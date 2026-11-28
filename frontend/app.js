// Keyless voice loop: browser ASR (Web Speech API) + browser TTS (speechSynthesis).
// A text box is always available as a fallback (Firefox, no mic, very noisy room).
const $ = (id) => document.getElementById(id);
let sessionId = null;

const DEMO_SCRIPT = [
  "Yaar, ye 48 volt ka EV scooter charge nahi le raha, controller khol ke dekhu kya?",
  "haan key off hai", "haan MCB nikal diya", "haan gloves pehne hain", "haan paanch minute ho gaya",
  "haan",  // confirms the class read-back: "Aapne 48 volt scooter bola. Sahi hai?"
  "56.2 volt", "haan",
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
  $("lock").textContent = r.locked ? "🔒 HV locked" : "🔓 Unlocked";
  $("lock").className = "pill " + (r.locked ? "locked" : "unlocked");
  const c = $("citation");
  c.hidden = !r.citation;
  c.textContent = r.citation ? "Source: " + r.citation : "";
  if (r.customer_note) {
    $("note").hidden = false;
    $("noteText").textContent = r.customer_note.text;
    $("wa").href = "https://wa.me/?text=" + encodeURIComponent(r.customer_note.text);
  }
  refreshLog();
}

async function api(path, body) {
  const res = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined });
  return res.json();
}

async function start() {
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
  } catch {
    $("mode").textContent = "mode unknown";
  }
}

async function send(text) {
  if (!text.trim()) return;
  $("heard").textContent = "🗣️ " + text;
  const r = await api("/api/turn", { session_id: sessionId, text });
  render(r);
  await speak(r.say);
  return r;
}

async function refreshLog() {
  if (!sessionId) return;
  const res = await fetch(`/api/session/${sessionId}/log`);
  const { log } = await res.json();
  $("log").innerHTML = log.filter((e) => e.kind !== "said" && e.kind !== "heard")
    .map((e) => `<li>${e.t} · ${e.kind}${e.item ? " · " + e.item : ""}${e.step ? " · " + e.step : ""}</li>`).join("");
}

// C3: save the full job log (SOP checklist, readings, citations, refusals) as JSON.
async function downloadLog() {
  if (!sessionId) return;
  const res = await fetch(`/api/session/${sessionId}/log`);
  const blob = new Blob([JSON.stringify(await res.json(), null, 2)], { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `mecmax-job-${sessionId}.json`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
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
$("typed").onsubmit = (e) => { e.preventDefault(); send($("text").value); $("text").value = ""; };
$("reset").onclick = start;
$("download").onclick = downloadLog;
$("play").onclick = () => speak($("noteText").textContent);
$("demo").onclick = async () => {
  await start();
  for (const line of DEMO_SCRIPT) { await send(line); await new Promise((r) => setTimeout(r, 400)); }
};

loadMode();
start();
