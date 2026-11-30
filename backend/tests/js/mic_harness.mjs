// T4: runs frontend/app.js under Node with a fake DOM, fake fetch, fake timers, fake speechSynthesis and a
// fake webkitSpeechRecognition that the scenarios drive by hand (onstart / onerror / onend / onresult).
// usage: node mic_harness.mjs <path to app.js>   -> prints one JSON object {scenario: result}
// Used by backend/tests/test_t4_mic.py. No dependencies.
import { readFileSync } from "node:fs";
import vm from "node:vm";

const APP = readFileSync(process.argv[2], "utf-8");
const tick = () => new Promise((r) => setImmediate(r));
const flush = async () => { for (let i = 0; i < 30; i++) await tick(); };

function element(id) {
  const classes = new Set();
  const attrs = {};
  return {
    id, textContent: "", hidden: false, disabled: false, value: "", href: "", src: "",
    onclick: null, onsubmit: null,
    get className() { return [...classes].join(" "); },
    set className(v) { classes.clear(); String(v).split(/\s+/).filter(Boolean).forEach((c) => classes.add(c)); },
    classList: {
      toggle(c, on) { if (on === undefined) on = !classes.has(c); on ? classes.add(c) : classes.delete(c); return on; },
      add(...c) { c.forEach((x) => classes.add(x)); },
      remove(...c) { c.forEach((x) => classes.delete(x)); },
      contains(c) { return classes.has(c); },
    },
    setAttribute(k, v) { attrs[k] = v; }, removeAttribute(k) { delete attrs[k]; },
    scrollIntoView() {}, replaceChildren() {}, click() {},
  };
}

// opts: { sr: true|false, speechSynthesis: true|false, secure: true|false }
async function boot(opts = {}) {
  const els = {};
  const timers = [];
  let now = 1_000_000, nextId = 1;
  const errors = [];
  const turnBodies = []; // U4: the JSON body of every /api/turn
  const ctx = {
    console: { log() {}, warn() {}, error: (...a) => errors.push(a.join(" ")) },
    document: {
      getElementById: (id) => (els[id] ||= element(id)),
      createElement: (t) => element(t),
    },
    setTimeout: (fn, ms = 0) => { const id = nextId++; timers.push({ id, at: now + Math.max(0, ms), fn }); return id; },
    clearTimeout: (id) => { const i = timers.findIndex((t) => t.id === id); if (i >= 0) timers.splice(i, 1); },
    Date: class extends Date { static now() { return now; } },
    URL: { createObjectURL: () => "blob:x", revokeObjectURL() {} },
    Blob: class {},
    Audio: class { play() { return Promise.resolve(); } pause() {} },
    encodeURIComponent, JSON, Promise, Error, Math, Object, Array, String, Number, Boolean, Set, Map,
    isSecureContext: opts.secure !== false,
    fetch: async (path, init) => {
      if (path === "/api/turn") turnBodies.push(JSON.parse(init.body));
      const bodies = {
        "/api/session": { session_id: "s1", say: "Namaste", state: "INTAKE", locked: false, sop_done: false, notice: "none" },
        "/api/health": { mode_label: "KEYLESS", tts: "browser" },
        "/api/turn": { say: "Theek hai", say_spoken: "ठीक है", state: "SAFETY", locked: true, sop_done: false, notice: "none" },
      };
      const body = bodies[path] || { log: [] };
      return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => body };
    },
  };
  // speakMs: how long each utterance speaks. cancel() interrupts the current one (onerror "interrupted").
  const tts = {
    speaking: false, stuck: false, noEnd: false, spokenWhileRecRunning: 0, cancels: 0, spoken: [], interrupted: 0, speakMs: 10, current: null, timer: null,
    cancel() {
      this.cancels++;
      const u = this.current;
      this.current = null;
      ctx.clearTimeout(this.timer);
      if (!this.stuck) this.speaking = false;
      if (u) { this.interrupted++; u.onerror && u.onerror({ error: "interrupted" }); }
    },
    speak(u) {
      this.spoken.push(u.text);
      const r = recs[0];
      if (r && r.running && !r.aborting) this.spokenWhileRecRunning++; // U4: the mic must be closed first
      if (this.noEnd) { this.speaking = true; ctx.setTimeout(() => { this.speaking = false; }, this.speakMs); return; }
      this.current = u;
      this.speaking = true;
      this.timer = ctx.setTimeout(() => {
        if (this.current !== u) return;
        this.current = null;
        this.speaking = false;
        u.onend && u.onend();
      }, this.speakMs);
    },
  };
  if (opts.speechSynthesis !== false) {
    ctx.speechSynthesis = tts;
    ctx.SpeechSynthesisUtterance = class { constructor(t) { this.text = t; } };
  }
  const recs = [];
  class FakeRec {
    constructor() { this.starts = 0; this.aborts = 0; this.running = false; this.throwOnStart = null; recs.push(this); }
    start() {
      if (this.throwOnStart) { const e = new Error(this.throwOnStart.message); e.name = this.throwOnStart.name; throw e; }
      if (this.running) { const e = new Error("already started"); e.name = "InvalidStateError"; throw e; }
      this.running = true; this.starts++;
    }
    abort() {
      this.aborts++;
      if (!this.running || this.aborting) return;
      this.aborting = true;
      // Like Chrome: abort() fires "aborted" then end, asynchronously; until end, start() throws InvalidStateError.
      ctx.setTimeout(() => {
        // Already ended (the scenario fired Chrome's own end first): nothing more comes, like Chrome.
        if (!this.running) { this.aborting = false; return; }
        this.onerror && this.onerror({ error: "aborted" });
        this.running = false; this.aborting = false;
        this.onend && this.onend();
      }, 0);
    }
    stop() { this.abort(); }
  }
  if (opts.sr !== false) ctx.webkitSpeechRecognition = FakeRec;
  // opts.perm: the Permissions API's microphone state ("prompt", "granted", "denied"), "throws", or absent.
  if (opts.perm) {
    ctx.navigator = { permissions: { query: async ({ name }) => {
      if (opts.perm === "throws" || name !== "microphone") throw new TypeError("bad permission name");
      return { state: opts.perm };
    } } };
  }
  ctx.window = ctx;
  vm.createContext(ctx);
  vm.runInContext(APP, ctx, { filename: "app.js" });
  await flush();

  const h = {
    ctx, els, tts, errors, turnBodies,
    get rec() { return recs[0]; },
    heard: () => (els.heard ? els.heard.textContent : ""),
    heardClass: () => (els.heard ? els.heard.className : ""),
    listening: () => !!els.talk && els.talk.classList.contains("listening"),
    async tap() { els.talk.onclick && els.talk.onclick(); await flush(); },
    async fire(type, ev = {}) {
      const r = recs[0];
      if (type === "end") r.running = false;
      const fn = r["on" + type];
      if (fn) fn.call(r, ev); // not awaited: onresult waits on fake timers (TTS)
      await flush();
    },
    async advance(ms) {
      const until = now + ms;
      for (;;) {
        timers.sort((a, b) => a.at - b.at || a.id - b.id);
        const t = timers[0];
        if (!t || t.at > until) break;
        timers.shift();
        now = t.at;
        t.fn();
        await flush();
      }
      now = until;
    },
    state() {
      return { heard: h.heard(), heardClass: h.heardClass(), listening: h.listening(),
        starts: recs[0] ? recs[0].starts : 0, aborts: recs[0] ? recs[0].aborts : 0,
        talk: els.talk ? els.talk.textContent : "", talkDisabled: els.talk ? els.talk.disabled : null,
        cancels: tts.cancels, interrupted: tts.interrupted, errors };
    },
  };
  return h;
}

const result = (h, extra = {}) => ({ ...h.state(), ...extra });
const scenarios = {
  async onstart_shows_mic_on() {
    const h = await boot();
    await h.tap();
    const before = h.heard();
    await h.fire("start");
    const opening = h.heard();
    await h.fire("audiostart");
    return result(h, { before, opening });
  },
  async onstart_without_audiostart() {
    const h = await boot();
    await h.tap();
    await h.fire("start"); // the service started but audio never arrives
    const afterStart = h.state();
    await h.advance(4500);
    return { afterStart, at45s: h.state() };
  },
  async audiostart_shows_mic_on() {
    const h = await boot();
    await h.tap();
    await h.fire("audiostart");
    return result(h);
  },
  async no_speech_first_turn() {
    const h = await boot();
    await h.tap();
    await h.fire("start");
    await h.fire("audiostart");
    await h.fire("error", { error: "no-speech" });
    const afterError = h.state();
    await h.fire("end");
    const afterEnd = h.state();
    await h.fire("start");
    await h.fire("audiostart");
    return { afterError, afterEnd, nextTurn: h.state() };
  },
  async two_silent_turns_stop() {
    const h = await boot();
    await h.tap();
    await h.fire("start");
    await h.fire("audiostart");
    await h.fire("error", { error: "no-speech" });
    await h.fire("end");
    await h.fire("start");
    await h.fire("audiostart");
    await h.fire("error", { error: "no-speech" });
    await h.fire("end");
    await h.advance(2000);
    return result(h);
  },
  async silent_end_without_error() {
    const h = await boot();
    await h.tap();
    await h.fire("start");
    await h.fire("end");
    return result(h);
  },
  async aborted_not_ours() {
    const h = await boot();
    await h.tap();
    await h.fire("start");
    await h.fire("error", { error: "aborted" });
    await h.fire("end");
    await h.advance(2000);
    return result(h);
  },
  async own_stop_is_quiet() {
    const h = await boot();
    await h.tap();
    await h.fire("start");
    await h.tap(); // tap to stop: our own abort() fires "aborted" + end
    await h.advance(2000);
    return result(h);
  },
  async watchdog_fires() {
    const h = await boot();
    await h.tap();
    await h.advance(3000);
    const at3s = h.state();
    await h.advance(1500);
    return { at3s, at45s: h.state() };
  },
  async watchdog_quiet_after_start() {
    const h = await boot();
    await h.tap();
    await h.fire("start");
    await h.fire("audiostart");
    await h.advance(10000);
    return result(h);
  },
  async result_then_relisten() {
    const h = await boot();
    await h.tap();
    await h.fire("start");
    await h.fire("audiostart");
    await h.fire("result", { results: [[{ transcript: "haan key off hai" }]] });
    await h.fire("end"); // Chrome ends the turn right after the result, while the reply is being sent
    await h.advance(3000); // the reply is spoken (fake TTS ends after 10 ms; speak() polls), then the mic reopens
    const afterReply = h.state();
    await h.fire("start");
    await h.fire("audiostart");
    return { afterReply, relistened: h.state() };
  },
  async tts_stuck_speaking_does_not_block_forever() {
    const h = await boot();
    h.tts.speaking = true;
    h.tts.stuck = true; // cancel() does not clear it (the Windows bug)
    await h.tap();
    const at3s = (await h.advance(3000), h.state());
    await h.advance(3000);
    return { at3s, at6s: h.state() };
  },
  async no_speech_synthesis_tap_works() {
    const h = await boot({ speechSynthesis: false });
    await h.tap();
    await h.fire("start");
    await h.fire("audiostart");
    return result(h);
  },
  async error_codes() {
    const out = {};
    for (const code of ["not-allowed", "service-not-allowed", "network", "audio-capture", "language-not-supported", "bad-grammar"]) {
      const h = await boot();
      await h.tap();
      await h.fire("start");
      await h.fire("error", { error: code });
      await h.fire("end");
      await h.advance(2000);
      out[code] = h.state();
    }
    return out;
  },
  async unsupported_browser() {
    const h = await boot({ sr: false });
    await h.tap();
    return result(h);
  },
  async insecure_context() {
    const h = await boot({ secure: false });
    const onLoad = h.state();
    await h.tap();
    return { onLoad, afterTap: h.state() };
  },
  async start_throws() {
    const h = await boot();
    h.rec.throwOnStart = { name: "NotAllowedError", message: "Permission dismissed" };
    await h.tap();
    return result(h);
  },
  async start_invalid_state_is_quiet() {
    const h = await boot();
    h.rec.throwOnStart = { name: "InvalidStateError", message: "already started" };
    await h.tap();
    const quiet = h.state();
    await h.advance(4500); // never ends or starts: the watchdog still reports it
    return { quiet, stuck: h.state() };
  },
  async heard_line_clears_error_style() {
    const h = await boot();
    await h.tap();
    await h.fire("start");
    await h.fire("audiostart");
    await h.fire("error", { error: "no-speech" });
    const hint = h.state();
    await h.fire("end");
    await h.fire("start");
    await h.fire("audiostart");
    await h.fire("result", { results: [[{ transcript: "haan" }]] });
    return { hint, heardLine: h.state() };
  },
  async stop_then_quick_retap() {
    const h = await boot();
    await h.tap();
    await h.fire("start");
    await h.fire("audiostart");
    await h.tap(); // stop: abort()'s "aborted" + end are still pending
    await h.tap(); // talk again before they arrive: start() throws InvalidStateError
    const beforeStale = h.state();
    await h.advance(0); // the stale "aborted" + end arrive
    const afterStale = h.state();
    await h.fire("start");
    await h.fire("audiostart");
    return { beforeStale, afterStale, opened: h.state() };
  },
  async typed_then_quick_retap() {
    const h = await boot();
    await h.tap();
    await h.fire("start");
    await h.fire("audiostart");
    const $ = (id) => h.ctx.document.getElementById(id);
    $("text").value = "56.2 volt";
    $("typed").onsubmit({ preventDefault() {} }); // typed input stops the mic
    await h.tap();
    await h.advance(0);
    await h.advance(1000); // the typed line's reply is spoken first; then the mic opens
    return result(h);
  },
  async play_long_note_while_listening() {
    const h = await boot();
    await h.tap();
    await h.fire("start");
    await h.fire("audiostart");
    h.ctx.document.getElementById("noteText").textContent = "Customer note: charging port ki thermal wiring mein fault mila.";
    h.tts.speakMs = 12000; // a long note, read by the browser voice
    h.ctx.document.getElementById("play").onclick();
    await h.fire("end"); // the mic turn ends while the note plays; listen() must wait for it
    await h.advance(8000);
    const at8s = h.state();
    await h.advance(6000);
    return { at8s, at14s: h.state() };
  },
  async perm_prompt_open_long() {
    const h = await boot({ perm: "prompt" });
    await h.tap();
    const atTap = h.state();
    await h.advance(6000); // the user takes 6 s to click Allow
    const at6s = h.state();
    await h.fire("start");
    await h.fire("audiostart");
    return { atTap, at6s, allowed: h.state() };
  },
  async perm_granted_keeps_watchdog() {
    const h = await boot({ perm: "granted" });
    await h.tap();
    await h.advance(4500);
    return result(h);
  },
  // ---- U4: the mic is closed while Mecmax speaks, reopens ~400 ms after, and the server hears "played" ----
  async u4_rec_stopped_before_tts() {
    const h = await boot();
    await h.tap();
    await h.fire("start");
    await h.fire("audiostart");
    // The result arrives while Chrome's recognition is still running (no end yet): the reply must not play over it.
    await h.fire("result", { results: [[{ transcript: "haan key off hai" }]] });
    await h.advance(3000);
    return result(h, { spokenWhileRecRunning: h.tts.spokenWhileRecRunning, spoken: h.tts.spoken.length });
  },
  async u4_play_note_stops_rec() {
    const h = await boot();
    await h.tap();
    await h.fire("start");
    await h.fire("audiostart");
    h.ctx.document.getElementById("noteText").textContent = "Customer note.";
    h.ctx.document.getElementById("play").onclick();
    await h.advance(3000);
    return result(h, { spokenWhileRecRunning: h.tts.spokenWhileRecRunning });
  },
  async u4_restart_400ms_after_reply() {
    const h = await boot();
    await h.tap();
    await h.fire("start");
    await h.fire("audiostart");
    await h.fire("result", { results: [[{ transcript: "haan key off hai" }]] });
    await h.fire("end");
    await h.advance(10); // the fake reply speaks for 10 ms and fires onend
    await h.advance(300);
    const at300 = h.state();
    await h.advance(300);
    return { at300, at600: h.state() };
  },
  async u4_tts_end_never_fires() {
    const h = await boot();
    h.tts.noEnd = true; // onend never fires; the speaking flag clears after speakMs
    await h.tap();
    await h.fire("start");
    await h.fire("audiostart");
    await h.fire("result", { results: [[{ transcript: "haan key off hai" }]] });
    await h.fire("end");
    await h.advance(3000); // speak()'s poll fallback (~2 s for a short reply) + 400 ms, before the 4 s watchdog
    return result(h);
  },
  async u4_played_flag_sent() {
    const h = await boot();
    await h.tap();
    await h.fire("start");
    await h.fire("audiostart");
    await h.fire("result", { results: [[{ transcript: "haan key off hai" }]] });
    await h.fire("end");
    await h.advance(1000);
    await h.fire("start");
    await h.fire("audiostart");
    await h.fire("result", { results: [[{ transcript: "सही है" }]] });
    await h.fire("end");
    await h.advance(1000);
    return { turns: h.turnBodies };
  },
  async perm_query_throws_keeps_watchdog() {
    const h = await boot({ perm: "throws" });
    await h.tap();
    await h.advance(4500);
    return result(h);
  },
};

const only = process.argv.slice(3);
const out = {};
for (const [name, fn] of Object.entries(scenarios)) {
  if (only.length && !only.includes(name)) continue;
  try { out[name] = await fn(); } catch (err) { out[name] = { exception: String(err && err.stack || err) }; }
}
process.stdout.write(JSON.stringify(out));
