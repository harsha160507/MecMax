# /review of sub-phase 1F (1E QA fixes #1 to #10)

Reviewed range: `cfd8577..35c7cea` on branch `claude/project-thread-6htb45` (10 commits, 13 files, +660/−31).
Date: 29 Nov 2026. Suite at review time: `414 passed, 3 xfailed`, run on a clean worktree of `35c7cea`.

**Result: 0 critical, 21 informational (after removing duplicates). Nothing fixed yet: the user picks which ones to fix.**

How it ran:
- Specialists: testing, state machines and red-team (the diff is 915 lines). Maintainability, security, performance, API contract, design and simplification were waived because this is a prototype, the same waiver as in the 1B review. The design side was covered by the 1F browser check instead.
- One adversarial reviewer ran on the whole diff.
- The outside-voice review did not run: `CODEX_MODE: not_installed` (codex is not on PATH).
- Every reviewer worked read-only in a clean worktree, so the uncommitted `.env.example` change was never read.
- Gate edits: 5 listed, 5 read, 2 findings. 1 was kept: RH-13, the `# noqa: E402` on imports in the middle of `test_1f.py` and `test_1f_8.py`; the reason (verified) is that the repo has no linter and the imports are grouped by item. 0 were restored. 1 is open: the refusal asserts in `test_c1.py` and `test_engine.py` were loosened from `==` to startswith + endswith (see T1).

The safety invariants hold. The state-machine reviewer checked each one by driving the engine:
- No spec number and no diagnostic step before the SOP checklist is done.
- Echo can't confirm anything, including a tail of the longer refusal + prompt reply.
- A reading is compared only after the range check, the read-back and a "haan".
- The prompts appended in #8 add no numbers.
- The job log stays JSON-safe.

The safety caveat in N1 below still applies.

---

## New in 1F (caused by the 1F changes)

- **N1** (red-team, 6/10) `engine.py:459`. A spoken 72 V question in CONFIRM_CLASS now ends with the 48 V read-back. For example, "bahattar volt scooter ka charger kitna hai?" after a 48 V intake returns `CLASS_REFUSAL` followed by "Aapne 48 volt scooter bola. Sahi hai?". The next "haan" confirms 48 V. With digits, the same question clears the class and refuses instead. The fix: for an unsupported class asked in CONFIRM_CLASS, clear the class (as `_on_confirm_class` does) and ask `CLASS_QUESTION`.
- **N2** (state machine + adversarial, 7/10) `engine.py:79-80, 656-658`. After a refusal that ends with a question, the echo guard swallows a genuine short answer: a bare "nahi" (REFUSAL itself contains "nahi"), or a bare "48 volt" / "60 volt" reading after CLASS_REFUSAL. The echo reply repeats the same text, so this can loop. It fails safe, because nothing is confirmed. The loop existed before 1F, but 1F makes it more likely. The fix: check 1–2-word heard text only against the tail of `last_said`, or never treat a pure "no" as echo.
- **N3** (adversarial, INVESTIGATE) Refusal + prompt is now 252–304 characters, about 20 s of speech. That eats demo-video time and risks Chrome's long-utterance cut-off. When the cut-off happens, `listen()` retries forever (`app.js:171`). Options: shorten the refusal when a prompt is appended, speak the two parts separately, or cap the retry.
- **N4** (red-team + adversarial) Some "🔒 Spec withheld" replies write no log row: `_locked_reply`, the CONFIRM_CLASS reply and "Ye value vehicle class par depend karti hai". So the job log doesn't show what the screen said. The fix: `s.record("spec_withheld", ...)` with a reason on each.
- **N5** (red-team + adversarial) The on-screen log row for a rejected reading shows "bound 0 volt to 80 volt" without saying it is a sanity bound and not a spec. That looks like an uncited number. The fix: label it "sanity bound (not a spec)".
- **N6** (red-team) Static files have no version suffix. A cached old `app.js` with the new `index.html` (or the other way round) can break the page or silently drop the 562 V demo step. The fix: `app.js?v=1f` / `style.css?v=1f`, and hard-reload before recording.
- **N7** (adversarial) A voice reset hides the sample player but doesn't pause it (removing `src` doesn't stop playback), and the SARVAM `new Audio()` isn't tracked. The re-opened mic can hear it. This can't happen today because there is no sample `.mp3` yet. The fix: `pause()` + `load()`, and keep a handle to the SARVAM audio.
- **N8** (adversarial) The customer notes still promise outcomes: "badalne ki zaroorat nahi hai" about untested parts, "Naya charger lagane se problem theek ho jayegi", and "Sirf woh wiring" where the mechanic text says "thermistor ya uski wiring". The charger note also says "motor", which no step checks.
- **N9** (red-team) `docs/demo-script.md` is out of date. It is missing the 562 V rejection step and the badge sequence (SOP pending → HV locked → Unlocked). Step 5 still says "The BMS and controller are fine".
- **N10** (adversarial) The log rows can mislead in places: the previous job's rows show under a new job after a voice reset, `safety_confirmed` rows drop the "self-declaration" note, and a late `refreshLog` response can overwrite the new job's log.
- **N11** (adversarial) After an intake 72 V or e-rickshaw refusal, a green "🔓 Unlocked" badge sits next to "✋ Refused". `sop_done` is inferred from the state, not from `safety_checklist_complete`.

## Test strength (testing specialist; mutations that still passed all 414 tests)

- **T1** The loosened refusal asserts in `test_engine.py:61` and `test_c1.py:422` accept any text between the refusal and the prompt, including an uncited number. The fix: assert equality with `f"{REFUSAL} {step say}"` (gate finding, open).
- **T2** The static checks on `app.js` are vacuous:
  - The badge: an inverted ternary still passes.
  - `NOTICE_LABELS`: swapped keys, or a tag that is always hidden, still pass.
  - The `"INTAKE"` reset branch: `!==` still passes.
  - `textContent`: the check is satisfied by a comment, and `insertAdjacentHTML` would pass.
  - The log fields: removing reading, range or pass/fail still passes.
- **T3** `test_1f_56.py:49` checks only that spec, range and citation are truthy; `citation="x"` passes.
- **T4** The `_then_prompt` dedupe branch (`engine.py:658`) is never reached. There is no positive echo test for the longer refusal, and `notice` on echo replies is not pinned.
- **T5** Duplicate tests: `never_says_safe` duplicates `note_overclaims`, and the end-to-end thermistor test replays the test_engine full story.

## Existing before 1F (found again, not caused by 1F)

- **P1** An echo reply repeats a spec value with `citation: None` and drops `notice`/`refused`.
- **P2** Bug 7 (a known limit): a spec question with digits is taken as a reading.
- **P3** The 5-minute discharge wait in the SOP checklist is a number with no corpus citation.
- **P4** There is no lock on the in-memory session dict, and the per-session log has no size limit.
