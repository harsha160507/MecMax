"""1F: review fixes found after C7."""
import json
import re

import pytest

from app.engine import DATA_DIR, Engine

TREE = json.loads((DATA_DIR / "tree_ev_not_charging.json").read_text(encoding="utf-8"))
SAFETY = ["haan, key off hai", "haan MCB nikal diya", "haan gloves pehne hain", "haan 5 minute ho gaya"]


def run(engine, sid, *lines):
    out = None
    for line in lines:
        out = engine.turn(sid, line)
    return out


# ---------------------------------------------------------------------------
# Item 7: customer notes must not overclaim. The flow only tests the charger
# output, the port fuse and the port thermistor, so a note may never call the
# battery, motor or controller "safe" or "theek". Where it names them, it must
# say they were not tested and/or don't need replacing.
# ---------------------------------------------------------------------------

UNTESTED_PARTS = re.compile(r"\b(battery|motor|controller)\b", re.IGNORECASE)
SAFE_WORD = re.compile(r"\b(safe|surakshit)\b", re.IGNORECASE)
THEEK_WORD = re.compile(r"\btheek\b", re.IGNORECASE)
HEDGES = ("test nahi", "badalne ki zaroorat nahi")


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"[.!?;।]", text) if s.strip()]


def note_overclaims(text: str) -> list[str]:
    """Every rule the note breaks (empty list means the note is fine)."""
    problems = []
    if SAFE_WORD.search(text):
        problems.append(f"says 'safe': {text!r}")
    for sentence in _sentences(text):
        if not UNTESTED_PARTS.search(sentence):
            continue
        if THEEK_WORD.search(sentence):
            problems.append(f"calls an untested part 'theek': {sentence!r}")
        if not any(h in sentence.lower() for h in HEDGES):
            problems.append(f"names an untested part without 'test nahi'/'badalne ki zaroorat nahi': {sentence!r}")
    return problems


@pytest.mark.parametrize("diagnosis", sorted(TREE["diagnoses"]))
def test_1f_customer_note_does_not_overclaim(diagnosis):
    text = TREE["diagnoses"][diagnosis]["customer"]
    assert note_overclaims(text) == []


@pytest.mark.parametrize("diagnosis", sorted(TREE["diagnoses"]))
def test_1f_customer_note_never_says_safe(diagnosis):
    assert not re.search(r"\bsafe\b", TREE["diagnoses"][diagnosis]["customer"], re.IGNORECASE)


def test_1f_overclaim_checker_catches_the_old_wording():
    # Guards the checker itself: each pre-1F note must be flagged.
    for old in (
        "Namaste. Aapke scooter ki battery aur motor bilkul theek hain. Sirf charger kharab hai.",
        "Namaste. Aapke scooter ki battery aur controller safe hain.",
        "Namaste. Aapke scooter ki main battery aur controller bilkul safe hain.",
        "Battery aur controller SAFE hain.",
        "Battery theek hai.",
    ):
        assert note_overclaims(old), old


def test_1f_overclaim_checker_allows_tested_parts_and_hedged_untested_parts():
    # "theek" about parts that WERE tested (charger, charging point) is allowed, as in escalate_bms.
    assert note_overclaims(
        "Namaste. Humne aapke scooter ke charger aur charging point ki jaanch ki, woh theek hain."
    ) == []
    assert note_overclaims(
        "Battery aur controller humne test nahi kiye, unhe badalne ki zaroorat nahi. Problem theek ho jayegi."
    ) == []
    assert note_overclaims("Unsafe kuch nahi.") == []  # word-level: "unsafe" is not "safe"


def test_1f_thermistor_flow_end_to_end_note_does_not_overclaim():
    e = Engine()
    sid = e.new_session().id
    run(e, sid, "48 volt scooter charge nahi ho raha", *SAFETY, "haan")  # "haan" confirms the 48 V class
    run(e, sid, "56.2 volt", "haan")      # charger OK
    run(e, sid, "0.2 ohm", "haan")        # fuse OK
    r = run(e, sid, "open hai", "haan")   # thermistor open -> harness fault
    assert r["diagnosis"] == "port_thermistor_harness"
    r = e.turn(sid, "customer ke liye note bana do")
    text = r["customer_note"]["text"]
    assert text == TREE["diagnoses"]["port_thermistor_harness"]["customer"]
    assert note_overclaims(text) == []
    assert not re.search(r"\bsafe\b", text, re.IGNORECASE)
    assert "wiring" in text.lower()  # still names the actual fault
    assert len(r["customer_note"]["trace"]) == 3


# ---------------------------------------------------------------------------
# Item 1: the scripted demo must show "impossible reading rejected" before the
# first read-back, and still reach the thermistor diagnosis, the refusal and
# the customer note.
# ---------------------------------------------------------------------------

from pathlib import Path  # noqa: E402

APP_JS = Path(__file__).resolve().parents[2] / "frontend" / "app.js"


def demo_script_lines() -> list[str]:
    js = APP_JS.read_text(encoding="utf-8")
    m = re.search(r"const\s+DEMO_SCRIPT\s*=\s*\[(.*?)\];", js, re.DOTALL)
    assert m, "DEMO_SCRIPT array literal not found in frontend/app.js"
    body = re.sub(r"//[^\n]*", "", m.group(1))  # drop // comments (they may contain quotes)
    lines = [json.loads(f'"{s}"') for s in re.findall(r'"((?:[^"\\]|\\.)*)"', body)]
    assert lines, "DEMO_SCRIPT is empty"
    return lines


def test_1f_demo_script_lines_are_non_empty():
    lines = demo_script_lines()
    assert all(line.strip() for line in lines), lines


def test_1f_demo_script_shows_rejected_reading_before_read_back():
    e = Engine()
    sid = e.new_session().id
    r = run(e, sid, *demo_script_lines())
    s = e.sessions[sid]
    kinds = [(i, x["kind"], x.get("step")) for i, x in enumerate(s.log)]
    rejected = [i for i, k, step in kinds if k == "reading_rejected" and step == "s1_charger"]
    confirmed = [i for i, k, step in kinds if k == "reading_confirmed" and step == "s1_charger"]
    assert rejected, "demo never shows an impossible s1_charger reading being rejected"
    assert confirmed and rejected[0] < confirmed[0], "the rejection must come before the first s1_charger read-back"
    assert s.state == "DIAGNOSED" and s.diagnosis == "port_thermistor_harness"
    assert r.get("customer_note") and r["customer_note"]["text"]
    assert any(k == "refusal" for _, k, _ in kinds), "the aftermarket torque refusal is gone from the demo"


# ---------------------------------------------------------------------------
# Item 2: at INTAKE nothing is unlocked yet (no spec number is given until the
# SOP checklist is done), so the badge must not say "Unlocked". Every reply
# carries sop_done; `locked` stays True only in SAFETY.
# ---------------------------------------------------------------------------

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"


def _api_turn(client, sid, text):
    r = client.post("/api/turn", json={"session_id": sid, "text": text})
    assert r.status_code == 200, r.text
    return r.json()


def test_1f_sop_done_tracks_the_checklist_through_the_api():
    client = TestClient(app)
    first = client.post("/api/session").json()
    assert first.get("sop_done") is False and first["locked"] is False  # INTAKE: neither locked nor SOP done
    sid = first["session_id"]

    r = _api_turn(client, sid, "48 volt scooter charge nahi ho raha")
    assert r["state"] == "SAFETY" and r.get("sop_done") is False and r["locked"] is True
    r = _api_turn(client, sid, SAFETY[0])  # mid-checklist
    assert r["state"] == "SAFETY" and r.get("sop_done") is False and r["locked"] is True
    for line in SAFETY[1:]:
        r = _api_turn(client, sid, line)
    assert r.get("sop_done") is True and r["locked"] is False  # all 4 SOP items confirmed

    for line in ("haan", "56.2 volt", "haan", "0.2 ohm", "haan", "open hai", "haan"):
        r = _api_turn(client, sid, line)
    assert r.get("diagnosis") == "port_thermistor_harness"
    assert r["state"] == "DIAGNOSED" and r.get("sop_done") is True and r["locked"] is False
    r = _api_turn(client, sid, "customer ke liye note bana do")
    assert r.get("sop_done") is True and r["locked"] is False

    r = _api_turn(client, sid, "naya job")  # voice reset: a new job starts at INTAKE, SOP not done
    assert r["state"] == "INTAKE" and r.get("sop_done") is False and r["locked"] is False


def test_1f_every_engine_reply_carries_sop_done():
    e = Engine()
    sid = e.new_session().id
    lines = ["48 volt scooter charge nahi ho raha", *SAFETY, "haan", "56.2 volt", "haan",
             "aftermarket controller ka torque kitna hai?", "naya job"]
    for line in lines:
        r = e.turn(sid, line)
        assert isinstance(r.get("sop_done"), bool), (line, r)
        assert r["sop_done"] == (r["state"] not in ("INTAKE", "SAFETY")), (line, r)


def test_1f_frontend_badge_has_sop_pending_state():
    js = (FRONTEND_DIR / "app.js").read_text(encoding="utf-8")
    css = (FRONTEND_DIR / "style.css").read_text(encoding="utf-8")
    assert "sop_done" in js
    assert "SOP pending" in js
    assert re.search(r"\.pill\.pending\s*\{", css), "style.css has no .pill.pending rule"


# ---------------------------------------------------------------------------
# Item 4: a rejected reading and a withheld spec must look different from a
# normal step. Every reply carries `notice`: "rejected", "withheld", "refused"
# or None.
# ---------------------------------------------------------------------------

ANY = object()  # notice not pinned for this reply (only the key must exist)


def _check_notices(script):
    e = Engine()
    sid = e.new_session().id
    for line, want in script:
        r = e.turn(sid, line)
        assert "notice" in r, (line, r["say"])
        if want is not ANY:
            assert r["notice"] == want, (line, r["state"], r["say"], r.get("notice"))
        if r.get("refused"):
            assert r["notice"] == "refused", (line, r["say"])


def test_1f_notice_withheld_before_sop_and_class():
    _check_notices([
        ("fuse ka resistance kitna hona chahiye?", "withheld"),   # INTAKE: SPEC_BEFORE_SOP
        ("charger output kitna hona chahiye?", "withheld"),       # INTAKE: "vehicle class par depend karti hai"
        ("scooter charge nahi ho raha", ANY),                     # -> SAFETY (no class named)
        (SAFETY[0], ANY),
        ("fuse ka resistance kitna hona chahiye?", "withheld"),   # SAFETY: _locked_reply
        (SAFETY[1], ANY), (SAFETY[2], ANY), (SAFETY[3], ANY),     # -> ASK_CLASS
        ("fuse ka resistance kitna hona chahiye?", "withheld"),   # "vehicle class confirm hone ke baad"
        ("charger output kitna hona chahiye?", "withheld"),       # "depend karti hai" after SOP
    ])


def test_1f_notice_on_the_main_flow():
    _check_notices([
        ("48 volt scooter charge nahi ho raha", ANY),
        *[(x, ANY) for x in SAFETY],                              # -> CONFIRM_CLASS
        ("fuse ka resistance kitna hona chahiye?", "withheld"),   # "Pehle vehicle class confirm karo"
        ("haan", None),                                           # class confirmed, first step: normal
        ("562 volt", "rejected"),                                 # implausible at s1_charger
        ("aftermarket controller ka torque kitna hai?", "refused"),
        ("bahattar volt scooter ka charger kitna hai?", "refused"),  # unsupported class (72 V) question
        # (spelled out on purpose: with literal digits, "72 volt ... kitna hai?" is taken as a reading)
        ("56.2 volt", None),                                      # read-back
        ("haan", None),                                           # next step
        ("fuse ka resistance kitna hona chahiye?", None),         # cited spec answer is not withheld
        ("0.2 ohm", None), ("haan", None),
        ("open hai", None), ("haan", None),                       # diagnosis
        ("customer ke liye note bana do", None),
    ])


def test_1f_new_session_reply_has_notice_none():
    first = TestClient(app).post("/api/session").json()
    assert "notice" in first and first["notice"] is None


def test_1f_frontend_shows_notice_tag():
    html = (FRONTEND_DIR / "index.html").read_text(encoding="utf-8")
    js = (FRONTEND_DIR / "app.js").read_text(encoding="utf-8")
    css = (FRONTEND_DIR / "style.css").read_text(encoding="utf-8")
    assert 'id="tag"' in html
    assert "notice" in js
    for label in ("Reading rejected", "Spec withheld", "Refused"):
        assert label in js, label
    assert re.search(r"#say\.rejected\s*[{,]", css), "style.css has no #say.rejected rule"
    assert re.search(r"\.tag\s*[{,]", css), "style.css has no .tag rule"


# ---------------------------------------------------------------------------
# Item 3: after a voice reset ("naya job") the previous job's customer note,
# wa.me link and sample player must not stay on screen.
# ---------------------------------------------------------------------------


def _js_function_body(js: str, name: str) -> str | None:
    """Body of `function name(...) { ... }`, brace-matched, skipping strings and comments."""
    m = re.search(r"(?:async\s+)?function\s+" + re.escape(name) + r"\s*\([^)]*\)\s*\{", js)
    if not m:
        return None
    i, depth, start = m.end(), 1, m.end()
    while i < len(js) and depth:
        c = js[i]
        if c in "\"'`":
            j = i + 1
            while j < len(js) and js[j] != c:
                j += 2 if js[j] == "\\" else 1
            i = j + 1
            continue
        if js.startswith("//", i):
            i = js.find("\n", i)
            i = len(js) if i < 0 else i
            continue
        if js.startswith("/*", i):
            i = js.find("*/", i) + 2
            continue
        depth += {"{": 1, "}": -1}.get(c, 0)
        i += 1
    return js[start:i - 1]


def _render_code() -> str:
    """render()'s body plus the bodies of any app.js functions it calls (a clearNote() helper counts)."""
    js = (FRONTEND_DIR / "app.js").read_text(encoding="utf-8")
    body = _js_function_body(js, "render")
    assert body is not None, "render() not found in frontend/app.js"
    parts = [body]
    for called in set(re.findall(r"\b([A-Za-z_]\w*)\s*\(", body)) - {"render", "$"}:
        extra = _js_function_body(js, called)
        if extra:
            parts.append(extra)
    return "\n".join(parts)


def _el(id_: str) -> str:
    return r"""\$\(\s*["']""" + id_ + r"""["']\s*\)"""


def test_1f_render_clears_old_note_on_reset():
    code = _render_code()
    assert re.search(r"""["']INTAKE["']""", code), "render() never checks for state INTAKE"
    assert re.search(_el("note") + r"\.hidden\s*=\s*true", code), "render() never hides #note"
    assert re.search(_el("noteText") + r"""\.textContent\s*=\s*(["']{2}|``)""", code), "render() never clears #noteText"
    assert re.search(_el("wa") + r"""(\.removeAttribute\(\s*["']href["']\s*\)|\.href\s*=\s*["']{2})""", code), \
        "render() never clears the wa.me link"
    assert re.search(_el("sample") + r"\.hidden\s*=\s*true", code), "render() never hides #sample on reset"
    assert re.search(_el("sampleAudio") + r"""\.removeAttribute\(\s*["']src["']\s*\)""", code)


def test_1f_reset_after_diagnosis_reply_has_no_customer_note():
    e = Engine()
    sid = e.new_session().id
    run(e, sid, "48 volt scooter charge nahi ho raha", *SAFETY, "haan", "56.2 volt", "haan", "0.2 ohm", "haan")
    r = run(e, sid, "open hai", "haan")
    assert r["diagnosis"] == "port_thermistor_harness"
    assert e.turn(sid, "customer ke liye note bana do").get("customer_note")
    r = e.turn(sid, "naya job")
    assert r["state"] == "INTAKE" and not r.get("customer_note")
