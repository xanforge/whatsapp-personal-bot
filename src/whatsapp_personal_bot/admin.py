"""Admin privileges: owner identification, allowlist, PIN, audit, rate limits.

Security model
--------------
- Admins are identified ONLY by the ``ADMIN_NUMBERS`` env var
  (comma-separated WhatsApp numbers). No admin number is hardcoded.
- Optional ``ADMIN_PIN`` env var gates sensitive commands. PINs are compared
  in constant time and are never logged or stored.
- ``sender=None`` means local CLI/simulation on the owner's own machine and
  is treated as the owner. Any real WhatsApp sender is checked.
- Non-admin, non-allowed senders get only /help and about (plus a limited
  demo command when PUBLIC_DEMO=1). Personal data is denied by default.
- Allowed users (added by an admin with /allow) may use the bot's commands.
  WARNING: this is a single-owner database, so allowed users share the same
  personal data. Only allow people you trust with it.
"""
from __future__ import annotations
import hmac, json, os, re
from datetime import datetime, timedelta, timezone

def normalize_number(raw):
    """Normalize a WhatsApp number to digits-only international form.

    '+234 703 795 0212' -> '2347037950212'; '00234...' -> '234...';
    Nigerian local '07037950212' (11 digits) -> '2347037950212'.
    Returns '' for empty/invalid input.
    """
    digits = re.sub(r"\D", "", str(raw or ""))
    if digits.startswith("00"):
        digits = digits[2:]
    if len(digits) == 11 and digits.startswith("0"):
        digits = "234" + digits[1:]  # Nigerian local format convenience
    return digits if 7 <= len(digits) <= 15 else ""

def mask_number(number):
    n = normalize_number(number)
    return f"{n[:4]}****{n[-3:]}" if len(n) > 7 else "****"

def admin_numbers(explicit=None):
    """Admin set from explicit arg or ADMIN_NUMBERS env (never hardcoded)."""
    if explicit is not None:
        raw = explicit if isinstance(explicit, (list, tuple, set)) else str(explicit).split(",")
    else:
        raw = os.environ.get("ADMIN_NUMBERS", "").split(",")
    return {n for n in (normalize_number(x) for x in raw) if n}

def is_admin(sender, explicit=None):
    if sender is None:
        return True  # local CLI / simulation on owner's machine
    n = normalize_number(sender)
    return bool(n) and n in admin_numbers(explicit)

def is_allowed(conn, sender):
    n = normalize_number(sender)
    if not n:
        return False
    row = conn.execute("SELECT 1 FROM users WHERE number=? AND role='allowed'", (n,)).fetchone()
    return row is not None

def record_user(conn, sender, now, role_hint=None):
    """Track seen users + message counts for /stats and /users."""
    n = normalize_number(sender)
    if not n:
        return
    ts = now.isoformat(timespec="seconds")
    conn.execute(
        "INSERT INTO users(number,role,first_seen,last_seen,msg_count) VALUES(?,?,?,?,1) "
        "ON CONFLICT(number) DO UPDATE SET last_seen=excluded.last_seen, msg_count=msg_count+1",
        (n, role_hint or "guest", ts, ts))
    conn.commit()

def audit(conn, actor, action, detail, now):
    """Append-only audit log. Never pass tokens/PINs as detail."""
    conn.execute("INSERT INTO audit_log(ts,actor,action,detail) VALUES(?,?,?,?)",
                 (now.isoformat(timespec="seconds"),
                  mask_number(actor) if actor else "local", action, str(detail)[:300]))
    conn.commit()

def verify_pin(supplied, explicit_pin=None):
    """Constant-time PIN check. No PIN configured -> no PIN required."""
    expected = explicit_pin if explicit_pin is not None else os.environ.get("ADMIN_PIN", "")
    if not expected:
        return True
    if not supplied:
        return False
    return hmac.compare_digest(str(supplied), str(expected))

def pin_required(explicit_pin=None):
    expected = explicit_pin if explicit_pin is not None else os.environ.get("ADMIN_PIN", "")
    return bool(expected)

def extract_pin(text):
    """Pull trailing 'pin=1234' / 'pin 1234' from a command. Returns (text, pin)."""
    m = re.search(r"\s+pin[= ](\S+)\s*$", text or "", re.I)
    if m:
        return text[:m.start()].strip(), m.group(1)
    return (text or "").strip(), None

def rate_limited(conn, sender, now, limit=None):
    """Per-number sliding window: default 30 msgs/min (RATE_LIMIT_PER_MIN)."""
    if sender is None:
        return False
    n = normalize_number(sender)
    if not n:
        return True
    if limit is None:
        try:
            limit = int(os.environ.get("RATE_LIMIT_PER_MIN", "30"))
        except ValueError:
            limit = 30
    epoch = now.replace(tzinfo=timezone.utc).timestamp()
    conn.execute("DELETE FROM rate_events WHERE ts_epoch < ?", (epoch - 60,))
    count = conn.execute("SELECT COUNT(*) FROM rate_events WHERE number=? AND ts_epoch>=?",
                         (n, epoch - 60)).fetchone()[0]
    conn.execute("INSERT INTO rate_events(number,ts_epoch) VALUES(?,?)", (n, epoch))
    conn.commit()
    return count >= limit

def get_meta(conn, key, default=None):
    row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row[0] if row else default

def set_meta(conn, key, value):
    conn.execute("INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                 (key, str(value)))
    conn.commit()

def killswitch_on(conn):
    return get_meta(conn, "killswitch", "0") == "1"

def set_pending(conn, actor, action, payload, now, ttl_minutes=10):
    key = f"pending:{normalize_number(actor) or 'local'}"
    set_meta(conn, key, json.dumps({"action": action, "payload": payload,
                                    "expires": (now + timedelta(minutes=ttl_minutes)).isoformat()}))

def pop_pending(conn, actor, action, now):
    key = f"pending:{normalize_number(actor) or 'local'}"
    raw = get_meta(conn, key)
    if not raw:
        return None
    conn.execute("DELETE FROM meta WHERE key=?", (key,)); conn.commit()
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return None
    if data.get("action") != action:
        return None
    if datetime.fromisoformat(data["expires"]) < now:
        return None
    return data.get("payload")
