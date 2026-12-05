"""WhatsApp through an Evolution API server.

Evolution drives an ordinary WhatsApp account. It is **not** an official
channel: WhatsApp may block the number, and a 2xx answer means the server took
the message, not that the phone received it. Use it for a demo; use Meta's
Cloud API (``meta.py``) for real customers.

Endpoints, as Evolution API v2 documents them:

* ``POST {url}/message/sendMedia/{instance}``  JSON, the file in base64
* ``POST {url}/message/sendText/{instance}``

Not verified against a running Evolution server from this repository: the
tests use a fake transport. Check the paths against the version you deploy.
"""

from __future__ import annotations

import base64
import json
import logging
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

from app.providers.notify_base import SendResult, failed

log = logging.getLogger(__name__)

Transport = Callable[[str, dict[str, str], bytes, float], tuple[int, dict[str, Any]]]


def _http(url: str, headers: dict[str, str], body: bytes, timeout: float) -> tuple[int, dict[str, Any]]:
    if not url.lower().startswith(("https://", "http://")):
        raise ValueError("the Evolution URL must be http or https")
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - scheme checked above
            parsed = json.loads(response.read() or b"{}")
            return response.status, parsed if isinstance(parsed, dict) else {}
    except urllib.error.HTTPError as exc:
        return exc.code, {}


class EvolutionWhatsApp:
    name = "evolution"

    def __init__(
        self,
        url: str | None,
        api_key: str | None,
        instance: str | None,
        *,
        timeout: float = 25.0,
        transport: Transport = _http,
    ) -> None:
        self._url = (url or "").rstrip("/")
        self._key = api_key
        self._instance = instance
        self._timeout = timeout
        self._transport = transport

    def ready(self) -> bool:
        return bool(self._url and self._key and self._instance)

    def _post(self, path: str, payload: dict[str, Any]) -> SendResult:
        if not self.ready():
            return failed(self.name, "auth_failed")
        url = f"{self._url}/message/{path}/{self._instance}"
        headers = {"apikey": self._key or "", "Content-Type": "application/json"}
        try:
            status, body = self._transport(url, headers, json.dumps(payload).encode(), self._timeout)
        except (OSError, TimeoutError, ValueError) as exc:
            log.info("Evolution call failed: %s", type(exc).__name__)
            return failed(self.name, "network", retryable=True)
        if 200 <= status < 300:
            key = body.get("key") if isinstance(body.get("key"), dict) else {}
            return SendResult(ok=True, provider=self.name, message_id=key.get("id"))
        log.info("Evolution refused a send: status %s.", status)
        if status in (401, 403):
            return failed(self.name, "auth_failed")
        if status == 429:
            return failed(self.name, "rate_limited", retryable=True)
        if status == 413:
            return failed(self.name, "too_large")
        if status == 400:
            return failed(self.name, "not_on_whatsapp")  # Evolution answers 400 for a number it cannot reach.
        return failed(self.name, "unknown", retryable=status >= 500)

    def send_document(self, to: str, pdf: bytes, filename: str, caption: str, language: str) -> SendResult:
        return self._post(
            "sendMedia",
            {
                "number": to,
                "mediatype": "document",
                "mimetype": "application/pdf",
                "caption": caption,
                "media": base64.b64encode(pdf).decode("ascii"),
                "fileName": filename,
            },
        )

    def send_text(self, to: str, text: str) -> SendResult:
        return self._post("sendText", {"number": to, "text": text})
