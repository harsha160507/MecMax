# Mecmax: Round 2 build plan (through submission)

Written 28 Nov 2026, ~20:00 IST. **Hard deadline: 30 Nov 2026, 11:59 pm IST, one submission only (team locks on submit).**
Our own target: **submit by 30 Nov, 6:00 pm IST**, which leaves a 6-hour buffer for upload or form problems.

All times are IST. Each block has a time box. If a block runs over, apply its cut line and move on. The submission phase is never cut.

## What the official rules require (and where each item is covered)

| Requirement (official Round 2 rules) | Covered in |
|---|---|
| Theme: Livelihoods and small business | Deck §1–2 (independent mechanics' income) |
| Public GitHub repo | Phase 5, step 1 (flip back to public) |
| `docker compose up` starts and shows the main screen with **no secret keys**; keyed features may say "key not set" | Already true. Re-checked in Phase 1 (C6) and Phase 5 |
| ~300+ lines of our own code | ~1,590 lines on 30 Nov (`backend/app` incl. providers, plus `frontend` HTML/JS/CSS), plus ~6,200 lines of tests. Re-counted in Phase 5 |
| YouTube demo, up to 3 min | Phase 3 |
| Pitch deck PDF, readable as text: problem/solution, users and how many, dependencies (voice tools, models) and what happens if they get costly or stop, launch plan | Phase 2 |
| Optional live link (small bonus) | Phase 4 (cut first if behind) |

## Locked decisions (from the coordinator chat; don't reopen)

- Keep Mecmax. No pivot.
- **Scope:** 48–72 V electric two-wheelers (e-scooters) and e-rickshaws, one symptom: "not charging". BS6 and inverter AC appear only on the roadmap slide. *(C1 trimmed by the user: 48 V and 60 V scooters only; cars, 3W/4W, e-bus, 72 V and e-rickshaws are pitch roadmap wording only, revisit after 1E.)*
- **Readings:** read back every number **and** reject values outside a physically plausible range before the read-back.
- **Safety step** is framed as an **SOP checklist with a timestamped log**. Never call it "verification" or "guaranteed safe".
- **Content source:** public BharatSkills / NIMI EV-mechanic course material, used only after its licence is checked. Fallback: keep the clearly labelled fictional DS-1 sample manual.
- **Statistics:** every number in the deck has a source link, or it is cut. The FY26 EV sales figure and the Sarvam prices from another AI's analysis are **unverified**. Don't use them until a primary source is found.

---

## Phase 0: Housekeeping (28 Nov, 8:00–9:00 pm)

- [ ] **0.1 Make the repo private** (person, GitHub settings; Claude's proxy can't change repo settings). Settings → General → Danger Zone → Change visibility → Private.
- [x] **0.2 Paste the Round 2 brief** into CLAUDE.md §1b (done 28 Nov; there is no separate official problem statement).
- [x] **0.3 Fix the bare `pytest -q`**. It currently fails with `ModuleNotFoundError: app`; only `python -m pytest` works. Add `backend/pytest.ini` with `pythonpath = .`. *(5 min)*
- [x] **0.4 Solo or team:** team; Naghul submits (team locks on submit). Still open: who records the video.

## Phase 1: Code (28 Nov 9:00 pm → 29 Nov 3:00 pm, ~10 working hours)

In priority order. Each item ships with tests in `backend/tests/`. Run `/review` (gstack) before each push.

### Status (29 Nov 2026)

Phase 1 is built in sub-phases (1A–1G), followed by Phase R, R2 and R3 (below). Commits are local on `claude/project-thread-6htb45`; the remote branch ends at the cleanup commit `e71242a`, and nothing after it is pushed. Suite: `1263 passed, 3 xfailed` (after Phase R3, below). Older suite counts in this file are the counts at the time of each sub-phase.

| Sub-phase | Items | Status |
|---|---|---|
| 1A | C6 mode badge, C2 sanity-bound rejection, spoken-number normaliser, parse bugs 1–5 and 8 | **Built and committed** (`570523d`, `e0f1a90`…`b1f998e`) |
| 1B | C1 vehicle class (48 V and 60 V scooters only), C3 SOP checklist and job log, auto re-listen after one tap (approved), and their fixes | **Built and committed** (`45e6571`…`db900a1`). **5 critical review findings fixed** (`71b6dea`…`66c8535`, tests in `backend/tests/test_review_1b.py`); 8 informational ones still open, see `docs/REVIEW_1B.md` |
| 1C | C5 customer note (sample `.mp3` needs a teammate's recording), 200-session cap, keyless TestClient test | **Built and committed** (`81c1b3a`…`c178ba2`). Sample `.mp3` still to be recorded by a teammate |
| 1D | C4 licence check (fallback DS-1), C7 Sarvam stub | **Built and committed** (`109a4a4`…`b6e226d`). Licence not yet confirmed, so DS-1 is kept |
| 1E | Browser QA (incl. the 1C customer-note caption and sample player, and the 1D Play path), design review, secrets check, fresh-clone Docker check | **Done** (29 Nov, no commits). Both secrets checks print nothing; a fresh clone with no `.env` starts KEYLESS and `GET /` is 200; 13 QA findings, 1–10 approved for 1F |
| 1F | Fix 1E QA findings 1–10 (11–13 left alone) | **Built and committed** (`d839fc3`…`35c7cea`). `/review` found 0 critical and 21 informational issues; N1, N6 and N9 fixed (`3c3790a`, `e65c075`, `3656e38`), the other 18 still open; see `docs/REVIEW_1F.md` |
| 1G | Real Sarvam Hindi voice (Bulbul `bulbul:v4-flash`, speaker setting `SARVAM_SPEAKER`, default `simran_hi_conversation`), Devanagari spoken text, browser fallback | **Built and committed** (`ba976d6`…`2780ddc`). Live call blocked: Sarvam returns HTTP 402 `insufficient_quota_error` (no credits on the account), so the app falls back to browser speech |

1F done (29 Nov), one commit per item in the user's order, each verified green on a clean worktree:
- `d839fc3` #7: customer notes no longer say untested battery, motor or controller are safe; they say these were not tested and don't need replacing.
- `4cc55e2` #1: the scripted demo includes "562 volt", which is rejected before the read-back.
- `55d6930` #2: replies carry `sop_done`; the badge reads "🔒 SOP pending" until the SOP checklist is done.
- `13e9916` #4: replies carry `notice` (rejected, withheld, refused); an on-screen tag and outline mark them.
- `d1f5c51` #3: a voice reset hides the previous job's customer note, its `wa.me` link and the sample player.
- `68a7d2d` #5: the customer note scrolls into view.
- `5283a80` #6: `reading_confirmed` log entries carry spec, range and citation; the on-screen log is built with `textContent` and shows them.
- `1f7ebf4` #8: a refusal ends with the prompt the mechanic is on (step, class question or class read-back).
- `c37aeaa` #9: a diagnosis reply that starts with the reading is capitalised.
- `35c7cea` #10: at 375 px the header wraps and pills never split.

1G done (29 Nov), approved by the user; Tester wrote 185 tests first with HTTP mocked, Builder committed, orchestrator checked each commit. Not pushed. Suite `625 passed, 3 xfailed`:
- `ba976d6` Provider: `sarvam.synthesize()` calls `POST https://api.sarvam.ai/text-to-speech` (stdlib urllib, `api-subscription-key` header, `bulbul:v4-flash`, `hi-IN`, WAV), 3 s timeout, fixed error messages (`Sarvam HTTP {code}`, timeout, network error, bad response, bad audio) that never carry the key. `tests/conftest.py` blocks real network and clears the key for every test.
- `3e2c422` `/api/health` always has `tts`: `"sarvam"` with a key, `"browser"` without; `/api/tts` returns `audio/wav` or the 200 browser fallback.
- `46a2934` Every reply carries `say_spoken` (Devanagari, from `backend/data/spoken_hi.json` via `app/spoken.py`; digits never change) next to the Roman `say`; the customer note carries `text_spoken`. The echo guard checks the Devanagari too.
- `a2c8c6f` Frontend speaks `say_spoken`: Sarvam WAV in SARVAM mode (mic stays closed while it plays), browser speech otherwise or on any failure. Cache suffix `?v=1g`.
- `2780ddc` README Modes row and a commented `SARVAM_SPEAKER` line in `.env.example` (`SARVAM_API_KEY=` stays empty).

1G still open:
- **Sarvam credits:** the live call (29 Nov) returned HTTP 402 `insufficient_quota_error`, "No credits available". No audio sample exists yet. Add credits, then rerun one live call.
- **Not checked in a browser:** Sarvam playback, autoplay rules, earpiece echo with the Sarvam voice.
- **Keyless voice change:** browser TTS now reads the Devanagari text. With a Hindi voice this sounds better; a browser with no Hindi voice may read nothing (the text is always on screen).
- **Devanagari wording** needs a native speaker's check (e.g. "key" → "की", cited spec texts transliterated word for word).
- Fresh-clone check (29 Nov, after 1G): no `.env`, `docker compose up --build` starts KEYLESS, `GET /` 200, `/api/health` `tts: browser`. Both secrets checks print nothing; the real key is not in git history.

### Phase R: reply quality (29–30 Nov)

A read-only Verifier ran 49 realistic inputs (Roman Hindi, Hinglish, Devanagari, noise, out of scope, haan/nahi, repeats, topic change): 33 pass, 14 real failures, 2 known bugs, no safety bypass. The user approved causes a2, b, a1, d1, d2, a3 and c (a4 and d3 skipped on purpose). For each cause a Tester wrote failing tests first, a Fixer committed with the suite green, and a Reviewer checked the commit; every Reviewer finding was fixed in a further commit before the next cause. Not pushed. Suite: `625 passed, 3 xfailed` → `1028 passed, 3 xfailed` (the 3 known xfails).

| Cause | Commits | Inputs: before → after |
|---|---|---|
| a2 Devanagari haan/nahi | `54ff4ec` | X1 "हाँ, चाबी बंद है", X2 "हां": checklist re-asked → next item (MCB). X3 "हाँ सही है": reading dropped → 56.2 confirmed. X4 "नहीं": a no only by accident → a real no |
| b Part questions got the charger spec | `c5b9014`, `aaf8a87`, `47f52b6` | R7 "controller ka voltage kitna hona chahiye?": §3.1 charger spec → "Controller ka koi cited number mere manual mein nahi hai. Main andaza nahi lagaunga." + step. Covers controller, motor, BMS, battery, spelling and Devanagari variants; only "battery charger" stays a charger question |
| a1 Charge spellings at intake | `14d4973`, `c95134b` | I1 "charj nhi ho rha", I2 "chaarge nahi le rahi", I3 "स्कूटर चार्ज नहीं हो रहा": out-of-scope → SOP checklist opens. Devanagari and misspelled e-rickshaw stay refused (two `test_c1.py` cases moved from "unclear" to "refused") |
| d1 Repeat requests | `38c28b8`, `dde8904` | S5, R5, X9 "phir se bolo / repeat karo": "not confirmed" or "Reading samajh nahi aayi" → "Main phir se bolta hoon: " + prompt. K1 "kya bola?" at a read-back: reading dropped → read-back repeated, reading kept. A no, a reading or a question is never a repeat |
| d2 Out of scope mid-flow | `c1fb8e9`, `a067f09` | X8 "petrol bike ka engine oil kaunsa daalu?": "Reading samajh nahi aayi" → "Ye mere scope se bahar hai. Main sirf EV scooter charging ka kaam karta hoon. Ab wapas job par." + step. Yes/no answers and in-scope lines are never called out of scope |
| a3 Question words | `bd3332c`, `ac20e11`, `8c05c64` | X5 "charger ka output kitne volt hota hai?": "Reading samajh nahi aayi" → §3.1 + step. I8 "battery kholo, battery kitne volt ki honi chahiye?": out-of-scope → "Controller ya battery abhi mat kholo." + spec withheld until SOP. Devanagari questions understood; a named component (charger, fuse, thermistor/NTC, aux, dc-dc) only gets its own cited spec. Corpus change: keyword lists only |
| c Spec answer then step | `438af77` | F2 "fuse kitna hona chahiye": bare §3.2 → §3.2 + fuse step. At a read-back a spec question gets the spec + the read-back, reading kept (it used to drop the reading). One `test_1g_spoken.py` selection changed from "equals spec text" to "starts with spec text" |

Phase R still open (none speaks an uncited number or loosens a safety step):
- **Skipped on purpose:** a4 (any no-word cancels a haan: "haan MCB nikal diya, ab koi current nahi hai" isn't accepted) and d3 (mid-check observations like "connector pe jalne ka nishaan" or "battery khol ke cell voltage check karu?").
- ~~A question that starts with a yes word confirms a pending reading~~: fixed in Phase R2 (below).
- **Non-EV vehicles get DS-1 numbers:** "petrol bike ka charger output kitna", "car ka fuse kitna", "petrol bike ka thermistor kitna" get the scooter specs with citations (also before Phase R).
- **Echo guard swallows some readings:** right after a spec answer, a boundary value from the spec text ("1.0 ohm", "11.0 kilo-ohm") is ignored as an echo; "sahi hai" alone at a read-back is always an echo.
- **INTAKE dead-end:** "charger ka output kitna hona chahiye" (Roman and now Devanagari) gets "Ye value vehicle class par depend karti hai" and stays at INTAKE; "car ki battery kitne volt" is withheld instead of called out of scope.
- **Minor:** "हाँ कर दिया ना" counts as a no; "dobara bolo ek baar" is read as 1 volt (known filler bug); "डीसी डीसी" with a space is refused; a question naming two components answers only one; "12 volt aux kitna" at the fuse step reads back "12 ohm" (known digits-in-question bug).
- **New reply wording** ("Main phir se bolta hoon", the scope line, the part refusal) needs a native speaker's check, like the rest of the Devanagari.

### Phase R2: questions and ji forms (30 Nov)

Three fixes, run one at a time with their own Tester (failing tests first), Fixer and Reviewer; each Reviewer finding was fixed before the next fix started. Not pushed. Suite: `1028 passed, 3 xfailed` → `1196 passed, 3 xfailed`.

| Fix | Commits | Inputs: before → after |
|---|---|---|
| 1 A question never confirms | `e187efd` | At the 56.2 V read-back, "kya sahi hai?", "haan kya?", "क्या सही है?": confirmed → read-back repeated, reading kept. "thik hai na? fuse kitna", "sahi fuse value kitna hona chahiye": confirmed → cited fuse text + read-back, reading kept. Checklist "haan key off hai?": confirmed → item asked again. Class read-back "kya sahi hai", "haan kya?": 48 V confirmed → read-back repeated. Plain "haan", "haan sahi hai", "हाँ", "theek hai" confirm as before |
| 1 review fixes | `74ac4a2`, `0a2a65b` | Class read-back "60 volt hai kya?" / "haan, 60 volt?" → 60 V read-back; "72 volt hai kya?" / "haan kya 72 volt?" → class refusal, class cleared (never the old 48 V). "haan range mein hai" at a read-back → read-back repeated, not the corpus refusal |
| 2 ji forms are yes | `9a60ba3` | "haanji", "haanjee", "हाँजी", "हांजी": treated as a no (reading dropped, class cleared, item not confirmed) → yes at all three points. "haan ji", "ha ji", "जी हाँ", "जी हां" already worked. Bare "ji"/"जी", "haanji kya?", "haanji nahi", "जी नहीं" never confirm |
| 3 Status line | `23a10aa` | Suite count and sub-phase list in the status line match the real suite. No test added (it would pin the count) |

How a question is spotted: a "?" or a question word (the spec question words plus kya, kyun, kaise, kaun, kaunsa, kahan, kab and their Devanagari). New log kind `question_at_readback`.

Phase R2 still open (none was caused by R2):
- ~~A yes followed by a different value confirms the old one~~ at the class and reading read-backs: fixed in Phase R3 (below). Still open: at an SOP item "haanji 72 volt" confirms it; "haan phir se bolo" at a read-back confirms instead of repeating.
- **Side effect of the question rule:** a yes with a question word ("haan sahi hai, ab kya karna hai", "haan key off kar di, ab kya?") no longer confirms; Mecmax asks again and a plain "haan" confirms. Safe, but costs one extra turn.
- Bare "ji"/"जी" at a read-back still acts as a no (reading dropped, class cleared); not changed on purpose.

**Phase R3 (30 Nov), a yes with a different value never confirms the old one** (`9043327`, review fixes `e4fd0dd`, `cfbe776`; Tester, Fixer, Reviewer; not pushed; suite `1196` → `1263 passed, 3 xfailed`): at the 48 V class read-back "haan 72 volt", "haan 72", "हाँ ७२ वोल्ट", "haanji e-rickshaw hai": 48 V confirmed → class refusal, class cleared; "haan 60 volt", "haan 60" → 60 V read-back. At the 56.2 V read-back "haanji 560 volt", "हाँजी 560 वोल्ट", "haan 56.2 se 58.8 volt", "haan 56.2 ohm": confirmed → read-back asked again, reading kept (log kind `reading_mismatch_at_readback`). "haan", "haanji", "haan 48 volt", "haan 56.2", "haan 5 minute ho gaya" (class read-back) still confirm. Still open: English number words ("haan sixty volt") act as a plain yes; "haan 2 baar check kiya" at the class read-back is refused as a class (safe, wrong wording).

**Phase T (30 Nov), bugs from manual Chrome testing** (Tester, Fixer, Reviewer per cause; every review finding fixed before the next cause; not pushed; suite `1276` → `7629 passed, 3 xfailed`, of which `7595` are T1–T3 and engine and the rest are the T4 mic tests): **T1** (`505ebde`, `8784f61`, `ac3be16`) "haan" at the 5-minute item looped because the mic's echo "5 मिनट वेट किया है" (Chrome writes पाँच as 5) was not caught as an echo (pre-existing since the first echo fix, not R2/R3); echoes are now also compared after number normalisation, and a bare reading in the step's own unit is never an echo. **T2** (`414dad4`…`721a33e`) a reply counts as yes at an SOP item when it says that item's own action in a done form, matched by a phonetic key over Roman and Devanagari, joined or spaced; negation, not-done forms (future, progressive, imperative, obligation, hedges), questions, other numbers, the item's `contradicts` data and another item's action never confirm. User decision: an item's own short done form ("off hai", "nikal diya") confirms even though it is a prompt tail; bare "hai" gets a re-ask. **T3** (`6ab6c92`…`9e217c1`) a no gets the item's `if_no` instruction then the question; an unclear reply gets "Main samjha nahi. Sirf haan ya nahi bolo."; a bare haan/nahi is an echo only from the prompt's tail. **T4** (mic) was fixed by a separate session (`907dd3d`…`cf484a0`). Still open: the echo reply re-says the previous line, including a spec number, without its citation (pre-existing); joined negations at the start of a word ("nhiignition"); English replies (T5: every reply is a Hinglish template, about 70–90 strings would need an English twin).

**Phase T4 (30 Nov), the mic button** (frontend only: `frontend/app.js`, `index.html` `?v=t4`, `style.css`; Tester, Fixer, Reviewer; not pushed). Report: "in Chrome on Windows at localhost:8000 the mic button doesn't work, though mic permission is allowed." A clean Chrome 158 profile ran recognition end to end, so the cause was silence on failure, not a dead mic: (1) nothing showed between tap and result, and `no-speech`/`aborted` were swallowed (about 16 s of "Sun raha hoon…" on a wrong or muted mic); (2) `listen()` waited with no limit while `speechSynthesis.speaking` was true, which can stick on Windows, so `rec.start()` never ran; (3) errors showed raw codes ("Mic error: network"). Commits: `907dd3d` "Mic khul raha hai…" / "Mic on. Boliye…", a hint on every silent turn, a 4 s start watchdog; `70fce45` 5 s cap on a stuck TTS flag; `b2695a2` plain messages for permission denied, no internet (Chrome speech needs Google's service), no mic device, hi-IN not supported, unsupported browser, non-https page; `cb4d185` `scripts/chrome_mic_check.mjs` (manual real-Chrome check over DevTools). Review fixes: `ce31f2a` our own late "aborted" never kills a quick re-tap; `db0b2b8` the cap never cuts Mecmax's own speech (e.g. a long customer note); `714bb10` no watchdog while Chrome's permission prompt is open; `cf484a0` "Mic on" only once audio flows. Tests: `backend/tests/test_t4_mic.py` runs `app.js` under Node with fake DOM, timers, speech synthesis and recognition (skipped without node). Proof: real Chrome 158, real mic: start → "Mic on" → heard "चार्ज नहीं हो रहा है" → SOP safety step. Still open: two T4 checks are text greps, not behaviour (low); not yet checked in the user's own Chrome profile.

**Phase U (30 Nov), replies refused in real Chrome** (fast plan from the user at 5:47 pm: U1 + U4 only, U3 dropped; one session did each fix with targeted tests first, then one review agent over both; not pushed; suite `10830` → `10931 passed, 3 xfailed`). Reported: "kiya maine" at "Disconnect ke baad paanch minute wait kiya hai?" repeated the prompt; "सही है" at "Aapne 52 volt bola. Sahi hai?" got "Ye meri apni awaaz lagti hai"; "हां वेट किया मैंने" did not advance. **U1** (`e20e14e`) `Engine.classify_reply(s, text)` → yes / no / number / unclear for the pending SOP item or read-back, used by both handlers; the question supplies the object, so a bare done form ("kiya maine", "ho gaya", "kar diya", "pura hua", "हो गया") is a yes and a not-done form ("nahi kiya", "abhi nahi", "baki hai") a no; no phrase lists: the item's own words through the phonetic key, plus the T2 negation, not-done, value and question checks. Fixed on the way: मैंने ("mainne") read as the "-nne" infinitive; another item's object in Devanagari ("डिस्कनेक्ट", "ग्लव्स", "की") now blocks a generic done form (consonant skeleton); "गलत है" is a no. Tests: `test_phase_u1.py` (3141, generated from the tree). **U4** (`2109779`) the frontend closes recognition before any TTS (`closeMic()`), reopens it 400 ms after the audio ends (speak()'s poll is the fallback when onend never fires; 4 s watchdog and plain errors kept; `?v=u4`) and sends `prompt_played` on `/api/turn`; with it, a reply of at most 3 tokens that is the prompt's tail is an answer; without it the echo guard is unchanged (CR-1 tail-echo test kept). Tests: `test_phase_u4.py` (backend + Node harness). **Review** (about 1,000 fuzz cases per seed, 2 seeds; no crashes; bare copula, future, progressive, questions and other numbers never confirmed) fixed in `b35dd2d`: a read-back reply with a number may use only the read-back's own words ("52 amp", "52 volt AC", "lagbhag 52" no longer confirm); bare "hua" is not done (only "pura hua") and partial amounts are hedges in the tree data; "एमसीबी" / "M C B" / "battery" name the MCB item; the wait item's own words confirm it again; a bare "bola" needs "maine". Tests: `test_phase_u_review.py`. Still open: `prompt_played` is client-supplied and trusted, so for short tails only the 400 ms gap guards against a lagging Bluetooth earpiece (with the flag, a bare "kiya" / "sahi" confirms); joined mixed-script negations ("हां mainne nhiहैं", "56.2VOLTNA", pre-existing); "haan" + a vague amount ("haan kam ho gaya") still confirms ("kam" shares its key with "kaam"); U3 (shorter re-ask on unclear replies) not built; not yet re-checked in real Chrome.

1F review fixes (29 Nov), one commit each, not pushed, suite `440 passed, 3 xfailed`:
- `3c3790a` N1: in CONFIRM_CLASS, a spec question naming another class (72 V, e-rickshaw, or the other supported class) clears the class, logs `vehicle_class_cleared` and asks the class question again, so a "haan" can no longer confirm the old class. Tests: `backend/tests/test_1f_n1.py`.
- `e65c075` N9: `docs/demo-script.md` matches the current app: badge sequence, class read-back, the "562 volt" rejection, the refusal that repeats the step, the text-only customer note; no claim that the BMS or controller are fine.
- `3656e38` N6: `index.html` loads `app.js?v=1f-n6` and `style.css?v=1f-n6`, and `GET /` is sent with `Cache-Control: no-cache`. Bump the suffix whenever either file changes. Tests: `backend/tests/test_1f_n6.py`.

Before recording the demo, a hard reload (Ctrl+Shift+R) is still a good idea for a browser that cached the page before N6.

1D done (29 Nov), one commit per small item, each with the suite green (agent per commit):
- `109a4a4` C4 (main session): BharatSkills/NIMI licence **not yet confirmed**. The website policy contradicts itself (its copyright policy needs DGT permission, its terms allow free reuse with acknowledgement) and the NIMI Mechanic Electric Vehicle book reserves all rights. DS-1 is kept; nothing is cited to BharatSkills, NIMI or DGT. Record and sources in `docs/LICENCE_CHECK_C4.md`; `content_licence` note in the corpus and README; `test_c4.py` guards it.
- `f880b42` C7 (Builder): Sarvam provider stub, never calls Sarvam. "Sarvam key not set" without a key (unset, empty or blank), "not built yet" with one. `tts_or_fallback()` falls back to browser speech on any error, bad return or a `PROVIDER_TIMEOUT_S` (3 s) timeout.
- `d705336` C7 (Builder): `POST /api/tts` (200 JSON fallback, never 500); `/api/health` adds `"tts": "browser"` when keyless; Play asks `/api/tts` only in SARVAM mode, else browser `speak()`.
- `c59ee41` C7 (Builder): README Modes table says the provider is a stub.
- `ec8d810` C7 (Tester): 47 fallback tests in `test_c7_fallback.py` (no key, every error type, bad returns, hung calls beyond the 4-thread pool, audio success, no network code, frontend guard). Found one wording bug.
- `b6e226d` C7 (Builder, bug from the Tester): a provider's own `TimeoutError` is reported as a provider error, not as a timeout.

1C done (29 Nov), one commit per small item, each with the suite green:
- `81c1b3a` C5: the customer note says it is a text note read aloud in the browser; the link reads "Share text on WhatsApp". `test_c5.py` keeps "voice note" out of the UI and every customer note.
- `f0dbb09` C5: optional labelled sample recording slot (`frontend/samples/customer_note_port_thermistor_harness.mp3`, see `frontend/samples/README.md`). The player shows only when the file exists. No audio file is in the repo yet.
- `d5979c6` README: the sample slot.
- `16e9d3d` In-memory sessions capped at 200 (`MAX_SESSIONS`), least recently used evicted; an evicted session gets the existing 404.
- `b418282` Dockerfile runs uvicorn with `--workers 1` (sessions are in memory); README note.
- `a3a2877` Tester: cap tests (LRU order, log reads don't refresh, 404 after eviction, reset keeps the id, one worker).
- `c178ba2` Tester: keyless rule test (`GET /` is 200 and `/api/health` is KEYLESS with no key or an empty key).

Fixed (29 Nov), one commit each, each with its repro as a test first (`backend/tests/test_review_1b.py`):
- `71b6dea` CR-1: a 1–2 word heard text that is a run of the last prompt is echo in guarded states, so prompt tails ("Sahi hai?", "nikal diya hai?") no longer confirm anything.
- `2732f60` CR-2: no spec number before the job's SOP checklist is complete (INTAKE, and after a voice reset); logged as `spec_withheld`.
- `05c6aa0` CR-3: no spec number, class-independent ones included, before the vehicle class is confirmed. `test_c1.py::test_class_agnostic_spec_answered_in_ask_class` pinned the old behaviour and is now `test_class_agnostic_spec_withheld_in_ask_class`.
- `c75a941` CR-4: "e-rickshaw nahi chal raha" stays unsupported; the marker is dropped only for a correction ("e-rickshaw nahi, 48 volt scooter").
- `66c8535` CR-5: heard text is made valid UTF-8 and cut to 500 characters in `Engine.turn()`, so the job log always encodes.

Still open:
- **The sample customer-note `.mp3`**: a teammate records it in their own voice, following `frontend/samples/README.md` (C5).
- **Browser check of the 1C customer-note caption and sample player**: not checked in a browser yet (covered only by file-content tests); left for 1E.
- **Browser check of the 1D customer-note Play path** (`playNote()` in `frontend/app.js`): covered only by static checks; left for 1E.
- **BharatSkills/NIMI licence** (C4): not yet confirmed. Using the material needs written permission from NIMI and DGT (contacts in `docs/LICENCE_CHECK_C4.md`); until then the deck says "licence not yet confirmed".
- **The 8 informational findings** in `docs/REVIEW_1B.md`. The session cap from item 5 is done in 1C; its API-level `max_length` on `Turn.text` is still open.
- **Bugs 6 and 7 from 1A** (README "Known limits"; strict xfail tests):
  - bug 6: filler number words become readings
  - bug 7: a spec question with digits is treated as a reading
- **Gate edit RH-16** (`catch {}` around `rec.abort()`) awaits a keep/restore decision. RH-13 is left as is.

| # | Item | Box | Cut line if behind |
|---|---|---|---|
| C1 | **Vehicle class at intake**: 48 V / 60 V / 72 V scooter, or e-rickshaw. Charger-output spec chosen per class from the corpus (one cited entry per class). Unknown class → refusal. | 2 h | Keep 48 V + 60 V scooter only |
| C2 | **Plausibility rejection**: each corpus spec gets `plausible_min/plausible_max` (labelled "sanity bound, not a spec", with its own citation note). A heard value outside it gets "Ye reading possible nahi lagti, dobara measure karo" *before* the read-back. Log the rejection. Also add the speech-to-number normaliser ("56 point 2", "दशमलव", Hindi number words; CLAUDE.md §5a item 3). | 1.5 h | Never cut (safety) |
| C3 | **SOP checklist + audit log**: rename UI text from "verified" to "SOP checklist". Add a "Download job log" button (JSON from `/api/session/{id}/log`, with timestamps, readings, citations, refusals). | 1.5 h | Skip the download button; keep the on-screen log |
| C4 | **Corpus from public material**: check the BharatSkills/NIMI EV mechanic licence (time-boxed). If it allows reuse with attribution, cite generic SOP steps (isolation, PPE, discharge wait) to it. Vehicle values stay in the fictional DS-1 sample and are labelled as such. | 1.5 h | Use DS-1 only, and say "licence not yet confirmed" in the deck |
| C5 | **Customer note**: keyless mode = **text** + read-aloud in the app + `wa.me` link (text only). Add one sample `.mp3` recorded in a team member's voice, labelled "sample". Never call it a WhatsApp voice note or claim the WhatsApp API. | 1 h | Text + `wa.me` only |
| C6 | **Mode status in the UI**: "KEYLESS mode, Sarvam key not set" badge from `/api/health`. | 0.5 h | Never cut (rule) |
| C7 | **Sarvam provider** (`providers/sarvam.py`): Bulbul TTS only (customer-note audio) when `SARVAM_API_KEY` is set, with a timeout and fallback to keyless. Saaras ASR stays a "key not set" stub. | 2 h | Leave as a documented stub that says "key not set" (allowed by the rules) |

Done when: `cd backend && pytest -q` is green, `docker compose up --build` from a fresh clone shows the main screen with no `.env`, and the scripted demo runs end to end. Merge to `main` by **29 Nov 3:00 pm**.

## Phase 2: Pitch deck PDF (29 Nov 3:00 → 8:00 pm)

Write it as Markdown in `docs/deck.md`, then export to PDF with real text (gstack `/make-pdf`, or an Artifact slide deck exported as PDF). **No image-only slides**, because judges read it as text. Run `/office-hours` (gstack) on the draft for critique.

Slides (map 1:1 to the required sections):
1. **Problem**: independent EV-2W and e-rickshaw mechanics work with greasy hands, can't read PDFs mid-job, and face high-voltage risk. Every stat is sourced (candidates: Vahan dashboard for EV registrations, SMEV, NSDC/ASDC skills-gap reports) or cut.
2. **Fit to the Round 2 statement + theme** (Livelihoods and small business): fewer wrong part swaps means more jobs per day and more customer trust.
3. **Solution**: voice loop, SOP safety checklist + log, cited specs + refusal, read-back + plausibility check, customer note (text + read-aloud; audio only from a labelled sample or Sarvam TTS).
4. **Users and how many**: target segment (independent 2W/e-rickshaw workshops), with a sourced count or a clearly labelled estimate and its method.
5. **Dependencies and what if they get costly or stop**: Web Speech API (browser), Sarvam Bulbul TTS (optional; built, tested with mocked HTTP only, not yet heard live because the account has no credits), Sarvam Saaras ASR (not built, a "key not set" stub). No LLM anywhere in the build. Fallbacks: keyless mode is the default; the provider interface is swappable; open Indic models (AI4Bharat IndicConformer / Indic-TTS); cached common prompts. Sarvam pricing only with a link to the official page.
6. **Unit economics**: rough cost per diagnosis in keyless vs Sarvam mode; pricing idea (per job or a cheap monthly plan).
7. **Liability**: an assistant, not a certifier; SOP checklist + audit log; refuses unknown specs.
8. **Launch plan**: pilot with 5–10 workshops in one city, ITI/BharatSkills partnership for content, then OEM/fleet (e-rickshaw) partners; roadmap 72 V scooters and e-rickshaws → more EV models (3W/4W, e-bus) → BS6 → inverter AC → more languages. Never claim support for anything beyond 48 V and 60 V scooters.

Cut line: slides 6–7 merge into one.

## Phase 3: Demo video (29 Nov 8:00 → 11:00 pm)

- [ ] Rehearse `docs/demo-script.md` twice (update it for vehicle class + plausibility rejection).
- [ ] Record ≤ 3:00 (phone camera on the "mechanic" + screen capture). Show: safety lock → a deliberately absurd reading rejected → read-back → refusal → customer note (read aloud, shared as `wa.me` text) → 5 s showing `docker compose up` with no keys. Briefly show that it was built by voice with Wispr Flow.
- [ ] Upload to YouTube. Use "Unlisted" unless the rules ask for public. Check the link opens in a logged-out window.

Cut line: one take with the scripted-demo button instead of a live mic.

## Phase 4: Optional live link (30 Nov 9:00 am → 12:00 pm)

Deploy the same Docker image keyless to a free host (e.g. Render or Hugging Face Spaces, Docker SDK). It needs HTTPS for the mic to work. **Cut first** if anything earlier slipped.

## Phase 5: Submission (30 Nov 12:00 → 6:00 pm, with buffer to 11:59 pm)

1. [ ] **Pre-public safety check**: no `.env`, keys or personal data in the repo or its history. Both must print nothing: `git log -p --all | grep -nE 'SARVAM_API_KEY=[A-Za-z0-9_-]{8,}'` and `git log --all --name-only | grep -iE '(^|/)\.env$'`. Then **flip the repo back to Public** (Settings → Danger Zone → Change visibility → Public). **This is mandatory; a private repo fails the rules.**
2. [ ] Fresh clone in a new folder → `docker compose up --build` with no `.env` → main screen loads. Screenshot it.
3. [ ] Line count of our own code (`backend/app`, `frontend`, tests) is ≥ 300.
4. [ ] README: one-command run, a link to the video, a link to the deck, a link to the live site if any, and the "fictional DS-1 sample data" disclaimer.
5. [ ] Open the YouTube link and the PDF logged out. Check that the PDF text is selectable.
6. [ ] Submit **once** (team locks). Save the confirmation screenshot.

## Timeline at a glance

| When (IST) | What |
|---|---|
| 28 Nov 8–9 pm | Phase 0: private repo, paste rules, pytest fix |
| 28 Nov 9 pm → 29 Nov 3 pm | Phase 1: code C1–C7, merged to main |
| 29 Nov 3–8 pm | Phase 2: deck PDF |
| 29 Nov 8–11 pm | Phase 3: video |
| 30 Nov 9 am–12 pm | Phase 4: live link (optional) |
| 30 Nov 12–6 pm | Phase 5: go public, final checks, submit |
| 30 Nov 11:59 pm | Official deadline |
