"""End-to-end proof harness for the secureauth flow against real Amazon.

Usage (interactive, run by a human):
    python -m alexapy_secure.prove enroll [--domain amazon.com]
    python -m alexapy_secure.prove refresh
    python -m alexapy_secure.prove cookies
    python -m alexapy_secure.prove probe
    python -m alexapy_secure.prove deregister

Credentials are stored in ./secureauth-creds.json (0600). This harness is
the "prove it" step from the design doc — it exercises enrollment, token
refresh, cookie re-minting, API probing, and deregistration end to end.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

import aiohttp

from .secureauth import (
    DeviceCredentials,
    EnrollmentFlow,
    TokenManager,
)

DEFAULT_STORE = Path("secureauth-creds.json")

PROBE_PATHS = (
    "/api/users/me",
    "/api/devices-v2/device?cached=false",
    "/api/bluetooth?cached=true",
    "/api/dnd/device-status-list",
)

_USER_AGENT = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 Mobile/15E148"
)


class CredentialStore:
    """Plain-file credential store for the proof harness (0600)."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def save(self, credentials: DeviceCredentials) -> None:
        fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as handle:
            json.dump(credentials.as_dict(), handle, indent=2)

    def load(self) -> DeviceCredentials | None:
        if not self.path.exists():
            return None
        with open(self.path, encoding="utf-8") as handle:
            return DeviceCredentials.from_dict(json.load(handle))


def _require_creds(store: CredentialStore) -> DeviceCredentials:
    creds = store.load()
    if creds is None:
        sys.exit(f"No credentials at {store.path}; run enroll first.")
    return creds


async def cmd_enroll(store: CredentialStore, domain: str) -> None:
    flow = EnrollmentFlow(domain=domain)
    print("1. Open this URL in YOUR browser and log in to Amazon:\n")
    print(flow.oauth_url)
    print(
        "\n2. After login you will land on an error/blank page at"
        " /ap/maplanding — that is expected."
        "\n3. Copy the FULL address-bar URL and paste it here."
        "\n   (The code expires in ~5 minutes.)\n"
    )
    pasted = input("Paste redirect URL: ")
    code = flow.parse_redirect_url(pasted)
    print("Authorization code extracted; exchanging at /auth/register ...")
    async with aiohttp.ClientSession(
        headers={"User-Agent": _USER_AGENT}
    ) as session:
        creds = await flow.async_register(session, code)
    store.save(creds)
    print(
        f"PROOF enroll: OK — refresh_token + mac_dms stored at {store.path}"
        f" (0600); customer_id={creds.customer_id}; serial={creds.serial}."
        "\nYour password and OTP were only ever typed into amazon.com."
    )


async def cmd_refresh(store: CredentialStore) -> None:
    manager = TokenManager(_require_creds(store))
    async with aiohttp.ClientSession(
        headers={"User-Agent": _USER_AGENT}
    ) as session:
        token = await manager.async_refresh_access_token(session)
    print(
        f"PROOF refresh: OK — access token minted ({len(token)} chars),"
        f" expires_at={manager.expires_at:.0f}."
    )


async def cmd_cookies(store: CredentialStore) -> None:
    manager = TokenManager(_require_creds(store))
    async with aiohttp.ClientSession(
        headers={"User-Agent": _USER_AGENT}
    ) as session:
        cookies = await manager.async_exchange_cookies(session)
    for domain, jar in cookies.items():
        print(f"PROOF cookies: OK — {domain}: {sorted(jar)}")


async def cmd_probe(store: CredentialStore) -> None:
    creds = _require_creds(store)
    manager = TokenManager(creds)
    async with aiohttp.ClientSession(
        headers={"User-Agent": _USER_AGENT}
    ) as session:
        cookies = await manager.async_exchange_cookies(session)
        jar = cookies.get(f".{creds.domain}", {})
        base = f"https://alexa.{creds.domain}"
        csrf = jar.get("csrf", "")
        headers = {"csrf": csrf} if csrf else {}
        for path in PROBE_PATHS:
            async with session.get(
                base + path, cookies=jar, headers=headers
            ) as response:
                print(f"PROOF probe: {response.status} {path}")


async def cmd_deregister(store: CredentialStore) -> None:
    manager = TokenManager(_require_creds(store))
    async with aiohttp.ClientSession(
        headers={"User-Agent": _USER_AGENT}
    ) as session:
        await manager.async_refresh_access_token(session)
        ok = await manager.async_deregister(session)
    if ok:
        store.path.unlink(missing_ok=True)
        print("PROOF deregister: OK — device deregistered, local creds deleted.")
    else:
        print("PROOF deregister: FAILED (best-effort; see Amazon device list).")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=["enroll", "refresh", "cookies", "probe", "deregister"],
    )
    parser.add_argument("--domain", default="amazon.com")
    parser.add_argument("--store", default=str(DEFAULT_STORE))
    args = parser.parse_args()
    store = CredentialStore(Path(args.store))
    if args.command == "enroll":
        asyncio.run(cmd_enroll(store, args.domain))
    elif args.command == "refresh":
        asyncio.run(cmd_refresh(store))
    elif args.command == "cookies":
        asyncio.run(cmd_cookies(store))
    elif args.command == "probe":
        asyncio.run(cmd_probe(store))
    elif args.command == "deregister":
        asyncio.run(cmd_deregister(store))


if __name__ == "__main__":
    main()
