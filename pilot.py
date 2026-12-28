"""Local integration rehearsal. Start n8n on this host first (see README)."""
import http.server
import json
import os
import secrets
import sqlite3
import statistics
import tempfile
import threading
import time
import urllib.error
import urllib.request
from contextlib import closing
from pathlib import Path

from dental import respond, setup, sync, sample, SLOTS

INPUT = os.environ["VOICE_KEY"]
OUTPUT = os.environ["BOOKING_KEY"]
if not INPUT or not OUTPUT or INPUT == OUTPUT:
    raise ValueError("Use two distinct, nonempty test credentials")
HOOK = "http://127.0.0.1:5678/webhook/dental-tool-v1"


class Endpoint(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path != "/reserve" or not secrets.compare_digest(
            self.headers.get("X-Booking-Key", "").encode(), OUTPUT.encode()
        ):
            return self.send_error(403)
        try:
            n = int(self.headers.get("Content-Length", 0))
            if not 0 < n <= 1024:
                raise ValueError
            payload = json.loads(self.rfile.read(n))
        except ValueError:
            return self.send_error(400)
        result = respond(self.server.db, payload)
        data = json.dumps(result).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def send(body, key=INPUT):
    req = urllib.request.Request(HOOK, json.dumps(body).encode(),
                                 {"X-Voice-Key": key, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as res:
        return json.load(res)


def exercise():
    try:
        send(sample(), "incorrect")
    except urllib.error.HTTPError as e:
        assert e.code in (401, 403), e.code
    else:
        raise AssertionError("n8n accepted invalid credentials")
    cases = [(sample(confirmed=False), "ask_for_confirmation"),
             (sample(confirmed="false"), "review_with_staff"),
             (sample(), "confirmed"), (sample("call_B"), "offer_another_time"),
             (sample(slot=SLOTS[1]), "review_with_staff")]
    for payload, status in cases:
        result = send(payload)
        assert result["status"] == status, result
    times = []
    for _ in range(50):
        start = time.perf_counter()
        reply = send(sample())
        times.append((time.perf_counter() - start) * 1000)
        assert reply == {"status": "confirmed", "receipt": "call_A"}, reply
    print(f"50 sequential replays, median {statistics.median(times):.2f} ms, p95 {sorted(times)[47]:.2f} ms")


def main():
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "calendar.db"
        with closing(setup(path)):
            pass
        with http.server.HTTPServer(("127.0.0.1", 8765), Endpoint) as server:
            server.db = sqlite3.connect(path, check_same_thread=False)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                if os.environ.get("SERVE_ONLY") == "1":
                    print("Synthetic booking service up. Press Enter after the demo.")
                    input()
                else:
                    exercise()
            finally:
                server.shutdown()
                thread.join()
                server.db.close()
        with closing(setup(path)) as db, closing(sqlite3.connect(":memory:")) as crm:
            sync(db, crm)
            for conn, table in [(db, "reservations"), (crm, "visits"), (db, "outbox")]:
                count = conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                print(table, count)
                if os.environ.get("SERVE_ONLY") != "1":
                    assert count == (0 if table == "outbox" else 1)


if __name__ == "__main__":
    main()
