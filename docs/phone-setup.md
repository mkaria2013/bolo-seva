# The phone number people call

Someone dials an ordinary number and fills a bank form by speaking. This page
sets that up with Exotel, from an empty account to a call that works.

The code was written from Exotel's documentation and then corrected against a
live trial account on 5 December 2026: the answer webhook, the socket, sound
both ways, keypad digits and speech all worked. So this is configuration, not
new integration. Placing a call back after a missed call has still never run
against Exotel.

## What has to be true

Five things, and the application tells you which of them are missing:

```
curl http://localhost:8080/api/telephony/ready
```

```json
{"provider":"exotel","webhook_secret":true,"answers_calls":true,
 "calls_back":true,"speech":true,"sends_form":true}
```

| Field | False means |
|---|---|
| `provider` | `mock`: `TELEPHONY_PROVIDER` is not `exotel`, or the key or token is empty. |
| `webhook_secret` | `TELEPHONY_WEBHOOK_SECRET` is not set. Every webhook is refused without it. |
| `answers_calls` | The two above, together. Until this is true, a call reaches nothing. |
| `calls_back` | `EXOTEL_CALLER_ID` or `EXOTEL_APP_ID` is missing. Incoming calls still work. |
| `speech` | **No server speech provider.** See below: this is not an Exotel setting. |
| `sends_form` | No WhatsApp account. The form is filled but cannot be delivered. |

## 1. Speech, which is not Exotel's part

A call has no browser, so both directions need a provider on the server. The
browser fallback the desk uses does not count, and a provider that answers MP3
cannot be played down a phone line. In practice that means **Sarvam**, which
answers WAV and speaks Gujarati well:

```
SARVAM_API_KEY=<your key>
```

`OPENAI_API_KEY` also satisfies it. With neither, `speech` stays false and a
caller hears nothing, however well Exotel is configured.

**`HOSTED_SPEECH_URL=on` makes `speech` say true without giving you a voice.**
The hosted provider is on the server side, so the readiness check accepts it;
but the public deployment has no key of its own and answers
`{"use_browser": true}`, which a phone cannot do. The call then connects and
ends in silence. Trust `speech: true` only when a real key is behind it.

## 2. The account

From **my.exotel.com > API Credentials**, into `.env` (never committed):

```
TELEPHONY_PROVIDER=exotel
EXOTEL_ACCOUNT_SID=boloseva2
EXOTEL_API_HOST=api.exotel.com
EXOTEL_API_KEY=<API KEY (USERNAME)>
EXOTEL_API_TOKEN=<API TOKEN (PASSWORD), behind the eye icon>
```

`TELEPHONY_PROVIDER` is the switch. It is `mock` by default, and with `mock`
the phone channel is off however good the rest of the settings are.

Then ask the account what it has, instead of hunting through the dashboard:

```
python backend/scripts/exotel_check.py
```

It proves the key and token are accepted, lists the numbers, and prints the
`EXOTEL_CALLER_ID` line to paste back. It reads only and spends no credit.

`EXOTEL_API_HOST` follows the account region, which that same page shows:
`api.exotel.com` for Singapore, `api.in.exotel.com` for Mumbai. The wrong one
fails authentication with no useful message.

## 3. An address Exotel can reach

Exotel needs a public HTTPS address for this machine. A quick tunnel is enough
for a demo:

```
cloudflared tunnel --url http://localhost:8080
```

It prints `https://<words>.trycloudflare.com`. Put it in `.env`:

```
PUBLIC_BASE_URL=https://<words>.trycloudflare.com
```

**The address changes every time cloudflared restarts**, and the applet below
then points nowhere. Leave the tunnel running for the whole demo, and if it
does restart, change `PUBLIC_BASE_URL`, restart the application and edit the
applet again.

## 4. The webhook address

The secret travels in the address, because Exotel does not sign its voice
webhooks. Print the address rather than building it by hand:

```
grep TELEPHONY_WEBHOOK_SECRET .env | cut -d= -f2 | \
  xargs -I{} echo "$(grep PUBLIC_BASE_URL .env | cut -d= -f2)/api/telephony/exotel/answer?secret={}"
```

Keep it off screen when you present. A secret in an address appears in access
logs, so an address that has been shown should be replaced: put a new value in
`TELEPHONY_WEBHOOK_SECRET`, restart, and edit the applet.

## 5. The number and the call flow

In the Exotel dashboard:

1. **ExoPhones** (under the account, sometimes "My Numbers"): the virtual
   number people will dial. A trial account normally includes one. Its digits
   go in `EXOTEL_CALLER_ID`, in full, with the country code.
2. **App Bazaar > Create App > Custom App**. Name it, then drag a **Voicebot**
   applet in as the first step and paste the address from step 4 into its URL
   field. Save.
3. The App's id is the number in the address bar while you edit it
   (`.../app/<id>/edit`). That is `EXOTEL_APP_ID`.
4. Back in **ExoPhones**, assign the App to the number for incoming calls.

Then restart and check:

```
docker compose up -d backend
curl http://localhost:8080/api/telephony/ready
```

All six fields true. Dial the number.

## When it does not work

* **The call connects and is silent.** `speech` is false, or the voice provider
  answers MP3. Look at the backend log for "no voice available".
* **The call is cut off at once.** The applet's URL is wrong, or the secret in
  it does not match `.env`. The webhook is refused without a word, on purpose.
* **Nothing reaches the machine.** The tunnel restarted and the address moved.
  Check `curl <PUBLIC_BASE_URL>/api/telephony/ready` from another network.
* **The dashboard shows the call failing immediately.** On a trial account the
  number may only accept calls from numbers verified in the dashboard. Add the
  phone you are dialling from.

## What a trial account will not do

Trial credit runs out, and a trial number may be withdrawn. Before the finale,
dial the number from the phone you will use on stage, on the network you will
use, and watch the credits. 150 credits is a few dozen minutes, not a day.
