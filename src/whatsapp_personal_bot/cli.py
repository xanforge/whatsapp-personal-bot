
"""CLI: demo / chat / export / serve (webhook)."""
from __future__ import annotations
import argparse, json, os, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse, parse_qs
from .core import connect, handle_message, export_csv, run_demo, drain_outbox
from .webhook import verify_webhook, parse_payload, send_reply

def main(argv=None):
    ap = argparse.ArgumentParser(prog="whatsapp-personal-bot", description="Personal WhatsApp bot proof-of-concept (Cloud-API-ready + local simulation)")
    ap.add_argument("--db", default=os.environ.get("BOT_DB", "personal_bot.sqlite3"))
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("demo", help="run fictional simulation transcript, no credentials needed")
    c = sub.add_parser("chat", help="send one message locally (owner unless --from given)"); c.add_argument("message", nargs="+"); c.add_argument("--from", dest="sender", default=None, help="simulate a WhatsApp sender number for admin/allowlist testing")
    e = sub.add_parser("export", help="export CSVs"); e.add_argument("--out", default="exports")
    s = sub.add_parser("serve", help="run Cloud API webhook server"); s.add_argument("--port", type=int, default=8000)
    args = ap.parse_args(argv)
    if args.cmd in (None, "demo"):
        print(run_demo()); return 0
    conn = connect(args.db)
    if args.cmd == "chat":
        reply = handle_message(conn, " ".join(args.message), sender=args.sender)
        print(reply if reply else "(no reply - killswitch)"); return 0
    if args.cmd == "export":
        for p in export_csv(conn, args.out): print(p)
        return 0
    if args.cmd == "serve":
        expected = os.environ.get("WHATSAPP_VERIFY_TOKEN", "")
        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                q = parse_qs(urlparse(self.path).query)
                challenge = verify_webhook(q.get("hub.mode", [""])[0], q.get("hub.verify_token", [""])[0], q.get("hub.challenge", [""])[0], expected)
                if challenge is None:
                    self.send_response(403); self.end_headers(); return
                self.send_response(200); self.end_headers(); self.wfile.write(str(challenge).encode())
            def do_POST(self):
                length = int(self.headers.get("Content-Length", 0))
                payload = json.loads(self.rfile.read(length) or b"{}")
                for msg in parse_payload(payload):
                    reply = handle_message(conn, msg["text"], sender=msg["from"])
                    if reply:
                        print(send_reply(msg["from"], reply))
                    for queued in drain_outbox(conn):  # admin broadcasts to allowed users
                        print(send_reply(queued["number"], queued["message"]))
                self.send_response(200); self.end_headers()
            def log_message(self, *a): pass
        print(f"Webhook on :{args.port} (verify token {'set' if expected else 'NOT set'})")
        HTTPServer(("0.0.0.0", args.port), H).serve_forever()
    return 0

if __name__ == "__main__":
    sys.exit(main())
