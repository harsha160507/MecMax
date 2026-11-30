<div align="center">

<img src="logo.png" alt="Mecmax" height="96">

# Mecmax

### Speak the fault. Follow the manual. Stay safe.

A voice-first Hinglish assistant for garage mechanics working on electric vehicle battery and charging faults.<br>
It guides the mechanic one spoken step at a time, using only values from the service manual, each with a citation.<br>
High-voltage steps stay locked until a spoken safety checklist is complete.

<img src="docs/screenshot-desktop.jpg" alt="Mecmax in dark mode: the current spoken step, the large Tap to talk button and the status pills" width="100%">

**[Run it](#try-it-in-two-minutes)** &nbsp;·&nbsp; **[How it works](#how-it-works)** &nbsp;·&nbsp; **[Architecture](#system-architecture)** &nbsp;·&nbsp; **[Tests](#testing)**

<sub>Actual application screenshot. Demo video: see submission.</sub>

</div>

> **The idea:** a mechanic with greasy hands and multimeter probes cannot type or scroll a PDF. Mecmax lets them do the whole diagnosis by speaking, and never invents a number.

## Contents

- [Why this project?](#why-this-project)
- [How it works](#how-it-works)
- [Try it in two minutes](#try-it-in-two-minutes)
- [Tech stack](#tech-stack)
- [System architecture](#system-architecture)
- [Testing](#testing)
- [Project layout](#project-layout)
- [Current scope and future work](#current-scope-and-future-work)
- [About the demo data](#about-the-demo-data)

## Why this project?

Small independent garages in India are moving from engine work to electric vehicle work. Service manuals are dense and in English, and diagnostic tools built on forms and screen wizards are hard to use when both hands hold multimeter probes. Without guidance, mechanics often swap expensive parts instead of running cheap checks first, and high-voltage work done without isolation steps can injure someone.

Mecmax is for the roadside or multi-brand mechanic in a small garage: someone who speaks Hindi or Hinglish, works from a phone, and has no dealer-grade scanner. The diagnosis is spoken from start to finish, and at the end the mechanic gets a short plain-Hindi note to share with the customer.

> **Core principle:** Mecmax is an assistant, not a certifier. It only speaks a spec value it can cite, and it refuses when the value is not in its corpus.

<img src="docs/screenshot-phone.jpg" alt="Mecmax on a 390 px phone screen in dark mode" width="280">

## How it works

- **Diagnostic tree:** one JSON-defined tree (symptom, cheap checks first, diagnosis, customer note) drives a deterministic state machine. No LLM generates steps or numbers.
- **SOP safety checklist:** high-voltage steps stay locked until the mechanic says yes to each checklist item (key off, MCB out, gloves, discharge wait). Each answer is logged with a timestamp and can be downloaded as a job log.
- **Read-back of every spoken value:** each reading is range-checked, then read back ("Aapne 56.2 volt bola, sahi hai?") and confirmed before it is compared with the spec.
- **Reply understanding from the question:** one classifier interprets "haan", "nahi", a question or a partial answer in the context of the question just asked, so "ho gaya" confirms the item being asked about and nothing else.
- **Echo guard:** the mic stays closed while Mecmax speaks, and the server ignores text that is only an echo of its own last prompt.
- **Citations for spec numbers:** every spec value shown or spoken comes from a corpus entry with its document and section. If no entry exists, the reply is a refusal, not a guess.

## Try it in two minutes

It starts with **no keys**. Speech runs in the browser (KEYLESS mode). A Sarvam API key is optional and only changes the voice used for replies.

You need **Python 3.12 or later** (the Docker image uses 3.12) and **Chrome or Edge** for voice. The text box works in any browser.

```sh
cd backend
pip install -r requirements.txt
python -m uvicorn app.main:app --port 8000
```

Open `http://localhost:8000` in Chrome or Edge, tap **Tap to talk**, and describe the problem, for example "48 volt ka scooter charge nahi ho raha". Use **Type instead** if there is no mic. If port 8000 is busy, pass another port such as `--port 8001`.

With Docker instead:

```sh
docker compose up --build
```

Then open `http://localhost:8000`.

Optional: set `SARVAM_API_KEY` in the environment (see `.env.example`) to have replies spoken by Sarvam text-to-speech. Without it the header shows "KEYLESS mode, Sarvam key not set" and everything works. On a phone the mic needs HTTPS; `localhost` on the same machine is exempt.

## Tech stack

| Layer | Technology | What it does here |
| --- | --- | --- |
| Backend | **Python 3.12 · FastAPI · Uvicorn** | Session API, state machine, static frontend |
| Frontend | **Plain HTML, CSS and JavaScript** | Tap-to-talk, current step, lock badge, citations, customer note |
| Speech (default) | **Browser Web Speech API (`hi-IN`) · `speechSynthesis`** | Listening and speaking with no keys |
| Speech (optional) | **Sarvam text-to-speech** | Devanagari voice for replies when a key is set; falls back to the browser |
| Data | **JSON files** | Diagnostic tree, cited spec corpus, Hindi number words |
| Tests | **pytest · httpx** | Engine, API and frontend contract tests |

There is no database, login, vector store or LLM. Sessions are kept in memory, so run one server process.

## System architecture

```text
 Mechanic's voice
       |
       v
 Browser speech (Web Speech hi-IN)  -- or typed text --
       |
       v
 FastAPI backend  (/api/session, /api/turn)
       |
       v
 Reply classifier  (yes / no / question / reading, echo guard)
       |
       v
 Diagnostic tree + state machine  <-->  Cited spec corpus
       |
       v
 SOP checklist and job log  (timestamped)
       |
       v
 Voice reply  (browser speech, or Sarvam TTS if a key is set) + on-screen text
```

- **Mechanic's voice and browser speech:** `frontend/app.js` handles tap-to-talk, closes the mic while a reply plays, and sends the heard text. `frontend/index.html` and `frontend/style.css` are the page.
- **FastAPI backend:** `backend/app/main.py` creates sessions, takes each turn, serves the job log and the frontend.
- **Reply classifier and echo guard:** `classify_reply`, `is_echo` and the number parser in `backend/app/engine.py`, with Hindi number words in `backend/data/hindi_numbers.json`.
- **Diagnostic tree and state machine:** `backend/app/engine.py` runs INTAKE → SAFETY → AWAIT_READING ⇄ CONFIRM_READING → DIAGNOSED over `backend/data/tree_ev_not_charging.json`.
- **Cited spec corpus:** `backend/data/corpus_demo_ds1.json`. Every entry carries a citation.
- **SOP checklist and job log:** checklist items live in the tree file; `engine.py` records each answer with a timestamp, and the log is served at `/api/session/{id}/log`.
- **Voice reply:** browser speech by default; `backend/app/providers/sarvam.py` and `backend/app/spoken.py` (Roman Hinglish to Devanagari) for the optional Sarvam voice.

## Testing

From `backend/`:

```sh
pip install -r requirements-dev.txt
python -m pytest -q
```

Current result: **10,931 passed, 3 xfailed**. The count is high because many tests are parametrized over spoken variants. The 3 expected failures document known input-handling gaps listed under [Current scope and future work](#current-scope-and-future-work).

## Project layout

```text
MecMax/
├── backend/
│   ├── app/
│   │   ├── main.py          FastAPI app and routes
│   │   ├── engine.py        state machine, reply classifier, echo guard, number parsing
│   │   ├── spoken.py        Hinglish to Devanagari for Sarvam TTS
│   │   └── providers/       Sarvam speech provider
│   ├── data/                diagnostic tree, cited demo corpus, Hindi word lists
│   ├── tests/               pytest suite
│   ├── requirements.txt
│   └── requirements-dev.txt
├── frontend/                index.html, style.css, app.js, logo
├── docs/                    build plan, demo script, pitch outline, screenshots
├── Dockerfile
├── docker-compose.yml
└── logo.png
```

## Current scope and future work

The aim is electric scooters, e-rickshaws and e-buses. **This build covers one flow only: a 48 V or 60 V electric scooter that will not charge.** 72 V scooters, e-rickshaws and other vehicles are refused for now.

- **Language:** Hinglish only (Hindi in Roman or Devanagari script, with English technical words).
- **Voice:** browser speech works in Chrome and Edge, needs internet, and sends audio to the browser's speech service. Some browsers have no Hindi voice; every reply is also shown on screen.
- **Safety checklist:** each item is the mechanic's own spoken confirmation, logged with a timestamp. Mecmax does not physically verify that the key is off or the MCB is out.
- **Known input gaps:** "Ek minute ruko" while a reading is expected can be heard as "1 volt", and a spec question that contains digits is treated as a reading. Both are caught at the read-back step, where the mechanic says "nahi" and repeats.

Next:

- English, Tamil, Telugu and Kannada.
- More vehicles: 72 V scooters, e-rickshaws and e-buses, then more symptoms beyond "not charging".
- Licensed manual content in place of the demo corpus.

## About the demo data

`backend/data/corpus_demo_ds1.json` describes a **fictional scooter, the DS-1**. Its values were written for this demo and **are not real OEM specs**. Do not use them on a real vehicle.

---

<div align="center">

**Speak the fault. Follow the manual. Stay safe.**

[Back to top](#mecmax)

</div>
