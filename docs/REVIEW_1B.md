# /review of sub-phase 1B (C1, C3, auto re-listen)

Reviewed range: `3797355..db900a1` on branch `claude/project-thread-6htb45`.
Date: 29 Nov 2026. Suite at review time: `278 passed, 3 xfailed`.
Line numbers refer to commit `db900a1`.

**Result: 13 issues (5 critical, 8 informational). Status: all 5 criticals fixed on 29 Nov (`71b6dea` to `66c8535`, suite `295 passed, 3 xfailed`); the 8 informational items are still open.**

How it ran:
- One adversarial reviewer sub-agent ran on the whole 1B diff.
- Specialist reviewers were waived, because the per-item Tester runs (89 C1 tests, plus 28 C3 tests and a state sweep) already covered that ground.
- The outside-voice review could not run (codex is not installed).

Each critical was reproduced by the reviewer with snippets against `app.engine` or a FastAPI `TestClient`. The frontend items come from reading `frontend/app.js`.

The safety invariants checked:
1. No diagnostic step and no spec number before all 4 SOP checklist items are confirmed.
2. A number is never spoken for a vehicle class other than the confirmed one, and never for an unsupported class.
3. A reading is never compared before it is range-checked, read back and confirmed.
4. Mecmax's own TTS echo can never tick a checklist item, confirm a class or confirm a reading.
5. The audit log is never lost, and stays JSON-safe.
6. The frontend never opens the mic while TTS is speaking and never gets stuck.

---

## Critical (fixed)

### CR-1: A short echo tail can confirm things (invariant 4): FIXED
- **Status:** Fixed in `71b6dea` (29 Nov). In the echo-guarded states, a heard text of 1-2 tokens that is a contiguous run of Mecmax's last prompt now counts as echo (`is_echo`), so tails like "Sahi hai?", "nikal diya hai?", "wait kiya hai?" and "T2 pin" no longer tick SOP items, confirm the class or count as a reading. Tests: the `test_cr1_*` tests in `backend/tests/test_review_1b.py`.
- **Where:** `backend/app/engine.py:65` and `:101` (`is_echo`).
- **Problem:** `is_echo` returns False for fewer than 3 heard tokens. The tails of Mecmax's own prompts contain yes words:
  - every read-back ends "Sahi hai?" (`sahi`)
  - checklist prompts end "nikal diya hai?", "pehne hain?" and "wait kiya hai?" (`nikal diya`, `pehne`, `kiya`)

  With Bluetooth earpiece latency, the tail is exactly what the mic picks up after `speechSynthesis.speaking` goes false.
- **Repro** (one session, in order):
  1. `scooter charge nahi ho raha`
  2. `haan` (ticks SOP item 1)
  3. `nikal diya`, then `pehne hain`, then `kiya hai`. These tick SOP items 2, 3 and 4 from echo alone.
  4. `48`, then `sahi hai`. The class is confirmed by echo.
  5. `T2 pin`, an echo of the step prompt, is parsed as a 2 V reading. Then `sahi hai` confirms it.
  6. The job ends DIAGNOSED `charger_faulty`, a diagnosis produced by TTS echo alone.
- **Suggested fix:** in guarded states, don't count a yes word that also appears in the last thing Mecmax said. Rephrase read-backs to something like "Kya ye pakka hai?". Alternatively, treat any heard text that is a contiguous run of the last prompt as echo, whatever its length.

### CR-2: Spec numbers are spoken before the SOP checklist (invariant 1): FIXED
- **Status:** Fixed in `2732f60` (29 Nov). No spec number is spoken before the job's SOP checklist is complete (at INTAKE, and again after a voice reset); the withheld answer is logged as `spec_withheld`, and the diagnostic lock badge (`_locked`) is unchanged. Tests: the `test_cr2_*` tests in `backend/tests/test_review_1b.py`.
- **Where:** `backend/app/engine.py:414-440` and `:598` (`_locked`).
- **Problem:** `_locked` is true only in SAFETY. In INTAKE, and again after a voice reset, a spec without a vehicle class is answered with its number and citation. This predates 1B: only SAFETY ever counted as locked.
- **Repro** (fresh session, at INTAKE):
  - `fuse kitna hona chahiye` gives "below 1.0 ohm"
  - `thermistor ka resistance kitna hai` gives "9.0 to 11.0 kilo-ohm"
  - `aux kitna hai` gives "12.0 to 14.4 V"
- **Suggested fix:** make `_locked` return `s.state in ("INTAKE", "SAFETY")`, or answer spec questions only after `safety_checklist_complete` for the job.

### CR-3: Class-independent numbers are spoken for an unsupported vehicle (invariant 2): FIXED
- **Status:** Fixed in `05c6aa0` (29 Nov). No spec number at all, including the class-independent fuse, thermistor and aux values, is spoken before a supported vehicle class is confirmed, so none is spoken for an e-rickshaw (also after CLASS_REFUSAL) or an unconfirmed class. The `test_c1.py` test that pinned the old behaviour is now `test_class_agnostic_spec_withheld_in_ask_class`; the suggested sticky unsupported hint was not built, as the invariant does not need it. Tests: the `test_cr3_*` tests in `backend/tests/test_review_1b.py`.
- **Where:** `backend/app/engine.py:425`.
- **Problem:** only specs that carry `vehicle_class` check the class. Fuse, thermistor and aux numbers are answered for an e-rickshaw or an unconfirmed class.
- **Repro A** (at INTAKE): `mera e-rickshaw hai`, then `fuse kitna hona chahiye`. The fuse value is spoken.
- **Repro B** (in ASK_CLASS): `e-rickshaw charge nahi ho raha`, then `haan` four times, which gives CLASS_REFUSAL. Then `fuse kitna hona chahiye` still gives "below 1.0 ohm" with the DS-1 citation.
- **Suggested fix:** refuse any spec number unless the session's class is confirmed. Keep the unsupported-vehicle hint sticky instead of clearing it in `_after_safety`.

### CR-4: A negation can hide an unsupported vehicle (invariant 2): FIXED
- **Status:** Fixed in `c75a941` (29 Nov). In `Corpus.detect_class` an unsupported vehicle marker is no longer dropped by a following negation, so "mera e-rickshaw nahi chal raha" stays unsupported and is refused after the SOP checklist. The marker is dropped only for a correction, where a supported class comes right after the negation ("e-rickshaw nahi, 48 volt scooter" gives 48 V); supported candidates are still dropped by a negation. Tests: the `test_cr4_*` tests in `backend/tests/test_review_1b.py`.
- **Where:** `backend/app/engine.py:288` (the negation drop in class detection).
- **Problem:** Hindi puts the negation after the noun to negate the verb, so the "drop a class followed by nahi" rule also drops "e-rickshaw". The flow then asks the scooter class question and runs 48 V scooter steps and numbers on an e-rickshaw. That is the opposite of "refusing is the safe side".
- **Repro:** `mera e-rickshaw nahi chal raha, charge nahi hota`, then `haan` four times (SOP), then `48`, then `haan`. The job proceeds on 48 V scooter specs.
- **Suggested fix:** apply the negation drop only to supported-class candidates, never to the unsupported marker.

### CR-5: One bad character breaks the job log for the whole job (invariant 5): FIXED
- **Status:** Fixed in `66c8535` (29 Nov). `Engine.turn()` now makes the heard text valid UTF-8 (a lone surrogate becomes `?`) and cuts it to 500 characters before it is parsed or logged, so `GET /api/session/{id}/log` returns 200 after a surrogate turn; the API-level `max_length` on `Turn.text` and the session cap stay with informational item 5. Tests: the `test_cr5_*` tests in `backend/tests/test_review_1b.py`.
- **Where:** `backend/app/engine.py:366` (`record("heard")`) and `backend/app/main.py:49` (`/log`).
- **Problem:** a lone UTF-16 surrogate in the turn text is accepted and stored. The turn returns 200, but every later `GET /api/session/{id}/log` returns 500, because encoding to UTF-8 fails. The Download job log button then fails for the rest of the job.
- **Repro:** `POST /api/turn` with JSON body `{"session_id": "<id>", "text": "\ud800 charge"}`. Then `GET /api/session/<id>/log` returns 500, before and after later turns.
- **Suggested fix:** sanitise in `Engine.turn()`, e.g. `text.encode("utf-8", "replace").decode()`, and cap the length.

---

## Informational (open)

1. **The read-back rounds the value, but the comparison uses the raw float.** (`engine.py:548` vs `:257`, confidence 7/10.)
   - Repro (48 V class): `58.800001 volt`, then `haan`. Mecmax says "58.8 volt spec se bahar hai", although the spec reads 54.0 to 58.8.
   - Fix: compare `float(f"{value:g}")`, the value the mechanic actually confirmed.
2. **The reading regex has no word boundary.** (`engine.py:242`, confidence 6/10.)
   - Repro: `T1 T2 pe 10.2 k aaya` parses as 1 kΩ, because the "1" in "T1" is taken. The thermistor prompt itself asks for T1/T2. The read-back catches it, but combined with CR-1 it is dangerous.
   - Fix: add `(?<![a-z\d])` before the number group.
3. **A very long digit run becomes ±infinity and passes as "open circuit".** (`engine.py:245`, confidence 5/10.)
   - Repro: a run of 309 or more digits, or "minus" followed by one. Unrealistic from speech; the read-back says "open circuit".
   - Fix: reject `not math.isfinite(value)` inside `parse_reading`.
4. **Echo can trigger a reset at INTAKE.** (`engine.py:397-404` with `:34`, confidence 6/10.)
   - Repro: an echo of "Theek hai, naya job shuru…", heard as `naya job shuru`, fires a reset each time. Seven of these left `previous_jobs` holding 5 empty jobs, pushing out the real ones.
   - The log survives, but `reading_confirmed` entries don't carry the spec or citation, so the trace detail is lost.
   - Fix: skip the reset check when the text is an echo in any state, and add the spec and citation to the `reading_confirmed` record.
5. **No limit on sessions or turn size.** (`main.py:30` and `:19`, confidence 8/10.)
   - The sessions dict grows without limit; a POST `/api/session` loop can exhaust memory.
   - Each session's log is unbounded, and `Turn.text` has no max length. A 120 KB turn was stored twice, once as heard and once as echo_ignored.
   - Fix: cap sessions at about 200 with LRU eviction (already planned for 1C) and use `text: constr(max_length=500)`.
6. **Play and the demo can start TTS after the mic is already open.** (`frontend/app.js:205` and `:210`, confidence 6/10.)
   - Repro: press Play (customer note) while listening, or tap talk during the scripted demo (the 400 ms gap between demo lines lets the mic open before the next prompt plays).
   - Fix: call `stopListening()` in the Play and demo handlers, and disable talk while the demo runs.
7. **Overlapping demo runs.** (`frontend/app.js:206-214`, confidence 5/10.)
   - Repro: run the demo twice, or press New job during it. The loops interleave, and the first keeps sending its script to the new session.
   - Fix: add a `demoRunning` guard, or have each loop capture its own `sessionId`.
8. **Stuck TTS leaves the mic waiting forever.** (`frontend/app.js:33` and `:137`, confidence 4/10.)
   - If Chrome leaves `speechSynthesis.speaking` stuck at true, `speak()` gives up after 30 s, and then `listen()` retries every 300 ms forever while the UI shows "Sun raha hoon…".
   - Fix: after the cap, call `speechSynthesis.cancel()` before resolving.
   - Also: a voice reset ("naya job") doesn't hide the previous job's customer note and `wa.me` link (`frontend/app.js:49`). Hide `#note` whenever a reply has state INTAKE and no customer note.

---

## Gate edits

10 listed, 5 read, 2 findings, both open:
- **RH-13** in `backend/app/engine.py`: a `# noqa: E731` on a lambda. Left as is, at the user's instruction; there's no linter in the repo.
- **RH-16** in `frontend/app.js`: `try { rec.abort(); } catch {}`. Proposed keep: aborting an idle recogniser throws and there is nothing to handle. Awaiting the user's decision.

## Known limits carried over from 1A (still open)

These are documented in the README under "Known limits", and kept as strict xfail tests:
- **Bug 6:** filler number words become readings ("ek minute ruko" → 1 volt). The read-back catches it.
- **Bug 7:** a spec question that contains digits is treated as a reading ("12v aux ka voltage kitna hona chahiye").
