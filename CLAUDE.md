# CLAUDE.md — Mecmax (Scaler x Wispr Flow "India Runs on Voice", Round 2 build)

This file gives any Claude session (or teammate) the full context for this project. Read it before writing code.
Last updated: 2026-11-28. **The time-boxed plan through submission is in `docs/BUILD_PLAN.md`. Follow it.**

## 0. Repo quick reference

```
docker compose up --build          # keyless demo at http://localhost:8000 (Chrome for voice)
cd backend && pytest -q            # engine tests; keep them green
cd backend && uvicorn app.main:app --reload
```

- `backend/app/engine.py`: the deterministic state machine (INTAKE → SAFETY → AWAIT_READING ⇄ CONFIRM_READING → DIAGNOSED). The safety rules in §5 are enforced here, and the tests in `backend/tests/` cover each one.
- `backend/data/tree_ev_not_charging.json`: the diagnostic tree (Hinglish prompts, safety checklist, steps, diagnoses, customer notes).
- `backend/data/corpus_demo_ds1.json`: the cited spec corpus. **The scooter DS-1 is FICTIONAL and its values are invented.** Swap in licensed data later, and keep the citation field on every entry.
- `backend/app/providers/`: speech. KEYLESS is the default (browser ASR/TTS). `sarvam.py` is a TODO stub, used only when `SARVAM_API_KEY` is set.
- `frontend/`: plain HTML/JS, with push-to-talk, a text fallback, a lock badge, citations, the voice note with a `wa.me` share link, and a scripted demo button.
- `docs/BUILD_PLAN.md` (time-boxed plan to submission), `docs/demo-script.md`, `docs/pitch-outline.md`.

Build conventions: no build step for the frontend. Don't add a dependency unless it's needed. The app must keep working with **no keys**. Any new numeric value must go in the corpus with a citation, never in code or LLM output.

## 1. Hackathon context

- Event: Scaler x Wispr Flow "India Runs on Voice" (official page: https://hackos.scaler.com/wispr/).
- Rounds: Round 1 warm-up (online, 5–26 Nov) · **Round 2 "The build" (online, 27–30 Nov)** · Round 3 finale (on campus, 13 Dec).
- Round 2 key dates: problem statement live **27 Nov**; **submit once by 30 Nov 2026, 11:59 pm IST** (per the official Round 2 rules; the public page earlier said 29 Nov); shortlist announced 2 Dec.
- Round 2 format (official page): "One problem statement for everyone, rooted in a real Indian need. Build your answer by voice, solo or in a team of up to 3." Includes a Wispr master class.
- Official themes: Civic services, Healthcare, Education, **Livelihoods and small business**, Everyday access. Mecmax is submitted under Livelihoods and small business.
- Build tooling is open (ChatGPT, Claude, Cursor, etc.), and you're expected to build by voice using Wispr Flow. Any language is allowed (Hindi, English, Tamil, Bengali…).
- Team is locked after the first submission.
- Prizes: ₹30L pool for the top 15 teams (₹7L / ₹5L / ₹3L / ₹1.25L for each of 4th–15th).

### Round 2 judging criteria: source status
The public pages do **not** publish Round 2 criteria. The official FAQ says criteria and rules "are shared in that round's details when it goes live." The weights below come from the review the person received, and they appear to come from the Round 2 brief. They have **not** been checked against an official source:

| Criterion | Weight |
|---|---|
| Voice-first | 25% |
| Impact | 20% |
| Innovation | 15% |
| Feasibility | 15% |
| Bharat fit | 10% |
| Scalability | 10% |
| Demo | 5% |

Rules the review attributes to the Round 2 brief, also not checked:
- The app must start with **no secret keys** (e.g. `docker-compose up` must show a working app).
- The pitch deck must cover **what happens if a third-party provider (e.g. Sarvam) gets costly or goes down**.

### 1a. Official Round 2 rules (as relayed from the Round 2 brief, 28 Nov)
- Submit **once** by **30 Nov 2026, 11:59 pm IST**. The team locks on submission.
- Theme: Livelihoods and small business.
- **Public** GitHub repo. `docker compose up` must start and show the main screen with **no secret keys**. Features that need keys may show "key not set".
- About **300+ lines** of your own code.
- **YouTube demo**, up to 3 minutes.
- **Pitch deck PDF** (read as text) covering: problem and solution; users and how many; dependencies (voice tools, models) and what happens if they get costly or stop; launch plan.
- Optional live link for a small bonus.
- The repo is **private during the build** and **must be flipped back to public before submitting** (BUILD_PLAN Phase 5).

TODO: paste the official problem statement text here word for word.

## 2. The idea (originally "UstaadVoice" in idea.pdf, now named **Mecmax**)

A hands-free, Hinglish/regional-language voice co-pilot for independent Indian mechanics (EV 2W, BS6, inverter AC). It runs on any phone with an earpiece and needs no scanner hardware.

Four pillars:
1. **Hands-free vernacular voice loop**: noise-tolerant VAD → Indic ASR (Sarvam Saaras) → one short spoken step at a time (Sarvam Bulbul TTS).
2. **Server-enforced HV safety interlock**: a deterministic state machine. When a query touches a high-voltage subsystem, diagnostic steps stay locked until the mechanic gives spoken confirmation of isolation/PPE (ignition off, MCB disconnected, gloves, discharge wait).
3. **Citation-locked RAG + deterministic refusal**: every number (V, Ω, pinout, torque) must be quoted verbatim from a verified manual chunk. If it isn't there, the reply is "Verified spec not in corpus, will not guess."
4. **Cheap-checks-first triage + customer voice note**: the order is fuse → continuity → sensor before any disassembly. At the end, it produces a ~20 s plain-Hindi voice note for the customer (WhatsApp) explaining the fault.

Demo story: Ramesh, EV scooter not charging → safety lock → fuse/thermistor checks → reads the multimeter value aloud → fault found in the charging-port thermal harness (not the BMS) → refuses a spec for an unindexed aftermarket controller → customer voice note.

Competitors listed in the doc: Ustaad (ustaadai.netlify.app), THINKCAR Tyler, DIYguru EV Diagnostic Assistant, IgnitionAI, MECH AI, Bluon MasterMechanic, Fleet Rabbit/Vivoka/CoSkip, Vocora.
The old name "UstaadVoice" collided with Ustaad, so the product is now **Mecmax**. Don't use "Ustaad" anywhere.

## 3. External review received (summary)

Overall ≈ 7.2/10. Voice-first 9 · Impact 7 · Innovation 6.5 · Feasibility 5 · Bharat fit 8.5 · Scalability 6 · Demo 8.
Main points: the stats have no sources; the verified-corpus source is unclear because OEM manuals are proprietary; the no-keys rule would break a Sarvam/LLM-only build; Hinglish ASR mishearing a reading is a safety issue; a spoken "haan, isolation done" isn't real verification; manual curation is the scaling bottleneck; per-query costs aren't addressed.
Suggested fixes: keyless fallback mode, 1–2 legally usable EV scooter manuals, source or cut stats, rename, a provider-risk slide.

## 4. Our evaluation of the review

**Verdict: the review is largely valid.** The arithmetic checks out (7.225). I'd score it **≈7.1**, because I'd lower Feasibility slightly for scope.

| Criterion | Review | Ours | Why |
|---|---|---|---|
| Voice-first (25%) | 9 | 9 | Agree. Greasy hands and probes in hand are a genuine need for voice. |
| Impact (20%) | 7 | 7 | Agree. The problem is real, but the doc's figures (2.45M EV sales FY26, "1 in 4 repairs fail", "25% productivity", "80% skills gap") have no citations. Willingness to pay is unaddressed. |
| Innovation (15%) | 6.5 | 6.5 | Agree. Voice + RAG for mechanics already exists. The edge is the safety gate, refusal, and customer note. |
| Feasibility (15%) | 5 | 4.5 | Agree with all four concerns, and the review missed a fifth: covering EV + BS6 + inverter AC is too broad for a 2-day build. |
| Bharat fit (10%) | 8.5 | 8.5 | Agree. |
| Scalability (10%) | 6 | 6 | Agree. Manual curation and per-query ASR/TTS/LLM cost are the bottlenecks. |
| Demo (5%) | 8 | 8 | Agree. The safety lock, the refusal, and the voice note are strong moments. |

Point-by-point notes:
- **Unsourced stats**: valid. Either cite each one (Vahan/SMEV for EV sales, NSDC/ASDC for the skills gap) or cut it. Never present an estimate as fact.
- **Corpus legality**: valid. Plan: use government ITI/DGT (BharatSkills) EV/electrician course material, cite it, and confirm its licence before using it. Alternatively, write your own clearly labelled "sample manual" for one fictional scooter model. State that the corpus is a demo-sized sample.
- **No-keys rule**: valid *if* the Round 2 brief says it (it isn't on the public pages, so confirm). Either way, a keyless fallback protects the demo.
- **ASR mishearing numbers**: valid, and the most important safety point. Fix: read every number back and wait for a "haan/nahi" confirmation before comparing it to the spec ("Aapne 12.4 volt bola, sahi hai?"). Also reject readings outside plausible ranges.
- **Spoken confirmation ≠ verification**: valid. Reframe it as a "mandatory safety checklist + timestamped audit log", not as verification. Drop the doc's claim that it "guarantees zero fabricated values"; say "only quotes values found in cited manuals."
- **Points the review missed:**
  1. Round 2 has **one shared problem statement** (released 27 Nov). The idea has to be framed as an answer to that statement, and this is the biggest unknown.
  2. **Scope**: demo exactly one flow (EV scooter not charging). Mention BS6 and inverter AC only as roadmap.
  3. **Hands-free trigger**: a browser can't truly listen hands-free without a tap. Use push-to-talk on the earpiece/media button, or continuous VAD after one tap, and say so honestly.
  4. **WhatsApp**: the prototype should produce a downloadable/shareable audio file plus a `wa.me` share link. Don't claim WhatsApp API integration.

## 5. Build plan (prototype)

Scope: **48–72 V e-scooters and e-rickshaws**, one symptom tree (not charging), 1–2 small cited documents. Content base: public BharatSkills/NIMI EV-mechanic material once its licence is confirmed; otherwise the fictional DS-1 sample. The safety step is an **SOP checklist with a timestamped log**, never "verification".

Architecture:
- Frontend: a web app (mobile-first). A big push-to-talk button, a transcript, the current step, and a lock indicator.
- Backend: a small API that holds the **deterministic state machine** (JSON-defined diagnostic tree with HV gates) plus retrieval over the small corpus (it can be keyword/BM25; no vector DB needed).
- Speech: a provider interface with two implementations:
  - `SARVAM` mode (if `SARVAM_API_KEY` is set): Saaras ASR + Bulbul TTS.
  - `KEYLESS` mode (default): browser Web Speech API (`hi-IN`) for ASR and `speechSynthesis` for TTS, plus pre-recorded sample audio and cached responses for the scripted demo.
- LLM: used only to phrase steps in Hinglish and to map free speech → tree intents. Numbers are **never** generated by the LLM; they're injected from cited chunks. In keyless mode, use rule/keyword intent matching with templated phrases.
- `docker-compose up` must start a fully working keyless demo. Keys are optional enhancements only, documented in `.env.example`.

Safety rules (do not break):
- Every numeric value spoken must carry a citation (doc + section/page).
- If a value is not in the corpus, refuse.
- HV branches stay locked until each checklist item is confirmed. Log every confirmation with a timestamp.
- Every heard number is first checked against a plausible range (reject impossible values and ask to re-measure), then read back and confirmed before it's compared.
- Stats from another AI's analysis (e.g. FY26 EV sales, Sarvam prices) are unverified. Source each from a primary page or cut it.

## 6. Pitch / submission checklist
- [ ] Problem statement fit: one slide mapping the idea to the official Round 2 statement.
- [x] New name: Mecmax.
- [ ] Every stat cited, or removed.
- [ ] Provider-risk slide: Sarvam cost/outage → keyless browser fallback, swappable provider interface, alternative Indic ASR/TTS (e.g. AI4Bharat IndicConformer / Indic-TTS open models), caching of common steps.
- [ ] Unit-economics slide: rough cost per diagnosis and a pricing idea (e.g. per-job or a cheap monthly plan).
- [ ] Liability slide: an assistant, not a certifier; checklist + audit log; refuses unknown specs.
- [ ] 3-minute demo script: safety lock → reading read-back → refusal → customer voice note.
- [x] README with a one-command keyless run (`docker compose up --build`).

## 7. Open risks
1. Round 2 problem statement mismatch (unknown; check first).
2. Deadline 30 Nov 11:59 pm IST (own target 6 pm). See `docs/BUILD_PLAN.md` cut lines.
6. Repo is private during the build: it must be made public again before submitting.
3. Corpus licensing.
4. ASR accuracy on Hinglish technical terms in noise (Web Speech `hi-IN` is weaker than Sarvam).
5. Liability framing for HV work.
