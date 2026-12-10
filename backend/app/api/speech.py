"""Speech over REST for the helper desk: audio in, text out, and text in, audio out.

The desk sends each turn over REST (POST /api/sessions/{id}/turn), so speech
comes the same way. Both endpoints use the provider router: Sarvam first when
its key is set, then OpenAI, then the browser. When only the browser is left
(no key, or every server provider failed), the answer says so and the desk
uses the browser's own speech engine. The application never stops for a
missing key.

Privacy: the audio and the text are never logged and never stored.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile

from app.api.limits import limit
from pydantic import BaseModel, Field

from app.forms.models import ErrorResponse, Language
from app.language.place_speech import for_speech
from app.providers.router import AllProvidersFailed, ClientSideFallback

router = APIRouter(prefix="/speech", tags=["speech"])

# Push-to-talk is short. 16 kHz mono WAV is 32 KB a second, so this is about two minutes.
MAX_AUDIO_BYTES = 4 * 1024 * 1024
MAX_TTS_CHARS = 1500
RESPONSES = {413: {"model": ErrorResponse}, 422: {"model": ErrorResponse}}


class SttResult(BaseModel):
    """`use_browser` true means: no server provider, use the browser speech engine."""

    use_browser: bool = False
    text: str | None = None
    language: str | None = None
    provider: str | None = None
    latency_ms: int | None = None


class TtsRequest(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_TTS_CHARS)
    language: Language


class TtsBrowser(BaseModel):
    use_browser: bool = True


def _router(request: Request):
    return getattr(request.app.state, "providers", None)


@router.post(
    "/stt",
    response_model=SttResult,
    responses=RESPONSES,
    summary="Speech to text",
    # One answer is one call. 40 a minute is far above a real conversation.
    dependencies=[Depends(limit("stt", 40))],
)
async def speech_to_text(
    request: Request,
    file: UploadFile = File(..., description="The recording, 16 kHz mono WAV."),
    language: Language = Form(...),
) -> SttResult:
    audio = await file.read(MAX_AUDIO_BYTES + 1)
    if len(audio) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="The recording is too long. Hold the button for one answer only.")
    if not audio:
        raise HTTPException(status_code=422, detail="The recording is empty.")
    providers = _router(request)
    if providers is None:
        return SttResult(use_browser=True)
    try:
        result = await providers.acall("stt", language.value, lambda p: p.transcribe(audio, language.value))
    except (ClientSideFallback, AllProvidersFailed):
        return SttResult(use_browser=True)
    text, detected, _ = result.value
    return SttResult(text=text, language=detected, provider=result.provider, latency_ms=result.latency_ms)


@router.post(
    "/tts",
    responses={200: {"content": {"audio/wav": {}, "application/json": {}}}, **RESPONSES},
    summary="Text to speech",
    dependencies=[Depends(limit("tts", 40))],
)
async def text_to_speech(request: Request, body: TtsRequest) -> Response:
    providers = _router(request)
    if providers is not None:
        try:
            # Places in capitals in the reader's script: "RAJKOT, GUJARAT" is said "રાજકોટ, ગુજરાત".
            said = for_speech(body.text, body.language.value)
            result = await providers.acall("tts", body.language.value, lambda p: p.synthesize(said, body.language.value))
            audio, mime, _ = result.value
            return Response(
                content=audio,
                media_type=mime,
                headers={"X-Provider": result.provider, "X-Latency-Ms": str(result.latency_ms), "Cache-Control": "no-store"},
            )
        except (ClientSideFallback, AllProvidersFailed):
            pass
    return Response(content=TtsBrowser().model_dump_json(), media_type="application/json")

