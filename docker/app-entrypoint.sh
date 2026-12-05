#!/bin/sh
# The agent's allowlist and the mock sites' cross-links use http://localhost:8101-8103,
# exactly as on the host. Inside this container, forward those ports (and the host's
# Postgres port 5433) to the sibling compose services, so one .env works everywhere.
set -e
socat TCP-LISTEN:8101,fork,reuseaddr,bind=127.0.0.1 TCP:shopdash:8101 &
socat TCP-LISTEN:8102,fork,reuseaddr,bind=127.0.0.1 TCP:parceltrack:8102 &
socat TCP-LISTEN:8103,fork,reuseaddr,bind=127.0.0.1 TCP:payport:8103 &
socat TCP-LISTEN:5433,fork,reuseaddr,bind=127.0.0.1 TCP:postgres:5432 &
sleep 1
disputedesk init-db
exec disputedesk serve --host 0.0.0.0 --port 8000
