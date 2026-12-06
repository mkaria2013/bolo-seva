# Phone call setup

Bolo Seva can answer a phone call. A person calls a number, hears the questions
by voice, answers by speaking or by pressing keys, and gets the filled form on
WhatsApp. This page shows how to set that up on any PC, from zero.

> **Proven on real calls on 5 December 2026**, with an Exotel trial account:
> the call connects, the caller hears Bolo Seva, key presses and speech are
> understood. Not yet proven: the call-back after a missed call.

## How it fits together

```
caller's phone  ->  Exotel number  ->  public https address  ->  Bolo Seva on your PC
                                        (tunnel or server)        (Docker)
```

Exotel owns the phone number. When someone calls it, Exotel asks Bolo Seva
where to send the sound, then passes the caller's voice to the app and plays
the app's voice back to the caller.

## What you need

| Thing | Why | Cost |
|---|---|---|
| A PC with Docker Desktop | runs Bolo Seva | free |
| An Exotel account | gives the phone number | free trial |
| A Sarvam API key | the voice (speaking and listening) | free credits |
| A public https address | Exotel cannot reach `localhost` | free with a tunnel |
| WhatsApp set up (optional) | sends the finished form to the caller | see [whatsapp-setup.md](whatsapp-setup.md) |

---

## Step 1. Get the phone number (Exotel)

1. Go to <https://my.exotel.com/auth/register> and sign up. Choose India.
2. Verify your own mobile number when it asks. **Use the phone you will test with.**
   A trial account only accepts calls from this verified number.
3. After sign-up, open **ExoPhones** in the left menu. Your number is listed
   there (ours looked like `079 4850 1967`). That is the number people will call.

Trial account limits:

- Only your verified mobile can call the number.
- The trial comes with free credits; each call uses a little. 150 credits is a
  few dozen minutes, not a day: before a finale, dial the number from the phone
  you will use, on the network you will use, and watch the credits.
- To let anyone call, finish KYC (business PAN or GST) under **KYC Docs** and
  buy the number. Approval takes 1 to 3 working days.

## Step 2. Copy four values from Exotel

1. Click **API Credentials** at the top of the Exotel dashboard.
2. Note down:
   - **API Key**
   - **API Token**
   - **Account SID** (a short name, like `yourname1`)
   - the **region** the same page shows: `api.exotel.com` for Singapore,
     `api.in.exotel.com` for Mumbai. The wrong one fails authentication with no
     useful message.
3. Note your **ExoPhone number** from step 1.

Keep the key and token private. Never put them in a chat or in git.

## Step 3. Start Bolo Seva on the PC

```bash
git clone https://github.com/mkaria2013/bolo-seva.git
cd bolo-seva
```

Create a file named `.env` in that folder with these lines. Fill in your own values.

```env
SARVAM_API_KEY=your-sarvam-key

TELEPHONY_PROVIDER=exotel
TELEPHONY_WEBHOOK_SECRET=any-long-random-text-you-make-up
PUBLIC_BASE_URL=
EXOTEL_API_KEY=your-api-key
EXOTEL_API_TOKEN=your-api-token
EXOTEL_ACCOUNT_SID=your-account-sid
EXOTEL_API_HOST=api.in.exotel.com
EXOTEL_CALLER_ID=your-exophone-number
EXOTEL_APP_ID=
```

`TELEPHONY_WEBHOOK_SECRET` is a password you invent (40 random letters is good).
Leave `PUBLIC_BASE_URL` and `EXOTEL_APP_ID` empty for now; steps 4 and 5 fill them.

`TELEPHONY_PROVIDER` is the switch, and it is `mock` by default: with `mock` the
phone channel is off however good every other setting is.

To check the key, the token and the region before going further, ask the account
what it has instead of hunting through the dashboard:

```bash
python backend/scripts/exotel_check.py
```

It proves the key and token are accepted, lists the numbers, and prints the
`EXOTEL_CALLER_ID` line to paste back. It reads only and spends no credit.

Then start the app:

```bash
docker compose up --build -d
```

Open <http://localhost:8080> to check that it runs.

## Step 4. Get a public address

Pick one.

### Option A: a tunnel (free, quick, temporary)

1. Install the tunnel tool:

   ```
   winget install Cloudflare.cloudflared
   ```

2. Start it and leave this window open:

   ```
   "C:\Program Files (x86)\cloudflared\cloudflared.exe" tunnel --url http://localhost:8080
   ```

3. It prints an address like `https://some-random-words.trycloudflare.com`.
   That is your public address.

A free tunnel address **stops working after some hours and changes every time
you start it**. Each time, repeat this step and step 5.3.

### Option B: a real server (permanent)

On a fresh Ubuntu server, from the repository folder:

```bash
bash deploy/server-setup.sh
```

It installs Docker, gives the server a fixed `https://` address and starts the
app. Use this for anything longer than a demo.

### Then, for both options

1. Put the address in `.env`:

   ```env
   PUBLIC_BASE_URL=https://your-public-address
   ```

2. Restart the app:

   ```bash
   docker compose up -d
   ```

## Step 5. Connect the number to Bolo Seva (in Exotel)

1. Open <https://my.exotel.com/apps> and click **CREATE** (next to "Custom Apps").
2. From the **Voice Applets** list on the right, drag **Voicebot** into the
   "Call Start" box.
3. Click the Voicebot box. In the URL field, paste this, with your own address
   and your own secret:

   ```
   https://your-public-address/api/telephony/exotel/answer?secret=your-TELEPHONY_WEBHOOK_SECRET
   ```

4. **Untick "Record this?"**. Bolo Seva tells the caller the call is not
   recorded, so Exotel must not record it.

   The secret travels in that address, because Exotel does not sign its voice
   webhooks, so keep it off screen when you present. An address that has been
   shown should be replaced: put a new value in `TELEPHONY_WEBHOOK_SECRET`,
   restart, and edit the applet.
5. Drag **Hangup** into the Voicebot's "Next" slot.
6. Give the app a name and click **SAVE**.
7. Back on the Apps list, note the **APP ID** number of your new app. Put it in
   `.env` as `EXOTEL_APP_ID=` and run `docker compose up -d` again.
8. Open **ExoPhones**, click your number, choose your new app for incoming
   calls, and save.

If there is no **Voicebot** in the applet list, your account does not have it.
Write to Exotel support (`hello@exotel.com`) and ask them to enable the
Voicebot applet.

## Step 6. Check, then call

Open this in a browser:

```
https://your-public-address/api/telephony/ready
```

You want to see:

```json
{"provider":"exotel","webhook_secret":true,"answers_calls":true,"speech":true, ...}
```

| Field | Meaning |
|---|---|
| `answers_calls: true` | the line is ready for incoming calls |
| `speech: true` | the Sarvam key works |
| `calls_back: true` | the four Exotel values and the app ID are set |
| `sends_form: true` | WhatsApp is set up, so the caller will get the form |

**`HOSTED_SPEECH_URL=on` makes `speech` say true without giving you a voice.**
That provider is on the server side, so the check accepts it, but the public
deployment has no key of its own and answers `{"use_browser": true}`, which a
phone cannot do. The call then connects and ends in silence. Trust
`speech: true` only when a real key is behind it.

Now call your ExoPhone number from your verified mobile.

---

## What happens on a call

1. **The call is picked up.** After a second or two the caller hears, in
   Gujarati by default: "Hello, I am Bolo Seva. On this call I will help you
   fill a bank form. This call is not recorded..."
2. **Consent.** The caller presses **1** for yes or **2** for no, or says it.
3. **Which form.** Bolo Seva asks which bank and which form.
4. **The questions.** One at a time. The caller can:
   - **speak** the answer, or
   - **type numbers on the keypad and press `#`** (Aadhaar, mobile, PIN code,
     amounts). A date is typed as eight digits: day, month, year, then `#`.
5. **Read-back.** Bolo Seva reads each part back. The caller presses 1 if it is
   right, 2 to change it.
6. **Sending the form.** "Shall I send the form by WhatsApp to the number you
   are calling from? Press 1 for yes. Press 2 for another number." The PDF goes
   to WhatsApp, locked with a password: the date of birth as eight digits, or
   else the last six digits of the mobile number.
7. **Goodbye.** The call ends.

Also good to know:

- A call ends by itself after 20 minutes, with a warning two minutes before
  (`PHONE_MAX_CALL_MINUTES` changes this).
- If the caller hangs up and calls again within 12 hours, Bolo Seva offers to
  continue where they stopped.
- If nobody speaks three times in a row, the call ends.
- **Without WhatsApp set up**, the conversation works but the form cannot be
  sent. Bolo Seva says so and tells the caller to use the website or a help desk.
- The language is set by `PRIMARY_LANGUAGE` in `.env`: `gu-IN` (the default), `hi-IN` or `en-IN`.

## When something goes wrong

| What you hear | Cause | Fix |
|---|---|---|
| Rings and rings, nobody answers | The number runs a flow with a **Connect** applet, which phones a person | Step 5: the flow must start with **Voicebot**, and the number must use that flow |
| It asks for a PIN, then cuts | You called the **trial number** shown under an app, not your ExoPhone | Call the ExoPhone number from the ExoPhones page |
| Exotel's own English/Hindi assistant talks | The Voicebot URL is still Exotel's sample | Paste your own URL (step 5.3) and save |
| Picks up, silence, cuts after about 10 seconds | The voice provider was too slow, or the Sarvam key is missing | Check `speech: true` in step 6; call again |
| Picks up, then cuts at once | The public address is wrong or the tunnel has stopped | Open the step 6 address in a browser; restart the tunnel; paste the new URL in Exotel |
| "Not allowed" or it does not connect | Trial account, calling from a number that is not verified | Call from the mobile you signed up with |

To see what the app saw, read its log while you call:

```bash
docker compose logs -f backend
```

A line with `/api/telephony/exotel/answer` means Exotel reached the app. If
that line never appears, the problem is in Exotel or in the public address,
not in the app.

**Do not confuse the two Exotel products.** "AI Voice Agents" (under "House of
AI") is Exotel's own talking assistant. Bolo Seva does not use it. Everything
here happens under **Apps** and **ExoPhones**.

## Limits today

- The call-back after a missed call is written but has never run on a real line.
- The first call after the app starts has a few seconds of silence while the
  greeting voice is made. Later calls start at once.
- The phone line does not run on Vercel. It needs Docker on a PC or a server,
  because a call keeps one connection open for minutes.
