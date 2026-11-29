// Voice loop: browser ASR (Web Speech API). Replies are spoken with Sarvam's Hindi voice when the server has a key
// (/api/health tts === "sarvam"), else with browser TTS (speechSynthesis); any Sarvam failure falls back to the browser.
// A text box is always available as a fallback (Firefox, no mic, very noisy room).
const $ = (id) => document.getElementById(id);
let sessionId = null;
let ttsMode = "browser"; // from /api/health; only "sarvam" asks the server for audio
let serverAudio = null;  // the Sarvam clip playing now (the mic stays closed while it plays)
let noteSpoken = "";     // the customer note in Devanagari, for Play
const AUDIO_CAP_MS = 30000; // a clip that never fires onended still releases the loop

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
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.lang = "hi-IN";
    u.rate = 1.0;
    let done = false;
    const finish = () => { if (!done) { done = true; resolve(); } };
    u.onend = u.onerror = finish;
    // Some browsers never fire onend. After a rough estimate, resolve only once nothing is speaking
    // (checked every 250 ms, hard cap 30 s), so the auto re-listen mic never hears Mecmax.
    const t0 = Date.now();
    const poll = () => {
      if (done) return;
      if (!speechSynthesis.speaking || Date.now() - t0 > 30000) return finish();
      setTimeout(poll, 250);
    };
    setTimeout(poll, 1500 + text.length * 80);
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
  $("heard").textContent = "🗣️ " + text;
  const r = await api("/api/turn", { session_id: sessionId, text });
  render(r);
  await speakReply(r.say_spoken || r.say);  // the screen shows Roman `say`; the voice reads Devanagari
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
  if (!res.ok) { $("heard").textContent = "Job log nahi mila (session expired?). New job dabao."; return; }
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
const SERVER_ERROR = "Server error. Tap to talk ya New job.";

function setTalk(on) {
  $("talk").classList.toggle("listening", on);
  $("talk").textContent = on ? "Sun raha hoon… (tap to stop)" : "🎙️ Tap to talk";
}

const MIC_DELAY_MS = 300; // pause after Mecmax stops speaking before the mic opens

function listen() {
  if (!rec || !listening || busy) return;
  // Never open the mic while Sarvam audio or browser TTS is playing; try again shortly (both are capped, so this ends).
  if (serverAudio || ("speechSynthesis" in window && speechSynthesis.speaking)) { setTimeout(listen, MIC_DELAY_MS); return; }
  gotResult = false;
  try { rec.start(); } catch (err) {
    if (err.name !== "InvalidStateError") stopListening("Mic error: " + err.name + ". Tap to talk, or use the text box.");
  } // InvalidStateError: already running
}

function stopListening(note) {
  listening = false;
  stopAudio();
  if ("speechSynthesis" in window) speechSynthesis.cancel();
  try { rec.abort(); } catch {}
  setTalk(false);
  if (note) $("heard").textContent = note;
}

if (SR) {
  rec = new SR();
  rec.lang = "hi-IN";
  rec.interimResults = false;
  rec.onresult = async (e) => {
    busy = true;
    gotResult = true;
    silentTurns = 0;
    let r;
    try {
      r = await send(e.results[0][0].transcript); // resolves after the reply is spoken
    } catch {
      return stopListening(SERVER_ERROR);
    } finally {
      busy = false;
    }
    if (!listening) return;
    if (r && r.state === "DIAGNOSED" && r.awaiting === "free") return stopListening("Job done. Mic band. Tap to talk again.");
    setTimeout(listen, MIC_DELAY_MS);
  };
  rec.onerror = (e) => {
    if (e.error === "no-speech") return; // counted in onend as a silent turn
    if (e.error === "not-allowed" || e.error === "service-not-allowed") return stopListening("Mic blocked: " + e.error + ". Use the text box.");
    // Any other error (network, audio-capture, ...) stops the session instead of retrying in a loop.
    if (e.error !== "no-speech" && e.error !== "aborted") stopListening("Mic error: " + e.error + ". Tap to talk, or use the text box.");
  };
  rec.onend = () => {
    // A turn that heard nothing (with or without a no-speech error) is a silent turn; two in a row stop the mic.
    if (listening && !busy && !gotResult && ++silentTurns >= 2) return stopListening("Kuch sunai nahi diya. Mic band. Tap to talk.");
    listen(); // onresult handles the normal path; listen() is a no-op while busy or stopped
  };
} else {
  $("talk").textContent = "🎙️ Voice not supported here. Use Chrome, or type below.";
  $("talk").disabled = true;
}

$("talk").onclick = () => {
  if (!rec) return;
  if (listening) return stopListening("Mic band.");
  stopAudio();
  speechSynthesis.cancel();
  listening = true;
  silentTurns = 0;
  setTalk(true);
  listen();
};
$("typed").onsubmit = (e) => {
  e.preventDefault();
  if (listening) stopListening("Mic band (typed input).");
  send($("text").value).catch(() => { $("heard").textContent = SERVER_ERROR; });
  $("text").value = "";
};
$("reset").onclick = start;
$("download").onclick = downloadLog;
// Play reads the note's Devanagari text_spoken (Sarvam voice in SARVAM mode, browser speech otherwise).
async function playNote() {
  return speakReply(noteSpoken || $("noteText").textContent);
}
$("play").onclick = playNote;
$("demo").onclick = async () => {
  if (listening) stopListening("Mic band (scripted demo).");
  stopAudio();
  try {
    await start();
    for (const line of DEMO_SCRIPT) { await send(line); await new Promise((r) => setTimeout(r, 400)); }
  } catch {
    $("heard").textContent = SERVER_ERROR;
  }
};

loadMode();
start();
