"""1G piece 4: frontend static checks (app.js / index.html) for spoken text, Sarvam audio and mic safety.

These read the source text. Each check pins a concrete code path, so a stray mention elsewhere does not pass it.
"""
import re
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
JS = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
HTML = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")


def _no_network(*a, **k):
    pytest.fail("un-patched urlopen called: a 1G test tried to reach the network")


@pytest.fixture(autouse=True)
def _guard(monkeypatch):
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    monkeypatch.delenv("SARVAM_SPEAKER", raising=False)
    monkeypatch.setattr(urllib.request, "urlopen", _no_network)
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", _no_network)
    yield


# ---------- tiny JS reader helpers ----------

def _strip_comments(js: str) -> str:
    out, i, n = [], 0, len(js)
    while i < n:
        c = js[i]
        if c in "\"'`":
            j = i + 1
            while j < n and js[j] != c:
                j += 2 if js[j] == "\\" else 1
            out.append(js[i:j + 1])
            i = j + 1
        elif js.startswith("//", i):
            i = js.find("\n", i)
            i = n if i < 0 else i
        elif js.startswith("/*", i):
            i = js.find("*/", i) + 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


CODE = _strip_comments(JS)


def _block_from(code: str, open_brace: int) -> str:
    """Text inside the braces starting at code[open_brace] == '{', skipping strings."""
    assert code[open_brace] == "{"
    i, depth = open_brace + 1, 1
    while i < len(code) and depth:
        c = code[i]
        if c in "\"'`":
            j = i + 1
            while j < len(code) and code[j] != c:
                j += 2 if code[j] == "\\" else 1
            i = j + 1
            continue
        depth += {"{": 1, "}": -1}.get(c, 0)
        i += 1
    return code[open_brace + 1:i - 1]


def fn_body(name: str) -> str | None:
    m = re.search(r"(?:async\s+)?function\s+" + re.escape(name) + r"\s*\([^)]*\)\s*\{", CODE)
    if not m:
        m = re.search(r"(?:const|let|var)\s+" + re.escape(name) + r"\s*=\s*(?:async\s*)?(?:\([^)]*\)|\w+)\s*=>\s*\{",
                      CODE)
    if not m:
        return None
    return _block_from(CODE, m.end() - 1)


def all_functions() -> dict[str, str]:
    names = set(re.findall(r"function\s+([A-Za-z_]\w*)\s*\(", CODE))
    names |= set(re.findall(r"(?:const|let|var)\s+([A-Za-z_]\w*)\s*=\s*(?:async\s*)?(?:\([^)]*\)|\w+)\s*=>\s*\{",
                            CODE))
    return {n: b for n in names if (b := fn_body(n)) is not None}


FUNCS = all_functions()


def expand(code: str, depth: int = 3) -> str:
    """code plus the bodies of app.js functions it calls (recursively, a few levels)."""
    parts, seen, frontier = [code], set(), [code]
    for _ in range(depth):
        nxt = []
        for c in frontier:
            for called in set(re.findall(r"\b([A-Za-z_]\w*)\s*\(", c)):
                if called in FUNCS and called not in seen:
                    seen.add(called)
                    parts.append(FUNCS[called])
                    nxt.append(FUNCS[called])
        frontier = nxt
    return "\n".join(parts)


def handler(el_id: str) -> str:
    """The code run by $("el_id").onclick = ... (an arrow body or a named function)."""
    m = re.search(r"\$\(\s*[\"']" + re.escape(el_id) + r"[\"']\s*\)\.onclick\s*=\s*", CODE)
    assert m, f"no onclick handler for #{el_id}"
    rest = CODE[m.end():]
    arrow = re.match(r"(?:async\s*)?\([^)]*\)\s*=>\s*\{", rest)
    if arrow:
        return _block_from(CODE, m.end() + arrow.end() - 1)
    name = re.match(r"([A-Za-z_]\w*)\s*;", rest)
    assert name, f"#{el_id} onclick is neither an arrow function nor a function name"
    body = FUNCS.get(name.group(1))
    assert body is not None, f"{name.group(1)}() not found"
    return f"{name.group(1)}();\n" + body


def func_containing(pattern: str) -> list[tuple[str, str]]:
    return [(n, b) for n, b in FUNCS.items() if re.search(pattern, b)]


def tts_mode_var() -> str:
    """The variable set from /api/health's tts field (e.g. `ttsMode = h.tts === "sarvam" ...`)."""
    m = re.search(r"\b([A-Za-z_]\w*)\s*=\s*\(?\s*\w+\.tts\s*===\s*[\"']sarvam[\"']", CODE)
    assert m, 'app.js never sets a mode from `h.tts === "sarvam"` (/api/health)'
    return m.group(1)


def server_audio_fn() -> tuple[str, str]:
    hits = func_containing(r"fetch\(\s*[\"']/api/tts[\"']")
    assert len(hits) == 1, f"expected exactly one function that fetches /api/tts, got {[h[0] for h in hits]}"
    return hits[0]


# ---------- spoken text vs screen text ----------

def test_screen_still_shows_roman_say():
    render = FUNCS.get("render")
    assert render is not None
    assert re.search(r"\$\(\s*[\"']say[\"']\s*\)\.textContent\s*=\s*r\.say\s*;", render)
    assert not re.search(r"\$\(\s*[\"']say[\"']\s*\)\.textContent\s*=\s*[^;]*say_spoken", CODE), \
        "the screen must show Roman `say`, not `say_spoken`"


def test_replies_are_spoken_from_say_spoken():
    send = FUNCS.get("send")
    assert send is not None, "send() not found"
    assert re.search(r"r\.say_spoken\s*\|\|\s*r\.say\b", send), "send() must speak r.say_spoken || r.say"
    # The old path that spoke the Roman text only is gone.
    assert not re.search(r"await\s+speak\(\s*r\.say\s*\)", send)


def test_spoken_text_reaches_a_speaking_function():
    send = FUNCS["send"]
    call = re.search(r"await\s+([A-Za-z_]\w*)\(\s*r\.say_spoken\s*\|\|\s*r\.say\s*\)", send)
    assert call, "send() must await a speaking function called with r.say_spoken || r.say"
    callee = call.group(1)
    assert callee in FUNCS, callee
    body = expand(FUNCS[callee])
    assert "speak(" in body or "speechSynthesis" in body


# ---------- SARVAM mode: server audio, KEYLESS: none ----------

def test_mode_comes_from_health_tts():
    var = tts_mode_var()
    load = FUNCS.get("loadMode")
    assert load is not None and "/api/health" in load
    assert re.search(re.escape(var) + r"\s*=\s*\(?\s*\w+\.tts\s*===\s*[\"']sarvam[\"']", load), \
        "the mode must be set inside loadMode() from /api/health"
    # Default (before health answers, or when it fails) is not Sarvam.
    decl = re.search(r"\blet\s+" + re.escape(var) + r"\s*=\s*([^;]+);", CODE)
    assert decl, f"{var} is not a module-level let"
    assert not re.search(r"sarvam|true", decl.group(1), re.I), f"{var} must not default to Sarvam"


def test_api_tts_only_in_sarvam_mode():
    var = tts_mode_var()
    name, body = server_audio_fn()
    fetch_at = re.search(r"fetch\(\s*[\"']/api/tts[\"']", body).start()
    assert re.search(r"\b" + re.escape(var) + r"\b", body[:fetch_at]), \
        f"{name}() must check {var} before it fetches /api/tts (KEYLESS makes no request)"
    # /api/tts is fetched only from that function.
    assert len(re.findall(r"[\"']/api/tts[\"']", CODE)) == 1


def test_server_audio_posts_spoken_text_and_plays_wav():
    name, body = server_audio_fn()
    assert re.search(r"method\s*:\s*[\"']POST[\"']", body)
    assert "JSON.stringify" in body
    assert re.search(r"startsWith\(\s*[\"']audio/[\"']\s*\)", body), "must check for an audio/ content type"
    assert "new Audio(" in body
    assert "onended" in body and "onerror" in body
    assert "URL.createObjectURL" in body and "URL.revokeObjectURL" in body


def test_server_audio_resolves_only_when_playback_ends():
    name, body = server_audio_fn()
    assert "new Promise" in body, f"{name}() must wait on a Promise that resolves when audio ends"
    p = body.index("new Promise")
    tail = body[p:]
    assert "onended" in tail, "the Promise must resolve from onended"
    assert "setTimeout" in tail, "a cap (setTimeout) must resolve it if onended never fires"


def test_server_audio_failure_falls_back_to_browser_speech():
    name, body = server_audio_fn()
    assert re.search(r"catch\b", body), f"{name}() needs a catch that falls back"
    catch_at = re.search(r"catch\b", body).start()
    assert "speak(" in body[catch_at:], "the catch must speak with browser TTS"
    # A non-audio / non-ok response speaks too.
    assert re.search(r"!\s*\w+\.ok\b", body), "a non-ok response must fall back"
    assert body.count("speak(") >= 2


def test_browser_tts_is_hindi():
    speak = FUNCS.get("speak")
    assert speak is not None
    assert re.search(r"\.lang\s*=\s*[\"']hi-IN[\"']", speak)
    assert "speechSynthesis.speak(" in speak


# ---------- the mic never hears Mecmax ----------

def _module_lets() -> set[str]:
    return set(re.findall(r"^let\s+([A-Za-z_]\w*)", CODE, re.M))


def test_listen_checks_server_audio():
    listen = FUNCS.get("listen")
    assert listen is not None
    assert "speechSynthesis.speaking" in listen, "listen() must still wait for browser TTS"
    _, body = server_audio_fn()
    assigned = {v for v in _module_lets() if re.search(r"\b" + re.escape(v) + r"\s*=(?!=)", body)}
    assert assigned, "the server-audio function must record the playing audio in a module-level variable"
    assert any(re.search(r"\b" + re.escape(v) + r"\b", listen) for v in assigned), \
        f"listen() must not open the mic while server audio plays (check one of {sorted(assigned)})"
    # And it retries later instead of opening the mic.
    assert re.search(r"setTimeout\(\s*listen", listen)


def _reaches_pause(code: str) -> bool:
    return ".pause()" in expand(code)


def test_audio_pause_exists():
    assert ".pause()" in CODE, "nothing ever pauses server audio"


def test_stop_listening_pauses_audio():
    assert _reaches_pause(FUNCS["stopListening"]), "stopListening() must pause server audio"


def test_reset_pauses_audio():
    assert _reaches_pause(handler("reset")), "New job must pause server audio"


def test_demo_pauses_audio():
    assert _reaches_pause(handler("demo")), "the scripted demo must pause server audio"



# ---------- customer note ----------

def test_play_note_uses_text_spoken():
    assert "text_spoken" in CODE
    play = handler("play")
    code = expand(play)
    direct = "text_spoken" in code
    via = [m.group(1) for m in re.finditer(r"\b([A-Za-z_]\w*)\s*=\s*[^;\n]*text_spoken", CODE)]
    assert direct or any(re.search(r"\b" + re.escape(v) + r"\b", code) for v in via), \
        "the note's Play button must speak customer_note.text_spoken"


def test_play_note_still_shows_and_shares_roman_text():
    assert 'wa.me/?text=" + encodeURIComponent(r.customer_note.text)' in CODE
    assert re.search(r"\$\(\s*[\"']noteText[\"']\s*\)\.textContent\s*=\s*r\.customer_note\.text\s*;", CODE)


def test_frontend_never_says_voice_note():
    assert "voice note" not in JS.lower() and "voice note" not in HTML.lower()


# ---------- cache suffix ----------

def test_cache_suffix_bumped_to_u4():
    for name in ("app.js", "style.css"):
        assert f'"/static/{name}?v=u4"' in HTML, f"{name} must load with ?v=u4"
    assert "v=1f-n6" not in HTML
