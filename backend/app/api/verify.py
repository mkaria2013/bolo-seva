"""GET /api/verify/public-key: the key the verify page checks a QR against.

Verification itself happens in the browser. This endpoint gives out only the
public key; it never receives a code, because a code holds a person's values.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, FastAPI, Request
from pydantic import BaseModel

from app.forms import verify_qr

router = APIRouter(prefix="/verify", tags=["verify"])


class PublicKeyResponse(BaseModel):
    algorithm: str = "Ed25519"
    # The 32 raw key bytes, base64url without padding.
    public_key: str
    key_id: str
    # True when VERIFY_SIGNING_KEY is not set and the public demo key signs.
    demo: bool


def signing_key(app: FastAPI | Any) -> verify_qr.SigningKey:
    """The application's signing key, made once and kept on the app state."""
    key = getattr(app.state, "verify_key", None)
    if key is None:
        secret = getattr(app.state.settings, "verify_signing_key", None)
        encoded = secret.get_secret_value() if secret is not None else None
        key = verify_qr.load_key(encoded)
        app.state.verify_key = key
    return key


@router.get("/public-key", response_model=PublicKeyResponse)
def public_key(request: Request) -> PublicKeyResponse:
    key = signing_key(request.app)
    return PublicKeyResponse(public_key=key.public_b64, key_id=key.key_id, demo=key.demo)
