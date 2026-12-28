# Telnyx + ElevenLabs + n8n | Dental receptionist reference integration

How do you handle a dropped reply after a caller has confirmed a booking? Keep one booking intent per demo conversation. Retry the same intent and return the original receipt.

**Measured path:** Python HTTP client → n8n authenticated webhook → local Python scheduling service → SQLite calendar → n8n JSON reply. A separate sync drains the CRM outbox after the timing loop.

**Provider path to configure:** Telnyx inbound DID → ElevenLabs via SIP → webhook tool → the same n8n workflow. This path requires your own provider accounts. No paid call, model response or production CRM was used in the measurements.

[Umair Inam · Voice AI portfolio](https://umair-portfolio-brown-one.vercel.app/voice-ai) · [Book a technical consultation](https://calendly.com/umairinam76/30min)

## Reproduce the local result

Use a clean, disposable local Bash environment with Python 3.10+, curl, git, Node 24, npm and ports 5678 and 8765 free. Run on your own machine, separate from any existing n8n deployment. Inspect the [workflow](booking_flow.json), [harness](pilot.py) and [runner](replay.sh) before executing. The runner imports one workflow and generates two temporary Header Auth credentials, binds to loopback and removes the temporary database on exit.

```bash
git clone https://github.com/umairinam76/elevenlabs-telnyx-voice-agent.git voice
git clone https://github.com/umairinam76/ai-receptionist-starter.git dental
git -C dental checkout 30fa4e5c4484a9a0c49ed014fbecb2d0ed36d236
npm install --prefix ./tools n8n@2.50.20
export PATH="$PWD/tools/node_modules/.bin:$PATH"
export PYTHONPATH="$PWD/dental"
python3 dental/receptionist.py
python3 dental/dental.py
bash voice/replay.sh
```

## Local results · 28 December 2026

One Linux run using n8n 2.50.20, Node 24.24.0 and Python 3.12.16. The harness first rejects a wrong key, checks an unconfirmed request and a malformed boolean, confirms one visit and exercises both a competing caller and a changed slot. It then replays that confirmed request 50 times sequentially.

| Measurement | Observed |
|---|---:|
| Median local HTTP round trip for duplicate receipt | 52.69 ms |
| p95, nearest rank (48th of 50, sorted) | 91.65 ms |
| Confirmed replays with original receipt | 50/50 |
| Reservations / synthetic CRM visits / pending tasks after sync | 1 / 1 / 0 |

Timings exclude telephony, model inference, speech, CRM delivery and internet transit. Counts are the acceptance criteria. Your machine will produce different timings.

## Wire an inbound test call

Use a sandbox number and synthetic conversations only. Leave the workflow disabled until both secrets and the destination are configured.

1. Follow the [ElevenLabs Telnyx guide](https://elevenlabs.io/docs/eleven-agents/phone-numbers/telephony/telnyx). Route the test number to ElevenLabs by SIP and assign the imported number to a test agent. Audio stays on the SIP leg.
2. In a dedicated local n8n instance import [booking_flow.json](booking_flow.json). Select two distinct Header Auth credentials. The Webhook node expects `X-Voice-Key`; the HTTP Request node sends `X-Booking-Key`. Set the same values locally as environment variables `VOICE_KEY` and `BOOKING_KEY`, respectively. Keep keys out of prompts, code and exports. Run `SERVE_ONLY=1 python3 voice/pilot.py` with the same PYTHONPATH. The booking server and n8n must share a loopback network. The synthetic calendar lasts for this process only. Press Enter to sync the mock CRM and exit.
3. Publish the n8n workflow on the isolated instance. Expose only the POST webhook through a controlled HTTPS gateway with rate limits and body size limits. Keep the editor, database and Python server private. In ElevenLabs add a [webhook tool](https://elevenlabs.io/docs/eleven-agents/customization/tools/webhook-tools) named `reserve_demo` pointing to the production webhook URL ending in `/webhook/dental-tool-v1`. Supply `X-Voice-Key` from the provider secret store.
4. Use [elevenlabs-request.json](elevenlabs-request.json) as the tool’s `request_body_schema` (only the body definition, not a complete tool). Configure all three required JSON fields. Bind string `request` to [system__conversation_id](https://elevenlabs.io/docs/eleven-agents/customization/personalization/dynamic-variables), never caller input. Use a string enum for `slot` with the two values below and a strict boolean for `confirmed`. A model-generated boolean is for this rehearsal only. In production, require independently validated authorization and confirmation before writing.

```json
{"request":"conv_demo_01","slot":"2027-01-05T09:00Z","confirmed":true}
```

**Example agent instructions**  
Offer a synthetic cleaning at 09:00 or 09:30 UTC on 5 January 2027. Use the exact values `2027-01-05T09:00Z` or `2027-01-05T09:30Z`. Read back the date, time and time zone. Only set confirmed to true after explicit agreement. Announce success only on status confirmed with a matching receipt. On ask_for_confirmation, ask again. On offer_another_time, propose the other slot and ask for fresh agreement. For review_with_staff, invalid responses, missing receipts, timeouts or service failures, tell the caller the booking needs staff verification. Never give clinical advice or solicit personal or medical details.

Check a replay, a competing second call and an unavailable backend before considering a real pilot. A production system needs authenticated callers and tenants, verified receipt binding, a staffed exception queue, privacy controls and a monitored CRM delivery worker. [Read the booking recovery walkthrough](https://github.com/umairinam76/ai-receptionist-starter/blob/main/lost-booking-reply.md).

## Optional standalone media adapter

The following separate experiment is useful when managing raw media directly. The SIP integration above does not require it.

Offline Python reference for the audio leg of a voice agent. It expects headerless mono 8 kHz μ-law audio and builds JSON messages for Telnyx bidirectional RTP streaming using PCMU. It does not make a call or send any data.

```sh
python3 media.py
```

Python 3.10+, standard library only. The three tests cover queue overflow, a 410-byte sample split across reads, final silence padding and state isolation.

```python
from media import Call
call = Call()
call.feed(bytes([255]) * 410, final=True)  # synthetic silence
while (message := call.next_message()) is not None:
    print(message)
```

### Connecting the boundaries

1. Request raw μ-law at 8 kHz from the [ElevenLabs speech stream](https://elevenlabs.io/docs/api-reference/text-to-speech/stream) when available. If the output format differs, decode and resample upstream. Never pass MP3 or WAV headers to this adapter.
2. Confirm the negotiated [Telnyx media format](https://developers.telnyx.com/docs/voice/programmable-voice/media-streaming) is PCMU at 8 kHz in bidirectional RTP mode. Allocate a Call per stream. Pass small byte chunks to feed and set final only at the end of an utterance.
3. Use a paced writer in the real application. At 8,000 bytes per second each 160-byte frame spans 20 ms. The example prints immediately for inspection. Stop reading or split an oversized chunk on BufferError. Do not discard the input.
4. Reset local buffers on teardown. Reset does not retract audio already sent. A real system must also authenticate the stream, manage credentials server-side and stop the upstream producer.

[Read the framing benchmark](https://umair-portfolio-brown-one.vercel.app/blog/voice-ai-audio-benchmark?utm_source=github&utm_medium=referral) · [Umair Inam, voice AI developer](https://umair-portfolio-brown-one.vercel.app/voice-ai)
