# Team setup — Bolo Seva

Everything you need to get running and pick up a piece of the build.
Read [PLAN.md](../PLAN.md) first — it's the spec. This file is just logistics.

**Deadline: 30 Nov, 23:59. One submission.** Feature freeze 18:00 on the 30th.

---

## 1. Get it running (5 minutes)

You need **Docker Desktop** and **git**. Nothing else — no Python, no Node, no API keys.

```powershell
git clone https://github.com/<owner>/<repo>.git bolo-seva
```

```powershell
cd bolo-seva; docker compose up --build
```

Open **http://localhost:8080**

If that doesn't work on a clean machine, that's a **blocking bug** — the judges run exactly these three
steps. Say so in the group immediately, don't work around it.

### Optional: keys for better voice

Only if you're recording the demo video or testing Sarvam/OpenAI quality:

```powershell
Copy-Item .env.example .env
```

Fill in what you have. **Never commit `.env`** — it's gitignored, and `gitleaks` will catch it if you force it.

---

## 2. Rules for this repo

1. **Never commit a key.** Not in code, not in a test, not in a screenshot, not "temporarily".
2. **Never commit anyone's real document.** No real Aadhaar, PAN, filled form, photo or scan. The
   `reference/` folder is gitignored for exactly this reason — put team material there, not in the repo.
   Test fixtures use clearly-fake values that fail the Aadhaar checksum on purpose.
3. **Run the secret scan before you push.** Install [gitleaks](https://github.com/gitleaks/gitleaks/releases), then:

```powershell
gitleaks protect --staged --config .gitleaks.toml --redact
```

4. **Commit often, with real messages.** The git history is our evidence that we wrote this during the
   hackathon. `feat: comb-cell detection for SBI AOF page 1` — not `update`, not `fix`, not `asdf`.
5. **The app must always start keyless.** If your change makes the app need a key to show its main screen,
   the change is wrong. Everything degrades to "key not set" and carries on.
6. **Branch per milestone**, PR into `main`: `m2-form-ingester`, `m3-state-machine`, `m3b-product-facts`.
   Small PRs. Don't sit on a branch for six hours.

### Pre-commit hook (recommended, 30 seconds to install)

```powershell
"gitleaks protect --staged --config .gitleaks.toml --redact" | Out-File -Encoding ascii .git/hooks/pre-commit
```

---

## 3. Who builds what

Milestones are in [PLAN.md §11](../PLAN.md). They're ordered by risk, not by preference — **M2 is the one
that can kill the project**, so it gets the strongest person and it happens first.

| Milestone | What | Rough size | Owner |
|---|---|---|---|
| **M1** Skeleton + Docker | FastAPI + React + nginx on 8080, `/api/status`, Setup-status panel, fresh-clone test | 2 h | _unassigned_ |
| **M2** Form ingester 🔴 | `scripts/ingest_form.py` — scan a real bank PDF, detect comb cells, produce `fieldmap.json`, stamp a dummy record, **look at the output PDF** | 4 h | _unassigned_ |
| **M3** Planner + state machine | `services.json`, `rules.json`, validators + tests, the deterministic flow, live form viewer, read-back, confirm, download | 4 h | _unassigned_ |
| **M3b** Product facts | Interest / minimum balance / debit-card packs, `EXPLAIN_PRODUCT`, staleness badge, card → form-field mapping | 2 h | _unassigned_ |
| **M4** Voice | Browser speech first, then Sarvam/OpenAI behind the provider router. Push-to-talk, barge-in, timings | 4 h | _unassigned_ |
| **M5** Forms 2 and 3 | DA-1 nomination + Form 15G packs, minor/guardian path, nominee rules, multi-form bundle | 5 h | _unassigned_ |
| **M6** OCR | Vision with a key, bundled SAMPLE fixture without | 2 h | _unassigned_ |
| **M7** Admin + notifications | Provider log, timings, audit log, WhatsApp/email with "key not set" | 2 h | _unassigned_ |
| **M8** Submission 🔴 | Fresh-clone test on a different machine, 3-min video, pitch deck PDF, upload, submit by 22:00 | 4 h | _unassigned_ |

**Parallel-safe:** M3b, M4 and M6 touch mostly separate files once M1 and M2 land. M2 and M3 are sequential —
M3 needs a working field map.

**If you have 30 minutes and no assignment**, do one of these:

- Download an official bank form PDF into `reference/forms/` and note the page you got it from
  (see [PLAN.md §16](../PLAN.md))
- Read a bank's deposit-rates / debit-card page and write down the figures with today's date, for a
  product pack
- Run the fresh-clone test and report anything that isn't one command
- Get a photo of a **correctly filled** account-opening form — hand-made is fine, and better than a real
  one. This is the most useful single file anyone can contribute

---

## 4. Non-negotiables from the hackathon rules

These aren't ours, and failing any one of them ends the run:

- Public GitHub repo
- `docker compose up` starts everything, one command, from a fresh clone
- One port serves the app (`8080`) and shows **our app**, not a default server page
- **Starts and shows its main screen with no keys**
- `.env.example` present; app starts with no `.env`
- Our own code, written now, 300+ lines (we'll be far past that)
- Video ≤ 3 min, public or unlisted
- Pitch deck as a PDF, **text-first** — the judges read the words, not the pictures

---

## 5. Product rules worth knowing before you write code

These come from the plan and they're the reason the product is defensible. Don't quietly break them:

- **The state machine decides what to ask next. The model never does.** The model only classifies intent,
  pulls one value out of one utterance, and phrases a reply.
- **Validation is code**, never "the model said it looked fine".
- **Product numbers come from a JSON pack, never from the model.** Interest rates and card fees are exactly
  what an LLM hallucinates confidently. Missing fact → the agent says it doesn't know.
- **Every stated figure carries its as-of date.** Never a bare number.
- **Disclose, don't advise.** State the terms, compare two products side by side if asked, never rank them.
- **The bank's PDF is never restyled, rebranded or watermarked.** We add a text layer and nothing else.
- **Nothing renders without an explicit spoken or typed confirmation**, logged with its timestamp,
  language and the original transcript.
- **Aadhaar is masked everywhere** except the one box on the form that legitimately needs it.
