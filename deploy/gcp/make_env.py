"""Build deploy/gcp/.env.gcp (the VM's .env) from the local .env, without printing secrets.

API keys and model settings are copied from the local .env. Every password and token is
replaced with a fresh random value (generated once, then reused on redeploys), the site URLs
become the public HTTPS names, and guardrails are forced on. The web-login and site
credentials a human needs are written to deploy/gcp/LOGIN.local.txt (gitignored).
  python3 deploy/gcp/make_env.py <public-host>
"""

import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOCAL_ENV = ROOT / ".env"
GCP_ENV = ROOT / "deploy/gcp/.env.gcp"
LOGIN = ROOT / "deploy/gcp/LOGIN.local.txt"
GENERATED = ("APP_PASSWORD", "APPROVAL_SECRET", "SITE_ADMIN_TOKEN", "SHOPDASH_PASS", "PAYPORT_PASS")


def read_env(path: Path) -> dict[str, str]:
    values = {}
    for line in path.read_text().splitlines() if path.exists() else []:
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            values[key.strip()] = value.split(" #", 1)[0].strip()
    return values


def main(host: str) -> None:
    local, previous = read_env(LOCAL_ENV), read_env(GCP_ENV)
    overrides = {
        key: previous.get(key) or secrets.token_urlsafe(32 if key == "APPROVAL_SECRET" else 18)
        for key in GENERATED
    }
    overrides |= {
        "PUBLIC_HOST": host,
        "SHOPDASH_URL": f"https://shopdash.{host}",
        "PARCELTRACK_URL": f"https://parceltrack.{host}",
        "PAYPORT_URL": f"https://payport.{host}",
        "GUARDRAILS": "on",
        "EVAL_MODE": "0",
    }
    lines = [f"{k}={v}" for k, v in local.items() if k not in overrides]
    lines += [f"{k}={v}" for k, v in overrides.items()]
    GCP_ENV.write_text("\n".join(lines) + "\n")
    GCP_ENV.chmod(0o600)
    LOGIN.write_text(
        f"DisputeDesk web app:  https://{host}\n"
        f"  password: {overrides['APP_PASSWORD']}\n\n"
        f"ShopDash (store admin):   https://shopdash.{host}\n"
        f"  user: {local.get('SHOPDASH_USER', 'merchant@demo.shop')}\n"
        f"  password: {overrides['SHOPDASH_PASS']}\n\n"
        f"PayPort (processor):      https://payport.{host}\n"
        f"  user: {local.get('PAYPORT_USER', 'merchant@demo.shop')}\n"
        f"  password: {overrides['PAYPORT_PASS']}\n\n"
        f"ParcelTrack (carrier, no login): https://parceltrack.{host}\n"
    )
    LOGIN.chmod(0o600)
    print(f"wrote {GCP_ENV.relative_to(ROOT)} and {LOGIN.relative_to(ROOT)} (values not shown)")


if __name__ == "__main__":
    main(sys.argv[1])
