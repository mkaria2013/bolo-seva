"""Prove that a real WhatsApp number receives a real PDF.

Every WhatsApp test in this repository uses a fake transport, so the code is
tested but the integration is not. Nobody has sent a form through a real
number. This script closes that gap: it uses the application's own provider,
built from the application's own settings, and sends one PDF to one number
you name.

    python scripts/verify_whatsapp.py --to +919876543210              # preflight only
    python scripts/verify_whatsapp.py --to +919876543210 --send       # really send
    python scripts/verify_whatsapp.py --to +919876543210 --send --pdf out/form.pdf
    python scripts/verify_whatsapp.py --to +919876543210 --send --protect

It sends nothing until you pass ``--send``, and then it asks you to type the
last four digits of the number, because a message to the wrong person cannot
be taken back.

What a pass proves: the token is accepted, the media upload works, the
document message is accepted, and the Graph API version in the settings is
one Meta still serves. What it does not prove: that a customer's own form is
correct, or that delivery inside the conversation works (``Notifier.send``
builds the PDF from a session; this script does not need a session).

Settings come from the environment, and from a ``.env`` file beside this
repository if there is one. A value is never printed: the report names the
settings that are present, not what they hold.

Standard library and the application's own code only. Run it from the
``backend`` directory.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import pathlib
import secrets
import sys

# The application's own code, so this script tests what really runs.
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from app.config import Settings  # noqa: E402
from app.language.mobile import to_e164_digits  # noqa: E402
from app.notify.service import mask_mobile, whatsapp_from  # noqa: E402

# What each failure code means, and what to do about it. The provider gives the
# code; the sentence is for the person reading the report.
ADVICE: dict[str, str] = {
    "not_on_whatsapp": "The number has no WhatsApp account. Check the digits and the country code.",
    "template_missing": (
        "META_WA_TEMPLATE_NAME names a template Meta does not have, or the template has no "
        "document header. Approve one in the WhatsApp Manager, or clear the setting and send "
        "inside the 24-hour window instead."
    ),
    "outside_window": (
        "Meta accepts a plain document only within 24 hours of the customer's last message to "
        "you. Write to the test number from that phone first, then run this again; or set "
        "META_WA_TEMPLATE_NAME to an approved template."
    ),
    "auth_failed": (
        "Meta refused the token. A Cloud API test token expires in 24 hours: make a new one, or "
        "use a permanent system-user token. Check META_WA_PHONE_NUMBER_ID is the number's id, "
        "not the number."
    ),
    "rate_limited": "Meta is throttling this number. Wait, then run it again.",
    "too_large": "The PDF is larger than WhatsApp accepts (100 MB for a document, less in practice).",
    "bad_address": "The provider would not take the number in this form.",
    "unknown": "The provider failed and did not say why. Turn on logging and look at the response.",
}

# "network" needs different advice for each provider, so it is not in ADVICE.
NETWORK_ADVICE: dict[str, str] = {
    "meta": (
        "The request did not reach Meta. Check the network. A 404 here often means the Graph API "
        "version no longer exists: set META_WA_API_VERSION to Meta's current one."
    ),
    "evolution": (
        "The request did not reach the Evolution server. Check EVOLUTION_API_URL, and that the "
        "server is running and its instance is connected to WhatsApp."
    ),
}


def load_dotenv(path: pathlib.Path) -> int:
    """Put a .env file into the environment, without overwriting what is set.

    The application never reads .env itself (docker compose passes it in), so a
    script run by hand has to do it. Only ``KEY=value`` lines are read.
    """
    if not path.is_file():
        return 0
    added = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip("'\"")
        if key and value and key not in os.environ:
            os.environ[key] = value
            added += 1
    return added


def test_pdf() -> bytes:
    """A one-page PDF that says what it is, so the person who gets it is not alarmed."""
    import io

    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4
    c.setTitle("Bolo Seva delivery test")
    c.setFont("Helvetica-Bold", 18)
    c.drawString(60, height - 90, "Bolo Seva: delivery test")
    c.setFont("Helvetica", 11)
    lines = [
        "This page is a test of the WhatsApp delivery path.",
        "It is not a bank form. It holds nobody's details.",
        "",
        f"Sent on {dt.datetime.now().strftime('%d %B %Y at %H:%M')}.",
        "",
        "If you received this, the integration works:",
        "the token was accepted, the file was uploaded, and",
        "the document message was delivered.",
    ]
    y = height - 130
    for line in lines:
        c.drawString(60, y, line)
        y -= 18
    c.showPage()
    c.save()
    return buffer.getvalue()


def preflight(settings: Settings, digits: str, pdf_size: int, protect: bool) -> list[str]:
    """Report the settings, and give back the reasons a send cannot be tried."""
    blockers: list[str] = []
    provider_name = settings.whatsapp_provider

    print("Settings")
    print(f"  WHATSAPP_PROVIDER        {provider_name}")
    if provider_name == "mock":
        blockers.append(
            "WHATSAPP_PROVIDER is 'mock', so nothing is ever sent. Set it to 'meta' or 'evolution'."
        )
    elif provider_name == "meta":
        print(f"  META_WA_TOKEN            {'set' if settings.meta_wa_token else 'NOT SET'}")
        print(f"  META_WA_PHONE_NUMBER_ID  {'set' if settings.meta_wa_phone_number_id else 'NOT SET'}")
        print(f"  META_WA_API_VERSION      {settings.meta_wa_api_version}")
        template = settings.meta_wa_template_name
        print(f"  META_WA_TEMPLATE_NAME    {template or 'not set (a plain document)'}")
        if not settings.meta_wa_token:
            blockers.append("META_WA_TOKEN is not set.")
        if not settings.meta_wa_phone_number_id:
            blockers.append("META_WA_PHONE_NUMBER_ID is not set.")
        if not template:
            print(
                "\n  Note: with no template, Meta accepts this only within 24 hours of the\n"
                "  customer's last message to you. Write to this number from that phone\n"
                "  first if the send is refused as 'outside_window'."
            )
    elif provider_name == "evolution":
        print(f"  EVOLUTION_API_URL        {settings.evolution_api_url or 'NOT SET'}")
        print(f"  EVOLUTION_API_KEY        {'set' if settings.evolution_api_key else 'NOT SET'}")
        print(f"  EVOLUTION_INSTANCE       {settings.evolution_instance or 'NOT SET'}")
        for value, name in (
            (settings.evolution_api_url, "EVOLUTION_API_URL"),
            (settings.evolution_api_key, "EVOLUTION_API_KEY"),
            (settings.evolution_instance, "EVOLUTION_INSTANCE"),
        ):
            if not value:
                blockers.append(f"{name} is not set.")
        print("\n  Note: Evolution is unofficial. A 2xx means the server took the message,")
        print("  not that the phone showed it. Look at the phone to be sure.")
    else:
        blockers.append(f"WHATSAPP_PROVIDER is {provider_name!r}, which is not 'meta' or 'evolution'.")

    print("\nThe send")
    print(f"  To                       +{digits}  ({mask_mobile(digits)})")
    if pdf_size:
        print(f"  PDF                      {pdf_size:,} bytes")
        print(f"  Password on the PDF      {'yes' if protect else 'no'}")
    else:
        print("  PDF                      none: a plain message (--text-only)")
    return blockers


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Send one PDF to one WhatsApp number, to prove the integration works.",
    )
    parser.add_argument("--to", required=True, help="The number to send to, with its country code.")
    parser.add_argument("--send", action="store_true", help="Really send. Without this, only the preflight runs.")
    parser.add_argument("--pdf", type=pathlib.Path, help="A PDF to send. Without it, a test page is made.")
    parser.add_argument("--protect", action="store_true", help="Put a password on the PDF, as delivery does.")
    parser.add_argument("--text-only", action="store_true", help="Send a message with no file, to test the token alone.")
    parser.add_argument("--yes", action="store_true", help="Do not ask for the last four digits.")
    args = parser.parse_args()

    added = load_dotenv(pathlib.Path(__file__).resolve().parent.parent.parent / ".env")
    if added:
        print(f"Read {added} setting(s) from .env\n")

    settings = Settings.from_env()

    digits = to_e164_digits(args.to, settings.default_country_code)
    if digits is None:
        print(f"'{args.to}' is not a mobile number this application will accept.", file=sys.stderr)
        return 2

    if args.text_only:
        pdf, filename = b"", ""
    elif args.pdf:
        if not args.pdf.is_file():
            print(f"No such file: {args.pdf}", file=sys.stderr)
            return 2
        pdf, filename = args.pdf.read_bytes(), args.pdf.name
    else:
        pdf, filename = test_pdf(), "bolo-seva-delivery-test.pdf"

    password = ""
    if args.protect and not args.text_only:
        from app.forms.protect import protect as protect_pdf

        password = secrets.token_hex(3)  # six characters, enough for a test
        pdf = protect_pdf(pdf, password)

    blockers = preflight(settings, digits, len(pdf), bool(password))
    if blockers:
        print("\nCannot send:")
        for b in blockers:
            print(f"  - {b}")
        print("\nSee docs/whatsapp-setup.md.")
        return 1

    if not args.send:
        print("\nPreflight only. Add --send to really send.")
        return 0

    if not args.yes:
        want = digits[-4:]
        print(f"\nThis sends a real WhatsApp message to +{digits}.")
        got = input("Type the last four digits of that number to go on, or anything else to stop: ").strip()
        if got != want:
            print("Stopped. Nothing was sent.")
            return 1

    provider = whatsapp_from(settings)
    if provider is None or not provider.ready():
        print("\nThe provider says it is not ready. Check the settings above.", file=sys.stderr)
        return 1

    print(f"\nSending through {provider.name}...")
    if args.text_only:
        result = provider.send_text(digits, "Bolo Seva: a test message. Nothing is being asked of you.")
    else:
        result = provider.send_document(
            digits,
            pdf,
            filename,
            "Bolo Seva: a test of the delivery path. This is not a bank form.",
            settings.primary_language,
        )

    print()
    if result.ok:
        print(f"SENT. provider={result.provider} message_id={result.message_id}")
        if password:
            print(f"The PDF password is: {password}")
        print("\nLook at the phone. A message id means the service took it, not that it was shown.")
        return 0

    print(f"FAILED. provider={result.provider} code={result.code} retryable={result.retryable}")
    if result.code == "network":
        advice = NETWORK_ADVICE.get(settings.whatsapp_provider, ADVICE["unknown"])
    else:
        advice = ADVICE.get(result.code or "unknown", ADVICE["unknown"])
    print(f"\n{advice}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
