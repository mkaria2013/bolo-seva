"""Load and check the form packs at startup.

A form pack is one directory in ``backend/app/form_packs/`` with these files:
form.pdf, source.json, fieldmap.json, services.json, rules.json.

A bad pack does not stop the application. The loader skips it, logs the
error and reports it in ``/api/status``. The tests make sure that every
committed pack loads with no error.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from pypdf import PdfReader

from app.forms.models import (
    FieldMap,
    FormSource,
    PackError,
    PageSize,
    RuleDef,
    ServiceDef,
    Rules,
    Services,
)

log = logging.getLogger(__name__)

PACKS_DIR = Path(__file__).resolve().parent.parent / "form_packs"
PACK_FILES = ("form.pdf", "source.json", "fieldmap.json", "services.json", "rules.json")


class PackLoadError(Exception):
    """A form pack is missing a file or breaks a contract."""


@dataclass(frozen=True)
class FormPack:
    path: Path
    source: FormSource
    fieldmap: FieldMap
    services: dict[str, ServiceDef]
    rules: dict[str, RuleDef]
    page_sizes: tuple[PageSize, ...]
    # The PDF itself, for a pack built from an upload. Such a pack has no
    # directory: a citizen's file must never be written into the shared packs.
    pdf_bytes: bytes | None = None
    # True when no human curated the field map (an uploaded form).
    auto_mapped: bool = False

    @property
    def form_id(self) -> str:
        return self.source.form_id

    @property
    def pdf_path(self) -> Path:
        return self.path / "form.pdf"

    def read_pdf(self) -> bytes:
        """The form's PDF bytes, from memory for an upload, else from the pack directory."""
        return self.pdf_bytes if self.pdf_bytes is not None else self.pdf_path.read_bytes()

    def expand(self, ref: str) -> list[str]:
        """Return the field ids that a reference names. "nominee_*" is a prefix match."""
        ids = [f.id for f in self.fieldmap.fields]
        if ref.endswith("*"):
            return [i for i in ids if fnmatch.fnmatchcase(i, ref)]
        return [ref] if ref in ids else []


@dataclass
class PackRegistry:
    packs: dict[str, FormPack] = field(default_factory=dict)
    errors: list[PackError] = field(default_factory=list)
    # The packs built from uploads (app.forms.ephemeral.EphemeralPacks), or None.
    # They are deliberately not in ``packs``: that dict is the public, reviewed
    # list (GET /api/forms, the bank question, the status page).
    ephemeral: Any = None

    def get(self, form_id: str) -> FormPack | None:
        """A reviewed pack, or the pack of a live upload ("up_...").

        Every caller that turns a form id into a pack comes through here, so an
        uploaded form runs through the same engine, filler and preflight.
        """
        pack = self.packs.get(form_id)
        if pack is None and self.ephemeral is not None and form_id.startswith("up_"):
            return self.ephemeral.get_pack(form_id)
        return pack


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 16), b""):
            digest.update(block)
    return digest.hexdigest()


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise PackLoadError(f"{path.name}: invalid JSON at line {exc.lineno}") from exc


def _validate(model: type, data: Any, filename: str) -> Any:
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(p) for p in first["loc"]) or "<root>"
        raise PackLoadError(
            f"{filename}: {where}: {first['msg']} ({exc.error_count()} error(s))"
        ) from exc


def _page_sizes(pdf: Path) -> tuple[PageSize, ...]:
    try:
        reader = PdfReader(pdf)
        sizes = []
        for number, page in enumerate(reader.pages, start=1):
            box = page.mediabox
            sizes.append(
                PageSize(page=number, width=float(box.width), height=float(box.height))
            )
    except Exception as exc:  # pypdf raises many types for a broken file
        raise PackLoadError(f"form.pdf: cannot read the PDF ({exc})") from exc
    if not sizes:
        raise PackLoadError("form.pdf: the PDF has no pages")
    return tuple(sizes)


def _check_references(pack: FormPack) -> None:
    """Every name in services.json and rules.json must point at a real field."""
    for service_id, service in pack.services.items():
        for kind in ("require", "skip"):
            for ref in getattr(service, kind):
                if not pack.expand(ref):
                    raise PackLoadError(
                        f"services.json: {service_id}.{kind} names no field: {ref!r}"
                    )
        both = {
            i for r in service.require for i in pack.expand(r)
        } & {i for r in service.skip for i in pack.expand(r)}
        if both:
            raise PackLoadError(
                f"services.json: {service_id} requires and skips {sorted(both)}"
            )
        for field_id in service.optional:
            if pack.fieldmap.get(field_id) is None:
                raise PackLoadError(f"services.json: {service_id}.optional names no field: {field_id!r}")
        for kind in ("ask_only_if", "force"):
            for field_id in getattr(service, kind):
                if pack.fieldmap.get(field_id) is None:
                    raise PackLoadError(
                        f"services.json: {service_id}.{kind} names no field: {field_id!r}"
                    )

    for rule_id, rule in pack.rules.items():
        for effect in rule.effects:
            verb, _, arg = effect.partition(":")
            # A misspelt verb used to be ignored without a word ("switch_to").
            if verb not in RULE_VERBS:
                raise PackLoadError(f"rules.json: {rule_id} has an unknown effect {verb!r}; use one of {sorted(RULE_VERBS)}")
            if verb == "switch_service" and arg not in pack.services:
                raise PackLoadError(f"rules.json: {rule_id} switches to an unknown service: {arg!r}")
            if verb == "require" and pack.fieldmap.get(arg) is None:
                raise PackLoadError(
                    f"rules.json: {rule_id} requires an unknown field: {arg!r}"
                )

    for f in pack.fieldmap.fields:
        if f.page > len(pack.page_sizes):
            raise PackLoadError(
                f"fieldmap.json: {f.id} is on page {f.page}, "
                f"but the PDF has {len(pack.page_sizes)} page(s)"
            )


# "note" carries a comment for people and does nothing.
# "refuse" stops the form: a rule that fires it means this person may not have it.
RULE_VERBS = {"require", "require_section", "block", "say", "switch_service", "note", "refuse"}


def load_pack(path: Path) -> FormPack:
    missing = [name for name in PACK_FILES if not (path / name).is_file()]
    if missing:
        raise PackLoadError(f"missing file(s): {', '.join(missing)}")

    source: FormSource = _validate(
        FormSource, _read_json(path / "source.json"), "source.json"
    )
    fieldmap: FieldMap = _validate(
        FieldMap, _read_json(path / "fieldmap.json"), "fieldmap.json"
    )
    services: Services = _validate(
        Services, _read_json(path / "services.json"), "services.json"
    )
    rules: Rules = _validate(Rules, _read_json(path / "rules.json"), "rules.json")

    actual = sha256_of(path / "form.pdf")
    if actual != source.sha256:
        raise PackLoadError(
            f"form.pdf: SHA-256 {actual} does not match source.json {source.sha256}"
        )

    page_sizes = _page_sizes(path / "form.pdf")
    if len(page_sizes) != source.pages:
        raise PackLoadError(
            f"source.json says {source.pages} page(s), the PDF has {len(page_sizes)}"
        )

    pack = FormPack(
        path=path,
        source=source,
        fieldmap=fieldmap,
        services=services.root,
        rules=rules.root,
        page_sizes=page_sizes,
    )
    _check_references(pack)
    return pack


def load_all(packs_dir: Path = PACKS_DIR) -> PackRegistry:
    registry = PackRegistry()
    if not packs_dir.is_dir():
        log.warning("Form pack directory %s does not exist.", packs_dir)
        return registry

    for path in sorted(p for p in packs_dir.iterdir() if p.is_dir()):
        if path.name.startswith((".", "_")):
            continue
        try:
            pack = load_pack(path)
        except PackLoadError as exc:
            log.error("Form pack %s skipped: %s", path.name, exc)
            registry.errors.append(PackError(pack=path.name, error=str(exc)))
            continue
        if pack.form_id in registry.packs:
            msg = f"form_id {pack.form_id!r} is also used by another pack"
            log.error("Form pack %s skipped: %s", path.name, msg)
            registry.errors.append(PackError(pack=path.name, error=msg))
            continue
        registry.packs[pack.form_id] = pack
        log.info(
            "Form pack %s loaded: %d field(s), %d service(s).",
            pack.form_id,
            len(pack.fieldmap.fields),
            len(pack.services),
        )
    return registry
