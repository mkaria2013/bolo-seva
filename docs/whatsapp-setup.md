# WhatsApp setup

Bolo Seva can do two things over WhatsApp:

1. **Send the finished form** to the customer (the "Send to WhatsApp" button, and
   the question "shall I send it to your WhatsApp?" after the final yes).
2. **Run the whole conversation in a chat** (the WhatsApp bot): the customer
   writes or sends voice notes to your number and gets the form back there.

With nothing configured, neither shows. The app works exactly as before and the
form is downloaded.

> **Not yet proven against a real number.** The code for both providers below is
> tested against stand-ins only. Nobody has sent a real message from this
> repository. Expect to adjust small things the first time you connect one, and
> please note what you had to change.

## Which provider

| | Meta Cloud API (`WHATSAPP_PROVIDER=meta`) | Evolution API (`WHATSAPP_PROVIDER=evolution`) |
|---|---|---|
| What it is | Meta's official business API | A server that drives an ordinary WhatsApp account |
| Use it for | Real customers | A demo |
| Risk | Needs a verified business and an approved template | Unofficial: WhatsApp may block the number |

## Settings

Put these in `.env` (see `.env.example`). Never commit real values.

### Meta Cloud API

| Variable | What it is |
|---|---|
| `WHATSAPP_PROVIDER=meta` | switches the provider on |
| `META_WA_TOKEN` | the access token of your WhatsApp Business app |
| `META_WA_PHONE_NUMBER_ID` | the id of the sending phone number (not the number itself) |
| `META_WA_API_VERSION` | the Graph API version, default `v21.0`. **Check Meta's current version when you connect.** |
| `META_WA_TEMPLATE_NAME` | optional: an approved template with a **document header** |
| `META_WA_APP_SECRET` | for the bot: signs Meta's webhook calls |
| `META_WA_VERIFY_TOKEN` | for the bot: any secret you choose, typed again when you register the webhook |

**Template or no template.** WhatsApp lets a business write first only with an
approved template. Without `META_WA_TEMPLATE_NAME` the app sends a plain document,
which Meta accepts only within 24 hours of the customer's last message to you.
That is always the case in the bot (the customer wrote first). For the send
button at a desk it usually is not, so create a template:

- category: Utility
- header: Document
- body, in each language you use: a short line that says the form is attached,
  how the file opens, and "never share an OTP". The app sends the language code
  of the conversation (`gu`, `hi`, `en`).

**Webhook, for the bot.** Point your app's webhook at
`https://<your host>/api/whatsapp/webhook`, give the verify token, and subscribe
to messages. The app refuses every webhook call until `META_WA_APP_SECRET` is set.

### Evolution API

**Run one on this machine.** There is a compose file for it, so no account and
no business verification is needed:

```
export EVOLUTION_API_KEY=$(openssl rand -hex 24)
docker compose -f docker-compose.evolution.yml up -d
python backend/scripts/evolution_pair.py
```

The script creates the instance, writes the pairing QR to `evolution-qr.png`,
waits for the phone, and then prints the lines to put in `.env`. Scan the image
from the spare phone: WhatsApp > Settings > Linked devices > Link a device. The
code expires in under a minute; run the script again for a new one.

> **Use a spare number.** Evolution is not an official channel and WhatsApp's
> terms do not allow it. The account can be blocked without notice. Never pair
> a personal number or one a real customer depends on.

The server answers on **8081**, because 8080 is the application's own port. It
binds to `127.0.0.1` only: a global API key on an open port is a WhatsApp
account somebody else can send from. `docker compose -f
docker-compose.evolution.yml down -v` removes it and the paired session.

Verified on 6 December 2026 against Evolution API 2.3.8: the instance is
created, the QR is produced and scannable, and the connection state is
reported. Nothing beyond that was tried, because pairing needs a real phone.

| Variable | What it is |
|---|---|
| `WHATSAPP_PROVIDER=evolution` | switches the provider on |
| `EVOLUTION_API_URL` | the address of your Evolution server |
| `EVOLUTION_API_KEY` | its API key |
| `EVOLUTION_INSTANCE` | the instance name (the connected WhatsApp account) |
| `EVOLUTION_WEBHOOK_SECRET` | for the bot: a secret you choose |

**Webhook, for the bot.** Point the instance's webhook at
`https://<your host>/api/whatsapp/evolution` and send the secret either as the
header `X-Webhook-Secret` or as `?secret=...`. For voice notes, switch on
"webhook base64" so the audio arrives with the event; without it the bot asks the
customer to type.

The endpoints used are `message/sendMedia`, `message/sendText` (and the
`messages.upsert` event). Check them against the Evolution version you run.

## Voice notes

A voice note arrives as OGG/Opus. The app converts it with `ffmpeg`, which is
left out of the Docker image by default to keep it small:

```bash
docker compose build --build-arg WITH_FFMPEG=1 backend
```

Without ffmpeg, or without a speech provider, the bot answers a voice note with
"please type your answer". Text always works.

## What the customer gets

- The PDF is **encrypted (AES-256)**. The password is their date of birth as
  eight digits (day, month, year), or else the last six digits of the mobile
  number it was sent to. The message says which rule applies. It never contains
  the password.
- If no password is possible, nothing is sent and the form is offered for download.
- `DELIVERY_PDF_PASSWORD=off` turns the encryption off. Use it only on a test bench.

## Privacy

- A number is stored only as a hash (to find the customer's session) and, in the
  delivery record, masked (`XXXXXXXX3210`).
- In the bot, `DELETE` erases the customer's session and the link to their number.
- No message text and no number is written to a log.

Setting this up on your own computer from scratch, step by step:
[docs/whatsapp-on-another-pc.md](whatsapp-on-another-pc.md).

## Check that it works

Start with the script. It uses the application's own provider and settings, so
a pass means the real path works, and a failure names the setting to change.

```
cd backend
python scripts/verify_whatsapp.py --to +91XXXXXXXXXX              # preflight only
python scripts/verify_whatsapp.py --to +91XXXXXXXXXX --send       # really send
```

It sends nothing without `--send`, and then it asks for the last four digits of
the number first. The preflight prints which settings are present (never their
values), and the Graph API version. Useful flags:

| Flag | What it does |
|---|---|
| `--text-only` | A message with no file: tests the token by itself. |
| `--pdf <path>` | Send a real filled form instead of the test page. |
| `--protect` | Put a password on the PDF, as delivery does, and print it. |

Then the rest:

1. `GET /api/status` shows `whatsapp` with a provider that is ready.
2. Finish a form at the desk. "Send to WhatsApp" appears under the download button.
3. For the bot: send "hi" to the number. The greeting and the consent question
   come back.

A message id means the service took the message, not that the phone showed it.
Look at the phone.
