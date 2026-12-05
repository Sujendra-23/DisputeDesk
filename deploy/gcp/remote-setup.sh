#!/usr/bin/env bash
# Runs ON the VM (deploy.sh pipes it over SSH): install Docker, unpack the uploaded release,
# start the stack with the GCP overlay, then load the demo scenario into the three sites.
set -euo pipefail

if ! command -v docker >/dev/null 2>&1; then
  # Adapted from https://docs.docker.com/engine/install/ubuntu/#install-using-the-convenience-script
  # — official installer; gives Docker Engine + the compose plugin (>= 2.24 needed for !reset).
  curl -fsSL https://get.docker.com | sudo sh
fi

mkdir -p ~/disputedesk
tar -xzf /tmp/disputedesk.tgz -C ~/disputedesk
install -m 600 /tmp/disputedesk.env ~/disputedesk/.env
rm -f /tmp/disputedesk.tgz /tmp/disputedesk.env
mkdir -p ~/disputedesk/screenshots
cd ~/disputedesk

COMPOSE=(sudo docker compose -f docker-compose.yml -f deploy/gcp/docker-compose.gcp.yml)
"${COMPOSE[@]}" up -d --build --remove-orphans

echo "waiting for the app to be healthy..."
for _ in $(seq 1 90); do
  status=$(sudo docker inspect -f '{{.State.Health.Status}}' "$("${COMPOSE[@]}" ps -q app)" 2>/dev/null || true)
  [ "$status" = "healthy" ] && break
  sleep 5
done
[ "$status" = "healthy" ] || { "${COMPOSE[@]}" ps; "${COMPOSE[@]}" logs --tail 50 app; exit 1; }

# Load the demo (dev) scenario only on first deploy, so redeploys keep demo progress.
# Pass RESET=1 to force a reset. Admin calls stay inside the compose network.
"${COMPOSE[@]}" exec -T -e RESET="${RESET:-0}" app python - <<'PY'
import os
import httpx
from disputedesk.config import get_settings

headers = {"X-Admin-Token": get_settings().site_admin_token.get_secret_value()}
state = httpx.get("http://payport:8103/admin/state", headers=headers, timeout=30).json()
if state.get("cases") and os.environ["RESET"] != "1":
    print(f"sites already loaded ({state.get('scenario_file')}); RESET=1 to reload")
else:
    for site, port in (("shopdash", 8101), ("parceltrack", 8102), ("payport", 8103)):
        response = httpx.post(
            f"http://{site}:{port}/admin/reset",
            headers=headers,
            json={"scenario_file": "dev.json", "layout": "a"},
            timeout=60,
        )
        response.raise_for_status()
        print(response.json())
PY

"${COMPOSE[@]}" ps
