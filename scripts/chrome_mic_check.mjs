// Manual real-Chrome mic check (T4). Not run by pytest: it needs a real Chrome, a real mic and you speaking.
//
// What it does: connects to Chrome over the DevTools protocol, loads http://localhost:8000, logs every
// SpeechRecognition event (start, audiostart, speechstart, result, error, end), really clicks #talk, then
// prints each change of the #talk / #heard / #say text for waitMs and saves <out>.png and <out>.log.
//
// How to run (Windows; keep your normal Chrome profile untouched):
//   1. Start the app: docker compose up --build   (or: cd backend && uvicorn app.main:app)
//   2. Launch a separate Chrome with remote debugging and its own profile, opening nothing else:
//        "C:\Program Files\Google\Chrome\Application\chrome.exe" --remote-debugging-port=9333 ^
//          --user-data-dir=%TEMP%\mecmax-chrome-check
//      In that window, allow the microphone for localhost:8000 once (🔒 icon -> Microphone -> Allow).
//   3. Run:  node scripts/chrome_mic_check.mjs 9333 out 20000
//   4. Speak (e.g. "48 volt scooter charge nahi ho raha") when the log shows rec.audiostart / "Mic on".
//   Read out.log: rec.start -> rec.audiostart -> rec.speechstart -> rec.result means voice works end to end;
//   an rec.error line names the failure, and #heard should show its message.
//
// usage: node scripts/chrome_mic_check.mjs <port> <outPrefix> [waitMs] [clickSelector]
import { writeFileSync } from "node:fs";
const [port, out, waitMs = "15000", sel = "#talk"] = process.argv.slice(2);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let targets;
for (let i = 0; i < 40; i++) {
  try { targets = await (await fetch(`http://127.0.0.1:${port}/json`)).json(); if (targets.some((t) => t.type === "page")) break; } catch {}
  await sleep(500);
}
const page = targets.find((t) => t.type === "page");
const ws = new WebSocket(page.webSocketDebuggerUrl);
await new Promise((r) => (ws.onopen = r));
let id = 0; const pending = new Map(); const logs = [];
ws.onmessage = (m) => {
  const d = JSON.parse(m.data);
  if (d.id && pending.has(d.id)) { pending.get(d.id)(d); pending.delete(d.id); }
  if (d.method === "Runtime.consoleAPICalled") logs.push(`[console.${d.params.type}] ` + d.params.args.map((a) => a.value ?? a.description).join(" "));
  if (d.method === "Runtime.exceptionThrown") logs.push("[exception] " + d.params.exceptionDetails.exception?.description);
};
const send = (method, params = {}) => new Promise((r) => { const i = ++id; pending.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
const ev = async (expr) => (await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true })).result?.result?.value;
await send("Runtime.enable"); await send("Page.enable");
await send("Page.navigate", { url: "http://localhost:8000/" });
await sleep(2500);
logs.push("[env] " + JSON.stringify(await ev(`(async()=>({ua:navigator.userAgent.match(/Chrome\\/[\\d.]+/)[0], secure:isSecureContext,
  perm:(await navigator.permissions.query({name:'microphone'})).state, sr:!!(window.SpeechRecognition||window.webkitSpeechRecognition),
  talk:document.getElementById('talk').textContent}))()`)));
await ev(`["start","audiostart","soundstart","speechstart","speechend","audioend","result","nomatch","error","end"].forEach(n=>rec.addEventListener(n,e=>console.log(new Date().toISOString().slice(11,23),"rec."+n,e.error||"",e.results?JSON.stringify(e.results[0][0].transcript):"")));1`);
const box = await ev(`(()=>{const r=document.querySelector(${JSON.stringify(sel)}).getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()`);
for (const type of ["mousePressed", "mouseReleased"]) await send("Input.dispatchMouseEvent", { type, x: box.x, y: box.y, button: "left", clickCount: 1 });
logs.push(`[click] ${sel} at ${Math.round(box.x)},${Math.round(box.y)}`);
const t0 = Date.now(); let last = "";
while (Date.now() - t0 < +waitMs) {
  const st = await ev(`JSON.stringify({talk:document.getElementById('talk').textContent,heard:document.getElementById('heard').textContent,say:document.getElementById('say').textContent})`);
  if (st !== last) { logs.push(`[ui +${Date.now() - t0}ms] ${st}`); last = st; }
  await sleep(300);
}
const shot = await send("Page.captureScreenshot", { format: "png" });
writeFileSync(out + ".png", Buffer.from(shot.result.data, "base64"));
writeFileSync(out + ".log", logs.join("\n") + "\n");
console.log(logs.join("\n"));
ws.close(); process.exit(0);
