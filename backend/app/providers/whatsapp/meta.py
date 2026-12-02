"""WhatsApp through Meta's Cloud API: the official way to send.

Two calls: upload the PDF as media, then send a document message that points
at it. With ``META_WA_TEMPLATE_NAME`` the message is an approved template with
the document as its header; a business may write first only with a template.
Without it a plain document is sent, which Meta accepts only inside the 24
hours after the customer last wrote.

Only the standard library. The response is read for its error code and its
message id; a body is never logged.

Not verified against Meta's servers from this repository: the tests use a
fake transport. Check ``META_WA_API_VERSION`` against Meta's current Graph
API version when you connect a real number.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
import uuid
from collections.abc import Callable
from typing import Any

from app.providers.notify_base import SendCode, SendResult, failed

log = logging.getLogger(__name__)

GRAPH = "https://graph.facebook.com"

# Meta's error codes, grouped by what the customer can do about them.
_CODES: dict[int, tuple[SendCode, bool]] = {
    131026: ("not_on_whatsapp", False),
    131047: ("outside_window", False),
    132000: ("template_missing", False),
    132001: ("template_missing", False),
    190: ("auth_failed", False),
    10: ("auth_failed", False),
    200: ("auth_failed", False),
    130429: ("rate_limited", True),
    131056: ("rate_limited", True),
    80007: ("rate_limited", True),
    131053: ("too_large", False),
    100: ("bad_address", False),
}

# (url, headers, body) -> (status, parsed JSON). A test replaces it.
Transport = Callable[[str, dict[str, str], bytes, float], tuple[int, dict[str, Any]]]


def _http(url: str, headers: dict[str, str], body: bytes, timeout: float) -> tuple[int, dict[str, Any]]:
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed https host
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read() or b"{}")
        except (ValueError, OSError):
            return exc.code, {}


def _multipart(fields: dict[str, str], filename: str, data: bytes, mime: str) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    parts: list[bytes] = []
    for name, value in fields.items():
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
        )
    parts.append(
        (
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
            f"Content-Type: {mime}\r\n\r\n"
        ).encode()
        + data
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


class MetaWhatsApp:
    name = "meta"

    def __init__(
        self,
        token: str | None,
        phone_number_id: str | None,
        *,
        api_version: str = "v21.0",
        template_name: str | None = None,
        timeout: float = 25.0,
        transport: Transport = _http,
    ) -> None:
        self._token = token
        self._phone_id = phone_number_id
        self._version = api_version
        self._template = template_name
        self._timeout = timeout
        self._transport = transport

    def ready(self) -> bool:
        return bool(self._token and self._phone_id)

    def _post(self, path: str, headers: dict[str, str], body: bytes) -> SendResult | dict[str, Any]:
        """One Graph call. A failure comes back as a ``SendResult``; success as the JSON."""
        url = f"{GRAPH}/{self._version}/{self._phone_id}/{path}"
        headers = {"Authorization": f"Bearer {self._token}", **headers}
        try:
            status, payload = self._transport(url, headers, body, self._timeout)
        except (OSError, TimeoutError, ValueError) as exc:
            log.info("Meta call failed: %s", type(exc).__name__)
            return failed(self.name, "network", retryable=True)
        if 200 <= status < 300 and "error" not in payload:
            return payload
        code = (payload.get("error") or {}).get("code")
        mapped, retry = _CODES.get(code if isinstance(code, int) else -1, ("unknown", status >= 500))
        log.info("Meta refused a send: status %s, code %s.", status, code)
        return failed(self.name, mapped, retryable=retry)

    def _send(self, message: dict[str, Any]) -> SendResult:
        body = json.dumps({"messaging_product": "whatsapp", **message}).encode()
        out = self._post("messages", {"Content-Type": "application/json"}, body)
        if isinstance(out, SendResult):
            return out
        messages = out.get("messages") or [{}]
        return SendResult(ok=True, provider=self.name, message_id=messages[0].get("id"))

    def send_document(self, to: str, pdf: bytes, filename: str, caption: str, language: str) -> SendResult:
        if not self.ready():
            return failed(self.name, "auth_failed")
        body, content_type = _multipart(
            {"messaging_product": "whatsapp", "type": "application/pdf"}, filename, pdf, "application/pdf"
        )
        uploaded = self._post("media", {"Content-Type": content_type}, body)
        if isinstance(uploaded, SendResult):
            return uploaded
        media_id = uploaded.get("id")
        if not media_id:
            return failed(self.name, "unknown")
        document = {"id": media_id, "filename": filename}
        if self._template:
            return self._send(
                {
                    "to": to,
                    "type": "template",
                    "template": {
                        "name": self._template,
                        "language": {"code": language.split("-")[0]},
                        "components": [
                            {"type": "header", "parameters": [{"type": "document", "document": document}]}
                        ],
                    },
                }
            )
        return self._send({"to": to, "type": "document", "document": {**document, "caption": caption}})

    def send_text(self, to: str, text: str) -> SendResult:
        if not self.ready():
            return failed(self.name, "auth_failed")
        return self._send({"to": to, "type": "text", "text": {"body": text}})

    def fetch_media(self, media_id: str, max_bytes: int = 2 * 1024 * 1024) -> bytes | None:
        """Download a voice note the customer sent. None when it cannot be had or is too large.

        Two steps, as Meta requires: ask for the media's address, then fetch it
        with the same token. The address is Meta's own; anything else is refused.
        """
        if not self.ready() or not media_id.isalnum():
            return None
        headers = {"Authorization": f"Bearer {self._token}"}
        try:
            info = json.loads(self._fetch(f"{GRAPH}/{self._version}/{media_id}", headers, self._timeout, 64 * 1024))
            url = str(info.get("url") or "")
            if not url.startswith("https://") or ".fbsbx.com/" not in url and ".facebook.com/" not in url:
                return None
            data = self._fetch(url, headers, self._timeout, max_bytes + 1)
        except (OSError, TimeoutError, ValueError) as exc:
            log.info("Meta media not fetched: %s", type(exc).__name__)
            return None
        return data if len(data) <= max_bytes else None

    @staticmethod
    def _fetch(url: str, headers: dict[str, str], timeout: float, limit: int) -> bytes:
        request = urllib.request.Request(url, headers=headers, method="GET")
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - https, host checked by the caller
            return response.read(limit)
