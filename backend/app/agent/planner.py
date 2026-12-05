"""The required field set for (form x service x answers so far).

    required = (require - ask_only_if keys) + (ask_only_if where true)
             + (rule "require:" effects) + (fields of "require_section:")
             - skip - (rule "block:" effects) - forced - leave_blank fields

The order is the page order, then the field-map order. A field outside the
set is never asked and never printed (docs/design-rules.md).

The planner runs again after every committed value, so a rule such as
"age(dob) < 18 -> require:guardian_name" fires in the middle of the talk.

Effect verbs:

* ``require:<field>``          add a field
* ``require_section:<name>``   add every field whose id starts with ``<name>_``
* ``block:[a, b]``             remove fields (wildcards allowed)
* ``say:<string key>``         the agent says this text once
* ``switch_service:<id>``      use another service of the same form
* anything else (``note:``)    ignored by the planner
"""

from __future__ import annotations

import datetime as dt

from app.clock import today as india_today
import logging
from collections.abc import Iterable, Mapping

from pydantic import BaseModel, Field

from app.agent.conditions import ConditionError, evaluate
from app.forms.models import TODAY_TOKEN, FieldValue
from app.forms.pack import FormPack

log = logging.getLogger(__name__)

MAX_SERVICE_SWITCHES = 3


class Plan(BaseModel):
    service_id: str
    required: list[str]
    skipped: list[str]
    forced: dict[str, FieldValue] = Field(default_factory=dict)
    blocked: list[str] = Field(default_factory=list)
    says: list[str] = Field(default_factory=list)
    fired_rules: list[str] = Field(default_factory=list)
    # Boxes the customer may still add (in the service's order); chosen ones are in required.
    optional: list[str] = Field(default_factory=list)
    # True when a rule says this form cannot be made for this person (a scheme's
    # age limit). No form is printed; the customer may correct the answer that
    # fired the rule, or choose another form.
    refused: bool = False

    def next_empty(self, values: Mapping[str, FieldValue]) -> str | None:
        return next((f for f in self.required if values.get(f) in (None, "")), None)

    def filled_count(self, values: Mapping[str, FieldValue]) -> int:
        return sum(1 for f in self.required if values.get(f) not in (None, ""))


def _true(condition: str, values: Mapping[str, FieldValue], today: dt.date, where: str) -> bool:
    try:
        return evaluate(condition, values, today)
    except ConditionError as exc:
        # A bad condition is a pack bug. Do not crash a live session for it.
        log.error("%s: %s", where, exc)
        return False


def _block_list(arg: str) -> list[str]:
    return [p.strip() for p in arg.strip().strip("[]").split(",") if p.strip()]


def plan(
    pack: FormPack,
    service_id: str,
    values: Mapping[str, FieldValue],
    today: dt.date | None = None,
    extra: Iterable[str] = (),
) -> Plan:
    """``extra``: optional boxes the customer chose to fill (email, PAN...)."""
    today = today or india_today()
    extra = tuple(extra)
    if service_id not in pack.services:
        raise KeyError(f"{pack.form_id} has no service {service_id!r}")

    for _ in range(MAX_SERVICE_SWITCHES + 1):
        result, switch_to = _plan_once(pack, service_id, values, today, extra)
        if not switch_to or switch_to == service_id or switch_to not in pack.services:
            return result
        service_id = switch_to
    log.error("%s: more than %d service switches; check rules.json", pack.form_id, MAX_SERVICE_SWITCHES)
    return result


def _plan_once(
    pack: FormPack, service_id: str, values: Mapping[str, FieldValue], today: dt.date, extra: tuple[str, ...] = ()
) -> tuple[Plan, str | None]:
    service = pack.services[service_id]
    # A continuation line (another field's wrap_to) holds the rest of that answer.
    # It is never asked on its own and never counted as "not for you".
    continuation = {ref for f in pack.fieldmap.fields for ref in f.render.wrap_to}
    # Boxes that repeat another answer (copy_of, words_of) are printed, never asked or skipped.
    derived = {f.id for f in pack.fieldmap.fields if (f.render.format or "").startswith(("copy_of:", "words_of:"))}
    fillable = [f.id for f in pack.fieldmap.fields if not f.render.leave_blank and f.id not in continuation and f.id not in derived]
    order = {f.id: (f.page, i) for i, f in enumerate(pack.fieldmap.fields)}

    wanted: set[str] = set()
    for ref in service.require:
        wanted.update(pack.expand(ref))
    wanted -= set(service.ask_only_if)
    for field_id, condition in service.ask_only_if.items():
        if _true(condition, values, today, f"{service_id}.ask_only_if.{field_id}"):
            wanted.add(field_id)

    blocked: set[str] = set()
    refused = False
    says: list[str] = []
    fired: list[str] = []
    switch_to: str | None = None
    rule_wanted: set[str] = set()  # a rule's "require" wins over the service's "skip"
    for rule_id, rule in pack.rules.items():
        if not rule.trigger or not _true(rule.trigger, values, today, f"rules.{rule_id}"):
            continue
        fired.append(rule_id)
        for effect in rule.effects:
            verb, _, arg = effect.partition(":")
            arg = arg.strip()
            if verb == "require":
                rule_wanted.update(pack.expand(arg))
            elif verb == "require_section":
                rule_wanted.update(pack.expand(f"{arg}_*"))
            elif verb == "block":
                for ref in _block_list(arg):
                    blocked.update(pack.expand(ref))
            elif verb == "refuse":
                refused = True
            elif verb == "say":
                says.append(arg)
            elif verb == "switch_service":
                switch_to = arg

    for ref in service.skip:
        wanted -= set(pack.expand(ref))
    wanted |= rule_wanted
    wanted |= set(extra) & set(service.optional)  # the customer chose these: asked like the rest
    wanted -= blocked
    # "@today": the date the form is filled. Nobody should be asked what day it is.
    forced = {k: (today.isoformat() if v == TODAY_TOKEN else v) for k, v in service.force.items()}
    wanted -= set(forced)
    wanted &= set(fillable)

    required = sorted(wanted, key=lambda f: order[f])
    # A box offered from another one (city and state from the PIN code) is asked
    # right after its source, wherever the form prints it.
    for fld in pack.fieldmap.fields:
        source = fld.derive_from
        if source and fld.id in required and source in required and required.index(source) > required.index(fld.id):
            required.remove(fld.id)
            required.insert(required.index(source) + 1, fld.id)
    # A blocked box is not offered as an extra either: "anything else to add?" must not list it.
    optional_left = [
        f for f in service.optional if f not in wanted and f in fillable and f not in forced and f not in blocked
    ]
    # Skipped: boxes that do not apply. Optional boxes are not skipped: the customer may add them.
    skipped = [f for f in fillable if f not in wanted and f not in forced and f not in optional_left]
    result = Plan(
        service_id=service_id,
        required=required,
        skipped=skipped,
        forced=forced,
        blocked=sorted(blocked, key=lambda f: order[f]),
        says=says,
        fired_rules=fired,
        optional=optional_left,
        refused=refused,
    )
    return result, switch_to
