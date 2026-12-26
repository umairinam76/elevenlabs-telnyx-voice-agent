# ElevenLabs to Telnyx voice agent audio adapter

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

## Connecting the boundaries

1. Request raw μ-law at 8 kHz from the [ElevenLabs speech stream](https://elevenlabs.io/docs/api-reference/text-to-speech/stream) when available. If the output format differs, decode and resample upstream. Never pass MP3 or WAV headers to this adapter.
2. Confirm the negotiated [Telnyx media format](https://developers.telnyx.com/docs/voice/programmable-voice/media-streaming) is PCMU at 8 kHz in bidirectional RTP mode. Allocate a Call per stream. Pass small byte chunks to feed and set final only at the end of an utterance.
3. Use a paced writer in the real application. At 8,000 bytes per second each 160-byte frame spans 20 ms. The example prints immediately for inspection. Stop reading or split an oversized chunk on BufferError. Do not discard the input.
4. Reset local buffers on teardown. Reset does not retract audio already sent. A real system must also authenticate the stream, manage credentials server-side and stop the upstream producer.

[Read the framing benchmark](https://umair-portfolio-brown-one.vercel.app/blog/voice-ai-audio-benchmark?utm_source=github&utm_medium=referral) · [Umair Inam, voice AI developer](https://umair-portfolio-brown-one.vercel.app/voice-ai)
