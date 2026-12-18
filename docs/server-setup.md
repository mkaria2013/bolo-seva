# Bolo Seva on a server

This puts the full app, with the phone line, WhatsApp and email, on one Ubuntu
server (Oracle Always Free works). At the end you have
`https://<ip-with-dashes>.sslip.io` with a real HTTPS certificate.

You need:
- an Ubuntu 22.04 or 24.04 server with a public IP
- your keys: Sarvam, Exotel, Meta WhatsApp, SMTP

---

## Step 1. Open the ports

**Oracle Cloud console:** VCN → Security List → allow TCP **80** and **443**
from `0.0.0.0/0` (22 is open already).

**On the server** (Oracle's Ubuntu also blocks them inside the machine):

```bash
ssh -i ~/.ssh/oracle_bolo ubuntu@<server-ip>
sudo iptables -I INPUT 6 -p tcp --dport 80 -j ACCEPT
sudo iptables -I INPUT 6 -p tcp --dport 443 -j ACCEPT
sudo netfilter-persistent save
```

## Step 2. Get the code

```bash
sudo apt-get update && sudo apt-get install -y git
git clone <repo-url> bolo
cd bolo
```

## Step 3. Make the .env file

```bash
cp deploy/server.env.example .env
chmod 600 .env
nano .env
```

Fill the blanks. Make the two secrets with:

```bash
openssl rand -hex 24     # use one for TELEPHONY_WEBHOOK_SECRET, run again for STUDIO_TOKEN
```

| Block | Where the values come from |
|---|---|
| Speech | dashboard.sarvam.ai → API keys |
| Exotel | my.exotel.com → **API Credentials** (key, token, SID, region). ExoPhone number from **ExoPhones**. APP ID from **Apps**. |
| WhatsApp | developers.facebook.com → your app → WhatsApp → API Setup |
| Email | Vercel → bolo-seva-api → Settings → Environment Variables |

Leave `EXOTEL_APP_ID` empty if you have no Voicebot app yet (step 5 makes one).
Do not write `SITE_HOST` or `PUBLIC_BASE_URL`: the script does.

## Step 4. Start it

```bash
sudo bash deploy/server-setup.sh
```

It installs Docker, works out the address from the server's IP, gets the HTTPS
certificate and starts everything. The last line prints your address, for
example `https://140-245-10-20.sslip.io`. Open it in a browser.

The first build on a small ARM server takes 5 to 10 minutes.

## Step 5. Point Exotel at the server

1. my.exotel.com → **Apps** → your Bolo Seva app → **Edit**
   (no app yet: **CREATE**, drag **Voicebot** into "Call Start", **Hangup** into its "Next").
2. Click the **Voicebot** box and put this URL in it:
   ```
   https://<your-address>/api/telephony/exotel/answer?secret=<TELEPHONY_WEBHOOK_SECRET>
   ```
3. Untick **Record this?** → **SAVE**.
4. New app: put its **APP ID** in `.env` as `EXOTEL_APP_ID=`, then run
   `sudo bash deploy/server-setup.sh` again. Then **ExoPhones** → your number →
   choose this app → save.

## Step 6. Point WhatsApp at the server (only for the WhatsApp bot)

developers.facebook.com → your app → WhatsApp → Configuration → Webhook:
- Callback URL: `https://<your-address>/api/whatsapp/webhook`
- Verify token: the same as `META_WA_VERIFY_TOKEN`
- Subscribe to **messages**

## Step 7. Check

Open `https://<your-address>/api/telephony/ready`. All of these should be `true`:

| Field | If false |
|---|---|
| `answers_calls` | `TELEPHONY_PROVIDER` or `TELEPHONY_WEBHOOK_SECRET` missing |
| `speech` | Sarvam key missing or wrong |
| `calls_back` | an Exotel value or `EXOTEL_APP_ID` missing |
| `sends_form` | WhatsApp not set up |

Check the Exotel keys (reads only, spends no credit):

```bash
sudo docker compose exec backend python scripts/exotel_check.py
```

Then call your ExoPhone from your verified mobile.

---

## Every day

| Task | Command (inside `bolo/`) |
|---|---|
| Update to the latest code | `git pull && sudo bash deploy/server-setup.sh` |
| Changed `.env` | `sudo bash deploy/server-setup.sh` |
| Watch the logs | `sudo docker compose logs -f backend` |
| Is it running? | `sudo docker compose ps` |
| Stop | `sudo docker compose -f docker-compose.yml -f docker-compose.server.yml down` |

## When something is wrong

| What you see | Do this |
|---|---|
| Browser cannot open the address | Ports 80/443: check both the Oracle Security List and iptables (step 1) |
| Certificate error | Wait one minute after start; check `sudo docker compose logs caddy` |
| Call rings, then cuts | `sudo docker compose logs -f backend` while calling. No `/api/telephony/exotel/answer` line = the Exotel URL or secret is wrong |
| Call connects, silence | `speech` is false, or `HOSTED_SPEECH_URL` is on: set a real Sarvam key |
| Exotel's own English voice answers | The Voicebot URL is still Exotel's sample: paste yours (step 5) |

The secret is inside the Exotel URL. If someone has seen it on screen, put a new
`TELEPHONY_WEBHOOK_SECRET` in `.env`, re-run the script, and edit the Voicebot URL.
