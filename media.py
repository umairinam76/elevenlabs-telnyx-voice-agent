"""Offline raw mu-law → Telnyx media messages. No network or secrets."""
from base64 import b64encode, b64decode
from collections import deque
import json
import unittest


class Call:
    """Create one per call. Serialize events in the application's event loop."""
    frame_size = 160

    def __init__(self, capacity=50):
        if not isinstance(capacity, int) or capacity < 1:
            raise ValueError("capacity must be positive")
        self.capacity = capacity
        self.pending = bytearray()
        self.frames = deque()

    def feed(self, audio, final=False):
        if not isinstance(audio, bytes):
            raise TypeError("Expected raw 8 kHz PCMU bytes")
        if len(self.pending) + len(audio) > (self.capacity - len(self.frames)) * self.frame_size:
            raise BufferError("Drain playback or split input before retrying")
        self.pending.extend(audio)
        while len(self.pending) >= self.frame_size:
            self.frames.append(bytes(self.pending[:self.frame_size]))
            del self.pending[:self.frame_size]
        if final and self.pending:
            self.frames.append(bytes(self.pending).ljust(self.frame_size, b"\xff"))
            self.pending.clear()

    def next_message(self):
        """Call every 20 ms. Returns None on underrun."""
        if not self.frames:
            return None
        data = b64encode(self.frames.popleft()).decode("ascii")
        return json.dumps({"event": "media", "media": {"payload": data}})

    def reset(self):
        self.frames.clear()
        self.pending.clear()


class Checks(unittest.TestCase):
    def test_split_and_flush(self):
        call = Call()
        sample = bytes(range(205)) * 2
        call.feed(sample[:93])
        self.assertIsNone(call.next_message())
        call.feed(sample[93:], final=True)
        frames = [json.loads(call.next_message()) for _ in range(3)]
        self.assertTrue(all(f["event"] == "media" for f in frames))
        self.assertEqual(b"".join(b64decode(f["media"]["payload"]) for f in frames),
                         sample + b"\xff" * 70)
        self.assertIsNone(call.next_message())

    def test_backpressure(self):
        call = Call(1)
        call.feed(b"x" * 100)
        with self.assertRaises(BufferError):
            call.feed(b"y" * 61)
        call.feed(b"y" * 60)
        self.assertEqual(len(call.frames), 1)

    def test_isolation(self):
        a, b = Call(), Call()
        a.feed(b"a" * 230)
        b.feed(b"b" * 160)
        a.reset()
        self.assertFalse(a.pending)
        self.assertIsNone(a.next_message())
        self.assertIsNotNone(b.next_message())


if __name__ == "__main__":
    unittest.main(verbosity=2)
