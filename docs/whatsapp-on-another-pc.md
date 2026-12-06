# Run the WhatsApp test on your own computer

Everything here runs on one machine. You do not need anything from anybody
else's computer, and you do not need an account with Meta or a business
verification. What you do need is Docker, the repository, and **a spare phone
number** you are willing to risk.

> **Read this before you start.** This uses Evolution API, which drives an
> ordinary WhatsApp account by pretending to be WhatsApp Web. WhatsApp's terms
> do not allow it and the account can be blocked without warning. Use a spare
> SIM. Never use your personal number, and never use a number a real customer
> or a teammate depends on.

The whole thing takes about ten minutes, most of it waiting for Docker to pull
images.

## 1. What you need

* **Docker Desktop**, running. Check with `docker info`; it should print a
  server version, not an error.
* **Python 3.13** with the project's requirements installed
  (`pip install -r backend/requirements.txt`).
* A clone of this repository.
* **Two phone numbers**: a spare one to send *from*, and any number to send
  *to*. They must be different, or you are messaging yourself and the test
  proves nothing.

## 2. Start the server

From the top of the repository:

```
export EVOLUTION_API_KEY=$(openssl rand -hex 24)
docker compose -f docker-compose.evolution.yml up -d
```

On Windows PowerShell, make the key with:

```
$env:EVOLUTION_API_KEY = -join ((1..24) | ForEach-Object { '{0:x2}' -f (Get-Random -Max 256) })
```

Keep that key. The dashboard asks for it, and the server will not start
without it. It is not written down anywhere for you, on purpose: a key with a
default value is not a key.

Four containers come up: the API, its database, Redis, and the dashboard.
Check the API is answering:

```
curl http://127.0.0.1:8081/
```

It replies with a version and `"Welcome to the Evolution API"`.

The API is on **8081**, not 8080, because 8080 is the application's own port.
Everything binds to `127.0.0.1`, so nothing is reachable from the network.

## 3. Put the settings in .env

In the repository root, make a `.env` file (it is never committed):

```
WHATSAPP_PROVIDER=evolution
EVOLUTION_API_URL=http://127.0.0.1:8081
EVOLUTION_API_KEY=<the key from step 2>
EVOLUTION_INSTANCE=bolo-seva
```

## 4. Link the spare number

```
python backend/scripts/evolution_pair.py
```

This writes `evolution-qr.png` in the repository root. Open it and scan it
from the spare phone: **WhatsApp > Settings > Linked devices > Link a device**.

The QR expires in well under a minute. Have the phone already at the "Link a
device" screen before you run the script, then scan at once. If it lapses, run
the script again for a new one.

The script waits and prints the state as it changes. `open` means it worked.

**If scanning is awkward**, ask for a code to type instead:

```
python backend/scripts/evolution_pair.py --number +91XXXXXXXXXX
```

That prints an eight-character code. On the phone: **Link a device > Link with
phone number instead**, then type it. The code lasts a few minutes rather than
seconds. It is less reliable than the QR, because phone-number pairing is the
weaker half of the library Evolution is built on, so fall back to the QR if it
refuses.

**If neither works**, open the dashboard at <http://localhost:3000> (or the
one built into the API at <http://127.0.0.1:8081/manager/>), give it
`http://127.0.0.1:8081` and your key, open the `bolo-seva` instance and press
Connect. Its QR refreshes by itself, which removes the timing problem.

## 5. Send a real PDF

```
python backend/scripts/verify_whatsapp.py --to +91XXXXXXXXXX
```

That is the preflight: it sends nothing, and prints which settings it found
and where the message would go. When it looks right:

```
python backend/scripts/verify_whatsapp.py --to +91XXXXXXXXXX --send
```

It asks you to type the last four digits of the number before it sends,
because a WhatsApp message cannot be taken back. What arrives is a one-page
PDF that says it is a delivery test and holds nobody's details.

Useful flags:

| Flag | What it does |
|---|---|
| `--text-only` | A message with no file: tests the token by itself. |
| `--pdf <path>` | Send a real filled form instead of the test page. |
| `--protect` | Put a password on the PDF, as delivery does, and print it. |

**A message id is not proof.** It means the server accepted the message, not
that the phone showed it. Look at the receiving phone.

## 6. When a send fails

The script prints a code and what to do about it. The ones you are likely to
see with Evolution:

| Code | What it means |
|---|---|
| `network` | The server is not reachable. Check `EVOLUTION_API_URL`, and that the containers are up. |
| `not_on_whatsapp` | That number has no WhatsApp account. Check the digits and the country code. |
| `bad_address` | The number was not accepted in that form. Give the country code. |
| `unknown` | The server failed and did not say why. Read its log. |

The server's own log says more:

```
docker compose -f docker-compose.evolution.yml logs --tail 50 evolution-api
```

## 7. Stop it

```
docker compose -f docker-compose.evolution.yml down
```

Add `-v` to delete the database and the paired session as well, which means
scanning the QR again next time.

## Reaching the dashboard from another device

By default nothing is published to the network. To open the dashboard from
another computer **on the same network**:

```
EVOLUTION_BIND=0.0.0.0 EVOLUTION_PUBLIC_URL=http://<this machine's address>:8081 \
  docker compose -f docker-compose.evolution.yml up -d
```

Then browse to `http://<this machine's address>:3000`.

Think about this before you do it. The API key controls the linked WhatsApp
account, so anybody on that network who gets it can send messages as that
number. Do it on a network you trust, and put it back to `127.0.0.1` when you
are done. A device on a **different** network cannot reach it this way at all;
that needs a tunnel or a private network such as Tailscale, and exposing this
dashboard to the open internet is a bad idea.

## What this proves, and what it does not

A successful send proves the provider code, the media upload and the document
message all work against a real WhatsApp account. It does not prove the Meta
Cloud API path, which is the one real customers would use and which has still
never been run. It also does not prove the conversation's own delivery step,
which builds the PDF from a session; the script does not need a session.
