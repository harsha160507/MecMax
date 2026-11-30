from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .engine import MAX_HEARD_CHARS, Engine
from .providers import mode_label, speech_mode, tts_or_fallback
from .spoken import to_spoken

app = FastAPI(title="Mecmax")
engine = Engine()

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
JOB_LOG_DISCLAIMER = ("Prototype. Fictional DS-1 sample data. SOP checklist answers are the mechanic's "
                      "spoken self-declaration, not verification.")


class Turn(BaseModel):
    session_id: str
    text: str
    prompt_played: bool = False  # U4: the mic was closed while the last prompt played (see Engine.turn)


class TtsRequest(BaseModel):
    text: str


@app.get("/api/health")
def health():
    mode = speech_mode()
    # "tts" tells the frontend whether to try server audio; health never calls Sarvam itself.
    return {"ok": True, "speech_mode": mode, "mode_label": mode_label(), "corpus": engine.corpus.document,
            "tts": "sarvam" if mode == "SARVAM" else "browser"}


@app.post("/api/tts")
def tts(body: TtsRequest):
    """Server TTS (Sarvam WAV) for every spoken reply. Any provider error or timeout gives a 200 browser fallback."""
    r = tts_or_fallback(body.text[:MAX_HEARD_CHARS])
    if r.get("audio"):
        return Response(content=r["audio"], media_type="audio/wav")
    return {"fallback": "browser", "provider": "KEYLESS", "reason": r.get("reason", "provider unavailable")}


@app.post("/api/session")
def new_session():
    s = engine.new_session()
    say = "Namaste, main Mecmax hoon. Problem batao."
    return {"session_id": s.id, "say": say, "say_spoken": to_spoken(say), "state": s.state,
            "locked": False, "sop_done": engine._sop_complete(s), "notice": None, "awaiting": "free",
            "speech_mode": speech_mode()}


@app.post("/api/turn")
def turn(body: Turn):
    if body.session_id not in engine.sessions:
        raise HTTPException(404, "unknown session")
    return engine.turn(body.session_id, body.text, prompt_played=body.prompt_played)


@app.get("/api/session/{session_id}/log")
def session_log(session_id: str):
    s = engine.sessions.get(session_id)
    if not s:
        raise HTTPException(404, "unknown session")
    return {"session_id": s.id, "vehicle_class": s.vehicle_class, "diagnosis": s.diagnosis,
            "trace": s.trace, "log": s.log, "previous_jobs": s.previous_jobs,
            "disclaimer": JOB_LOG_DISCLAIMER}


@app.get("/")
def index():
    # no-cache: the browser re-checks index.html each load, so the ?v= suffix on app.js/style.css takes effect
    return FileResponse(FRONTEND / "index.html", headers={"Cache-Control": "no-cache"})


app.mount("/static", StaticFiles(directory=FRONTEND), name="static")
