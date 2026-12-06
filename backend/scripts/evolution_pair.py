"""Pair a WhatsApp account with the local Evolution server, and print the settings.

Evolution drives an ordinary WhatsApp account. To use it, the account must be
linked to the server once, the same way WhatsApp Web is linked: the server
shows a QR code and somebody scans it with the phone. This script does the
parts a person should not have to do by hand, and leaves the scan to them.

    docker compose -f docker-compose.evolution.yml up -d
    python backend/scripts/evolution_pair.py

It creates the instance if there is none, writes the QR code to a PNG, waits
for the phone to connect, and then prints the three lines to put in ``.env``.
Afterwards, prove a form really arrives:

    python backend/scripts/verify_whatsapp.py --to +91XXXXXXXXXX --send

WARNING, read this before you scan. Evolution is not an official WhatsApp
channel. WhatsApp's terms do not allow it, and the account may be blocked
without notice. Use a spare number. Do not use a personal number, and do not
use a number a real customer depends on.

Settings, all optional:

    EVOLUTION_API_URL     the server (default http://127.0.0.1:8081)
    EVOLUTION_API_KEY     the server's global key (required)
    EVOLUTION_INSTANCE    the instance name (default bolo-seva)

The endpoints are Evolution API v2 (``/instance/create``,
``/instance/connect/{name}``, ``/instance/connectionState/{name}``, the
``apikey`` header). Standard library only.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import pathlib
import re
import sys
import time
import urllib.error
import urllib.request

DEFAULT_URL = "http://127.0.0.1:8081"
DEFAULT_INSTANCE = "bolo-seva"
# "open" is connected. The other states the API reports are "close" and "connecting".
CONNECTED = "open"
WAIT_SECONDS = 180


def call(url: str, key: str, path: str, method: str = "GET", body: dict | None = None) -> tuple[int, object]:
    """One request to the Evolution server. Gives back the status and the parsed body."""
    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = urllib.request.Request(url.rstrip("/") + path, data=data, method=method)
    request.add_header("apikey", key)
    if data is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            raw = response.read().decode("utf-8", "replace")
            return response.status, (json.loads(raw) if raw.strip() else None)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        try:
            return exc.code, json.loads(raw)
        except json.JSONDecodeError:
            return exc.code, raw
    except urllib.error.URLError as exc:
        print(f"\nCannot reach {url}: {exc.reason}", file=sys.stderr)
        print("Is the server up?  docker compose -f docker-compose.evolution.yml ps", file=sys.stderr)
        raise SystemExit(1) from exc


def existing_instance(url: str, key: str, name: str) -> dict | None:
    """The instance with this name, if the server already has it."""
    status, body = call(url, key, "/instance/fetchInstances")
    if status == 401:
        print("\nThe server refused the key. EVOLUTION_API_KEY must be the same value", file=sys.stderr)
        print("the server was started with (AUTHENTICATION_API_KEY).", file=sys.stderr)
        raise SystemExit(1)
    if status != 200 or not isinstance(body, list):
        return None
    for entry in body:
        if not isinstance(entry, dict):
            continue
        # The shape has moved between versions: the name is at the top level or
        # under "instance".
        inner = entry.get("instance") if isinstance(entry.get("instance"), dict) else entry
        if inner.get("instanceName") == name or inner.get("name") == name:
            return inner
    return None


def qr_from(payload: object) -> tuple[str | None, str | None]:
    """The QR code out of a create or connect answer: the PNG data URL, and the pairing text."""
    if not isinstance(payload, dict):
        return None, None
    block = payload.get("qrcode") if isinstance(payload.get("qrcode"), dict) else payload
    if not isinstance(block, dict):
        return None, None
    return block.get("base64"), block.get("code")


def write_png(data_url: str, path: pathlib.Path) -> bool:
    """Save a ``data:image/png;base64,...`` value as a file."""
    _, _, encoded = data_url.partition("base64,")
    if not encoded:
        return False
    try:
        path.write_bytes(base64.b64decode(encoded))
    except (ValueError, OSError):
        return False
    return True


def state_of(url: str, key: str, name: str) -> str:
    status, body = call(url, key, f"/instance/connectionState/{name}")
    if status != 200 or not isinstance(body, dict):
        return "unknown"
    instance = body.get("instance")
    if isinstance(instance, dict):
        return str(instance.get("state") or "unknown")
    return str(body.get("state") or "unknown")


def pairing_code_from(payload: object) -> str | None:
    """The eight-character code to type into WhatsApp, out of a create answer."""
    if not isinstance(payload, dict):
        return None
    block = payload.get("qrcode") if isinstance(payload.get("qrcode"), dict) else payload
    if not isinstance(block, dict):
        return None
    code = block.get("pairingCode")
    return str(code) if code else None


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Link a WhatsApp account to the local Evolution server.",
    )
    parser.add_argument(
        "--number",
        help=(
            "The spare number to link, with its country code. WhatsApp then shows a code to type "
            "on that phone, and nothing has to be scanned. Without it, a QR code is written."
        ),
    )
    args = parser.parse_args()

    url = os.environ.get("EVOLUTION_API_URL", DEFAULT_URL).strip() or DEFAULT_URL
    key = os.environ.get("EVOLUTION_API_KEY", "").strip()
    name = os.environ.get("EVOLUTION_INSTANCE", DEFAULT_INSTANCE).strip() or DEFAULT_INSTANCE

    number = re.sub(r"\D", "", args.number) if args.number else ""
    if args.number and len(number) < 10:
        print(f"'{args.number}' is not a number with a country code, such as +919876543210.", file=sys.stderr)
        return 2

    if not key:
        print("EVOLUTION_API_KEY is not set. It is the value the server was started with.", file=sys.stderr)
        print("\n  export EVOLUTION_API_KEY=<that value>", file=sys.stderr)
        return 2

    print(f"Server    {url}")
    print(f"Instance  {name}\n")

    found = existing_instance(url, key, name)

    # A pairing code is issued when the instance is made, so an unconnected one
    # is removed first. Nothing is lost: it was never linked to an account.
    if number and found is not None and state_of(url, key, name) != CONNECTED:
        print("Removing the unconnected instance, to ask for a pairing code...")
        call(url, key, f"/instance/delete/{name}", method="DELETE")
        # The delete is not immediate. Creating the name again too early is
        # refused with "already in use", so wait until the server lets it go.
        for _ in range(20):
            if existing_instance(url, key, name) is None:
                break
            time.sleep(1)
        else:
            print(f"\nThe server still holds {name!r}. Try again in a moment.", file=sys.stderr)
            return 1
        found = None

    if found is None:
        print(f"Creating the instance {name!r}...")
        body_out: dict[str, object] = {
            "instanceName": name,
            # "WHATSAPP-BAILEYS" is an ordinary WhatsApp account, not the Cloud API.
            "integration": "WHATSAPP-BAILEYS",
            "qrcode": True,
        }
        if number:
            body_out["number"] = number
        status, body = call(url, key, "/instance/create", method="POST", body=body_out)
        if status not in (200, 201):
            print(f"\nThe server would not create it (HTTP {status}):", file=sys.stderr)
            print(json.dumps(body, indent=2)[:1200] if body else "(no body)", file=sys.stderr)
            return 1
        pairing = pairing_code_from(body)
        if number and pairing:
            print(f"\n  Pairing code:  {pairing}\n")
            print(
                f"On the phone with +{number}: WhatsApp > Settings > Linked devices >\n"
                "Link a device > Link with phone number instead, then type that code.\n"
                "It expires in a few minutes."
            )
            return wait_for_link(url, key, name)
        if number:
            print("\nThe server gave no pairing code, so here is a QR code instead.")
        data_url, code = qr_from(body)
    else:
        print("The instance is already there.")
        if state_of(url, key, name) == CONNECTED:
            print("\nIt is already connected to WhatsApp. Nothing to scan.")
            print_settings(url, name)
            return 0
        print("It is not connected. Asking for a new QR code...")
        _, body = call(url, key, f"/instance/connect/{name}")
        data_url, code = qr_from(body)

    if not data_url and not code:
        print("\nThe server gave no QR code. Look at its log:", file=sys.stderr)
        print("  docker compose -f docker-compose.evolution.yml logs --tail 50 evolution-api", file=sys.stderr)
        return 1

    target = pathlib.Path(__file__).resolve().parent.parent.parent / "evolution-qr.png"
    if data_url and write_png(data_url, target):
        print(f"\nQR code written to {target}")
    elif code:
        print(f"\nNo image, but the pairing text is:\n\n  {code}")

    print(
        "\nOn the phone with the spare number: WhatsApp > Settings > Linked devices >\n"
        "Link a device, then scan that image. The code expires in under a minute;\n"
        "run this again for a new one."
    )
    return wait_for_link(url, key, name, spent_qr=target)


def wait_for_link(url: str, key: str, name: str, spent_qr: pathlib.Path | None = None) -> int:
    """Poll until the phone is linked, or give up."""
    print(f"\nWaiting up to {WAIT_SECONDS}s for the phone to connect...")
    deadline = time.monotonic() + WAIT_SECONDS
    last = ""
    while time.monotonic() < deadline:
        state = state_of(url, key, name)
        if state != last:
            print(f"  state: {state}")
            last = state
        if state == CONNECTED:
            print("\nConnected.")
            if spent_qr is not None:
                try:
                    spent_qr.unlink(missing_ok=True)  # spent; do not leave it lying about
                except OSError:
                    pass
            print_settings(url, name)
            return 0
        time.sleep(3)

    print("\nIt did not connect in time. Run this again for a fresh code.")
    return 1


def print_settings(url: str, name: str) -> None:
    print("\nPut these in .env (the key is the one you already have):\n")
    print("  WHATSAPP_PROVIDER=evolution")
    print(f"  EVOLUTION_API_URL={url}")
    print("  EVOLUTION_API_KEY=<the server's key>")
    print(f"  EVOLUTION_INSTANCE={name}")
    print("\nThen prove a form arrives:\n")
    print("  python backend/scripts/verify_whatsapp.py --to +91XXXXXXXXXX --send")


if __name__ == "__main__":
    sys.exit(main())
