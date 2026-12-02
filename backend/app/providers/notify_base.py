"""What every delivery provider gives back, and what it must be able to do.

A provider sends one file to one address. It reports the outcome as a code
the conversation can turn into a spoken sentence ("this number is not on
WhatsApp"), never as a provider's own error text. It never logs an address,
a file name or a message body.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol, runtime_checkable

# Why a send failed. "unknown" is the honest answer when the provider did not say.
SendCode = Literal[
    "not_on_whatsapp",
    "template_missing",
    "outside_window",
    "auth_failed",
    "rate_limited",
    "bad_address",
    "network",
    "too_large",
    "unknown",
]


@dataclass(frozen=True)
class SendResult:
    ok: bool
    provider: str
    message_id: str | None = None
    code: SendCode | None = None
    # True when trying once more may work (a timeout, a rate limit).
    retryable: bool = False


def failed(provider: str, code: SendCode, *, retryable: bool = False) -> SendResult:
    return SendResult(ok=False, provider=provider, code=code, retryable=retryable)


@runtime_checkable
class WhatsAppProvider(Protocol):
    name: str

    def ready(self) -> bool:
        """True when the settings this provider needs are present."""

    def send_document(self, to: str, pdf: bytes, filename: str, caption: str, language: str) -> SendResult:
        """Send a PDF. ``to`` is the number in digits with its country code, no plus sign."""

    def send_text(self, to: str, text: str) -> SendResult:
        """Send a plain message."""


@runtime_checkable
class EmailProvider(Protocol):
    name: str

    def ready(self) -> bool: ...

    def send_pdf(self, to: str, subject: str, body: str, pdf: bytes, filename: str) -> SendResult:
        """Send one email with the PDF attached."""
