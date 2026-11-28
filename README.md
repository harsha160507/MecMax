# Mecmax

A Hinglish voice co-pilot for independent Indian mechanics (tap-to-talk, one tap per reading). The prototype covers one flow: **a 48–72 V e-scooter or e-rickshaw that won't charge.**

- **SOP safety checklist:** high-voltage steps stay locked until the mechanic says yes to each checklist item. Every answer is logged with a timestamp, and the whole job log downloads as JSON. It's a checklist and a record, not verification.
- **Vehicle class:** 48 V, 60 V or 72 V scooter, or 48 V e-rickshaw. The charger spec comes from that class's cited entry. A class the corpus doesn't cover is refused.
- **No guessing:** every number Mecmax says comes from a cited manual entry. If a spec isn't in the manual, it refuses to answer.
- **Impossible readings rejected, then read-back:** "562 volt" on a 48 V charger is rejected before anything is read back. A plausible reading is repeated ("Aapne 56.2 volt bola, sahi hai?") and only compared with the spec after a "haan".
- **Spoken numbers understood:** "56 point 2", "छप्पन दशमलव दो", "fifty six point two" and "५६.२" all become 56.2 (`backend/app/numbers.py`).
- **Cheap checks first:** charger → fuse → thermistor, before anyone opens the controller or BMS.
- **Customer note:** a plain-Hindi explanation for the vehicle owner. In keyless mode it's text, read aloud in the app and shared as text through a `wa.me` link. With a Sarvam key it can also be made into real audio (Bulbul TTS) to download and attach.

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

## Modes

| Mode | When | Speech |
|---|---|---|
| KEYLESS (default) | no keys set | Browser Web Speech API (hi-IN) for listening, browser `speechSynthesis` for speaking. The header shows "KEYLESS · Sarvam key not set" |
| SARVAM | `SARVAM_API_KEY` set | Adds Sarvam Bulbul TTS for the customer note's audio (`backend/app/providers/sarvam.py`). Listening stays in the browser; Saaras ASR is not built. If Sarvam errors or times out, the text note and read-aloud still work |

Browser speech is itself a third-party service: Chrome's recognition sends audio to Google and needs internet, and it works in Chrome/Edge only. Every step is also shown as text, and the text box always works. On a phone the mic needs HTTPS (only `localhost` is exempt).

## Important

`backend/data/corpus_demo_ds1.json` describes a **fictional** scooter (DS-1, 48/60/72 V) and e-rickshaw (DR-1). Its values are invented for the demo and **are not real OEM specs.** The "plausible" bounds are Mecmax sanity bounds for catching misheard readings, not specs, and are never spoken. Mecmax is an assistant, not a safety certifier.

## Layout

```
backend/app/engine.py        deterministic state machine (SOP gate, vehicle class, plausibility, read-back, refusal, triage)
backend/app/numbers.py       spoken-number normaliser (point/dashamlav, Hindi and English number words)
backend/app/main.py          FastAPI API and static frontend
backend/app/providers/       speech providers (keyless / Sarvam)
backend/data/                diagnostic tree + cited demo corpus
backend/tests/               engine, number, API and keyless-start tests
frontend/                    mobile web UI (tap-to-talk, lock badge, citations, customer note, job log download)
docs/                        pitch outline and demo script
the project notes                    full project context for AI build sessions
```
