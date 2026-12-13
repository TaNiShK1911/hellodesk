# Hellodesk: 3-minute demo script

Run it **locally** (the adapted model and the Retrain button need PyTorch, which the free hosted backend does not have).
Phone nearby with the Telegram bot chat open (`@hellodesk_Bot`).

## Before you start (once)

```bash
python scripts/demo_reset.py                 # clean data: 9 sample appointments, no calls
# real providers (Gnani voice, Gemini, Telegram alerts): make sure .env has MOCK_VOICE=0 MOCK_LLM=0 MOCK_NOTIFY=0 and the keys
python -m uvicorn backend.main:app --port 8000
pnpm build && pnpm start                     # http://localhost:3000 (or: pnpm dev)
```

Open `http://localhost:3000/dashboard`. Overview should show 0 calls and "All connected". In **Settings** set Classifier to
**Adapted** (needed for scene 3) and Save.

**If something fails:** set `MOCK_VOICE=1 MOCK_LLM=1 MOCK_NOTIFY=1` and restart the backend. Everything below still works by typing
(the browser reads replies aloud). If Telegram is down the handoff is still recorded on the Handoffs page.

## Scene 1 (0:00-1:00): a Hindi booking call

1. **Try a call** -> language **हिन्दी** (or Auto) -> **Start call**. The receptionist plays the recording notice and greets in Hindi.
2. Say (hold the button) or type: `मुझे कल सुबह 11 बजे सफाई के लिए अपॉइंटमेंट चाहिए`
3. Name: `रीता` . Phone: `9876543210` . Confirm: `हाँ`.
4. Point out: it read back the **day, time and service** before booking, and the latency readout at the bottom.
5. Close the panel. **Appointments** now shows the booking with a link to the call. **Overview** counts it.

Say: "It asked one question at a time, replied in Hindi, and only booked after I confirmed."

## Scene 2 (1:00-1:45): English call that needs a human

1. **Try a call** -> English. Type: `I have a bad toothache, which painkiller should I take?`
2. The receptionist refuses to give medical advice and hands over. **Show your phone:** the 3-line Telegram alert
   (who / what they wanted / why handed off).
3. **Handoffs** page: the same summary, **View transcript**, **Mark resolved**.

Say: "It never gives medical advice. Medical questions, billing disputes and unhappy callers go to a person, with a summary."

## Scene 3 (1:45-2:40): honest evaluation, a correction, a retrain

1. **Insights**: the comparison chart. Say it straight: "On synthetic held-out data the generic Gemini model is more accurate;
   our small local model is about 40 times faster, free per call and keeps data on the machine. We report both."
   Mention the first two rows of the table and the "Synthetic data" badge.
2. New call, English, type exactly: `I won't make it on friday, so you can free up that slot`.
   The adapted model misreads it as a booking, so the receptionist asks **"Which service would you like?"** (wrong). End the call.
3. **Call history** -> open that call -> on the caller's line click **Wrong intent** -> **Cancellation** -> Save.
4. **Insights** -> **Teach your receptionist** -> **Retrain**. It takes about two minutes. Keep talking (scene 4) while it trains.
   When it finishes the panel shows what was fixed and that held-out accuracy did not drop. It only keeps the new model if accuracy did not get worse.
5. Place the **same call** again with the same sentence: it now asks **"May I have your name, please?"** (cancellation flow).
   Optional proof: `python ml/demo_example.py` prints the example the old model got wrong and the new one gets right.

## Scene 4 (2:40-3:00): impact and privacy (say while Retrain runs)

- "A small clinic misses calls when the front desk is busy. This answers in English or Hindi, books real slots, and escalates to the owner."
- "Dashboard time saved is an *estimate*: finished calls x 4 minutes. The formula is on screen."
- Privacy: recording notice at the start of every call, per-call **Delete call**, retention script, no names or numbers in logs, the adapted model runs locally.
- Honest limits: demo data is synthetic, browser calls only (no phone number yet), no login on this demo.

## Reset between runs

`python scripts/demo_reset.py` (data). To also restore the shipped model after a demo retrain: `git checkout -- ml/models ml/results ml/data`.
