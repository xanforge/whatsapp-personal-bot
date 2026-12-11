import os, sys, unittest
from datetime import datetime, timedelta
sys.path.insert(0, "src")
from whatsapp_personal_bot.core import connect, handle_message, drain_outbox
from whatsapp_personal_bot.admin import normalize_number, mask_number

NOW = datetime(2026, 12, 11, 20, 0)
ADMIN = "2347000000001"      # fictional
ALLOWED = "2347000000002"    # fictional
STRANGER = "2347000000999"   # fictional
PIN = "1234"

class AdminTests(unittest.TestCase):
    def setUp(self): self.c = connect(":memory:")
    def msg(self, text, sender=ADMIN, now=NOW, pin=PIN):
        return handle_message(self.c, text, now=now, sender=sender,
                              admin_numbers=[ADMIN], admin_pin=pin)
    def audit_actions(self):
        return [r[0] for r in self.c.execute("SELECT action FROM audit_log ORDER BY id")]

    def test_normalize_and_mask(self):
        self.assertEqual(normalize_number("+234 700 000 0001"), ADMIN)
        self.assertEqual(normalize_number("002347000000001"), ADMIN)
        self.assertEqual(normalize_number("07037950212"), "2347037950212")
        self.assertEqual(normalize_number(""), "")
        self.assertEqual(mask_number(ADMIN), "2347****001")

    def test_stranger_denied_personal_and_admin(self):
        self.msg("income 50000 salary")  # admin seeds data
        self.assertIn("Private bot", self.msg("balance", sender=STRANGER))
        self.assertIn("Admin only", self.msg("/stats", sender=STRANGER))
        self.assertIn("Admin only", self.msg("/killswitch on pin=1234", sender=STRANGER))
        self.assertIn("Personal Bot", self.msg("/help", sender=STRANGER))
        self.assertIn("XanForge", self.msg("about", sender=STRANGER))
        self.assertIn("admin_denied", self.audit_actions())

    def test_local_cli_is_owner(self):
        self.assertIn("Admin menu", handle_message(self.c, "/admin", now=NOW))
        self.assertIn("commands", handle_message(self.c, "/help", now=NOW))

    def test_allow_and_revoke(self):
        self.assertIn("Private bot", self.msg("goal", sender=ALLOWED))
        self.assertIn("PIN", self.msg(f"/allow +{ALLOWED}"))            # PIN required
        self.assertIn("PIN", self.msg(f"/allow +{ALLOWED} pin=9999"))   # wrong PIN
        self.assertIn("Allowed", self.msg(f"/allow +{ALLOWED} pin={PIN}"))
        self.assertIn("Goal:", self.msg("goal", sender=ALLOWED))
        self.assertIn("Admin only", self.msg("/stats", sender=ALLOWED))  # allowed != admin
        self.assertIn("Revoked", self.msg(f"/revoke +{ALLOWED} pin={PIN}"))
        self.assertIn("Private bot", self.msg("goal", sender=ALLOWED))
        self.assertEqual(self.audit_actions().count("pin_failed"), 2)
        self.assertIn("allow", self.audit_actions()); self.assertIn("revoke", self.audit_actions())

    def test_stats_users_export_backup(self):
        self.msg("spent 500 transport"); self.msg("balance", sender=STRANGER)
        stats = self.msg("/stats"); self.assertIn("Users seen: 2", stats); self.assertIn("Money 1", stats)
        users = self.msg("/users"); self.assertIn("2347****001", users); self.assertNotIn(ADMIN, users)
        self.assertIn("money,1", self.msg("/export"))
        self.assertIn("Backup", self.msg("/backup"))

    def test_config_goal_currency(self):
        self.assertIn("goal_target = 6,000", self.msg("/config"))
        self.assertIn("updated", self.msg(f"/config set goal_target 8000 pin={PIN}"))
        self.assertIn("updated", self.msg(f"/config set goal_deadline 2027-04-30 pin={PIN}"))
        self.assertIn("updated", self.msg(f"/config set currency NGN pin={PIN}"))
        self.assertIn("NGN0 / NGN8,000", self.msg("goal"))
        self.assertIn("positive number", self.msg(f"/config set goal_target -5 pin={PIN}"))
        self.assertIn("YYYY-MM-DD", self.msg(f"/config set goal_deadline soon pin={PIN}"))
        self.assertIn("Unknown key", self.msg(f"/config set token abc pin={PIN}"))

    def test_killswitch(self):
        self.msg(f"/allow +{ALLOWED} pin={PIN}")
        self.assertIn("Killswitch ON", self.msg(f"/killswitch on pin={PIN}"))
        self.assertEqual(self.msg("/help", sender=STRANGER), "")
        self.assertEqual(self.msg("goal", sender=ALLOWED), "")
        self.assertIn("Stats", self.msg("/stats"))  # admin unaffected
        self.assertIn("resumed", self.msg(f"/killswitch off pin={PIN}"))
        self.assertIn("Personal Bot", self.msg("/help", sender=STRANGER))

    def test_broadcast_confirm_flow(self):
        self.msg(f"/allow +{ALLOWED} pin={PIN}")
        self.assertIn("confirm", self.msg("/broadcast hello team"))
        self.assertEqual(drain_outbox(self.c), [])  # nothing queued before confirm
        self.assertIn("PIN", self.msg("/broadcast confirm"))  # PIN gate; pending consumed
        self.msg("/broadcast hello team")
        out = self.msg(f"/broadcast confirm pin={PIN}")
        self.assertIn("queued to 1", out); self.assertIn("24-hour", out)
        queued = drain_outbox(self.c)
        self.assertEqual(queued, [{"number": ALLOWED, "message": "hello team"}])
        self.assertEqual(drain_outbox(self.c), [])  # drained once
        self.assertIn("broadcast", self.audit_actions())

    def test_reset_requires_confirm_and_pin(self):
        self.msg("spent 500 transport"); self.msg("saved 250")
        self.assertIn("confirm RESET", self.msg("/reset"))
        self.assertIn("aborted", self.msg(f"/reset confirm yes pin={PIN}"))
        self.assertIn("Balance", self.msg("balance").replace("Income", "Balance"))  # data intact
        self.msg("/reset")
        self.assertIn("PIN", self.msg("/reset confirm RESET"))  # missing PIN, nothing deleted
        self.assertIn("500", self.msg("balance"))
        self.msg("/reset")
        self.assertIn("wiped", self.msg(f"/reset confirm RESET pin={PIN}"))
        self.assertIn("Net 0", self.msg("balance"))
        self.assertIn("reset", self.audit_actions())

    def test_no_pin_configured(self):
        self.assertIn("Allowed", self.msg(f"/allow +{ALLOWED}", pin=""))
        self.assertIn("Killswitch ON", self.msg("/killswitch on", pin=""))

    def test_rate_limit(self):
        for _ in range(30):
            self.msg("/help", sender=STRANGER)
        self.assertIn("rate limit", self.msg("/help", sender=STRANGER))
        later = NOW + timedelta(minutes=2)
        self.assertIn("Personal Bot", self.msg("/help", sender=STRANGER, now=later))

    def test_public_demo_opt_in(self):
        out = handle_message(self.c, "demo", now=NOW, sender=STRANGER,
                             admin_numbers=[ADMIN], admin_pin=PIN, public_demo=True)
        self.assertIn("Demo:", out)
        out = handle_message(self.c, "demo", now=NOW, sender=STRANGER,
                             admin_numbers=[ADMIN], admin_pin=PIN, public_demo=False)
        self.assertIn("Private bot", out)

    def test_env_admin_numbers(self):
        old = os.environ.get("ADMIN_NUMBERS")
        os.environ["ADMIN_NUMBERS"] = "+2347000000001, +2347000000003"
        try:
            out = handle_message(self.c, "/admin", now=NOW, sender="2347000000003", admin_pin="")
            self.assertIn("Admin menu", out)
        finally:
            if old is None: os.environ.pop("ADMIN_NUMBERS", None)
            else: os.environ["ADMIN_NUMBERS"] = old

if __name__ == "__main__":
    unittest.main()
