from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .engine import Engine
from .providers import mode_label, speech_mode

app = FastAPI(title="Mecmax")
engine = Engine()

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


class Turn(BaseModel):
    session_id: str
    text: str


@app.get("/api/health")
def health():
    return {"ok": True, "speech_mode": speech_mode(), "mode_label": mode_label(),
            "corpus": engine.corpus.document}


@app.post("/api/session")
def new_session():
    s = engine.new_session()
    return {"session_id": s.id, "say": "Namaste, main Mecmax hoon. Problem batao.", "state": s.state,
            "locked": False, "awaiting": "free", "speech_mode": speech_mode()}


@app.post("/api/turn")
def turn(body: Turn):
    if body.session_id not in engine.sessions:
        raise HTTPException(404, "unknown session")
    return engine.turn(body.session_id, body.text)


@app.get("/api/session/{session_id}/log")
def session_log(session_id: str):
    s = engine.sessions.get(session_id)
    if not s:
        raise HTTPException(404, "unknown session")
    return {"log": s.log, "trace": s.trace, "diagnosis": s.diagnosis, "vehicle_class": s.vehicle_class}


@app.get("/")
def index():
    return FileResponse(FRONTEND / "index.html")


app.mount("/static", StaticFiles(directory=FRONTEND), name="static")
