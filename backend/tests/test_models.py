"""The contracts in app/forms/models.py reject bad data and accept the documented examples."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.forms.models import (
    FieldDef,
    FieldMap,
    FieldType,
    FormUpdate,
    Language,
    TurnRequest,
    TurnResponse,
    WsEvent,
)

LABEL = {"en": "Label"}


def comb(**over):
    field = {
        "id": "first_name",
        "page": 1,
        "type": "name",
        "label": LABEL,
        "placement": {"type": "comb", "x": 10, "y": 10, "cells": 5, "cell_width": 10, "height": 10},
        "render": {},
        "verified": False,
    }
    field.update(over)
    return field


def test_comb_with_absolute_position_is_valid():
    f = FieldDef.model_validate(comb())
    assert f.type is FieldType.NAME


def test_anchor_and_absolute_together_is_rejected():
    bad = comb(placement={"type": "comb", "anchor": {"text": "Name"}, "x": 1, "y": 1,
                          "cells": 5, "cell_width": 10, "height": 10})
    with pytest.raises(ValidationError, match="not both"):
        FieldDef.model_validate(bad)


def test_position_needs_anchor_or_both_coordinates():
    bad = comb(placement={"type": "comb", "x": 1, "cells": 5, "cell_width": 10, "height": 10})
    with pytest.raises(ValidationError, match="both x and y"):
        FieldDef.model_validate(bad)


def test_anchor_placement_from_plan_is_valid():
    f = FieldDef.model_validate(comb(placement={
        "type": "comb", "anchor": {"text": "First Name", "occurrence": 1},
        "dx": 0, "dy": -18, "cells": 20, "cell_width": 14.2, "height": 16}))
    assert f.placement.anchor.text == "First Name"


def test_unknown_placement_type_is_rejected():
    with pytest.raises(ValidationError):
        FieldDef.model_validate(comb(placement={"type": "circle", "x": 1, "y": 1}))


def test_unknown_key_is_rejected():
    with pytest.raises(ValidationError, match="Extra inputs"):
        FieldDef.model_validate(comb(colour="red"))


def test_max_chars_cannot_exceed_cells():
    with pytest.raises(ValidationError, match="cell count"):
        FieldDef.model_validate(comb(max_chars=6))


def test_enum_needs_options_matching_its_checkboxes():
    base = {
        "id": "gender", "page": 1, "type": "enum", "label": LABEL, "render": {}, "verified": False,
        "placement": {"type": "checkbox_group", "options": {"M": {"x": 1, "y": 1}, "F": {"x": 20, "y": 1}}},
    }
    with pytest.raises(ValidationError, match="needs options"):
        FieldDef.model_validate(base)
    with pytest.raises(ValidationError, match="must match"):
        FieldDef.model_validate({**base, "options": {"M": LABEL}})
    ok = FieldDef.model_validate({**base, "options": {"M": LABEL, "F": LABEL}})
    assert set(ok.options) == {"M", "F"}


def test_blank_region_needs_a_reason_and_no_type():
    region = {"id": "sig", "page": 1, "label": LABEL, "verified": False,
              "placement": {"type": "region", "x": 1, "y": 1, "w": 10, "h": 10}}
    with pytest.raises(ValidationError, match="needs a reason"):
        FieldDef.model_validate({**region, "render": {"leave_blank": True}})
    with pytest.raises(ValidationError, match="no type"):
        FieldDef.model_validate({**region, "type": "text",
                                 "render": {"leave_blank": True, "reason": "signature"}})
    ok = FieldDef.model_validate({**region, "render": {"leave_blank": True, "reason": "signature"}})
    assert ok.type is None


def test_fieldmap_rejects_duplicate_ids_and_unknown_wrap_target():
    with pytest.raises(ValidationError, match="duplicate"):
        FieldMap.model_validate({"fields": [comb(), comb()]})
    with pytest.raises(ValidationError, match="wrap_to"):
        FieldMap.model_validate({"fields": [comb(render={"wrap_to": ["nowhere"]})]})


def test_turn_response_example_from_work_orders_round_trips():
    example = {
        "state": "FILLING",
        "language": "gu-IN",
        "agent_text": "આખા કુટુંબની વર્ષની કુલ આવક દોઢ લાખ. બરાબર?",
        "current_field": "annual_income",
        "form_updates": [{"field_id": "annual_income", "value": 150000, "source": "typed"}],
        "progress": {"filled": 5, "required": 22, "skipped": 25},
        "needs_confirm": True,
        "error": None,
    }
    parsed = TurnResponse.model_validate(example)
    assert parsed.language is Language.GU
    assert parsed.form_updates[0].value == 150000
    assert parsed.model_dump(mode="json") == example


def test_turn_request_example_and_limits():
    req = TurnRequest.model_validate({"text": "દોઢ લાખ", "language_hint": "gu-IN", "source": "typed"})
    assert req.source == "typed"
    with pytest.raises(ValidationError):
        TurnRequest.model_validate({"text": ""})
    with pytest.raises(ValidationError):
        TurnRequest.model_validate({"text": "x", "source": "ocr"})


def test_form_update_keeps_value_types():
    assert FormUpdate(field_id="has_pan", value=True, source="voice").value is True
    assert FormUpdate(field_id="dob", value="1991-04-17", source="ocr").value == "1991-04-17"


def test_ws_event_names_are_fixed():
    assert WsEvent.model_validate({"event": "agent_text", "data": {"text": "નમસ્તે"}}).event == "agent_text"
    with pytest.raises(ValidationError):
        WsEvent.model_validate({"event": "agent_said", "data": {}})
