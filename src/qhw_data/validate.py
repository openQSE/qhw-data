"""JSON schema validation helpers for quantum hardware data."""

from __future__ import annotations

import json
from functools import lru_cache
from importlib.resources import files
from pathlib import Path
from typing import Any


@lru_cache(maxsize=None)
def load_schema(name: str) -> dict[str, Any]:
    """Load a bundled JSON schema by filename.

    Args:
        name: Schema filename, for example `qhw-result-v1.schema.json`.

    Returns:
        The parsed JSON schema dictionary.

    Notes:
        Source-tree schemas are preferred when present. Installed packages use
        the packaged `qhw_data/schemas/` copy.
    """
    source_schema = Path(__file__).resolve().parents[2] / "schemas" / name
    if source_schema.exists():
        with source_schema.open("r", encoding="utf-8") as stream:
            return json.load(stream)

    schema = files("qhw_data").joinpath("schemas", name)
    with schema.open("r", encoding="utf-8") as stream:
        return json.load(stream)


def _validate(data: dict[str, Any], schema_name: str) -> None:
    try:
        import jsonschema
    except ImportError as exc:
        raise RuntimeError("jsonschema is required for schema validation") from exc

    schema = load_schema(schema_name)
    jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.validate(data, schema)


def validate_result(data: dict[str, Any]) -> None:
    """Validate a `qhw-result-v1` record.

    Args:
        data: Result record dictionary.

    Raises:
        jsonschema.ValidationError: If the record does not match the schema.
        RuntimeError: If `jsonschema` is not installed.
    """
    _validate(data, "qhw-result-v1.schema.json")


def validate_device(data: dict[str, Any]) -> None:
    """Validate a `qhw-device-v1` record.

    Args:
        data: Device record dictionary.

    Raises:
        jsonschema.ValidationError: If the record does not match the schema.
        RuntimeError: If `jsonschema` is not installed.
    """
    _validate(data, "qhw-device-v1.schema.json")


def validate_coupling(data: dict[str, Any]) -> None:
    """Validate a `qhw-coupling-v1` record.

    Args:
        data: Coupling record dictionary.

    Raises:
        jsonschema.ValidationError: If the record does not match the schema.
        RuntimeError: If `jsonschema` is not installed.
    """
    _validate(data, "qhw-coupling-v1.schema.json")


def validate_calibration(data: dict[str, Any]) -> None:
    """Validate a `qhw-calibration-v1` record.

    Args:
        data: Calibration record dictionary.

    Raises:
        jsonschema.ValidationError: If the record does not match the schema.
        RuntimeError: If `jsonschema` is not installed.
    """
    _validate(data, "qhw-calibration-v1.schema.json")
