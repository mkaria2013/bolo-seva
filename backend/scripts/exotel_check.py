"""Ask the Exotel account what it has, so the dashboard does not have to be hunted through.

Setting up the phone number needs two values out of the Exotel dashboard, and
the menus differ between accounts and regions. This asks the account itself:

    python backend/scripts/exotel_check.py

It reads ``.env``, proves the API key and token are accepted, lists the
ExoPhone numbers on the account, and prints the ``EXOTEL_CALLER_ID`` line to
put back in ``.env``. It reads only; it places no call and spends no credit.

The App id (``EXOTEL_APP_ID``) is not here, because Exotel publishes no API
for App Bazaar. It is the number in the address bar while the App is open for
editing. Incoming calls do not need it: it is used only to call somebody back
after a missed call.

Endpoints, confirmed against Exotel's documentation (6 December 2026):

* ``GET /v1/Accounts/{sid}/IncomingPhoneNumbers.json`` lists the numbers. The
  documented path is ``/v2_beta/Accounts/{sid}/IncomingPhoneNumbers``, but the
  boloseva2 trial account answers 404 there and 200 on the v1 path, so v1 is
  asked first and v2_beta only if v1 is not there.
  https://developer.exotel.com/docs/exophones/api-reference/list-numbers
* ``GET /v1/Accounts/{sid}/Balance.json`` is the credit left, which a trial
  account runs out of quickly. Failure here is not an error: some accounts do
  not expose it.
* Basic authentication, API key as the user and API token as the password.
  https://developer.exotel.com/docs/voice-api/getting-started/authentication

Standard library and the application's own settings only.
"""

from __future__ import annotations

import base64
import json
import pathlib
import sys
import urllib.error
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from app.config import Settings  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
TIMEOUT = 20


def load_dotenv(path: pathlib.Path) -> None:
    """Put a .env file into the environment, without overwriting what is set."""
    if not path.is_file():
        return
    import os

    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip("'\"")
        if key and value and key not in os.environ:
            os.environ[key] = value


def call(host: str, path: str, key: str, token: str) -> tuple[int, object]:
    """One GET to Exotel. Gives back the status and the parsed body."""
    request = urllib.request.Request(f"https://{host}{path}", method="GET")
    pair = base64.b64encode(f"{key}:{token}".encode()).decode()
    request.add_header("Authorization", f"Basic {pair}")
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            raw = response.read().decode("utf-8", "replace")
            return response.status, (json.loads(raw) if raw.strip() else None)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        try:
            return exc.code, json.loads(raw)
        except json.JSONDecodeError:
            return exc.code, raw
    except urllib.error.URLError as exc:
        print(f"\nCannot reach {host}: {exc.reason}", file=sys.stderr)
        return 0, None


def tidy(entry: dict) -> dict:
    """One number in the same shape whichever path answered.

    v2_beta says ``phone_number`` and carries ``capabilities``; v1 says
    ``PhoneNumber`` and carries neither. Reading only v2_beta's spelling made
    a number that was plainly there look like no number at all.
    """
    number = entry.get("phone_number") or entry.get("PhoneNumber") or ""
    name = entry.get("friendly_name") or entry.get("FriendlyName") or ""
    can = entry.get("capabilities")
    # v1 does not say. A number that answers at all answers voice, so the
    # absence of the field is not taken for the absence of the capability.
    voice = can.get("voice", True) if isinstance(can, dict) else True
    flow = entry.get("voice_url") or entry.get("VoiceUrl") or ""
    return {"number": str(number), "name": str(name), "voice": bool(voice), "flow": str(flow)}


def numbers_from(body: object) -> list[dict]:
    """The number entries out of an answer, whatever shape the account returns."""
    if not isinstance(body, dict):
        return []
    for key in ("incoming_phone_numbers", "IncomingPhoneNumbers", "IncomingPhoneNumber"):
        found = body.get(key)
        if isinstance(found, list):
            return [tidy(e) for e in found if isinstance(e, dict)]
        if isinstance(found, dict):  # v1 answers a single number as an object
            return [tidy(found)]
    # Some accounts wrap it once more.
    response = body.get("response")
    if isinstance(response, dict):
        return numbers_from(response)
    return []


def app_id_from(flow_url: str) -> str:
    """The App id at the end of ``.../exoml/start_voice/1412899``."""
    tail = flow_url.rstrip("/").rsplit("/", 1)[-1]
    return tail if tail.isdigit() else ""


def empty_answer(body: object) -> bool:
    """True when the account answered "no numbers" rather than failing.

    The v1 path says so with HTTP 200 and a RestException that is not an
    exception: ``{"RestException": {"Status": 200, "Message": "No matching
    results"}}``. Read as an error, that becomes "the account was not found",
    which sends somebody looking for a problem with their key instead of
    asking Exotel for a number.
    """
    if not isinstance(body, dict):
        return False
    rest = body.get("RestException")
    return isinstance(rest, dict) and str(rest.get("Status")) == "200"


def main() -> int:
    load_dotenv(ROOT / ".env")
    settings = Settings.from_env()

    sid = settings.exotel_account_sid
    key = settings.exotel_api_key
    token = settings.exotel_api_token.get_secret_value() if settings.exotel_api_token else None
    host = settings.exotel_api_host

    print(f"Account   {sid or 'NOT SET'}")
    print(f"Host      {host}")
    print(f"API key   {'set' if key else 'NOT SET'}")
    print(f"API token {'set' if token else 'NOT SET'}\n")

    missing = [
        name
        for name, value in (
            ("EXOTEL_ACCOUNT_SID", sid),
            ("EXOTEL_API_KEY", key),
            ("EXOTEL_API_TOKEN", token),
        )
        if not value
    ]
    if missing:
        print("Cannot ask the account yet. Put these in .env first:")
        for name in missing:
            print(f"  - {name}")
        print("\nThey are at my.exotel.com > API Credentials. See docs/phone-setup.md.")
        return 1

    assert sid and key and token
    # v1 first: it is what the trial account answers on. v2_beta is the
    # documented path and may be the only one on other accounts.
    status, body = call(host, f"/v1/Accounts/{sid}/IncomingPhoneNumbers.json", key, token)
    if status == 404:
        status, body = call(host, f"/v2_beta/Accounts/{sid}/IncomingPhoneNumbers", key, token)

    if status == 0:
        return 1
    if status in (401, 403):
        print("The account refused the key and token.")
        print("\n  - Check they are copied whole, with no space at either end.")
        print("  - The token is behind the eye icon; the key is the longer value shown.")
        print(f"  - EXOTEL_API_HOST must match the account region. It is {host} now:")
        print("    api.exotel.com for Singapore, api.in.exotel.com for Mumbai.")
        return 1
    if status == 404:
        print(f"The account {sid!r} was not found on {host}.")
        print("The SID and the region must agree. See the note above about the host.")
        return 1
    if status != 200:
        print(f"The account answered HTTP {status}:")
        print(json.dumps(body, indent=2)[:800] if body else "(no body)")
        return 1

    found = [] if empty_answer(body) else numbers_from(body)
    if not found:
        print("The account has no ExoPhone number yet.")
        print("\nA number is what somebody dials, so nothing can be demonstrated")
        print("without one. Ask Exotel for one: a trial account does not always")
        print("include it, and the Voicebot applet this needs is not switched on")
        print("for every account either. Write to hello@exotel.in, or use the")
        print("chat in the dashboard, and ask for both:")
        print("\n  - an ExoPhone number on the account")
        print("  - the Voicebot applet enabled in App Bazaar")
        return 1

    print(f"{len(found)} ExoPhone number(s) on this account:\n")
    for entry in found:
        flow = app_id_from(entry["flow"])
        attached = f"flow {flow}" if flow else "no flow attached"
        print(f"  {entry['number'] or '?'}   {'voice' if entry['voice'] else 'no voice'}   {attached}")

    speaking = [e for e in found if e["voice"]]
    if not speaking:
        print("\nNone of them takes calls. An SMS-only number cannot be dialled.")
        return 1

    chosen = speaking[0]
    print("\nPut these in .env:\n")
    print(f"  EXOTEL_CALLER_ID={chosen['number'].lstrip('+')}")
    app_id = app_id_from(chosen["flow"])
    if app_id:
        print(f"  EXOTEL_APP_ID={app_id}")
        print("\nThat flow is already on the number. Open it and make sure its first")
        print("step is a Voicebot applet holding this application's answer address:")
        print(f"  https://my.exotel.com/{sid}/flow-builder/{app_id}")
    else:
        print("\nThe number has no call flow yet. Make one in App Bazaar with a")
        print("Voicebot applet as its first step, and put its id in EXOTEL_APP_ID.")
    print("\ndocs/phone-setup.md has the answer address and the rest of it.")

    status, body = call(host, f"/v1/Accounts/{sid}/Balance.json", key, token)
    if status == 200 and isinstance(body, dict):
        balance = body.get("Balance") if "Balance" in body else body
        print(f"\nCredit left: {json.dumps(balance)[:200]}")
        print("A call costs credit every minute. Test deliberately.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
