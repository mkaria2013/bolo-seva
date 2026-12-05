"""Email over SMTP, with the standard library alone.

One message: a short body in the customer's language and the PDF attached.
The body says how to open the file; it never carries the password.
"""

from __future__ import annotations

import logging
import smtplib
import socket
import ssl
from collections.abc import Callable
from email.message import EmailMessage
from email.utils import formataddr
from typing import Any

from app.providers.notify_base import SendResult, failed

log = logging.getLogger(__name__)

# (host, port, timeout) -> an object with the smtplib.SMTP methods. A test replaces it.
Connect = Callable[[str, int, float, str], Any]


def _connect(host: str, port: int, timeout: float, security: str) -> Any:
    if security == "ssl":
        return smtplib.SMTP_SSL(host, port, timeout=timeout, context=ssl.create_default_context())
    server = smtplib.SMTP(host, port, timeout=timeout)
    if security == "starttls":
        server.starttls(context=ssl.create_default_context())
    return server


class SmtpEmail:
    name = "smtp"

    def __init__(
        self,
        host: str | None,
        port: int,
        user: str | None,
        password: str | None,
        sender: str | None,
        *,
        sender_name: str = "Bolo Seva",
        security: str = "starttls",
        timeout: float = 25.0,
        connect: Connect = _connect,
    ) -> None:
        self._host = host
        self._port = port
        self._user = user
        self._password = password
        self._sender = sender
        self._sender_name = sender_name
        self._security = security
        self._timeout = timeout
        self._connect = connect

    def ready(self) -> bool:
        return bool(self._host and self._sender)

    def send_pdf(self, to: str, subject: str, body: str, pdf: bytes, filename: str) -> SendResult:
        if not self.ready():
            return failed(self.name, "auth_failed")
        message = EmailMessage()
        message["From"] = formataddr((self._sender_name, self._sender or ""))
        message["To"] = to
        message["Subject"] = subject
        message.set_content(body, charset="utf-8")
        message.add_attachment(pdf, maintype="application", subtype="pdf", filename=filename)
        try:
            server = self._connect(self._host or "", self._port, self._timeout, self._security)
            try:
                if self._user and self._password:
                    server.login(self._user, self._password)
                refused = server.send_message(message)
            finally:
                try:
                    server.quit()
                except (smtplib.SMTPException, OSError):
                    pass
        except smtplib.SMTPAuthenticationError:
            return failed(self.name, "auth_failed")
        except smtplib.SMTPRecipientsRefused:
            return failed(self.name, "bad_address")
        except smtplib.SMTPResponseException as exc:
            log.info("SMTP refused a message: code %s.", exc.smtp_code)
            if exc.smtp_code == 552:
                return failed(self.name, "too_large")
            return failed(self.name, "unknown", retryable=400 <= exc.smtp_code < 500)
        except (smtplib.SMTPException, socket.timeout, OSError) as exc:
            log.info("SMTP send failed: %s", type(exc).__name__)
            return failed(self.name, "network", retryable=True)
        if refused:
            return failed(self.name, "bad_address")
        return SendResult(ok=True, provider=self.name, message_id=message.get("Message-ID"))
