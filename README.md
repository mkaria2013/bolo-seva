# Bolo Seva — Bank Forms Edition

**A Gujarati-first voice agent that fills official Indian bank forms by conversation and gives you a
print-ready PDF.** You speak; it picks the bank's own official form, explains what the account actually
costs, asks one question at a time, validates every answer, reads the whole form back, and prints only the
boxes your service needs. The signature stays yours. So does the branch visit.

> **Live demo:** https://bolo-seva.vercel.app (the real engine, with Sarvam voice).
> Hackathon Round 2, submission 30 Nov 2026. The build plan is in [PLAN.md](PLAN.md).
> Teammates: [docs/team-setup.md](docs/team-setup.md) and [docs/work-orders.md](docs/work-orders.md).

---

## Run it

Needs only Docker. No API keys, no `.env` file, no database setup, no seed step.

```powershell
docker compose up --build
```

Then open **http://localhost:8080**

That's it. The app runs fully without any keys:

| Works with zero keys | Needs a key |
|---|---|
| The whole form-filling flow, by speaking or typing in Gujarati / Hindi / English | Better speech: Sarvam (or OpenAI) listens and speaks |
| Voice in and out via the browser's own speech engine (Chrome) | An AI model reads answers the rules cannot ("ઓગણીસો એકાણુંની સત્તરમી એપ્રિલ" → 17/04/1991). It never picks the next question, and every value still needs the customer's "yes" |
| Official bank forms, from the bundled SHA-256-verified form packs | Reading *your* Aadhaar/PAN photo (vision OCR) |
| The filled, print-ready PDF with a summary sheet | WhatsApp / email delivery |

Anything that needs a key says **"key not set"** in the Setup status panel and the app carries on.

To add keys locally, copy `.env.example` to `.env` and fill in what you have. Never commit `.env`.

---

## What it does

1. **You speak, in Gujarati.** "મારે બરોડા બેંકમાં ખાતું ખોલવું છે." Tap the mic once and speak; it stops
   by itself when you finish.
2. **It asks the bank, then the service** — for Bank of Baroda: a savings account (single holder or a
   minor's), the CKYC declaration, or an NEFT/RTGS slip — and opens that bank's own form beside the chat.
3. **It fills only the boxes your service needs**, and says how many do not apply to you. Those stay blank.
4. **One question per turn, validated in code** — mobile, dates, PIN code, IFSC, account numbers, PAN and
   Aadhaar formats, and whether the answer physically fits its boxes on the page (a long address continues
   on the form's next lines; a name goes in the form's First / Middle / Last sections).
5. **It knows the rules you'd get wrong** — a date of birth under 18 switches to the minor's account and
   asks for the parents; an amount is asked once and printed in figures and in words on both copies of a slip.
6. **It reads every answer back** and prints nothing without an explicit "yes". Any box can be changed by
   voice ("મોબાઇલ નંબર બદલો") or from the "All boxes" tab.
7. **You get a filled PDF**, with a summary sheet (in Gujarati) of every value, where to sign, and what to
   carry.

**Forms included:** Bank of Baroda account opening form, CKYC declaration and NEFT/RTGS slip, plus a
fictional demo form. Note: the bundled Bank of Baroda account opening PDF is the bank's **IFSC Banking
Unit (GIFT City)** version of the form. Every pack is marked `"verified": false` until it is checked
against a branch copy, and the summary sheet says so.

## What it deliberately does not do

No bank login. No OTP. No electronic submission to any bank. No signature, thumb impression or photo — those
boxes are left blank for you. No financial advice and no product recommendation. We are not affiliated with
any bank; the forms are the banks' own public documents, and the final submission and KYC happen at the
branch, by you.

---

## Repo map

| Path | What's in it |
|---|---|
| [PLAN.md](PLAN.md) | The full build plan — architecture, form-pack spec, milestones, acceptance criteria |
| [docs/team-setup.md](docs/team-setup.md) | Clone it, run it, who's building what |
| `backend/` | FastAPI, the state machine, validators, form packs, PDF filler |
| `frontend/` | React + Vite + Tailwind, mobile-first, Gujarati fonts |
| `docker-compose.yml` | The one command above |

---

## Licence and attribution

All code written by the team during the hackathon. Bank forms included in `backend/app/form_packs/` are the
banks' own public documents, unmodified, with their source URL and download date recorded in each pack's
`source.json`. Field maps are marked `"verified": false` until checked against a branch copy.
