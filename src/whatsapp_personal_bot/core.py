
"""Core command parser + SQLite storage for the personal WhatsApp bot.

Pure stdlib. All personal data lives in a local SQLite file the user owns.
"""
from __future__ import annotations
import csv, os, re, sqlite3
from datetime import datetime, date, timedelta, timezone
from . import admin as _admin

GOAL_TARGET_USD = 6000.0
GOAL_DEADLINE = date(2027, 3, 31)

SCHEMA = """
CREATE TABLE IF NOT EXISTS money(id INTEGER PRIMARY KEY, kind TEXT, amount REAL, category TEXT, note TEXT, ts TEXT);
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS reminders(id INTEGER PRIMARY KEY, text TEXT, due TEXT, created TEXT, done INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS bars(id INTEGER PRIMARY KEY, text TEXT, ts TEXT);
CREATE TABLE IF NOT EXISTS trades(id INTEGER PRIMARY KEY, symbol TEXT, model TEXT, grade TEXT, result TEXT, r REAL, ts TEXT);
CREATE TABLE IF NOT EXISTS pipeline(id INTEGER PRIMARY KEY, name TEXT UNIQUE, status TEXT, ts TEXT);
CREATE TABLE IF NOT EXISTS habits(id INTEGER PRIMARY KEY, name TEXT, day TEXT, UNIQUE(name, day));
CREATE TABLE IF NOT EXISTS users(number TEXT PRIMARY KEY, role TEXT, first_seen TEXT, last_seen TEXT, msg_count INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS audit_log(id INTEGER PRIMARY KEY, ts TEXT, actor TEXT, action TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS rate_events(id INTEGER PRIMARY KEY, number TEXT, ts_epoch REAL);
CREATE TABLE IF NOT EXISTS outbox(id INTEGER PRIMARY KEY, number TEXT, message TEXT, ts TEXT, status TEXT DEFAULT 'queued');
"""

def connect(path=":memory:"):
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    return conn

def _now(now=None):
    return now or datetime.now(timezone.utc).replace(tzinfo=None)

def _money(v):
    return f"${v:,.2f}" if abs(v) < 10000 and v != int(v) else f"{v:,.0f}"

HELP = """*Personal Bot* — commands:
• spent 500 transport / income 50000 salary
• balance — money summary
• saved 250 / goal — $6k by Mar 2027 tracker + weekly pace
• remind me tomorrow 9am <text> / reminders
• save bar <lyrics> / bars
• log trade XAUUSD SNRC1 A win 3R / trades
• applied <name> / pipeline / status <name> | <status>
• habit <name> / habits
• daily summary
• /help · /admin (owner only)"""

def _parse_reminder(rest, now):
    # tomorrow 9am X | today 18:30 X | 2026-12-12 09:00 X | in 2 hours X
    rest = rest.strip()
    m = re.match(r"in (\d+) (hour|hours|minute|minutes|day|days)\s+(.+)", rest, re.I)
    if m:
        n, unit, text = int(m.group(1)), m.group(2).lower(), m.group(3)
        delta = timedelta(hours=n) if unit.startswith("hour") else timedelta(minutes=n) if unit.startswith("minute") else timedelta(days=n)
        return now + delta, text
    m = re.match(r"(tomorrow|today)\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\s+(.+)", rest, re.I)
    if m:
        day = now.date() + (timedelta(days=1) if m.group(1).lower() == "tomorrow" else timedelta())
        hh, mm, ap = int(m.group(2)), int(m.group(3) or 0), (m.group(4) or "").lower()
        if ap == "pm" and hh < 12: hh += 12
        if ap == "am" and hh == 12: hh = 0
        return datetime.combine(day, datetime.min.time()).replace(hour=hh, minute=mm), m.group(5)
    m = re.match(r"(\d{4}-\d{2}-\d{2})\s+(\d{1,2}):(\d{2})\s+(.+)", rest)
    if m:
        d = date.fromisoformat(m.group(1))
        return datetime.combine(d, datetime.min.time()).replace(hour=int(m.group(2)), minute=int(m.group(3))), m.group(4)
    return None, rest

def goal_config(conn):
    try:
        target = float(_admin.get_meta(conn, "goal_target", GOAL_TARGET_USD))
    except (TypeError, ValueError):
        target = GOAL_TARGET_USD
    try:
        deadline = date.fromisoformat(_admin.get_meta(conn, "goal_deadline", GOAL_DEADLINE.isoformat()))
    except (TypeError, ValueError):
        deadline = GOAL_DEADLINE
    currency = _admin.get_meta(conn, "currency", "$") or "$"
    return target, deadline, currency

def goal_status(conn, now=None):
    now = _now(now)
    target, deadline, _cur = goal_config(conn)
    row = conn.execute("SELECT value FROM meta WHERE key='goal_saved'").fetchone()
    saved = float(row[0]) if row else 0.0
    days_left = max((deadline - now.date()).days, 0)
    weeks_left = days_left / 7 if days_left else 0
    remaining = max(target - saved, 0)
    pace = remaining / weeks_left if weeks_left else remaining
    pct = saved / target * 100 if target else 0
    return saved, remaining, days_left, pace, pct

def _handle_personal(conn, text, now=None):
    now = _now(now)
    raw = (text or "").strip()
    low = raw.lower()
    ts = now.isoformat(timespec="seconds")
    if not raw or low in ("/help", "help", "menu", "hi", "hello"):
        return HELP
    m = re.match(r"(spent|expense|paid)\s+([\d,]+(?:\.\d+)?)\s*(.*)", low)
    if m:
        amt = float(m.group(2).replace(",", "")); cat = (m.group(3) or "general").strip()
        conn.execute("INSERT INTO money(kind,amount,category,note,ts) VALUES('expense',?,?,?,?)", (amt, cat, raw, ts)); conn.commit()
        return f"Logged expense {_money(amt)} — {cat}."
    m = re.match(r"(income|earned|received|salary)\s+([\d,]+(?:\.\d+)?)\s*(.*)", low)
    if m:
        amt = float(m.group(2).replace(",", "")); cat = (m.group(3) or m.group(1)).strip()
        conn.execute("INSERT INTO money(kind,amount,category,note,ts) VALUES('income',?,?,?,?)", (amt, cat, raw, ts)); conn.commit()
        return f"Logged income {_money(amt)} — {cat}."
    if low in ("balance", "money", "money summary"):
        inc = conn.execute("SELECT COALESCE(SUM(amount),0) FROM money WHERE kind='income'").fetchone()[0]
        exp = conn.execute("SELECT COALESCE(SUM(amount),0) FROM money WHERE kind='expense'").fetchone()[0]
        top = conn.execute("SELECT category,SUM(amount) s FROM money WHERE kind='expense' GROUP BY category ORDER BY s DESC LIMIT 3").fetchall()
        lines = [f"Income {_money(inc)} · Expenses {_money(exp)} · Net {_money(inc-exp)}"]
        if top: lines.append("Top spend: " + ", ".join(f"{c} {_money(s)}" for c, s in top))
        return "\n".join(lines)
    m = re.match(r"(saved|save|goal saved)\s+\$?([\d,]+(?:\.\d+)?)", low)
    if m:
        amt = float(m.group(2).replace(",", ""))
        saved, *_ = goal_status(conn, now); saved += amt
        conn.execute("INSERT INTO meta(key,value) VALUES('goal_saved',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (str(saved),)); conn.commit()
        s, rem, days, pace, pct = goal_status(conn, now)
        tgt, dl, cur = goal_config(conn)
        return f"Goal: {cur}{s:,.0f} / {cur}{tgt:,.0f} ({pct:.1f}%). {cur}{rem:,.0f} left, {days} days — save ~{cur}{pace:,.2f}/week."
    if low in ("goal", "goal status", "$6k", "6k"):
        s, rem, days, pace, pct = goal_status(conn, now)
        tgt, dl, cur = goal_config(conn)
        return f"Goal: {cur}{s:,.0f} / {cur}{tgt:,.0f} ({pct:.1f}%) by {dl:%d %b %Y}. {cur}{rem:,.0f} left, {days} days — pace ~{cur}{pace:,.2f}/week."
    if low.startswith("remind me "):
        due, text_r = _parse_reminder(raw[10:], now)
        if due is None:
            return "Try: remind me tomorrow 9am call the lawyer"
        conn.execute("INSERT INTO reminders(text,due,created) VALUES(?,?,?)", (text_r, due.isoformat(timespec="minutes"), ts)); conn.commit()
        return f"Reminder set for {due:%a %d %b %H:%M}: {text_r}"
    if low in ("reminders", "due", "due reminders"):
        rows = conn.execute("SELECT id,text,due FROM reminders WHERE done=0 ORDER BY due").fetchall()
        if not rows: return "No pending reminders."
        return "\n".join(f"#{i} {d} — {t}" for i, t, d in rows)
    m = re.match(r"done reminder\s+(\d+)", low)
    if m:
        conn.execute("UPDATE reminders SET done=1 WHERE id=?", (int(m.group(1)),)); conn.commit()
        return f"Reminder #{m.group(1)} done. ✅"
    if low.startswith("save bar ") or low.startswith("bar:"):
        bar = raw[9:].strip() if low.startswith("save bar ") else raw[4:].strip()
        if not bar: return "Send: save bar <your lyrics>"
        conn.execute("INSERT INTO bars(text,ts) VALUES(?,?)", (bar, ts)); conn.commit()
        n = conn.execute("SELECT COUNT(*) FROM bars").fetchone()[0]
        return f"Bar saved to vault 🎤 ({n} total)"
    if low in ("bars", "list bars", "my bars"):
        rows = conn.execute("SELECT text FROM bars ORDER BY id DESC LIMIT 10").fetchall()
        return "\n".join(f"• {r[0]}" for r in rows) if rows else "Vault empty. Send: save bar <lyrics>"
    m = re.match(r"log trade\s+(\S+)\s+(\S+)\s+([ab])\s+(win|loss|be|breakeven)\s+(-?[\d.]+)r", low)
    if m:
        sym, model, grade, result, r = m.group(1).upper(), m.group(2).upper(), m.group(3).upper(), m.group(4), float(m.group(5))
        if result == "loss" and r > 0: r = -r
        if result in ("be", "breakeven"): r = 0.0
        conn.execute("INSERT INTO trades(symbol,model,grade,result,r,ts) VALUES(?,?,?,?,?,?)", (sym, model, grade, result, r, ts)); conn.commit()
        return f"Trade logged: {sym} {model} grade {grade} {result} {r:+.1f}R"
    if low in ("trades", "trade stats", "journal", "sev stats"):
        rows = conn.execute("SELECT result,r,model,grade FROM trades").fetchall()
        if not rows: return "No trades logged. Try: log trade XAUUSD SNRC1 A win 3R"
        wins = sum(1 for r in rows if r[1] > 0); total_r = sum(r[1] for r in rows)
        by_model = {}
        for _, r, model, _g in rows: by_model.setdefault(model, []).append(r)
        lines = [f"Trades {len(rows)} · Win rate {wins/len(rows)*100:.0f}% · Total {total_r:+.1f}R · Expectancy {total_r/len(rows):+.2f}R"]
        lines += [f"{m}: n={len(v)} {sum(v):+.1f}R" for m, v in sorted(by_model.items())]
        return "\n".join(lines)
    m = re.match(r"applied\s+(.+)", raw, re.I)
    if m:
        name = m.group(1).strip()
        conn.execute("INSERT INTO pipeline(name,status,ts) VALUES(?,?,?) ON CONFLICT(name) DO UPDATE SET status='applied',ts=excluded.ts", (name, "applied", ts)); conn.commit()
        return f"Pipeline: {name} — applied."
    m = re.match(r"status\s+(.+?)\s*\|\s*(.+)", raw, re.I)
    if m:
        name, status = m.group(1).strip(), m.group(2).strip()
        conn.execute("INSERT INTO pipeline(name,status,ts) VALUES(?,?,?) ON CONFLICT(name) DO UPDATE SET status=excluded.status,ts=excluded.ts", (name, status, ts)); conn.commit()
        return f"Pipeline: {name} — {status}."
    if low in ("pipeline", "applications", "jobs"):
        rows = conn.execute("SELECT name,status FROM pipeline ORDER BY ts DESC").fetchall()
        return "\n".join(f"• {n} — {s}" for n, s in rows) if rows else "Pipeline empty. Send: applied <name>"
    m = re.match(r"(habit|checkin|check-in)\s+(.+)", low)
    if m:
        name = m.group(2).strip()
        conn.execute("INSERT OR IGNORE INTO habits(name,day) VALUES(?,?)", (name, now.date().isoformat())); conn.commit()
        n = conn.execute("SELECT COUNT(*) FROM habits WHERE name=?", (name,)).fetchone()[0]
        return f"Habit '{name}' checked in ✅ ({n} days total)"
    if low in ("habits",):
        rows = conn.execute("SELECT name,COUNT(*) FROM habits GROUP BY name ORDER BY 2 DESC").fetchall()
        return "\n".join(f"• {n}: {c} days" for n, c in rows) if rows else "No habits yet. Send: habit gym"
    if low in ("daily summary", "summary", "today"):
        s, rem, days, pace, pct = goal_status(conn, now)
        due = conn.execute("SELECT COUNT(*) FROM reminders WHERE done=0 AND due<=?", ((now+timedelta(days=1)).isoformat(),)).fetchone()[0]
        pipe = conn.execute("SELECT COUNT(*) FROM pipeline").fetchone()[0]
        bars = conn.execute("SELECT COUNT(*) FROM bars").fetchone()[0]
        tgt, dl, cur = goal_config(conn)
        return (f"Daily summary — Goal {cur}{s:,.0f}/{cur}{tgt:,.0f} ({pct:.1f}%, pace {cur}{pace:,.2f}/wk) · "
                f"Reminders due soon: {due} · Pipeline: {pipe} · Bars in vault: {bars}\n"
                + _handle_personal(conn, "balance", now))
    return "Didn't catch that. Send /help for commands."

def export_csv(conn, outdir):
    os.makedirs(outdir, exist_ok=True)
    written = []
    for table in ("money", "reminders", "bars", "trades", "pipeline", "habits", "users", "audit_log"):
        cur = conn.execute(f"SELECT * FROM {table}")
        path = os.path.join(outdir, f"{table}.csv")
        with open(path, "w", newline="") as f:
            wtr = csv.writer(f); wtr.writerow([d[0] for d in cur.description]); wtr.writerows(cur.fetchall())
        written.append(path)
    return written

DEMO_MESSAGES = [
    "/help", "income 50000 salary", "spent 500 transport", "spent 2000 food", "balance",
    "saved 250", "goal", "remind me tomorrow 9am send Peng WhatsApp pitch", "reminders",
    "save bar Cause I feel like Bruce when I go batshit, I'm fantastic", "bars",
    "log trade XAUUSD SNRC1 A win 3R", "log trade GER40 QM B loss 1R", "trades",
    "applied Heinrich Logistics", "status Heinrich Logistics | awaiting reply", "pipeline",
    "habit outreach", "habits", "daily summary",
]

DEMO_ADMIN = "2347000000001"      # fictional demo owner number
DEMO_STRANGER = "2347000000999"   # fictional stranger
DEMO_ALLOWED = "2347000000002"    # fictional allowed user
DEMO_PIN = "1234"                 # demo only - real PIN comes from ADMIN_PIN env

def run_demo(now=None):
    conn = connect(":memory:")
    out = []
    for msg in DEMO_MESSAGES:
        out.append(f"You: {msg}")
        out.append(f"Bot: {handle_message(conn, msg, now=now)}")
    out.append("\n--- Admin privileges demo (fictional numbers/PIN) ---")
    def as_user(label, number, msg):
        out.append(f"{label}: {msg}")
        reply = handle_message(conn, msg, now=now, sender=number,
                               admin_numbers=[DEMO_ADMIN], admin_pin=DEMO_PIN)
        out.append(f"Bot: {reply if reply else '(no reply - killswitch)'}")
    as_user("Stranger", DEMO_STRANGER, "balance")
    as_user("Stranger", DEMO_STRANGER, "/stats")
    as_user("Admin", DEMO_ADMIN, "/admin")
    as_user("Admin", DEMO_ADMIN, f"/allow +{DEMO_ALLOWED} pin={DEMO_PIN}")
    as_user("Allowed", DEMO_ALLOWED, "goal")
    as_user("Admin", DEMO_ADMIN, "/stats")
    as_user("Admin", DEMO_ADMIN, "/users")
    as_user("Admin", DEMO_ADMIN, f"/config set goal_target 6000 pin={DEMO_PIN}")
    as_user("Admin", DEMO_ADMIN, "/config")
    as_user("Admin", DEMO_ADMIN, "/broadcast Sprint update: first gig by 20 Dec!")
    as_user("Admin", DEMO_ADMIN, f"/broadcast confirm pin={DEMO_PIN}")
    as_user("Admin", DEMO_ADMIN, f"/killswitch on pin={DEMO_PIN}")
    as_user("Stranger", DEMO_STRANGER, "/help")
    as_user("Admin", DEMO_ADMIN, f"/killswitch off pin={DEMO_PIN}")
    as_user("Admin", DEMO_ADMIN, "/export")
    as_user("Admin", DEMO_ADMIN, "/backup")
    as_user("Admin", DEMO_ADMIN, "/audit")
    as_user("Admin", DEMO_ADMIN, f"/revoke +{DEMO_ALLOWED} pin={DEMO_PIN}")
    return "\n".join(out)

# ---------------------------------------------------------------- admin layer
ABOUT = ("*Personal Bot* by XanForge — a private assistant for its owner: "
         "expenses, goal tracking, reminders, notes, trade journal and pipeline. "
         "Personal data is private; only the owner/admin can access it. Send /help.")
PUBLIC_HELP = ("*Personal Bot*\n• /help — this menu\n• about — what this bot is\n"
               "Personal commands are owner-only. Ask the owner to /allow your number if you need access.")
ADMIN_HELP = """*Admin menu* 👑
• /admin — this menu
• /stats — users, messages, record counts
• /users — list known/allowed users (masked)
• /allow <number> · /revoke <number> — grant/remove bot access (shared data!)
• /config — view · /config set goal_target 6000 · goal_deadline 2027-03-31 · currency $
• /export — CSV-style summary of all records
• /backup — database info + how to back up
• /killswitch on|off|status — pause replies to everyone except admin
• /broadcast <msg> — to allowed users only, asks to confirm first
• /reset — wipe personal data (confirm phrase + PIN if set)
• /audit — recent admin actions
Sensitive commands take pin=<PIN> when ADMIN_PIN is set. All admin actions are audit-logged."""

def _counts(conn):
    tables = ("money", "reminders", "bars", "trades", "pipeline", "habits", "users", "audit_log", "outbox")
    return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables}

def _pin_ok(conn, sender, supplied, explicit_pin, now, action):
    if _admin.verify_pin(supplied, explicit_pin):
        return True
    _admin.audit(conn, sender, "pin_failed", action, now)
    return False

def _handle_admin(conn, raw, sender, now, explicit_pin):
    low = raw.lower().strip()
    body, pin = _admin.extract_pin(raw.strip())
    blow = body.lower()
    actor = sender
    if blow in ("/admin", "admin"):
        return ADMIN_HELP
    if blow in ("/stats", "stats"):
        c = _counts(conn)
        msgs = conn.execute("SELECT COALESCE(SUM(msg_count),0) FROM users").fetchone()[0]
        allowed = conn.execute("SELECT COUNT(*) FROM users WHERE role='allowed'").fetchone()[0]
        return (f"*Stats* 📊\nUsers seen: {c['users']} (allowed {allowed}) · Messages: {msgs}\n"
                f"Money {c['money']} · Reminders {c['reminders']} · Bars {c['bars']} · Trades {c['trades']} · "
                f"Pipeline {c['pipeline']} · Habits {c['habits']}\nAudit entries: {c['audit_log']} · "
                f"Killswitch: {'ON' if _admin.killswitch_on(conn) else 'off'}")
    if blow in ("/users", "/users list", "users"):
        rows = conn.execute("SELECT number,role,msg_count,last_seen FROM users ORDER BY last_seen DESC LIMIT 20").fetchall()
        if not rows:
            return "No users seen yet."
        return "\n".join(f"• {_admin.mask_number(n)} — {r} · {m} msgs · last {ls}" for n, r, m, ls in rows)
    m = re.match(r"/(allow|revoke)\s+(\+?[\d\s-]+)$", body, re.I)
    if m:
        if not _pin_ok(conn, actor, pin, explicit_pin, now, m.group(1)):
            return "Wrong or missing PIN. Try: /allow <number> pin=<PIN>"
        number = _admin.normalize_number(m.group(2))
        if not number:
            return "That number doesn't look valid. Use international format, e.g. /allow +2347037950212"
        ts = now.isoformat(timespec="seconds")
        if m.group(1).lower() == "allow":
            conn.execute("INSERT INTO users(number,role,first_seen,last_seen,msg_count) VALUES(?,'allowed',?,?,0) "
                         "ON CONFLICT(number) DO UPDATE SET role='allowed'", (number, ts, ts)); conn.commit()
            _admin.audit(conn, actor, "allow", _admin.mask_number(number), now)
            return (f"Allowed {_admin.mask_number(number)} ✅ They can now use bot commands. "
                    "Note: data is shared single-owner data — only allow people you trust.")
        conn.execute("UPDATE users SET role='guest' WHERE number=?", (number,)); conn.commit()
        _admin.audit(conn, actor, "revoke", _admin.mask_number(number), now)
        return f"Revoked {_admin.mask_number(number)}. They now get /help + about only."
    if blow in ("/config", "/config view"):
        tgt, dl, cur = goal_config(conn)
        return (f"*Config*\ngoal_target = {tgt:,.0f}\ngoal_deadline = {dl.isoformat()}\ncurrency = {cur}\n"
                f"killswitch = {'on' if _admin.killswitch_on(conn) else 'off'}\n"
                "Set with: /config set <key> <value>")
    m = re.match(r"/config\s+set\s+(\w+)\s+(.+)$", body, re.I)
    if m:
        if not _pin_ok(conn, actor, pin, explicit_pin, now, "config_set"):
            return "Wrong or missing PIN. Try: /config set goal_target 6000 pin=<PIN>"
        key, value = m.group(1).lower(), m.group(2).strip()
        if key == "goal_target":
            try:
                v = float(value.replace(",", ""))
                assert v > 0
            except (ValueError, AssertionError):
                return "goal_target must be a positive number."
            _admin.set_meta(conn, key, v)
        elif key == "goal_deadline":
            try:
                date.fromisoformat(value)
            except ValueError:
                return "goal_deadline must be YYYY-MM-DD."
            _admin.set_meta(conn, key, value)
        elif key == "currency":
            if len(value) > 4:
                return "currency should be a symbol/code up to 4 chars, e.g. $ or NGN."
            _admin.set_meta(conn, key, value)
        else:
            return "Unknown key. Allowed: goal_target, goal_deadline, currency."
        _admin.audit(conn, actor, "config_set", f"{key}={value}", now)
        return f"Config updated: {key} = {value} ✅"
    if blow == "/export":
        c = _counts(conn)
        inc = conn.execute("SELECT COALESCE(SUM(amount),0) FROM money WHERE kind='income'").fetchone()[0]
        exp = conn.execute("SELECT COALESCE(SUM(amount),0) FROM money WHERE kind='expense'").fetchone()[0]
        s, rem, days, pace, pct = goal_status(conn, now)
        _admin.audit(conn, actor, "export", "summary", now)
        return ("*Export summary* (full CSVs via CLI: ./run.sh export)\n"
                + "\n".join(f"{k},{v}" for k, v in c.items())
                + f"\nincome_total,{inc:.2f}\nexpense_total,{exp:.2f}\ngoal_saved,{s:.2f}\ngoal_pct,{pct:.1f}")
    if blow == "/backup":
        db_path = "in-memory (simulation)"
        try:
            row = conn.execute("PRAGMA database_list").fetchone()
            if row and row[2]:
                db_path = row[2]
        except Exception:
            pass
        size = os.path.getsize(db_path) if db_path and os.path.exists(db_path) else 0
        return (f"*Backup*\nDatabase: {db_path} ({size} bytes)\n"
                "Back up by copying that SQLite file somewhere safe (it contains ALL personal data — "
                "treat it like a password). Restore = put the file back and restart. "
                "CSV export: ./run.sh export")
    m = re.match(r"/killswitch\s+(on|off|status)$", blow)
    if m:
        if m.group(1) == "status":
            return f"Killswitch is {'ON — replies paused except admin' if _admin.killswitch_on(conn) else 'off'}."
        if not _pin_ok(conn, actor, pin, explicit_pin, now, "killswitch"):
            return "Wrong or missing PIN. Try: /killswitch on pin=<PIN>"
        _admin.set_meta(conn, "killswitch", "1" if m.group(1) == "on" else "0")
        _admin.audit(conn, actor, "killswitch", m.group(1), now)
        return ("Killswitch ON 🛑 Bot replies paused for everyone except admin. /killswitch off to resume."
                if m.group(1) == "on" else "Killswitch off ✅ Bot replies resumed.")
    if blow == "/broadcast confirm":
        payload = _admin.pop_pending(conn, actor, "broadcast", now)
        if not payload:
            return "No pending broadcast (or it expired). Start with /broadcast <message>."
        if not _pin_ok(conn, actor, pin, explicit_pin, now, "broadcast"):
            return "Wrong or missing PIN. Nothing sent."
        recipients = [r[0] for r in conn.execute("SELECT number FROM users WHERE role='allowed'").fetchall()]
        ts = now.isoformat(timespec="seconds")
        for number in recipients:
            conn.execute("INSERT INTO outbox(number,message,ts) VALUES(?,?,?)", (number, payload, ts))
        conn.commit()
        _admin.audit(conn, actor, "broadcast", f"to {len(recipients)} allowed users", now)
        return (f"Broadcast queued to {len(recipients)} allowed user(s) 📣\n"
                "⚠️ WhatsApp Cloud API: free-form messages only reach users inside the 24-hour "
                "customer-service window; outside it you must use an approved template message.")
    if blow == "/broadcast cancel":
        _admin.pop_pending(conn, actor, "broadcast", now)
        return "Broadcast cancelled. Nothing sent."
    m = re.match(r"/broadcast\s+(.+)$", body, re.I | re.S)
    if m:
        recipients = conn.execute("SELECT COUNT(*) FROM users WHERE role='allowed'").fetchone()[0]
        _admin.set_pending(conn, actor, "broadcast", m.group(1).strip(), now)
        pin_hint = " pin=<PIN>" if _admin.pin_required(explicit_pin) else ""
        return (f"Broadcast to {recipients} allowed user(s) only:\n\"{m.group(1).strip()}\"\n"
                f"Reply /broadcast confirm{pin_hint} within 10 minutes to send, or /broadcast cancel.\n"
                "⚠️ Outside the 24-hour window WhatsApp requires approved templates.")
    if blow == "/reset":
        _admin.set_pending(conn, actor, "reset", "1", now)
        pin_hint = " pin=<PIN>" if _admin.pin_required(explicit_pin) else ""
        return ("⚠️ This wipes ALL personal data: money, goal, reminders, bars, trades, pipeline, habits. "
                f"Users/config/audit are kept. Reply exactly: /reset confirm RESET{pin_hint} within 10 minutes.")
    m = re.match(r"/reset\s+confirm\s+(\S+)$", body, re.I)
    if m:
        if m.group(1) != "RESET":
            return "Reset aborted — confirm phrase must be exactly RESET."
        if not _admin.pop_pending(conn, actor, "reset", now):
            return "No pending reset (or it expired). Start with /reset."
        if not _pin_ok(conn, actor, pin, explicit_pin, now, "reset"):
            return "Wrong or missing PIN. Nothing deleted."
        for table in ("money", "reminders", "bars", "trades", "pipeline", "habits", "outbox"):
            conn.execute(f"DELETE FROM {table}")
        conn.execute("DELETE FROM meta WHERE key='goal_saved'"); conn.commit()
        _admin.audit(conn, actor, "reset", "personal data wiped", now)
        return "Personal data wiped 🧹 Fresh start. Users, config and audit log kept."
    if blow in ("/audit", "/audit log"):
        rows = conn.execute("SELECT ts,actor,action,detail FROM audit_log ORDER BY id DESC LIMIT 10").fetchall()
        return "\n".join(f"{ts} {a} {act}: {d}" for ts, a, act, d in rows) if rows else "Audit log empty."
    return None

def drain_outbox(conn):
    """Return queued broadcast messages and mark them sent (webhook layer sends)."""
    rows = conn.execute("SELECT id,number,message FROM outbox WHERE status='queued' ORDER BY id").fetchall()
    for row_id, _n, _m in rows:
        conn.execute("UPDATE outbox SET status='sent' WHERE id=?", (row_id,))
    conn.commit()
    return [{"number": n, "message": m} for _i, n, m in rows]

def handle_message(conn, text, now=None, sender=None, admin_numbers=None, admin_pin=None, public_demo=None):
    """Auth-gated entry point.

    sender=None -> local CLI/simulation (owner). Real WhatsApp senders must be
    admin (ADMIN_NUMBERS env) or allowed (/allow) to reach personal commands.
    Returns '' when the killswitch pauses replies to non-admins.
    """
    now = _now(now)
    raw = (text or "").strip()
    low = raw.lower()
    owner = _admin.is_admin(sender, admin_numbers)
    if sender is not None:
        _admin.record_user(conn, sender, now, "admin" if owner else None)
        if _admin.rate_limited(conn, sender, now):
            return "Slow down — rate limit hit. Try again in a minute."
    if _admin.killswitch_on(conn) and not owner:
        return ""  # paused: no reply to non-admins
    is_admin_cmd = low.startswith(("/admin", "/stats", "/users", "/allow", "/revoke", "/config",
                                   "/export", "/backup", "/killswitch", "/broadcast", "/reset", "/audit"))
    if is_admin_cmd:
        if not owner:
            _admin.audit(conn, sender, "admin_denied", low.split()[0], now)
            return "Admin only 👑 That command is reserved for the bot owner."
        out = _handle_admin(conn, raw, sender, now, admin_pin)
        if out is not None:
            return out
    if owner or sender is None or _admin.is_allowed(conn, sender):
        return _handle_personal(conn, raw, now)
    # Stranger: public surface only, personal data denied by default.
    if low in ("/help", "help", "menu", "hi", "hello", ""):
        return PUBLIC_HELP
    if low in ("about", "/about"):
        return ABOUT
    demo_on = public_demo if public_demo is not None else os.environ.get("PUBLIC_DEMO", "") == "1"
    if demo_on and low in ("demo", "/demo"):
        return ("Demo: this bot tracks expenses, goals, reminders, notes and a trade journal "
                "for its owner. Example owner commands: 'spent 500 transport', 'goal', 'daily summary'. "
                "Your data is not stored in demo mode.")
    return "🔒 Private bot — personal commands are owner-only. Send /help or about."
