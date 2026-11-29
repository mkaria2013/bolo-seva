"""The result type that every validator returns."""

from __future__ import annotations

from pydantic import BaseModel

from app.forms.models import FieldValue


class ValidationResult(BaseModel):
    """``ok`` with a canonical ``value``, or not ``ok`` with an ``error`` code.

    The error code is a key in ``app/agent/strings.py``. The agent turns it into
    a specific hint in the session language. A ``warning`` does not block the
    value, but the agent says it with the confirmation.
    """

    ok: bool
    value: FieldValue = None
    error: str | None = None
    warning: str | None = None

    @classmethod
    def good(cls, value: FieldValue, warning: str | None = None) -> ValidationResult:
        return cls(ok=True, value=value, warning=warning)

    @classmethod
    def bad(cls, error: str) -> ValidationResult:
        return cls(ok=False, error=error)
