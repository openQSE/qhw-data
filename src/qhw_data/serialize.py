"""Serialization helpers for quantum hardware data records."""

from __future__ import annotations

import json
from typing import Any


def to_json(data: dict[str, Any], *, indent: int | None = None) -> str:
    """Serialize a hardware data record as deterministic JSON.

    Args:
        data: Schema record dictionary.
        indent: Optional JSON indentation level. Use `None` for compact JSON.

    Returns:
        JSON string with sorted keys.
    """
    return json.dumps(data, indent=indent, sort_keys=True)


def from_json(payload: str) -> dict[str, Any]:
    """Deserialize a hardware data JSON payload.

    Args:
        payload: JSON text containing one schema record.

    Returns:
        Parsed record dictionary.

    Raises:
        ValueError: If the JSON root is not an object.
    """
    data = json.loads(payload)
    if not isinstance(data, dict):
        raise ValueError("hardware data JSON payload must be an object")
    return data


def to_msgpack(data: dict[str, Any]) -> bytes:
    """Serialize a hardware data record to MessagePack.

    Args:
        data: Schema record dictionary.

    Returns:
        MessagePack encoded bytes.

    Raises:
        RuntimeError: If the optional `msgpack` dependency is not installed.
    """
    try:
        import msgpack
    except ImportError as exc:
        raise RuntimeError("msgpack is required for MessagePack output") from exc
    return msgpack.packb(data, use_bin_type=True)


def from_msgpack(payload: bytes) -> dict[str, Any]:
    """Deserialize a MessagePack hardware data payload.

    Args:
        payload: MessagePack encoded bytes.

    Returns:
        Parsed record dictionary.

    Raises:
        RuntimeError: If the optional `msgpack` dependency is not installed.
        ValueError: If the decoded root is not an object.
    """
    try:
        import msgpack
    except ImportError as exc:
        raise RuntimeError("msgpack is required for MessagePack input") from exc
    data = msgpack.unpackb(payload, raw=False)
    if not isinstance(data, dict):
        raise ValueError("hardware data MessagePack payload must be an object")
    return data
