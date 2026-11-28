// Keyless voice loop: browser ASR (Web Speech API) + browser TTS (speechSynthesis).
// A text box is always available as a fallback (Firefox, no mic, very noisy room).
const $ = (id) => document.getElementById(id);
let sessionId = null;
let seq = 0;          // replies seen; sent with each turn so a double tap can't confirm twice
let busy = false;     // one utterance in flight at a time
let audioUrl = null;
let sarvamKey = false;

async function loadMode() {
  try {
    const h = await (await fetch("/api/health")).json();
    sarvamKey = !!h.sarvam_key_set;
    $("mode").textContent = sarvamKey ? "Sarvam TTS on" : "KEYLESS · Sarvam key not set";
    $("mode").classList.toggle("keyless", !sarvamKey);
  } catch { $("mode").textContent = "Offline"; }
}

const DEMO_SCRIPT = [
  "Yaar, ye EV scooter charge nahi le raha, controller khol ke dekhu kya?",
  "haan key off hai", "haan MCB nikal diya", "haan gloves pehne hain", "haan paanch minute ho gaya",
  "48 volt wala scooter hai",
  "562 volt",            // ASR dropped the decimal point: rejected before any read-back
  "56 point 2 volt", "haan",
  "0.2 ohm", "haan",
  "aftermarket controller ka torque kitna hai?",
  "OL aa raha hai, open hai", "haan",
  "customer ke liye note bana do",
];

function speak(text) {
  return new Promise((resolve) => {
    if (!("speechSynthesis" in window)) return resolve();
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.lang = "hi-IN";
    u.rate = 1.0;
    u.onend = u.onerror = resolve;
    setTimeout(resolve, 1500 + text.length * 80); // some browsers never fire onend
    speechSynthesis.speak(u);
  });
}

function render(r) {
  $("say").textContent = r.say;
  $("say").classList.toggle("refused", !!r.refused);
  $("say").classList.toggle("rejected", !!r.rejected);
  if (typeof r.seq === "number") seq = r.seq;
  // Only show "Unlocked" once the server says the SOP checklist is done; before that it's "not started".
  const started = r.state && r.state !== "INTAKE";
  $("lock").textContent = r.locked ? "🔒 HV locked" : started ? "🔓 Unlocked" : "○ Checklist not started";
  $("lock").className = "pill " + (r.locked ? "locked" : started ? "unlocked" : "");
  const c = $("citation");
  c.hidden = !r.citation;
  c.textContent = r.citation ? "Source: " + r.citation : "";
  if (r.customer_note) {
    $("note").hidden = false;
    $("noteText").textContent = r.customer_note.text;
    $("wa").href = "https://wa.me/?text=" + encodeURIComponent(r.customer_note.text);
    $("audio").hidden = !sarvamKey;
  }
  refreshLog();
}

async function api(path, body) {
  const res = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw Object.assign(new Error(data.detail || res.statusText), { status: res.status });
  return data;
}

function showError(msg) {
  // Never touch the lock badge on an error: a failed request must not look "Unlocked".
  $("say").textContent = msg;
  $("say").classList.add("refused");
}

let startSeq = 0;
async function start() {
  const mine = ++startSeq;
  const r = await api("/api/session");
  if (mine !== startSeq) return; // a newer "New job" / demo click won; ignore this stale session
  sessionId = r.session_id;
  seq = r.seq || 0;
  $("download").href = `/api/session/${sessionId}/log?download=1`;
  $("note").hidden = true;
  if (audioUrl) { URL.revokeObjectURL(audioUrl); audioUrl = null; }
  $("player").hidden = true;
  $("audioMsg").textContent = "";
  render(r);
}

async function send(text) {
  if (!text.trim() || !sessionId) return false;
  if (busy) { $("heard").textContent = "Ek second, pichla jawab abhi chal raha hai…"; return false; }
  busy = true;
  const mySession = sessionId, myStart = startSeq;
  $("heard").textContent = "🗣️ " + text;
  try {
    const r = await api("/api/turn", { session_id: mySession, text, seq });
    if (mySession !== sessionId || myStart !== startSeq) return false; // a new job started meanwhile
    render(r);
    await speak(r.say);
    return r;
  } catch (e) {
    if (e.status === 404) {
      await start();
      showError("Server restart ki wajah se ye job kho gaya. Naya job shuru kiya hai, problem phir se batao.");
    } else {
      showError("Server se jawab nahi aaya (" + e.message + "). Dobara bolo ya type karo.");
    }
  } finally {
    busy = false;
  }
}

async function refreshLog() {
  if (!sessionId) return;
  const res = await fetch(`/api/session/${sessionId}/log`);
  if (!res.ok) return;
  const { log } = await res.json();
  const esc = (x) => String(x).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  $("log").innerHTML = log.filter((e) => e.kind !== "said" && e.kind !== "heard")
    .map((e) => "<li>" + esc([e.t, e.kind, e.item, e.step, e.reading || e.parsed, e.vehicle_class, e.citation]
      .filter(Boolean).join(" · ")) + "</li>").join("");
}

// ---- browser speech recognition -----------------------------------------
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
let rec = null;
if (SR) {
  rec = new SR();
  rec.lang = "hi-IN";
  rec.interimResults = false;
  rec.onresult = (e) => send(e.results[0][0].transcript);
  rec.onend = () => { $("talk").classList.remove("listening"); $("talk").textContent = "🎙️ Tap to talk"; };
  rec.onerror = (e) => { $("heard").textContent = "Mic error: " + e.error + ". Use the text box."; };
} else {
  $("talk").textContent = "🎙️ Voice not supported here. Use Chrome, or type below.";
  $("talk").disabled = true;
}

$("talk").onclick = () => {
  if (!rec) return;
  speechSynthesis.cancel();
  $("talk").classList.add("listening");
  $("talk").textContent = "Sun raha hoon…";
  rec.start();
};
$("typed").onsubmit = async (e) => {
  e.preventDefault();
  if (busy) speechSynthesis.cancel(); // typed text shouldn't wait for the voice to finish
  await new Promise((r) => setTimeout(r, 50));
  if ((await send($("text").value)) !== false) $("text").value = "";
};
$("reset").onclick = start;
$("play").onclick = () => speak($("noteText").textContent);
$("audio").onclick = async () => {
  $("audioMsg").textContent = "Audio ban raha hai…";
  const res = await fetch(`/api/session/${sessionId}/note-audio`, { method: "POST" });
  if (!res.ok) {
    const { detail } = await res.json().catch(() => ({ detail: res.statusText }));
    $("audioMsg").textContent = detail + ". Text note and read-aloud still work.";
    return;
  }
  if (audioUrl) URL.revokeObjectURL(audioUrl);
  const url = audioUrl = URL.createObjectURL(await res.blob());
  $("player").src = url;
  $("player").hidden = false;
  $("audioMsg").innerHTML = `<a href="${url}" download="mecmax-customer-note.wav">⬇ Download audio</a> (attach it in WhatsApp)`;
  $("player").play();
};
$("demo").onclick = async () => {
  await start();
  const run = startSeq; // "New job" or another demo click stops this loop
  for (const line of DEMO_SCRIPT) {
    if (run !== startSeq) return;
    await send(line);
    await new Promise((r) => setTimeout(r, 400));
  }
};

loadMode();
start();
