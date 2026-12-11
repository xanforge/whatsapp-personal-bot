
import sys, unittest
from datetime import datetime
sys.path.insert(0, "src")
from whatsapp_personal_bot.core import connect, handle_message, goal_status, run_demo, export_csv
from whatsapp_personal_bot.webhook import verify_webhook, parse_payload, send_reply
import tempfile, os

NOW = datetime(2026, 12, 11, 20, 0)

class BotTests(unittest.TestCase):
    def setUp(self): self.c = connect(":memory:")
    def msg(self, t): return handle_message(self.c, t, now=NOW)
    def test_help(self): self.assertIn("commands", self.msg("/help"))
    def test_expenses_balance(self):
        self.msg("income 50000 salary"); self.msg("spent 500 transport"); self.msg("spent 2000 food")
        out = self.msg("balance"); self.assertIn("47,500", out); self.assertIn("food", out)
    def test_goal_pace(self):
        out = self.msg("saved 250"); self.assertIn("250", out); self.assertIn("/week", out)
        s, rem, days, pace, pct = goal_status(self.c, NOW)
        self.assertEqual(s, 250); self.assertGreater(pace, 300); self.assertLess(pace, 450)
    def test_reminders(self):
        self.assertIn("Reminder set", self.msg("remind me tomorrow 9am call lawyer"))
        self.assertIn("call lawyer", self.msg("reminders"))
        self.msg("done reminder 1"); self.assertIn("No pending", self.msg("reminders"))
    def test_reminder_in_hours(self):
        self.assertIn("Reminder set", self.msg("remind me in 2 hours check charts"))
    def test_bars(self):
        self.msg("save bar Bruce when batshit fantastic")
        self.assertIn("Bruce when", self.msg("bars"))
    def test_journal_stats(self):
        self.msg("log trade XAUUSD SNRC1 A win 3R"); self.msg("log trade GER40 QM B loss 1R")
        out = self.msg("trades"); self.assertIn("50%", out); self.assertIn("+2.0R", out); self.assertIn("SNRC1", out)
    def test_pipeline(self):
        self.msg("applied Motu Novu"); self.msg("status Motu Novu | interview")
        self.assertIn("interview", self.msg("pipeline"))
    def test_habits(self):
        self.msg("habit outreach"); self.msg("habit outreach")
        self.assertIn("1 days", self.msg("habits"))
    def test_daily_summary(self):
        self.msg("saved 100"); self.assertIn("Daily summary", self.msg("daily summary"))
    def test_unknown(self): self.assertIn("/help", self.msg("blah blah"))
    def test_demo(self):
        out = run_demo(now=NOW)
        for needle in ("Goal:", "Bar saved", "Trade logged", "Daily summary"): self.assertIn(needle, out)
    def test_export(self):
        self.msg("spent 100 food")
        with tempfile.TemporaryDirectory() as td:
            files = export_csv(self.c, td)
            self.assertEqual(len(files), 8); self.assertTrue(os.path.exists(os.path.join(td, "money.csv")))
    def test_webhook_verify(self):
        self.assertEqual(verify_webhook("subscribe", "tok", "123", "tok"), "123")
        self.assertIsNone(verify_webhook("subscribe", "bad", "123", "tok"))
    def test_webhook_parse(self):
        payload = {"entry": [{"changes": [{"value": {"messages": [{"from": "2347000000000", "id": "wamid.1", "type": "text", "text": {"body": "balance"}}]}}]}]}
        msgs = parse_payload(payload)
        self.assertEqual(msgs[0]["text"], "balance"); self.assertEqual(msgs[0]["from"], "2347000000000")
    def test_send_reply_simulation_no_creds(self):
        out = send_reply("2347000000000", "hi", token="", phone_number_id="")
        # env may override empty? explicit empty falls back to env; in CI env unset
        if not os.environ.get("WHATSAPP_TOKEN"):
            self.assertFalse(out["sent"])

if __name__ == "__main__":
    unittest.main()
