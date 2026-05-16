"""Result schema constants and timing derivation helpers."""

from __future__ import annotations

from datetime import datetime, timezone

RESULT_SCHEMA = "qhw-result-v1"

TIMESTAMP_FIELDS = (
    "created_at",
    "submitted_at",
    "accepted_at",
    "received_at",
    "queued_at",
    "validation_started_at",
    "validation_ended_at",
    "compilation_started_at",
    "compilation_ended_at",
    "execution_started_at",
    "execution_ended_at",
    "postprocess_started_at",
    "postprocess_ended_at",
    "ready_at",
    "completed_at",
)

DURATION_PAIRS = (
    ("created_to_received_seconds", "created_at", "received_at"),
    (
        "received_to_validation_started_seconds",
        "received_at",
        "validation_started_at",
    ),
    ("validation_seconds", "validation_started_at", "validation_ended_at"),
    (
        "validation_to_compilation_seconds",
        "validation_ended_at",
        "compilation_started_at",
    ),
    ("compilation_seconds", "compilation_started_at", "compilation_ended_at"),
    (
        "compilation_to_execution_seconds",
        "compilation_ended_at",
        "execution_started_at",
    ),
    ("execution_seconds", "execution_started_at", "execution_ended_at"),
    (
        "execution_to_postprocess_seconds",
        "execution_ended_at",
        "postprocess_started_at",
    ),
    ("postprocess_seconds", "postprocess_started_at", "postprocess_ended_at"),
    ("ready_to_completed_seconds", "ready_at", "completed_at"),
    ("provider_total_seconds", "created_at", "completed_at"),
)


def parse_timestamp(value: str | datetime | None) -> datetime | None:
    """Parse a schema timestamp into a timezone-aware UTC datetime.

    Args:
        value: ISO-8601 string, `datetime`, or `None`. Strings ending in `Z`
            are treated as UTC. Naive datetimes are assumed to be UTC.

    Returns:
        Timezone-aware UTC `datetime`, or `None`.

    Raises:
        TypeError: If `value` is not a supported timestamp type.
    """
    if value is None:
        return None
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        raw = value[:-1] + "+00:00" if value.endswith("Z") else value
        parsed = datetime.fromisoformat(raw)
    else:
        raise TypeError(f"unsupported timestamp type: {type(value).__name__}")

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def normalize_timestamp(value: str | datetime | None) -> str | None:
    """Normalize a timestamp to a UTC ISO-8601 string ending in `Z`.

    Args:
        value: ISO-8601 string, `datetime`, or `None`.

    Returns:
        Normalized timestamp string, or `None`.
    """
    parsed = parse_timestamp(value)
    if parsed is None:
        return None
    return parsed.isoformat().replace("+00:00", "Z")


def seconds_between(start: str | datetime | None,
                    end: str | datetime | None) -> float | None:
    """Return a non-negative duration in seconds.

    Args:
        start: Start timestamp as an ISO-8601 string, `datetime`, or `None`.
        end: End timestamp as an ISO-8601 string, `datetime`, or `None`.

    Returns:
        Duration in seconds, or `None` when either endpoint is missing.

    Raises:
        ValueError: If `end` is earlier than `start`.
    """
    start_time = parse_timestamp(start)
    end_time = parse_timestamp(end)
    if start_time is None or end_time is None:
        return None

    delta = (end_time - start_time).total_seconds()
    if delta < 0:
        raise ValueError("timestamp order produces a negative duration")
    return delta


def derive_durations(timestamps: dict[str, str | datetime | None]) -> dict[str, float]:
    """Derive schema duration fields from known timestamp pairs.

    Args:
        timestamps: Mapping from schema timestamp field names to timestamp
            values.

    Returns:
        Dictionary of derived duration names to seconds. Only durations with
        both endpoints present are included.
    """
    durations: dict[str, float] = {}
    for name, start_key, end_key in DURATION_PAIRS:
        duration = seconds_between(timestamps.get(start_key),
                                   timestamps.get(end_key))
        if duration is not None:
            durations[name] = duration
    return durations
