#!/usr/bin/env bash
# Run on a clean local machine with the n8n CLI on PATH. Never target a shared DB.
set -euo pipefail
cd "$(dirname "$0")"
command -v n8n >/dev/null
if [[ -n "${DB_TYPE:-}" || -n "${N8N_USER_FOLDER:-}" || -n "${DB_SQLITE_DATABASE:-}" ]]; then
  echo 'Use an isolated shell with no n8n database settings.' >&2
  exit 1
fi
umask 077
work=$(mktemp -d)
cleanup() {
  if [[ -n "${pid:-}" ]]; then kill "$pid" 2>/dev/null || true; wait "$pid" || true; fi
  rm -rf -- "$work"
}
trap cleanup EXIT
export N8N_USER_FOLDER="$work" N8N_LISTEN_ADDRESS=127.0.0.1 N8N_HOST=127.0.0.1
export N8N_PORT=5678 N8N_PROTOCOL=http N8N_DIAGNOSTICS_ENABLED=false N8N_VERSION_NOTIFICATIONS_ENABLED=false
export N8N_TEMPLATES_ENABLED=false N8N_PERSONALIZATION_ENABLED=false N8N_COMMUNITY_PACKAGES_ENABLED=false
export DB_TYPE=sqlite DB_SQLITE_DATABASE=database.sqlite
export VOICE_KEY=$(python3 -c 'import secrets; print(secrets.token_hex())')
export BOOKING_KEY=$(python3 -c 'import secrets; print(secrets.token_hex())')
python3 - "$work" <<'PY'
import json, os, sys, socket
from pathlib import Path
path = Path(sys.argv[1])
for port in (5678,8765):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', port))
flow = json.loads(Path("booking_flow.json").read_text())
flow["id"] = "demoDentalBooking"
creds = []
for node, header, key in zip(flow["nodes"], ["X-Voice-Key","X-Booking-Key"], ["VOICE_KEY","BOOKING_KEY"]):
    creds.append(dict(**node["credentials"]["httpHeaderAuth"], type="httpHeaderAuth",
                      data={"name":header, "value":os.environ[key]}))
(path/"keys.json").write_text(json.dumps(creds))
(path/"flow.json").write_text(json.dumps([flow]))
PY
n8n import:credentials --input="$work/keys.json"
n8n import:workflow --input="$work/flow.json"
n8n publish:workflow --id=demoDentalBooking
n8n start >"$work/server.log" 2>&1 &
pid=$!
for attempt in {1..90}; do
  if ! kill -0 "$pid" 2>/dev/null; then tail -20 "$work/server.log"; exit 1; fi
  if curl --silent --fail http://127.0.0.1:5678/healthz/readiness >/dev/null; then break; fi
  sleep 1
done
python3 pilot.py || { tail -25 "$work/server.log"; exit 1; }
