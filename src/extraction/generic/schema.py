"""
Gemini response schemas and value coercion, both derived from a document
type's pydantic result model, so a type defines its fields once.
"""

from __future__ import annotations

import types
from typing import Any, Union, get_args, get_origin

from pydantic import BaseModel

_SCALARS = {str: "STRING", int: "INTEGER", float: "NUMBER", bool: "BOOLEAN"}


def _unwrap(annotation: Any) -> tuple[Any, bool]:
    """(inner type, nullable) for X | None."""
    if get_origin(annotation) in (Union, types.UnionType):
        args = [a for a in get_args(annotation) if a is not type(None)]
        return (args[0] if len(args) == 1 else str), len(args) < len(get_args(annotation))
    return annotation, False


def gemini_schema(model: type[BaseModel]) -> dict[str, Any]:
    properties: dict[str, Any] = {}
    for name, info in model.model_fields.items():
        node = _node(info.annotation)
        if info.description:
            node["description"] = info.description
        properties[name] = node
    return {"type": "OBJECT", "properties": properties}


def _node(annotation: Any) -> dict[str, Any]:
    inner, nullable = _unwrap(annotation)
    if get_origin(inner) is list:
        (item,) = get_args(inner) or (str,)
        node: dict[str, Any] = {"type": "ARRAY", "items": _node(item)}
    elif isinstance(inner, type) and issubclass(inner, BaseModel):
        node = gemini_schema(inner)
    else:
        node = {"type": _SCALARS.get(inner, "STRING")}
    if nullable:
        node["nullable"] = True
    return node


def _text(value: Any) -> str | None:
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned if cleaned and cleaned.lower() not in ("not found", "null", "n/a", "na", "-") else None


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    cleaned = str(value).replace(",", "").replace("₹", "").replace("Rs.", "").replace("INR", "").strip()
    negative = cleaned.endswith(("Dr", "DR")) or (cleaned.startswith("(") and cleaned.endswith(")"))
    cleaned = cleaned.removesuffix("Dr").removesuffix("DR").removesuffix("Cr").removesuffix("CR").strip("() ")
    try:
        number = float(cleaned)
    except ValueError:
        return None
    return -number if negative else number


def coerce(model: type[BaseModel], data: Any) -> dict[str, Any]:
    """Best-effort conversion of an engine's raw JSON to the model's types, before validation."""
    data = data if isinstance(data, dict) else {}
    out: dict[str, Any] = {}
    for name, info in model.model_fields.items():
        out[name] = _coerce_value(info.annotation, data.get(name))
    return out


def _coerce_value(annotation: Any, value: Any) -> Any:
    inner, _ = _unwrap(annotation)
    if get_origin(inner) is list:
        (item,) = get_args(inner) or (str,)
        return [_coerce_value(item, v) for v in value] if isinstance(value, list) else []
    if isinstance(inner, type) and issubclass(inner, BaseModel):
        return coerce(inner, value) if isinstance(value, dict) else None
    if inner is bool:
        if isinstance(value, str):
            return value.strip().lower() in ("true", "yes", "1")
        return None if value is None else bool(value)
    if inner is int:
        number = _number(value)
        return None if number is None else int(number)
    if inner is float:
        return _number(value)
    return _text(value)
