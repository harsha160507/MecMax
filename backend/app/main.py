from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .engine import Engine
from .providers import sarvam, sarvam_key_set, speech_mode

app = FastAPI(title="Mecmax")
engine = Engine()

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
_note_audio: dict[str, bytes] = {}  # diagnosis id -> WAV from Sarvam


class Turn(BaseModel):
    session_id: str = Field(max_length=64)
    text: str = Field(max_length=500)  # one spoken utterance; keeps a single session's log bounded per turn
    seq: int | None = None  # replies the client has seen; stops a double tap confirming two items


def _session(session_id: str):
    s = engine.get(session_id)
    if s is None:
        raise HTTPException(404, "unknown session")
    return s


@app.get("/api/health")
def health():
    key = sarvam_key_set()
    return {
        "ok": True,
        "speech_mode": speech_mode(),
        "sarvam_key_set": key,
        "asr": "browser",  # Saaras ASR is not built in the Round 2 prototype (the project notes §5a item 6)
        "tts": "browser" + (" + sarvam (customer note)" if key else ""),
        "corpus": engine.corpus.document,
    }


@app.post("/api/session")
def new_session():
    s = engine.new_session()
    return {"session_id": s.id, "say": "Namaste, main Mecmax hoon. Problem batao.", "state": s.state,
            "locked": False, "awaiting": "free", "speech_mode": speech_mode(), "seq": s.turns}


@app.post("/api/turn")
def turn(body: Turn):
    try:
        return engine.turn(body.session_id, body.text, body.seq)
    except KeyError:
        raise HTTPException(404, "unknown session") from None


@app.get("/api/session/{session_id}/log")
def session_log(session_id: str, download: bool = False):
    s = _session(session_id)
    headers = {"Content-Disposition": f'attachment; filename="mecmax-job-{s.id}.json"'} if download else None
    return JSONResponse(engine.job_log(s), headers=headers)


@app.post("/api/session/{session_id}/note-audio")
def note_audio(session_id: str):
    """Customer note as real audio via Sarvam Bulbul TTS. Without a key this says 'key not set' and the
    frontend keeps the keyless text + browser read-aloud path."""
    s = _session(session_id)
    if not s.diagnosis:
        raise HTTPException(409, "no diagnosis yet")
    if not sarvam_key_set():
        raise HTTPException(503, "Sarvam key not set")
    key = s.diagnosis
    if key not in _note_audio:  # the note text is fixed per diagnosis: one paid TTS call each, ever
        try:
            _note_audio[key] = sarvam.synthesize(engine.customer_note(s)["text"])
        except sarvam.ProviderUnavailable as exc:
            raise HTTPException(503, f"Sarvam unavailable: {exc}") from exc
        s.record("customer_note_audio", provider="sarvam")
    return Response(_note_audio[key], media_type="audio/wav")


@app.get("/")
def index():
    return FileResponse(FRONTEND / "index.html")


app.mount("/static", StaticFiles(directory=FRONTEND), name="static")
