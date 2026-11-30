"""A small, safe evaluator for the conditions in services.json and rules.json.

There is no ``eval``. The grammar:

    expr       := and_expr ("or" and_expr)*
    and_expr   := comparison ("and" comparison)*
    comparison := operand (op operand)?
    operand    := "age(" field ")" | field | integer | true | false | 'text' | "text"
    op         := < <= > >= == !=

Examples: ``age(dob) < 18``, ``has_pan == true``, ``holders > 1``,
``account_type == 'minor_savings'``.

Field names are plain field ids. Write ``age(dob)``, not ``age(applicant.dob)``.

A missing value makes a comparison false, never an error: a rule that depends
on the date of birth does not fire before the user gives it. A syntax error
raises ``ConditionError``, because that is a bug in the pack.
"""

from __future__ import annotations

import datetime as dt

from app.clock import today as india_today
import re
from collections.abc import Mapping
from typing import Any

from app.forms.models import FieldValue
from app.validators.age import age_on

_TOKEN = re.compile(
    r"\s*(?:(?P<num>-?\d+)|(?P<str>'[^']*'|\"[^\"]*\")|(?P<op><=|>=|==|!=|<|>)"
    r"|(?P<lp>\()|(?P<rp>\))|(?P<name>[a-z][a-z0-9_]*))"
)


class ConditionError(ValueError):
    """The condition text is not valid."""


class _Missing:
    """A value that is not known yet. Every comparison with it is false."""


MISSING = _Missing()


def _tokenize(text: str) -> list[tuple[str, str]]:
    pos, out = 0, []
    text = text.strip()
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m or m.end() == pos:
            raise ConditionError(f"cannot read {text[pos:]!r} in {text!r}")
        kind = m.lastgroup
        assert kind is not None
        out.append((kind, m.group(kind)))
        pos = m.end()
        while pos < len(text) and text[pos].isspace():
            pos += 1
    return out


class _Parser:
    def __init__(self, text: str, values: Mapping[str, FieldValue], today: dt.date):
        self.text = text
        self.toks = _tokenize(text)
        self.i = 0
        self.values = values
        self.today = today

    def peek(self) -> tuple[str, str] | None:
        return self.toks[self.i] if self.i < len(self.toks) else None

    def take(self, kind: str | None = None, value: str | None = None) -> tuple[str, str]:
        tok = self.peek()
        if tok is None or (kind and tok[0] != kind) or (value and tok[1] != value):
            raise ConditionError(f"unexpected {tok[1] if tok else 'end'!r} in {self.text!r}")
        self.i += 1
        return tok

    def parse(self) -> bool:
        result = self.or_expr()
        if self.peek() is not None:
            raise ConditionError(f"unexpected {self.peek()[1]!r} in {self.text!r}")
        return result

    def or_expr(self) -> bool:
        result = self.and_expr()
        while self.peek() == ("name", "or"):
            self.take()
            right = self.and_expr()
            result = result or right
        return result

    def and_expr(self) -> bool:
        result = self.comparison()
        while self.peek() == ("name", "and"):
            self.take()
            right = self.comparison()
            result = result and right
        return result

    def comparison(self) -> bool:
        left = self.operand()
        tok = self.peek()
        if tok and tok[0] == "op":
            op = self.take()[1]
            right = self.operand()
            return _compare(left, op, right)
        return left is not MISSING and bool(left)

    def operand(self) -> Any:
        kind, value = self.take()
        if kind == "num":
            return int(value)
        if kind == "str":
            return value[1:-1]
        if kind == "name":
            if value in ("true", "false"):
                return value == "true"
            if value == "age" and self.peek() == ("lp", "("):
                self.take("lp")
                field = self.take("name")[1]
                self.take("rp")
                return self._age(self.values.get(field))
            if value in ("and", "or"):
                raise ConditionError(f"unexpected {value!r} in {self.text!r}")
            v = self.values.get(value)
            return MISSING if v is None or v == "" else v
        raise ConditionError(f"unexpected {value!r} in {self.text!r}")

    def _age(self, raw: FieldValue) -> Any:
        if not isinstance(raw, str):
            return MISSING
        try:
            return age_on(dt.date.fromisoformat(raw), self.today)
        except ValueError:
            return MISSING


def _compare(left: Any, op: str, right: Any) -> bool:
    if left is MISSING or right is MISSING:
        return False
    # bool is a subclass of int; do not let True == 1 pass.
    if isinstance(left, bool) != isinstance(right, bool):
        return False
    numeric = isinstance(left, int) and isinstance(right, int)
    if op in ("<", "<=", ">", ">=") and not numeric:
        return False
    if not numeric and type(left) is not type(right):
        return False
    return {
        "<": lambda: left < right,
        "<=": lambda: left <= right,
        ">": lambda: left > right,
        ">=": lambda: left >= right,
        "==": lambda: left == right,
        "!=": lambda: left != right,
    }[op]()


def evaluate(text: str, values: Mapping[str, FieldValue], today: dt.date | None = None) -> bool:
    return _Parser(text, values, today or india_today()).parse()


def check_syntax(text: str) -> None:
    """Raise ``ConditionError`` if ``text`` is not a valid condition."""
    evaluate(text, {}, dt.date(2000, 1, 1))


def field_names(text: str) -> set[str]:
    """The field ids that a condition reads."""
    reserved = {"age", "and", "or", "true", "false"}
    return {v for k, v in _tokenize(text) if k == "name" and v not in reserved}
