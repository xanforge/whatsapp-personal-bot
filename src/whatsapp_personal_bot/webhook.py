
"""WhatsApp Cloud API webhook: verification, payload parsing, reply sending.

Official path only. Sending happens only when WHATSAPP_TOKEN and
WHATSAPP_PHONE_NUMBER_ID env vars are present; otherwise replies are
returned/logged locally (simulation). No unofficial automation.
"""
from __future__ import annotations
import hmac, json, os, urllib.request

def verify_webhook(mode, token, challenge, expected_token):
    if mode == "subscribe" and expected_token and token and hmac.compare_digest(str(token), str(expected_token)):
        return challenge
    return None

def parse_payload(payload):
    """Return list of {from, text, id} for incoming text messages."""
    out = []
    for entry in (payload or {}).get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            for msg in value.get("messages", []):
                if msg.get("type") == "text":
                    out.append({"from": msg.get("from", ""), "text": msg.get("text", {}).get("body", ""), "id": msg.get("id", "")})
    return out

def send_reply(to, text, token=None, phone_number_id=None, opener=None):
    token = token or os.environ.get("WHATSAPP_TOKEN")
    phone_number_id = phone_number_id or os.environ.get("WHATSAPP_PHONE_NUMBER_ID")
    if not token or not phone_number_id:
        return {"sent": False, "reason": "WHATSAPP_TOKEN / WHATSAPP_PHONE_NUMBER_ID not set (simulation)"}
    url = f"https://graph.facebook.com/v21.0/{phone_number_id}/messages"
    body = json.dumps({"messaging_product": "whatsapp", "to": to, "type": "text", "text": {"body": text}}).encode()
    req = urllib.request.Request(url, data=body, headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"}, method="POST")
    open_fn = opener or urllib.request.urlopen
    with open_fn(req, timeout=15) as resp:
        return {"sent": True, "status": getattr(resp, "status", 200)}
