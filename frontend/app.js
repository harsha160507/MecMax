// Voice loop: browser ASR (Web Speech API). Replies are spoken with Sarvam's Hindi voice when the server has a key
// (/api/health tts === "sarvam"), else with browser TTS (speechSynthesis); any Sarvam failure falls back to the browser.
// A text box is always available as a fallback (Firefox, no mic, very noisy room).
const $ = (id) => document.getElementById(id);
let sessionId = null;
let ttsMode = "browser"; // from /api/health; only "sarvam" asks the server for audio
let serverAudio = null;  // the Sarvam clip playing now (the mic stays closed while it plays)
let noteSpoken = "";     // the customer note in Devanagari, for Play
const AUDIO_CAP_MS = 30000; // a clip that never fires onended still releases the loop
let ownUtterance = null; // the browser-TTS utterance speak() is playing now (null once it finishes)
let speechEndedAt = 0;   // U4: when Mecmax last stopped speaking; the mic reopens MIC_DELAY_MS after it
let promptPlayed = false; // U4: the last reply finished playing with the mic closed (sent as prompt_played)

// U4: close the mic before Mecmax speaks, so recognition never hears the prompt. Its late "aborted" + end are ours.
function closeMic() {
  if (typeof rec === "undefined" || !rec || !recRunning || ownAbort) return;
  ownAbort = true;
  try { rec.abort(); } catch {}
}

const DEMO_SCRIPT = [
  "Yaar, ye 48 volt ka EV scooter charge nahi le raha, controller khol ke dekhu kya?",
  "haan key off hai", "haan MCB nikal diya", "haan gloves pehne hain", "haan paanch minute ho gaya",
  "haan",  // confirms the class read-back: "Aapne 48 volt scooter bola. Sahi hai?"
  "562 volt",  // rejected by the plausibility range before any read-back (562 V is the misheard "56.2 volt")
  "56.2 volt", "haan",
  "0.2 ohm", "haan",
  "aftermarket controller ka torque kitna hai?",
  "OL aa raha hai, open hai", "haan",
  "customer ke liye note bana do",
];

function speak(text) {
  text = text || "";
  return new Promise((resolve) => {
    if (!text || !("speechSynthesis" in window)) return resolve();
    closeMic();
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.lang = "hi-IN";
    u.rate = 1.0;
    let done = false;
    const finish = () => {
      if (!done) { done = true; if (ownUtterance === u) ownUtterance = null; speechEndedAt = Date.now(); resolve(); }
    };
    u.onend = u.onerror = finish;
    // Timeout fallback: some browsers never fire onend. After a rough estimate, resolve only once nothing is speaking
    // (checked every 250 ms, hard cap 30 s), so the auto re-listen mic never hears Mecmax.
    const t0 = Date.now();
    const poll = () => {
      if (done) return;
      if (!speechSynthesis.speaking || Date.now() - t0 > 30000) return finish();
      setTimeout(poll, 250);
    };
    setTimeout(poll, 1500 + text.length * 80);
    ownUtterance = u;
    speechSynthesis.speak(u);
  });
}

// Speak one reply: Sarvam audio in SARVAM mode, resolving only when playback ends (or errors, or the cap);
// a non-audio reply, an HTTP or network error, or a blocked play() speaks with the browser instead.
// In KEYLESS mode no server TTS request is made.
async function speakReply(text) {
  text = text || "";
  if (ttsMode !== "sarvam" || !text.trim()) return speak(text);
  try {
    const res = await fetch("/api/tts", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }) });
    if (!res.ok || !(res.headers.get("content-type") || "").startsWith("audio/")) return speak(text);
    const url = URL.createObjectURL(await res.blob());
    stopAudio();
    closeMic();
    if ("speechSynthesis" in window) speechSynthesis.cancel();
    const audio = new Audio(url);
    serverAudio = audio;
    let failed = false;
    await new Promise((resolve) => {
      let done = false;
      let cap = null;
      const finish = () => {
        if (!done) {
          done = true;
          clearTimeout(cap);
          URL.revokeObjectURL(url);
          if (serverAudio === audio) serverAudio = null;
          speechEndedAt = Date.now();
          resolve();
        }
      };
      audio.onended = audio.onerror = audio.onpause = finish;  // stopAudio() pauses, which also resolves
      cap = setTimeout(() => { audio.pause(); finish(); }, AUDIO_CAP_MS);
      audio.play().catch(() => { failed = true; finish(); });  // e.g. autoplay blocked
    });
    if (failed) return speak(text);
  } catch {
    return speak(text);
  }
}

function stopAudio() {
  const a = serverAudio;
  serverAudio = null;
  if (a) a.pause();
}

const NOTICE_LABELS = { rejected: "⚠ Reading rejected", withheld: "🔒 Spec withheld", refused: "✋ Refused" };

function render(r) {
  $("say").textContent = r.say;
  $("say").classList.toggle("refused", !!r.refused || r.notice === "withheld");
  $("say").classList.toggle("rejected", r.notice === "rejected");
  const tag = $("tag");
  tag.hidden = !NOTICE_LABELS[r.notice];
  tag.textContent = NOTICE_LABELS[r.notice] || "";
  tag.className = "tag" + (r.notice === "rejected" ? " rejected" : "");
  const badge = r.locked ? ["🔒 HV locked", "locked"] : !r.sop_done ? ["🔒 SOP pending", "pending"] : ["🔓 Unlocked", "unlocked"];
  $("lock").textContent = badge[0];
  $("lock").className = "pill " + badge[1];
  const c = $("citation");
  c.hidden = !r.citation;
  c.textContent = r.citation ? "Source: " + r.citation : "";
  if (r.customer_note) {
    $("note").hidden = false;
    $("noteText").textContent = r.customer_note.text;
    $("wa").href = "https://wa.me/?text=" + encodeURIComponent(r.customer_note.text);
    noteSpoken = r.customer_note.text_spoken || r.customer_note.text;
    // C5: an optional labelled sample recording, only when the server found the file (no broken player).
    const sample = r.customer_note.sample_audio;
    $("sample").hidden = !sample;
    $("sampleLabel").textContent = sample ? r.customer_note.sample_label : "";
    if (sample) $("sampleAudio").src = sample; else $("sampleAudio").removeAttribute("src");
    $("note").scrollIntoView({ behavior: "smooth", block: "nearest" });  // the note lands below the fold
  } else if (r.state === "INTAKE") {  // voice reset ("naya job"): drop the old job's note and share link
    $("note").hidden = true;
    $("noteText").textContent = "";
    noteSpoken = "";
    $("wa").removeAttribute("href");
    $("sample").hidden = true;
    $("sampleAudio").removeAttribute("src");
  }
  refreshLog();
}

async function api(path, body) {
  const res = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined });
  if (!res.ok) throw new Error("HTTP " + res.status);
  return res.json();
}

async function start() {
  stopAudio();
  const r = await api("/api/session");
  sessionId = r.session_id;
  $("download").disabled = !sessionId;
  $("note").hidden = true;
  render(r);
}

// Mode badge (C6): read once from /api/health so it reflects the server's real key status.
async function loadMode() {
  try {
    const res = await fetch("/api/health");
    if (!res.ok) throw new Error(res.status);
    const h = await res.json();
    $("mode").textContent = h.mode_label || "mode unknown";
    ttsMode = h.tts === "sarvam" ? "sarvam" : "browser";
  } catch {
    $("mode").textContent = "mode unknown";
  }
}

async function send(text) {
  if (!text.trim()) return;
  lastHeard = text;
  showHeard("🗣️ " + text);
  // prompt_played: the previous reply finished playing while the mic was closed, so a short reply that is the
  // prompt's tail ("सही है" after "...Sahi hai?") is the mechanic, not an echo (the server's fallback guard).
  const r = await api("/api/turn", { session_id: sessionId, text, prompt_played: promptPlayed });
  promptPlayed = false;
  render(r);
  await speakReply(r.say_spoken || r.say);  // the screen shows Roman `say`; the voice reads Devanagari
  promptPlayed = true;
  return r;
}

async function refreshLog() {
  if (!sessionId) return;
  const res = await fetch(`/api/session/${sessionId}/log`);
  if (!res.ok) return;
  const { log } = await res.json();
  // One row per event: time, kind, then whichever details it carries. Built with textContent only,
  // because heard/query text is user input.
  const line = (e) => {
    const verdict = e.passed === true ? "pass" : e.passed === false ? "fail" : null;
    const parts = [e.item, e.step, e.reading, verdict, e.range, e.bound && "bound " + e.bound,
      e.diagnosis, e.query, e.reason].filter(Boolean);
    return [`${e.t} · ${e.kind}`, ...parts].join(" · ") + (e.citation ? ` (${e.citation})` : "");
  };
  $("log").replaceChildren(...log.filter((e) => e.kind !== "said" && e.kind !== "heard").map((e) => {
    const li = document.createElement("li");
    li.textContent = line(e);
    return li;
  }));
}

// C3: save the full job log (SOP checklist, readings, citations, refusals) as JSON.
async function downloadLog() {
  if (!sessionId) return;
  const res = await fetch(`/api/session/${sessionId}/log`);
  if (!res.ok) { showHeard("Job log nahi mila (session expired?). New job dabao.", true); return; }
  const blob = new Blob([JSON.stringify(await res.json(), null, 2)], { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `mecmax-job-${sessionId}.json`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

// ---- browser speech recognition -----------------------------------------
// Tap once to start: the mic reopens after each spoken reply (never while Mecmax is speaking).
// Tap again to stop. It also stops when the job is diagnosed, after two silent turns, or if the
// mic is blocked. The scripted demo and the text box never open the mic.
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
let rec = null;
let listening = false; // the one-tap listening session is on
let busy = false;      // a heard line is being sent and spoken; don't reopen the mic yet
let silentTurns = 0;
let gotResult = false;  // did the current mic turn hear anything?
let turnCounted = false; // this mic turn was already counted as silent (no-speech error), so onend skips it
let micStarted = false;  // onaudiostart fired for the current rec.start() (audio is flowing)
let startWatch = null;   // watchdog timer: the mic never started
let lastHeard = "";      // last line heard, kept on screen next to the "Mic on" status
let recRunning = false;  // rec.start() succeeded and its onend has not fired yet
let permPrompt = false;  // Chrome's mic permission prompt is open: no start watchdog until it is answered
let ownAbort = false;    // stopListening() aborted a running rec: its late "aborted" + end are ours, not a failure
const SERVER_ERROR = "Server error. Tap to talk ya New job.";
const MIC_ON = "🎙️ Mic on. Boliye…";
const MIC_OPENING = "🎙️ Mic khul raha hai…";
const NO_SPEECH = "Kuch sunai nahi diya. Mic ke paas bolo. (Check the selected mic in Chrome settings.)";
const NO_SPEECH_STOP = "Kuch sunai nahi diya. Mic band. Tap to talk. (Check the selected mic in Chrome settings.)";
const MIC_ABORTED = "Mic ruk gaya (aborted; another app or tab may have taken the mic). Tap to talk, or use the text box.";
const MIC_PROMPT = "Chrome is asking for mic permission: click Allow.";
const MIC_NO_START = "Mic start nahi hua. Check Chrome's mic device and internet, or use the text box.";
// SpeechRecognition error codes -> what the mechanic sees in #heard (never a silent failure).
const MIC_ERRORS = {
  "not-allowed": "Mic permission blocked. Click the 🔒 icon in the address bar → Microphone → Allow, then reload. Or use the text box.",
  "service-not-allowed": "Mic blocked: Chrome speech service blocked (service-not-allowed). Click the 🔒 icon in the address bar → Microphone → Allow, then reload. Or use the text box.",
  "network": "No internet: Chrome voice recognition needs internet (Google speech service). Check connection, or use the text box.",
  "audio-capture": "No mic found, or another app is using it. Check Windows mic settings / plug in a mic. Or use the text box.",
  "language-not-supported": "Hindi (hi-IN) voice recognition not available in this browser. Use Chrome, or type below.",
};
const micErrorText = (code) => MIC_ERRORS[code] || "Mic error: " + code + ". Tap to talk, or use the text box.";
const NOT_SUPPORTED = "Voice not supported in this browser. Use Chrome or Edge, or type below.";
const NOT_SECURE = "Mic needs a secure page: open Mecmax on https:// or http://localhost (a plain http://192.168.x.x address blocks the mic). Or use the text box.";

function setTalk(on) {
  $("talk").classList.toggle("listening", on);
  $("talk").textContent = on ? "Sun raha hoon… (tap to stop)" : "🎙️ Tap to talk";
}

// #heard shows what was heard and the mic status; isError marks a failure so it stands out (style.css .heard.error).
function showHeard(text, isError) {
  $("heard").textContent = text;
  $("heard").classList.toggle("error", !!isError);
}

const MIC_DELAY_MS = 400;          // pause after Mecmax stops speaking before the mic opens (U4)
const MIC_START_TIMEOUT_MS = 4000; // rec.start() with no onaudiostart by then: stop and say so

const TTS_WAIT_CAP_MS = 5000;       // speechSynthesis.speaking can stick true (Windows); stop waiting after this
let ttsWaitSince = 0;              // when listen() started waiting on browser TTS (0: not waiting)

function listen() {
  if (!rec || !listening || busy) return;
  // Never open the mic while Sarvam audio plays (its clip is capped, so this ends); try again shortly.
  if (serverAudio) { setTimeout(listen, MIC_DELAY_MS); return; }
  // Nor while browser TTS speaks. Our own utterance (a reply, or the note's Play) is waited for in full:
  // speak() has its own 30 s cap. A `speaking` flag with no utterance of ours still true after
  // TTS_WAIT_CAP_MS is stuck (Windows): cancel it and open the mic anyway rather than wait forever.
  if ("speechSynthesis" in window && speechSynthesis.speaking) {
    if (ownUtterance) { ttsWaitSince = 0; setTimeout(listen, MIC_DELAY_MS); return; }
    if (!ttsWaitSince) ttsWaitSince = Date.now();
    if (Date.now() - ttsWaitSince < TTS_WAIT_CAP_MS) { setTimeout(listen, MIC_DELAY_MS); return; }
    speechSynthesis.cancel();
  }
  ttsWaitSince = 0;
  // U4: the mic opens only MIC_DELAY_MS after the audio ended (a late earpiece tail is not heard as an answer).
  const since = Date.now() - speechEndedAt;
  if (speechEndedAt && since < MIC_DELAY_MS) { setTimeout(listen, MIC_DELAY_MS - since); return; }
  try { rec.start(); } catch (err) {
    if (err.name !== "InvalidStateError") {
      stopListening("Mic error: " + err.name + (err.message ? " (" + err.message + ")" : "") + ". Tap to talk, or use the text box.", true);
      return;
    }
    // InvalidStateError: a recognition is still running (its onend calls listen() again); this turn's flags stay.
    // If none has started yet, the watchdog below still catches one that never ends or starts.
    if (!micStarted && !startWatch) armStartWatch();
    return;
  }
  recRunning = true;
  gotResult = false;
  turnCounted = false;
  micStarted = false;
  armStartWatch();
}

function armStartWatch() {
  clearTimeout(startWatch);
  startWatch = null;
  if (permPrompt) return; // the user may take a while to click Allow; that is not a dead mic
  startWatch = setTimeout(() => {
    startWatch = null;
    if (listening && !micStarted) stopListening(MIC_NO_START, true);
  }, MIC_START_TIMEOUT_MS);
}

// At tap: if Chrome will show its mic permission prompt, drop the start watchdog and say what to click.
// No Permissions API (or no "microphone" name in it): keep the 4 s watchdog.
async function checkMicPrompt() {
  try {
    const p = await navigator.permissions.query({ name: "microphone" });
    if (p.state !== "prompt" || !listening || micStarted) return;
    permPrompt = true;
    clearTimeout(startWatch);
    startWatch = null;
    showHeard(MIC_PROMPT);
  } catch {}
}

function stopListening(note, isError) {
  listening = false;
  permPrompt = false;
  ttsWaitSince = 0;
  micStarted = false;
  clearTimeout(startWatch);
  startWatch = null;
  stopAudio();
  if ("speechSynthesis" in window) speechSynthesis.cancel();
  if (recRunning) ownAbort = true; // Chrome fires "aborted" then end later, maybe after a quick re-tap
  try { rec.abort(); } catch {}
  setTalk(false);
  if (note) showHeard(note, isError);
}

// A mic turn that heard nothing. The first shows a hint right away; the second in a row stops the mic.
function silentTurn() {
  if (++silentTurns >= 2) return stopListening(NO_SPEECH_STOP, true);
  showHeard(NO_SPEECH, true);
}

if (SR) {
  rec = new SR();
  rec.lang = "hi-IN";
  rec.interimResults = false;
  // Keep the last silent-turn hint (or the last heard line) on screen next to the mic status.
  const micStatus = (status) => {
    const before = silentTurns ? NO_SPEECH : lastHeard ? "🗣️ " + lastHeard : "";
    showHeard((before ? before + "  ·  " : "") + status);
  };
  // onstart: the service started, audio may not flow yet, so the watchdog keeps running.
  rec.onstart = () => {
    if (micStarted || !listening || permPrompt) return; // keep the "click Allow" message while the prompt is open
    micStatus(MIC_OPENING);
  };
  // onaudiostart: the mic really captures audio; only now is the start watchdog cleared.
  rec.onaudiostart = () => {
    clearTimeout(startWatch);
    startWatch = null;
    if (micStarted || !listening) return;
    micStarted = true;
    permPrompt = false;
    micStatus(MIC_ON);
  };
  rec.onresult = async (e) => {
    busy = true;
    gotResult = true;
    silentTurns = 0;
    let r;
    try {
      r = await send(e.results[0][0].transcript); // resolves after the reply is spoken
    } catch {
      return stopListening(SERVER_ERROR, true);
    } finally {
      busy = false;
    }
    if (!listening) return;
    if (r && r.state === "DIAGNOSED" && r.awaiting === "free") return stopListening("Job done. Mic band. Tap to talk again.");
    setTimeout(listen, MIC_DELAY_MS);
  };
  rec.onerror = (e) => {
    // After our own stopListening (its abort() fires "aborted"), even if the user already tapped talk again.
    if (!listening || ownAbort) return;
    if (e.error === "no-speech") { turnCounted = true; return silentTurn(); }
    if (e.error === "aborted") return stopListening(MIC_ABORTED, true); // not ours (listening is still on): say so, don't loop
    // Any other error (permission, network, audio-capture, ...) stops the session with its own message, no retry loop.
    stopListening(micErrorText(e.error), true);
  };
  rec.onend = () => {
    recRunning = false;
    if (ownAbort) {
      // The end of the recognition we aborted. If talk was tapped again meanwhile (its start() hit
      // InvalidStateError), open the mic now; this end is not a silent turn.
      ownAbort = false;
      return listen();
    }
    // A turn that heard nothing (and had no no-speech error, counted already) is a silent turn too.
    if (listening && !busy && !gotResult && !turnCounted) {
      silentTurn();
      if (!listening) return;
    }
    listen(); // onresult handles the normal path; listen() is a no-op while busy or stopped
  };
  if (window.isSecureContext === false) showHeard(NOT_SECURE, true);
} else {
  $("talk").textContent = "🎙️ Voice not supported here. Use Chrome, or type below.";
  $("talk").disabled = true;
  showHeard(NOT_SUPPORTED, true);
}

$("talk").onclick = () => {
  if (!rec) return;
  if (listening) return stopListening("Mic band.");
  if (window.isSecureContext === false) return showHeard(NOT_SECURE, true); // the browser would block the mic anyway
  stopAudio();
  if ("speechSynthesis" in window) speechSynthesis.cancel();
  listening = true;
  silentTurns = 0;
  setTalk(true);
  listen();
  checkMicPrompt();
};
$("typed").onsubmit = (e) => {
  e.preventDefault();
  if (listening) stopListening("Mic band (typed input).");
  send($("text").value).catch(() => showHeard(SERVER_ERROR, true));
  $("text").value = "";
};
$("reset").onclick = start;
$("download").onclick = downloadLog;
// Play reads the note's Devanagari text_spoken (Sarvam voice in SARVAM mode, browser speech otherwise).
async function playNote() {
  return speakReply(noteSpoken || $("noteText").textContent);
}
$("play").onclick = playNote;
// The scripted demo button is no longer on the page; the handler stays for tests and for re-adding it.
if ($("demo")) $("demo").onclick = async () => {
  if (listening) stopListening("Mic band (scripted demo).");
  stopAudio();
  try {
    await start();
    for (const line of DEMO_SCRIPT) { await send(line); await new Promise((r) => setTimeout(r, 400)); }
  } catch {
    showHeard(SERVER_ERROR, true);
  }
};

loadMode();
start();
