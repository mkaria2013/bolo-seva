# Bolo Seva — Bank Forms Edition

**A Gujarati-first voice agent that fills official Indian bank forms by conversation and gives you a
print-ready PDF.** You speak; it picks the bank's own official form, explains what the account actually
costs, asks one question at a time, validates every answer, reads the whole form back, and prints only the
boxes your service needs. The signature stays yours. So does the branch visit.

> 🚧 **Status: in development** (hackathon Round 2, submission 30 Nov 2026). The build plan is in
> [PLAN.md](PLAN.md) — read that first. Teammates: [docs/team-setup.md](docs/team-setup.md) and
> your work order in [docs/work-orders.md](docs/work-orders.md).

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
| The whole form-filling flow, by typing in Gujarati / Hindi / English | Higher-quality speech (Sarvam / OpenAI) |
| Voice in and out via the browser's own speech engine (Chrome) | Reading *your* Aadhaar/PAN photo (vision OCR) |
| Official bank forms, from the bundled SHA-256-verified form packs | Fetching a form live from the bank's site |
| Product facts — interest, minimum balance, debit-card fees | WhatsApp / email delivery |
| The filled, print-ready PDF | |

Anything that needs a key says **"key not set"** in the Setup status panel and the app carries on.

To add keys locally, copy `.env.example` to `.env` and fill in what you have. Never commit `.env`.

---

## What it does

1. **You speak, in Gujarati.** "મારે SBI માં દીકરીનું ખાતું ખોલાવવું છે."
2. **It gets the bank's official form** — tries the bank's own URL, falls back to the bundled copy, and tells
   you which one it used.
3. **It tells you what you're opening** — interest rate, minimum balance, and what each debit card costs per
   year with its daily ATM limit. Every number carries the date it was published and a link to the bank's
   page. It will not tell you which product is better; it will tell you the facts.
4. **It fills only the boxes your service needs.** A minor's savings account needs 22 of the form's 47
   boxes. The other 25 stay blank, on purpose, and the app shows you the count.
5. **One question per turn, validated in code** — PAN format, Aadhaar checksum, IFSC, mobile, PIN code,
   dates, and whether your name physically fits the character boxes on the page.
6. **It knows the rules you'd get wrong** — under 18 switches to the guardian path; a nomination may name
   only one person; a nominee under 18 needs an appointee too.
7. **It reads the whole form back** and submits nothing without an explicit spoken yes.
8. **You get a filled PDF**, plus a summary sheet listing every value, where to sign, and what to carry.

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
