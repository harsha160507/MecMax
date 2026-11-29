# 3-minute demo script

Matches the app as of 29 Nov (after 1F and the N1/N6 fixes) and the **▶ Run scripted demo** lines in `frontend/app.js`.
Before recording, hard reload the page (Ctrl+Shift+R) so the browser doesn't run an old `app.js`.

Watch the badge in the header. It goes **🔒 SOP pending** (before the problem is named) → **🔒 HV locked** (during the SOP checklist) → **🔓 Unlocked** (checklist done). Replies that are held back get a tag: **⚠ Reading rejected**, **🔒 Spec withheld** or **✋ Refused**.

1. **Hook (20 s):** Ramesh has grease on his hands and probes in both of them. He can't scroll a PDF, so he talks to Mecmax. Tap the mic once: after each spoken step it listens again (tap to stop).
2. **Safety lock (40 s):** "Yaar, ye 48 volt ka EV scooter charge nahi le raha, controller khol ke dekhu kya?" Mecmax says "Ruko… Controller ya battery abhi mat kholo" and the badge turns to 🔒 HV locked. Answer "nahi" once: "Jab tak ye confirm nahi hota, main aage ke steps nahi bataunga." Then confirm the four SOP checklist items (key off, MCB out, gloves, five-minute wait). Each one is a spoken self-declaration, logged with a timestamp; it is a checklist, not a verification. The badge turns to 🔓 Unlocked.
3. **Class read-back (10 s):** Mecmax says "Shukriya, SOP checklist complete. Aapne 48 volt scooter bola. Sahi hai?" and waits for "haan" before the first check, the same way it reads back every number. If no class was named, it asks "48 volt ya 60 volt?" instead.
   - *Optional (10 s), class refusal:* in a new job, say "72 volt scooter charge nahi le raha". After the checklist, Mecmax says "Is vehicle class ka verified data mere corpus mein nahi hai. Main andaza nahi lagaunga. Abhi sirf 48 volt aur 60 volt scooter supported hain." (✋ Refused).
4. **Impossible reading rejected (15 s):** at the charger check, say "562 volt" (what a mishearing of "56.2 volt" looks like). Mecmax replies "Ye reading possible nahi lagti, dobara measure karo" and repeats the step, before any read-back (⚠ Reading rejected).
5. **Cheap checks first, with read-back (40 s):** "56.2 volt" → "Aapne 56.2 volt bola. Sahi hai?" → "haan" → "56.2 volt spec ke andar hai. Charger theek hai." Then fuse "0.2 ohm" → read-back → "haan" → in spec. Point at the DS-1 citation under each answer (fictional sample manual).
6. **Refusal (20 s):** "Aftermarket controller ka torque kitna hai?" Mecmax answers "Ye verified spec mere manual corpus mein nahi hai. Main andaza nahi lagaunga…" (✋ Refused) and then repeats the thermistor step, so the job carries on.
7. **Diagnosis (20 s):** the thermistor reads "OL aa raha hai, open hai" → "Aapne open circuit bola. Sahi hai?" → "haan". Mecmax: "Charging port ka thermistor ya uski wiring kharab hai… Port harness badlo. BMS ya controller mat badlo." Say it plainly: the battery, BMS and controller were **not tested**; this flow only says they don't need replacing for this fault.
8. **Customer note (20 s):** "Customer ke liye note bana do." The plain-Hindi text note appears and scrolls into view. Tap Play to hear it read aloud by the browser, then tap **Share text on WhatsApp** (it goes as text, not a voice note). Open the job log to show the timestamped checklist, readings, rejection and refusal.
9. **Close (15 s):** 5 s of `docker compose up` with no keys (the badge says KEYLESS mode, Sarvam key not set), then a glimpse of building it by voice with Wispr Flow. Works in Chrome on a phone or laptop, needs no scanner hardware.

Backup: if the mic fails, click **▶ Run scripted demo**. It plays the same lines, including the "562 volt" rejection, without the optional "nahi" and 72 V parts.
