# Mecmax

A hands-free Hinglish voice co-pilot for independent Indian mechanics. The prototype covers one flow: **an EV scooter that won't charge.**

- **Safety lock:** high-voltage steps stay locked until the mechanic says yes to each item on a safety checklist. Every confirmation is logged with a timestamp.
- **No guessing:** every number Mecmax says comes from a cited manual entry. If a spec isn't in the manual, it refuses to answer.
- **Read-back:** it repeats every reading the mechanic says ("Aapne 56.2 volt bola, sahi hai?") before it compares it with the spec.
- **Cheap checks first:** charger → fuse → thermistor, before anyone opens the controller or BMS.
- **Customer voice note:** a plain-Hindi explanation for the vehicle owner, with a WhatsApp share link.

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
| KEYLESS (default) | no keys set | Browser Web Speech API (hi-IN) for listening, browser `speechSynthesis` for speaking |
| SARVAM | `SARVAM_API_KEY` set | Sarvam ASR/TTS on the server (`backend/app/providers/sarvam.py`, TODO). Falls back to KEYLESS if Sarvam errors |

## Important

`backend/data/corpus_demo_ds1.json` describes a **fictional** scooter (DS-1). Its values are invented for the demo and **are not real OEM specs.** Mecmax is an assistant, not a safety certifier.

## Layout

```
backend/app/engine.py        deterministic state machine (safety gate, read-back, refusal, triage)
backend/app/main.py          FastAPI API and static frontend
backend/app/providers/       speech providers (keyless / Sarvam)
backend/data/                diagnostic tree + cited demo corpus
backend/tests/               engine tests
frontend/                    mobile web UI (push-to-talk, lock badge, citations, voice note)
docs/                        pitch outline and demo script
the project notes                    full project context for AI build sessions
```
