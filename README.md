# WhatsApp Personal Bot — proof of concept

A personal WhatsApp assistant for **Blxkhearted Xvn / Godbless Niboro (XanForge)**:
expenses, $6k goal tracking, reminders, rap-bars vault, SEV trade journal,
job/freelance pipeline and habits — controlled by plain WhatsApp-style messages.
Built phone-first as portfolio proof before any business/client bot.

> **Honest status:** this is a working proof-of-concept. The command engine,
> storage, webhook handler and simulation are real and tested. Going live on a
> real WhatsApp number uses the **official WhatsApp Cloud API**, which requires
> a Meta app, business verification for a production number, an HTTPS webhook,
> and template-message rules. Unofficial WhatsApp automation (scraping /
> reverse-engineered clients) risks a number ban and is **not** used here.

## Try it now (no credentials, no WhatsApp account)

```bash
./whatsapp-personal-bot demo          # fictional conversation, all features
./run.sh chat "spent 500 transport"  # one message, local SQLite
./run.sh chat "goal"
python3 scripts/build_zipapp.py && python3 dist/whatsapp-personal-bot.pyz demo
```

Windows: `run.bat demo`

## Commands

| Message | Does |
|---|---|
| `/help` | command list |
| `spent 500 transport` / `income 50000 salary` | log money |
| `balance` | income / expenses / net / top spend |
| `saved 250` / `goal` | $6,000 by 31 Mar 2027 tracker + weekly pace needed |
| `remind me tomorrow 9am <text>` / `reminders` / `done reminder 1` | reminders (also `in 2 hours …`, `2026-12-12 09:00 …`) |
| `save bar <lyrics>` / `bars` | rap bars vault 🎤 |
| `log trade XAUUSD SNRC1 A win 3R` / `trades` | SEV journal + win rate / R stats by model |
| `applied <name>` / `status <name> \| <status>` / `pipeline` | job & freelance pipeline |
| `habit outreach` / `habits` | daily check-ins |
| `daily summary` | goal + reminders + pipeline + bars + money |

Data: local SQLite (`personal_bot.sqlite3`), CSV export via `./run.sh export`.

## Admin privileges 👑

The owner gets full admin control; everyone else is locked out of personal
data by default.

**Setup:** set `ADMIN_NUMBERS` in env to your WhatsApp number(s),
comma-separated, international format (see `.env.example` — placeholder
only, never hardcode your number in code). Optionally set `ADMIN_PIN` to
gate sensitive commands. Local CLI/simulation (`./run.sh chat ...`) runs on
your own machine and is treated as owner; use
`./run.sh chat --from <number> <msg>` to simulate another sender.

| Who | Can do |
|---|---|
| **Admin** (in `ADMIN_NUMBERS`) | everything below + all personal commands |
| **Allowed** (`/allow`ed by admin) | personal commands — ⚠️ data is single-owner/shared, only allow people you trust |
| **Stranger** | `/help` and `about` only (+ limited `demo` if `PUBLIC_DEMO=1`); personal data denied |

| Admin command | Does |
|---|---|
| `/admin` | admin menu |
| `/stats` | users, message counts, record counts, killswitch state |
| `/users` | known/allowed users, numbers masked |
| `/allow <number>` / `/revoke <number>` | grant/remove bot access |
| `/config` / `/config set goal_target 6000` | view/set goal target, `goal_deadline YYYY-MM-DD`, `currency` |
| `/export` | CSV-style summary (full CSV files via `./run.sh export`) |
| `/backup` | database path/size + backup instructions |
| `/killswitch on\|off\|status` | pause replies to everyone except admin |
| `/broadcast <msg>` | allowed users only; requires `/broadcast confirm` within 10 min |
| `/reset` | wipe personal data; requires `/reset confirm RESET` (+ PIN) |
| `/audit` | recent admin actions |

**Security:** sensitive commands (allow/revoke, config set, killswitch,
broadcast confirm, reset) require `pin=<ADMIN_PIN>` when a PIN is set —
compared in constant time, never logged. Every admin action (including
denied attempts and PIN failures) is written to an audit log. Per-number
rate limit (default 30 msgs/min). Tokens/PINs live only in env vars.
Broadcasts respect WhatsApp rules: free-form messages only reach users
inside the 24-hour customer-service window; outside it, approved template
messages are required — the bot warns you before confirming.



## Go live on WhatsApp (official Cloud API)

1. Create a Meta developer app → add **WhatsApp** product. Meta gives a free
   **test number** + temporary token immediately — perfect for proof.
2. Set env vars (see `.env.example`): `WHATSAPP_TOKEN`,
   `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_VERIFY_TOKEN` (your random string),
   plus `ADMIN_NUMBERS` (your number) and optionally `ADMIN_PIN`.
3. Host the webhook over HTTPS: `./run.sh serve --port 8000` behind a free-tier
   host / tunnel (e.g. Render/Railway/Fly free tier, or ngrok/cloudflared for
   testing from a PC). Register `https://<host>/` as the webhook with your
   verify token; subscribe to `messages`.
4. Add your personal number as a test recipient, message the test number —
   replies come from this bot.
5. Production number later: Meta business verification + a dedicated number
   (a number registered to the Cloud API can't also use the normal WhatsApp
   app). Outside the 24-hour customer-service window you must use approved
   **template messages**; inside it, free-form replies like these are fine.
   Reminders therefore work best as replies/digests inside the window, or as
   approved templates.

Without env credentials the bot never calls Meta — `send_reply` reports
simulation mode. Secrets stay in env vars, never in code/chat.

## Development

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
make demo && make build
```

Stdlib-only Python 3.10+. CI runs tests + demo + zipapp on 3.10–3.12;
tagging `v*` publishes a release with the `.pyz`.

## Roadmap

Voice-note bars transcription, SEV level alerts into WhatsApp, weekly goal
digest template, then a business edition (catalogue/orders/appointments).

Built by XanForge — Telegram/WhatsApp bots & workflow automation.
Pilot builds $150–$250 · xandamaestro@gmail.com · +2347037950212 · github.com/xanforge

MIT © 2026 Godbless Niboro
