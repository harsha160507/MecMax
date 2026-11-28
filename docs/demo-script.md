# 3-minute demo script

1. **Hook (20 s):** Ramesh has grease on his hands and multimeter probes in both of them. He can't scroll a PDF, so he talks to Mecmax instead (one tap per reading).
2. **SOP safety lock (35 s):** "Scooter charge nahi le raha, controller khol du?" Mecmax says "Ruko, mat kholo" and the 🔒 badge comes on. Answer "nahi" once to show the steps stay locked. Then answer the four checklist items. Say it's a logged checklist, not verification.
3. **Vehicle class (10 s):** "48 volt wala scooter hai." The charger spec now comes from the 48 V entry.
4. **Impossible reading rejected (15 s):** say "562 volt" (as if the ASR dropped the point). Mecmax: "Ye reading possible nahi lagti, dobara measure karo." Nothing is read back or compared.
5. **Read-back (30 s):** "56 point 2 volt" → "Aapne 56.2 volt bola, sahi hai?" → "haan" → in spec. Fuse 0.2 Ω → in spec.
6. **Refusal (15 s):** "Aftermarket controller ka torque kitna?" → "Main andaza nahi lagaunga."
7. **Diagnosis (20 s):** thermistor reads OL, so the port harness is faulty. The BMS and controller are fine, which saves the customer an expensive part.
8. **Customer note (20 s):** "Customer ke liye note bana do." Tap Read aloud, then Share text on WhatsApp. Open the job log and tap Download. Don't call it a WhatsApp voice note: it's text in keyless mode.
9. **Close (15 s):** `docker compose up` with no keys, header says "KEYLESS · Sarvam key not set". Works on any phone browser, no scanner hardware.

Backup: if the mic fails, click **▶ Run scripted demo** (it plays steps 2–8, including the rejected 562 V reading).
