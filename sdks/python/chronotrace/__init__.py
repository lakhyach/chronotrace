"""Writer for canonical agent-session JSONL events."""

import json
from pathlib import Path
from typing import BinaryIO, Mapping, Union

MAX_EVENT_BYTES = 16 * 1024 * 1024
UNIFIED_HEADER = {
    "type": "session.format",
    "data": {"version": 1},
    "provenance": {
        "component": "collector",
        "phase": "conclusion",
        "path": "usage/aw_session.jsonl",
        "index": 0,
    },
}


class TraceWriter:
    """Write canonical `{type, data}` events as UTF-8 JSON Lines."""

    def __init__(self, destination: Union[str, Path, BinaryIO], *, unified: bool = True):
        self._owned = not hasattr(destination, "write")
        self._stream = open(destination, "wb") if self._owned else destination
        self._closed = False
        if unified:
            self._write(UNIFIED_HEADER)

    def record(self, event_type: str, data: Mapping[str, object], **metadata: object) -> None:
        if self._closed:
            raise ValueError("trace writer is closed")
        if not isinstance(event_type, str) or not event_type.strip():
            raise ValueError("event_type must be a non-empty string")
        if not isinstance(data, Mapping):
            raise ValueError("data must be a mapping")
        if "type" in metadata or "data" in metadata:
            raise ValueError("metadata cannot override the event envelope")
        self._write({"type": event_type, **metadata, "data": dict(data)})

    def _write(self, event: dict) -> None:
        try:
            frame = (json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        except (TypeError, ValueError) as error:
            raise ValueError(f"event is not JSON serializable: {error}") from error
        if len(frame) > MAX_EVENT_BYTES:
            raise ValueError(f"event exceeds {MAX_EVENT_BYTES} bytes")
        self._stream.write(frame)

    def close(self) -> None:
        if self._closed:
            return
        self._stream.flush()
        if self._owned:
            self._stream.close()
        self._closed = True

    def flush(self) -> None:
        """Flush buffered bytes without closing the trace writer."""
        if self._closed:
            raise ValueError("trace writer is closed")
        self._stream.flush()

    def __enter__(self) -> "TraceWriter":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


from .capture import (  # noqa: E402
    CaptureCloseError,
    CaptureClosedError,
    CaptureStats,
    CaptureWriter,
)
from .checkpoint import (  # noqa: E402
    CheckpointCompatibilityError,
    CheckpointError,
    CheckpointReference,
    Checkpointable,
    create_checkpoint_reference,
    restore_checkpoint,
)
from .replay import (  # noqa: E402
    ReplayDivergenceError,
    ReplayFixtureError,
    ReplayPrivacyError,
    ReplayRecorder,
    ReplayRedactor,
    ReplaySession,
)

__all__ = [
    "TraceWriter",
    "UNIFIED_HEADER",
    "CaptureWriter",
    "CaptureStats",
    "CaptureCloseError",
    "CaptureClosedError",
    "CheckpointError",
    "CheckpointCompatibilityError",
    "CheckpointReference",
    "Checkpointable",
    "create_checkpoint_reference",
    "restore_checkpoint",
    "ReplayRecorder",
    "ReplayRedactor",
    "ReplaySession",
    "ReplayFixtureError",
    "ReplayPrivacyError",
    "ReplayDivergenceError",
]
