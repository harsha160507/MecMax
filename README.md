<p><img src="logo.png" alt="Mecmax" height="64"></p>

# Mecmax

A Hinglish voice co-pilot (tap once to start; it listens again after each spoken step, tap to stop) for independent Indian mechanics. The prototype covers one flow: **an EV scooter that won't charge.**

- **Safety lock:** high-voltage steps stay locked until the mechanic says yes to each item on an SOP checklist. Every confirmation is logged with a timestamp.
- **No guessing:** every spec number Mecmax says comes from a cited entry in its corpus, which today is the fictional DS-1 sample manual (see Important below). If a spec isn't in the corpus, it refuses to answer.
- **Read-back:** it repeats every reading the mechanic says ("Aapne 56.2 volt bola, sahi hai?") before it compares it with the spec.
- **Cheap checks first:** charger → fuse → thermistor, before anyone opens the controller or BMS.
- **Customer note:** a plain-Hindi text explanation for the vehicle owner, read aloud in the app and shared on WhatsApp as text via a `wa.me` link. Optionally, one pre-recorded sample (a team member's own voice, labelled "sample") can be played for the demo diagnosis; the slot is described in `frontend/samples/README.md`. With no recording, only the text note is shown.

## Run it (no keys needed)

```bash
docker compose up --build
# open http://localhost:8000 in Chrome (voice needs Chrome or Edge; the text box works everywhere)
```

Click **▶ Run scripted demo** to see the whole story without a mic.

Without Docker:

```bash
cd backend && pip install -r requirements-dev.txt
uvicorn app.main:app --reload   # http://localhost:8000
pytest -q
```

Run a single server process (one uvicorn worker): sessions live in memory, capped at the 200 most recently used.

## Modes

| Mode | When | Speech |
|---|---|---|
| KEYLESS (default) | no keys set | Browser Web Speech API (hi-IN) for listening, browser `speechSynthesis` for speaking |
| SARVAM | `SARVAM_API_KEY` set (optional `SARVAM_SPEAKER`, default `simran_hi_conversation`) | Every reply is spoken in Devanagari by Sarvam Bulbul TTS (`bulbul:v4-flash`, WAV via `POST /api/tts`); any error or a timeout of `PROVIDER_TIMEOUT_S` (3 s) falls back to browser speech. Listening stays in the browser: Sarvam ASR is still a stub (`backend/app/providers/sarvam.py`). **Not yet heard live:** tested only with mocked HTTP, because the Sarvam account has no credits (a live call returns HTTP 402), so in practice the app falls back to browser speech |

## Important

`backend/data/corpus_demo_ds1.json` describes a **fictional** scooter (DS-1). Its values are invented for the demo and **are not real OEM specs.** Public BharatSkills/NIMI EV-mechanic course material was checked as a content source (licence not yet confirmed), so nothing is taken from or cited to it (`docs/LICENCE_CHECK_C4.md`). Mecmax is an assistant, not a safety certifier. Supported today: 48 V and 60 V e-scooters only; 72 V scooters, e-rickshaws and other vehicles are refused.

## Known limits

- **Vehicles:** 48 V and 60 V e-scooters only, with one symptom (not charging). 72 V scooters, e-rickshaws and everything else are refused.
- **Data:** the corpus is the fictional DS-1 sample (values invented, licence for public material not yet confirmed). Refusals call it "sample spec" / "sample data" (fixed 30 Nov; they used to say "verified"), because no value is from a checked OEM manual.
- **Voice:** the voice is the browser's own speech (Chrome or Edge, `hi-IN`; a browser with no Hindi voice may stay silent, but every reply is also on screen). No recorded clips are in the repo yet; only an empty slot for one sample customer-note recording. The Sarvam voice is built but not yet heard live (no credits). On a phone the mic needs HTTPS.
- **The SOP checklist is a self-declaration:** each item is the mechanic's spoken yes, logged with a timestamp. Mecmax does not check that the key is off or the MCB is out.

Open input-handling gaps (none speaks an uncited number):

- **English number words act as a plain yes.** "haan sixty volt" at the 56.2 V read-back confirms 56.2 V, and "haan seventy two volt" at the 48 V class read-back confirms 48 V. Hindi number words and digits are checked.
- **A yes with a number at an SOP checklist item still confirms it.** "haanji 72 volt" at "ignition key off hai?" confirms that item.
- **"haan 2 baar check kiya" at the class read-back is refused as a vehicle class.** Safe (nothing is confirmed), but the wording is wrong.
- **"haan phir se bolo" at a read-back confirms** instead of repeating the prompt.

Every reading is range-checked and then read back ("Aapne 56.2 volt bola, sahi hai?") before it is compared, so these are caught at the read-back step:

- **Number words used as filler become readings.** "Ek minute ruko" while a reading is expected is heard as "1 volt" and read back. The mechanic says "nahi" and repeats the reading. (Test: `test_bug_filler_number_word_becomes_reading`, xfail.)
- **A spec question that contains digits is treated as a reading.** "12v aux ka voltage kitna hona chahiye" is parsed as a 12 V reading, so a question with a number in it can't reach its spec. Ask without the number ("auxiliary supply kitna hona chahiye"). (Test: `test_bug_question_with_digits_is_treated_as_reading`, xfail.)

## Layout

```
backend/app/engine.py        deterministic state machine (safety gate, read-back, refusal, triage)
backend/app/main.py          FastAPI API and static frontend
backend/app/providers/       speech providers (keyless / Sarvam)
backend/data/                diagnostic tree + cited demo corpus
backend/tests/               engine tests
frontend/                    mobile web UI (tap-to-talk, lock badge, citations, customer note)
docs/                        pitch outline and demo script
the project notes                    full project context for AI build sessions
```
