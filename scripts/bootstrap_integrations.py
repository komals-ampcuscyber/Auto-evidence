"""
Register GRACE integrations from integrations.local.json (gitignored).

Usage:
  1. Copy integrations.local.json.example to integrations.local.json
  2. Fill in your read-only credentials (never commit this file)
  3. Start GRACE: docker compose up --build
  4. Run: python scripts/bootstrap_integrations.py

Optional: GRACE_API_URL=http://localhost:8000/api/v1
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "integrations.local.json"
API_BASE = os.environ.get("GRACE_API_URL", "http://localhost:8000/api/v1").rstrip("/")


def get_json(path: str) -> dict | list:
    req = urllib.request.Request(f"{API_BASE}{path}", method="GET")
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    if not CONFIG_PATH.exists():
        print(f"Missing {CONFIG_PATH.name} — copy integrations.local.json.example and add credentials.")
        return 1

    payload = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    tenant_id = payload.get("tenant_id", "demo-tenant")
    integrations = payload.get("integrations", [])
    if not integrations:
        print("No integrations defined in integrations.local.json")
        return 1

    print(f"GRACE API: {API_BASE}")
    print(f"Tenant: {tenant_id}")
    print(f"Integrations to register: {len(integrations)}\n")

    try:
        existing = get_json(f"/integrations?tenant_id={tenant_id}")
        existing_providers = {item.get("provider") for item in existing}
    except urllib.error.URLError as exc:
        print(f"Cannot reach API — is docker compose running? ({exc})")
        return 1

    ok = 0
    for entry in integrations:
        name = entry.get("name", entry.get("provider"))
        provider = entry.get("provider")
        if provider in existing_providers:
            print(f"[SKIP] {name} — {provider} already registered for {tenant_id}")
            continue
        body = {
            "tenant_id": tenant_id,
            "provider": entry["provider"],
            "name": name,
            "auth_type": entry.get("auth_type"),
            "credentials": entry["credentials"],
            "config": entry.get("config", {}),
        }
        body = {k: v for k, v in body.items() if v is not None}

        try:
            result = post_json("/integrations", body)
        except urllib.error.URLError as exc:
            print(f"[FAIL] {name}: cannot reach API — is docker compose running? ({exc})")
            continue

        test = result.get("connection_test", {})
        status = test.get("status", "unknown")
        if status == "success":
            ok += 1
            existing_providers.add(provider)
            print(f"[OK]   {name} — {test.get('message', 'connected')}")
            integration_id = result.get("integration", {}).get("integration_id")
            if integration_id and entry.get("trigger_sync", True):
                try:
                    sync = post_json(f"/integrations/{integration_id}/sync", {})
                    print(f"       Sync queued: {sync.get('message', sync)}")
                except urllib.error.HTTPError as exc:
                    print(f"       Sync failed: {exc.read().decode()}")
        else:
            print(f"[FAIL] {name} — {test.get('message') or test.get('error_message')}")
            if test.get("permission_hint"):
                print(f"       Hint: {test['permission_hint']}")

    print(f"\nDone: {ok}/{len(integrations)} connected.")
    return 0 if ok else 1


def post_json(path: str, body: dict) -> dict:
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        f"{API_BASE}{path}",
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read().decode("utf-8"))


if __name__ == "__main__":
    sys.exit(main())
