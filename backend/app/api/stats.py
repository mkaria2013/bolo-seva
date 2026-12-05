"""GET /api/stats: the impact numbers.

How many forms were finished, how long they took, in which language, and how
often the scam guard spoke. Totals only. A row in the counter table holds no
session id and nothing a customer said, so nothing here can point at a person.

The numbers are what this installation counted, since the day shown. A form
made by the demo seed is not a customer and is not counted.
"""

from __future__ import annotations

import statistics
from collections import Counter

from fastapi import APIRouter, Request
from pydantic import BaseModel

router = APIRouter(tags=["stats"])


class HardField(BaseModel):
    form: str
    field: str
    attempts: int
    errors: int  # answers that could not be read
    noes: int  # values the customer rejected when they were read back
    trouble_percent: int


# A box asked fewer times than this says nothing yet.
MIN_ATTEMPTS = 3


def hardest(rows: list[tuple[str, str, int, int, int, int, int]], limit: int = 10) -> list[HardField]:
    """The boxes with the largest share of failed or rejected answers."""
    out = [
        HardField(
            form=form,
            field=field,
            attempts=attempts,
            errors=errors,
            noes=noes,
            trouble_percent=round(100 * min(errors + noes, attempts) / attempts),
        )
        for form, field, attempts, errors, noes, _typed, _assisted in rows
        if attempts >= MIN_ATTEMPTS and errors + noes > 0
    ]
    return sorted(out, key=lambda h: (-h.trouble_percent, -h.attempts, h.form, h.field))[:limit]


class StatsResponse(BaseModel):
    # The first day with a counted event, ISO date. None: nothing counted yet.
    since: str | None
    forms_completed: int
    by_form: dict[str, int]
    by_language: dict[str, int]
    # Medians over the finished forms. None when there is none.
    median_minutes: float | None
    median_turns: int | None
    # Share of finished forms in which every answer was spoken, 0 to 100.
    voice_only_percent: int | None
    scam_warnings: int
    # Forms sent by each channel ("whatsapp", "email").
    deliveries: dict[str, int] = {}
    # The boxes customers stumble on most, worst first: asked at least a few
    # times, ranked by the share of answers that were not understood or were
    # rejected at the read-back. A form's box and counts, nothing else.
    hardest_fields: list[HardField] = []


def summarize(rows: list[tuple[str, str, str, str, int, int, int]]) -> StatsResponse:
    """Turn the counter rows into totals. Pure, so it is easy to test."""
    done = [r for r in rows if r[1] == "form_completed"]
    turns = [r[4] for r in done]
    minutes = [r[5] / 60 for r in done]
    # A turn is typed or spoken. Every turn spoken: the customer never needed the keyboard.
    voice_only = sum(1 for r in done if r[4] > 0 and r[6] >= r[4])
    return StatsResponse(
        since=min((r[0] for r in rows), default=None),
        forms_completed=len(done),
        by_form=dict(Counter(r[2] for r in done)),
        by_language=dict(Counter(r[3] for r in done)),
        median_minutes=round(statistics.median(minutes), 1) if minutes else None,
        median_turns=int(statistics.median(turns)) if turns else None,
        voice_only_percent=round(100 * voice_only / len(done)) if done else None,
        scam_warnings=sum(1 for r in rows if r[1] == "scam_guard"),
        deliveries=dict(Counter(r[1].removeprefix("delivery_") for r in rows if r[1].startswith("delivery_"))),
    )


@router.get("/stats", response_model=StatsResponse)
def stats(request: Request) -> StatsResponse:
    store = request.app.state.engine.store
    out = summarize(store.stat_rows())
    out.hardest_fields = hardest(store.field_stat_rows())
    return out
