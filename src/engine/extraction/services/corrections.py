"""
Field corrections (PATCH /{id}/fields): pure functions over an extraction record.

A correction changes the stored result in place, keeps what the engine said
in `original`, marks the field source "user" with confidence 1.0, and is
appended to the record's audit trail. The corrected result is re-validated
against the document type's result model, so a correction cannot store a
value of the wrong type (e.g. text in invoice_total).
"""

from __future__ import annotations

import copy
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from src.common.errors.exceptions import BadRequestError, UnprocessableError
from src.engine.extraction.models.outcome import FieldSource, FieldValue, OriginalValue
from src.engine.extraction.registry import ResultSchema


class LineItemChange(BaseModel):
    index: int | None = Field(default=None, ge=0, description="Row to change; omit to add a new row")
    values: dict[str, Any] = Field(default_factory=dict)
    remove: bool = False


class CorrectionRequest(BaseModel):
    fields: dict[str, Any] = Field(
        default_factory=dict, description='Field path to new value, e.g. {"invoice.invoice_number": "INV-9"}'
    )
    line_items: list[LineItemChange] = Field(default_factory=list)
    revision: int | None = Field(
        default=None, description="The revision you edited; the request is refused if the fields changed since"
    )


def _set_path(result: dict[str, Any], path: str, value: Any) -> None:
    node = result
    *parents, leaf = path.split(".")
    for key in parents:
        if not isinstance(node.get(key), dict):
            node[key] = {}  # a section the engine could not read (e.g. supplier) is created
        node = node[key]
    node[leaf] = value


def _leaves(node: Any, prefix: str = "", *, skip: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if isinstance(node, dict):
        for key, child in node.items():
            if not prefix and key == skip:
                continue
            if child is None and not prefix:
                continue  # whole section missing
            path = f"{prefix}.{key}" if prefix else key
            out.update(_leaves(child, path, skip=skip) if isinstance(child, dict) else {path: child})
    return out


def _corrected(previous: FieldValue | None, value: Any) -> FieldValue:
    original = None
    if previous is not None:
        original = previous.original or OriginalValue(
            value=previous.value, confidence=previous.confidence, source=previous.source
        )
    return FieldValue(value=value, confidence=1.0, source=FieldSource.USER, original=original)


def apply_corrections(
    record: dict[str, Any], request: CorrectionRequest, schema: ResultSchema
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    """Returns (result, fields, line_items, changes). Raises 400/422 on bad input."""
    if not request.fields and not request.line_items:
        raise BadRequestError("Nothing to change: send `fields` and/or `line_items`.")

    unknown = [path for path in request.fields if path not in set(schema.field_paths())]
    item_names = set(schema.line_item_fields())
    unknown += [
        f"line_items.{name}" for change in request.line_items for name in change.values if name not in item_names
    ]
    if unknown:
        raise BadRequestError("Unknown field names.", details={"unknown_fields": unknown})

    key = schema.line_items_key
    result = copy.deepcopy(record.get("result") or {})
    rows: list[dict[str, Any]] = list(result.get(key) or [])
    old_fields = {path: FieldValue(**value) for path, value in (record.get("fields") or {}).items()}
    old_cells = [{name: FieldValue(**cell) for name, cell in row.items()} for row in record.get("line_items") or []]

    changes: list[dict[str, Any]] = []
    for path, value in request.fields.items():
        _set_path(result, path, value)

    # Line items: updates and removals address current rows; additions go last.
    removed: set[int] = set()
    for change in request.line_items:
        if change.index is None:
            continue
        if change.index >= len(rows):
            raise BadRequestError(f"Line item {change.index} does not exist.", details={"line_items": len(rows)})
        if change.remove:
            removed.add(change.index)
            changes.append({"path": f"{key}.{change.index}", "old": rows[change.index], "new": None})
            continue
        rows[change.index] = {**rows[change.index], **change.values}
    additions = [change for change in request.line_items if change.index is None and not change.remove]
    keep = [i for i in range(len(rows)) if i not in removed]
    result[key] = [rows[i] for i in keep] + [dict(change.values) for change in additions]

    try:
        validated = schema.result_model.model_validate(result).model_dump(mode="json")
    except ValidationError as exc:
        details = [{"loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()]
        raise UnprocessableError("A corrected value has the wrong type.", details=details) from None

    # Header fields: corrected paths become user values; untouched paths keep their score.
    fields: dict[str, Any] = {}
    for path, value in _leaves(validated, skip=key).items():
        previous = old_fields.get(path)
        if path in request.fields:
            if previous is None or previous.value != value or previous.source is not FieldSource.USER:
                changes.append({"path": path, "old": previous.value if previous else None, "new": value})
            fields[path] = _corrected(previous, value)
        elif previous is not None:
            fields[path] = previous
        else:
            fields[path] = FieldValue(value=value, confidence=0.0, source=FieldSource.MODEL)

    # Line items: same rule per cell, after removals and additions.
    new_cells = [old_cells[i] if i < len(old_cells) else {} for i in keep]
    new_cells += [{} for _ in additions]
    updated = {
        change.index: change.values for change in request.line_items if change.index is not None and not change.remove
    }
    origin = keep + [None] * len(additions)
    line_items: list[dict[str, Any]] = []
    for position, row in enumerate(validated.get(key) or []):
        source_index = origin[position]
        touched = updated.get(source_index, {}) if source_index is not None else additions[position - len(keep)].values
        out_row: dict[str, Any] = {}
        for name, value in row.items():
            previous = new_cells[position].get(name)
            if name in touched:
                changes.append(
                    {"path": f"{key}.{position}.{name}", "old": previous.value if previous else None, "new": value}
                )
                out_row[name] = _corrected(previous, value)
            elif previous is not None:
                out_row[name] = previous
            else:
                out_row[name] = FieldValue(value=value, confidence=0.0, source=FieldSource.MODEL)
        line_items.append(out_row)

    return (
        validated,
        {path: fv.model_dump(mode="json") for path, fv in fields.items()},
        [{name: fv.model_dump(mode="json") for name, fv in row.items()} for row in line_items],
        changes,
    )
