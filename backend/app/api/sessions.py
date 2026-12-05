"""Session endpoints (section 5.3). Owner: the conversation engine.

    POST /api/sessions                 -> SessionCreated (the id and the opening line)
    GET  /api/sessions/{id}            -> SessionView (masked values)
    POST /api/sessions/{id}/turn       -> TurnResponse (one agent turn from typed text)
    POST /api/sessions/{id}/language   -> SessionView (the user tapped the language badge)
"""

from __future__ import annotations

from fastapi import APIRouter, Body, HTTPException, Request, Response

from app.agent.orchestrator import ConversationEngine, SessionNotFound
from app.forms.models import (
    CreateSessionRequest,
    ErrorResponse,
    SessionCreated,
    SessionView,
    SetLanguageRequest,
    TurnRequest,
    TurnResponse,
)

router = APIRouter(prefix="/sessions", tags=["sessions"])

NOT_FOUND = {404: {"model": ErrorResponse, "description": "No session has this id."}}


def _engine(request: Request) -> ConversationEngine:
    return request.app.state.engine


def _not_found(session_id: str) -> HTTPException:
    return HTTPException(status_code=404, detail=f"No session {session_id!r}.")


@router.post("", response_model=SessionCreated, status_code=201, responses=NOT_FOUND)
def create_session(
    request: Request, body: CreateSessionRequest | None = Body(default=None)
) -> SessionCreated:
    body = body or CreateSessionRequest()
    try:
        s = _engine(request).create_session(body.form_id, body.service_id, body.language)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc.args[0])) from exc
    return SessionCreated(
        session_id=s.session_id, state=s.state, language=s.language, agent_text=s.last_agent_text
    )


@router.get("/{session_id}", response_model=SessionView, responses=NOT_FOUND)
def get_session(request: Request, session_id: str) -> SessionView:
    try:
        return _engine(request).view(session_id)
    except SessionNotFound as exc:
        raise _not_found(session_id) from exc


@router.delete("/{session_id}", status_code=204)
def delete_session(request: Request, session_id: str) -> Response:
    """Delete a session and every answer in it, now.

    The summary sheet tells the customer their data goes when the helper
    starts the next customer; this is what the desk calls then. Deleting twice,
    or deleting an id that never existed, is not an error: the data is gone.
    """
    _engine(request).delete(session_id)
    return Response(status_code=204)


@router.post("/{session_id}/turn", response_model=TurnResponse, responses=NOT_FOUND)
def turn(request: Request, session_id: str, body: TurnRequest) -> TurnResponse:
    try:
        return _engine(request).run_turn(session_id, body.text, body.language_hint, body.source, body.turn_id)
    except SessionNotFound as exc:
        raise _not_found(session_id) from exc


@router.post("/{session_id}/language", response_model=SessionView, responses=NOT_FOUND)
def set_language(request: Request, session_id: str, body: SetLanguageRequest) -> SessionView:
    try:
        return _engine(request).set_language(session_id, body.language)
    except SessionNotFound as exc:
        raise _not_found(session_id) from exc
