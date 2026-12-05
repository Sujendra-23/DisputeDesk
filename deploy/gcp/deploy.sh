#!/usr/bin/env bash
# Deploy DisputeDesk to one Compute Engine VM: the same docker compose stack as local, plus
# Caddy for HTTPS on <ip>.sslip.io names. Idempotent: re-run it to ship new code.
#   deploy/gcp/deploy.sh             # create-or-update
#   RESET=1 deploy/gcp/deploy.sh     # also reload the demo scenario on the sites
# Stop paying when done:  gcloud compute instances stop disputedesk --zone us-west1-b
set -euo pipefail
cd "$(dirname "$0")/../.."

PROJECT=${PROJECT:-$(gcloud config get-value project 2>/dev/null)}
ZONE=${ZONE:-us-west1-b}
REGION=${ZONE%-*}
VM=${VM:-disputedesk}
MACHINE=${MACHINE:-e2-standard-2}
G=(gcloud --project "$PROJECT" --quiet)

"${G[@]}" services enable compute.googleapis.com

if ! "${G[@]}" compute addresses describe "$VM-ip" --region "$REGION" >/dev/null 2>&1; then
  "${G[@]}" compute addresses create "$VM-ip" --region "$REGION"
fi
IP=$("${G[@]}" compute addresses describe "$VM-ip" --region "$REGION" --format='value(address)')
HOST="${IP//./-}.sslip.io"

if ! "${G[@]}" compute firewall-rules describe "$VM-web" >/dev/null 2>&1; then
  "${G[@]}" compute firewall-rules create "$VM-web" --network default --direction INGRESS \
    --allow tcp:80,tcp:443 --target-tags "$VM-web" --source-ranges 0.0.0.0/0
fi

if ! "${G[@]}" compute instances describe "$VM" --zone "$ZONE" >/dev/null 2>&1; then
  "${G[@]}" compute instances create "$VM" --zone "$ZONE" --machine-type "$MACHINE" \
    --image-family ubuntu-2404-lts-amd64 --image-project ubuntu-os-cloud \
    --boot-disk-size 30GB --boot-disk-type pd-balanced \
    --address "$IP" --tags "$VM-web"
  echo "waiting for SSH..."
  for _ in $(seq 1 30); do
    "${G[@]}" compute ssh "$VM" --zone "$ZONE" --command true >/dev/null 2>&1 && break
    sleep 10
  done
fi

python3 deploy/gcp/make_env.py "$HOST"

# Ship the working tree minus secrets, local state and caches.
BUNDLE=$(mktemp -d)/disputedesk.tgz
COPYFILE_DISABLE=1 tar -czf "$BUNDLE" \
  --exclude=./.git --exclude=./.env --exclude='./deploy/gcp/.env.gcp' \
  --exclude='./deploy/gcp/*.local*' --exclude=./.venv --exclude=./screenshots \
  --exclude=./evals/results --exclude=./mocksites/data --exclude=./.rocketride \
  --exclude=./.claude --exclude=./.github --exclude='*/__pycache__' \
  --exclude=./.pytest_cache --exclude=./.ruff_cache .

"${G[@]}" compute scp --zone "$ZONE" "$BUNDLE" "$VM:/tmp/disputedesk.tgz"
"${G[@]}" compute scp --zone "$ZONE" deploy/gcp/.env.gcp "$VM:/tmp/disputedesk.env"
rm -f "$BUNDLE"
"${G[@]}" compute ssh "$VM" --zone "$ZONE" --command "RESET=${RESET:-0} bash -s" \
  < deploy/gcp/remote-setup.sh

echo
echo "DisputeDesk is live at https://$HOST (credentials: deploy/gcp/LOGIN.local.txt)"
