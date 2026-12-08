"""Opt-in, offline replay for explicitly allowlisted Python function boundaries."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Callable, Literal, Mapping, Sequence, Union

from . import MAX_EVENT_BYTES, TraceWriter

MAX_FIXTURE_BYTES = 16 * 1024 * 1024
MAX_FIELD_VALUE_BYTES = 1024 * 1024
MAX_BOUNDARY_BYTES = 256
MAX_FIELD_BYTES = 128
MAX_EXCHANGES = 100_000
_STARTED = "chronotrace.replay.fixture.started"
_EXCHANGE = "chronotrace.replay.exchange"
_CLOSED = "chronotrace.replay.fixture.closed"
ReplayRedactor = Callable[[str, Literal["request", "response"], str, object], object]


class ReplayFixtureError(ValueError):
    """A replay fixture is malformed, incomplete, unsafe, or unsupported."""


class ReplayPrivacyError(ReplayFixtureError):
    """A request or response contains fields outside its explicit allowlist."""


class ReplayDivergenceError(RuntimeError):
    """The application called a replay boundary differently from the fixture."""


@dataclass(frozen=True)
class _BoundaryFields:
    request: frozenset[str]
    response: frozenset[str]


def _field_set(value: Sequence[str], label: str) -> frozenset[str]:
    if isinstance(value, (str, bytes)) or not value:
        raise ValueError(f"{label} must be a non-empty sequence of field names")
    fields = frozenset(value)
    if len(fields) != len(value):
        raise ValueError(f"{label} cannot contain duplicate field names")
    for field in fields:
        if not isinstance(field, str) or not field.strip():
            raise ValueError(f"{label} entries must be non-empty string names")
        try:
            field_size = len(field.encode("utf-8"))
        except UnicodeEncodeError as error:
            raise ValueError(f"{label} entries must be valid UTF-8") from error
        if field_size > MAX_FIELD_BYTES:
            raise ValueError(f"{label} entries must be non-empty names up to {MAX_FIELD_BYTES} bytes")
    return fields


def _boundary_fields(
    allowlist: Mapping[str, Mapping[str, Sequence[str]]],
) -> dict[str, _BoundaryFields]:
    if not isinstance(allowlist, Mapping) or not allowlist:
        raise ValueError("allowlist must declare at least one boundary")
    result: dict[str, _BoundaryFields] = {}
    for boundary, fields in allowlist.items():
        if not isinstance(boundary, str) or not boundary.strip():
            raise ValueError("boundary names must be non-empty strings")
        try:
            boundary_size = len(boundary.encode("utf-8"))
        except UnicodeEncodeError as error:
            raise ValueError("boundary names must be valid UTF-8") from error
        if boundary_size > MAX_BOUNDARY_BYTES:
            raise ValueError(
                f"boundary names must be non-empty and at most {MAX_BOUNDARY_BYTES} bytes"
            )
        if not isinstance(fields, Mapping) or set(fields) != {"request", "response"}:
            raise ValueError("each boundary allowlist must declare exactly request and response fields")
        result[boundary] = _BoundaryFields(
            request=_field_set(fields["request"], f"{boundary} request allowlist"),
            response=_field_set(fields["response"], f"{boundary} response allowlist"),
        )
    return result


def _allowed_values(
    value: Mapping[str, object], allowed: frozenset[str], *, label: str
) -> dict[str, object]:
    if not isinstance(value, Mapping):
        raise ReplayPrivacyError(f"{label} must be a mapping")
    extra = set(value) - allowed
    if extra:
        names = ", ".join(sorted(str(name)[:MAX_FIELD_BYTES] for name in extra)[:8])
        raise ReplayPrivacyError(f"{label} contains fields outside its allowlist: {names}")
    projected: dict[str, object] = {}
    for name, item in value.items():
        if not isinstance(name, str) or name not in allowed:
            raise ReplayPrivacyError(f"{label} has an invalid field name")
        if not (item is None or isinstance(item, (str, bool, int, float))):
            raise ReplayPrivacyError(f"{label} field {name} must be a JSON scalar")
        if isinstance(item, float) and not math.isfinite(item):
            raise ReplayPrivacyError(f"{label} field {name} must be a finite number")
        if isinstance(item, str):
            if len(item) > MAX_FIELD_VALUE_BYTES:
                raise ReplayFixtureError(
                    f"{label} field {name} exceeds {MAX_FIELD_VALUE_BYTES} characters"
                )
            try:
                value_size = len(item.encode("utf-8"))
            except UnicodeEncodeError as error:
                raise ReplayPrivacyError(f"{label} field {name} must be valid UTF-8") from error
            if value_size > MAX_FIELD_VALUE_BYTES:
                raise ReplayFixtureError(
                    f"{label} field {name} exceeds {MAX_FIELD_VALUE_BYTES} UTF-8 bytes"
                )
        projected[name] = item
    return projected


def _redacted_values(
    values: Mapping[str, object],
    allowed: frozenset[str],
    *,
    boundary: str,
    side: Literal["request", "response"],
    redactor: ReplayRedactor | None,
) -> dict[str, object]:
    safe = _allowed_values(values, allowed, label=side)
    if redactor is None:
        return safe
    try:
        result = {name: redactor(boundary, side, name, value) for name, value in safe.items()}
        return _allowed_values(result, allowed, label=f"redacted {side}")
    except Exception:
        # Never include exception text or values: either may contain captured data.
        raise ReplayPrivacyError("redaction policy failed or returned an unsafe value") from None


def _canonical(value: object) -> str:
    try:
        return json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError) as error:
        raise ReplayFixtureError("fixture value is not valid JSON") from error


def _frame_size(event_type: str, data: Mapping[str, object]) -> int:
    return len((_canonical({"type": event_type, "data": data}) + "\n").encode("utf-8"))


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate object key")
        result[key] = value
    return result


def _reject_json_constant(_: str) -> object:
    raise ValueError("non-standard JSON constant")


class ReplayRecorder:
    """Write an offline fixture for only the declared scalar fields.

    Payload capture is opt-in: construction requires a non-empty allowlist for each
    named boundary. Nested objects, undeclared fields, and non-finite numbers are
    rejected before they reach the trace writer. String values are limited to one
    mebibyte. The recorder is synchronous and is not safe for concurrent use.
    """

    def __init__(
        self,
        destination: Union[str, Path, BinaryIO],
        *,
        allowlist: Mapping[str, Mapping[str, Sequence[str]]],
        redactor: ReplayRedactor | None = None,
    ) -> None:
        self._allowlist = _boundary_fields(allowlist)
        if redactor is not None and not callable(redactor):
            raise TypeError("redactor must be callable")
        self._redactor = redactor
        self._writer = TraceWriter(destination, unified=False)
        self._closed = False
        self._failed = False
        self._count = 0
        start_data = {"contract_version": 1}
        self._bytes_written = _frame_size(_STARTED, start_data)
        if self._bytes_written > MAX_FIXTURE_BYTES:
            raise ReplayFixtureError("fixture start record exceeds the fixture size limit")
        self._writer.record(_STARTED, start_data)

    def record(
        self,
        boundary: str,
        request: Mapping[str, object],
        response: Mapping[str, object],
    ) -> None:
        if self._closed:
            raise ValueError("replay recorder is closed")
        if self._failed:
            raise ReplayFixtureError("replay recorder is unusable after a privacy failure")
        if not isinstance(boundary, str):
            raise ReplayPrivacyError("boundary must be a declared string name")
        if self._count >= MAX_EXCHANGES:
            raise ReplayFixtureError(f"fixture exceeds {MAX_EXCHANGES} exchanges")
        fields = self._allowlist.get(boundary)
        if fields is None:
            raise ReplayPrivacyError("boundary is not declared in the fixture allowlist")
        try:
            safe_request = _redacted_values(
                request, fields.request, boundary=boundary, side="request", redactor=self._redactor
            )
            safe_response = _redacted_values(
                response, fields.response, boundary=boundary, side="response", redactor=self._redactor
            )
        except (ReplayPrivacyError, ReplayFixtureError):
            if self._redactor is not None:
                self._failed = True
            raise
        # Serialize once before writing so event-size and JSON errors occur at this boundary.
        _canonical({"request": safe_request, "response": safe_response})
        data = {
            "contract_version": 1,
            "boundary": boundary,
            "sequence": self._count,
            "request": safe_request,
            "response": safe_response,
        }
        frame_size = _frame_size(_EXCHANGE, data)
        close_size = _frame_size(
            _CLOSED,
            {"contract_version": 1, "complete": True, "exchange_count": self._count + 1},
        )
        if self._bytes_written + frame_size + close_size > MAX_FIXTURE_BYTES:
            raise ReplayFixtureError(f"fixture exceeds {MAX_FIXTURE_BYTES} bytes")
        self._writer.record(_EXCHANGE, data)
        self._bytes_written += frame_size
        self._count += 1

    def close(self, *, complete: bool = True) -> None:
        if self._closed:
            return
        if not isinstance(complete, bool):
            raise ValueError("complete must be a boolean")
        data = {
            "contract_version": 1,
            "complete": complete and not self._failed,
            "exchange_count": self._count,
        }
        if self._bytes_written + _frame_size(_CLOSED, data) > MAX_FIXTURE_BYTES:
            raise ReplayFixtureError(f"fixture exceeds {MAX_FIXTURE_BYTES} bytes")
        self._writer.record(_CLOSED, data)
        self._writer.close()
        self._closed = True

    def __enter__(self) -> "ReplayRecorder":
        return self

    def __exit__(self, exc_type: object, *_: object) -> None:
        self.close(complete=exc_type is None)


class ReplaySession:
    """Consume a complete fixture without network or external-service fallback."""

    def __init__(
        self,
        exchanges: list[tuple[str, dict[str, object], dict[str, object]]],
        allowlist: dict[str, _BoundaryFields],
        redactor: ReplayRedactor | None = None,
    ) -> None:
        self._exchanges = exchanges
        self._allowlist = allowlist
        self._redactor = redactor
        self._cursor = 0

    @classmethod
    def from_path(
        cls,
        source: Union[str, Path],
        *,
        allowlist: Mapping[str, Mapping[str, Sequence[str]]],
        redactor: ReplayRedactor | None = None,
    ) -> "ReplaySession":
        path = Path(source)
        if path.stat().st_size > MAX_FIXTURE_BYTES:
            raise ReplayFixtureError(f"fixture exceeds {MAX_FIXTURE_BYTES} bytes")
        return cls.from_bytes(path.read_bytes(), allowlist=allowlist, redactor=redactor)

    @classmethod
    def from_bytes(
        cls,
        content: bytes,
        *,
        allowlist: Mapping[str, Mapping[str, Sequence[str]]],
        redactor: ReplayRedactor | None = None,
    ) -> "ReplaySession":
        declared = _boundary_fields(allowlist)
        if redactor is not None and not callable(redactor):
            raise TypeError("redactor must be callable")
        if not isinstance(content, bytes) or len(content) > MAX_FIXTURE_BYTES:
            raise ReplayFixtureError(f"fixture must be bytes no larger than {MAX_FIXTURE_BYTES}")
        lines = content.splitlines()
        if len(lines) < 2:
            raise ReplayFixtureError("fixture is empty or incomplete")
        if len(lines) > MAX_EXCHANGES + 2:
            raise ReplayFixtureError(f"fixture exceeds {MAX_EXCHANGES} exchanges")

        events: list[dict[str, object]] = []
        for line_number, line in enumerate(lines, 1):
            if not line or len(line) > MAX_EVENT_BYTES:
                raise ReplayFixtureError(f"fixture line {line_number} is empty or exceeds the event limit")
            try:
                event = json.loads(
                    line,
                    object_pairs_hook=_unique_object,
                    parse_constant=_reject_json_constant,
                )
            except (UnicodeDecodeError, ValueError, json.JSONDecodeError) as error:
                raise ReplayFixtureError(f"fixture line {line_number} is malformed") from error
            if (
                not isinstance(event, dict)
                or set(event) != {"type", "data"}
                or not isinstance(event.get("data"), dict)
            ):
                raise ReplayFixtureError(f"fixture line {line_number} must contain an event object")
            events.append(event)

        start_data = events[0]["data"]
        if (
            events[0].get("type") != _STARTED
            or set(start_data) != {"contract_version"}
            or type(start_data.get("contract_version")) is not int
            or start_data.get("contract_version") != 1
        ):
            raise ReplayFixtureError("fixture has an unsupported or missing start record")
        if events[-1].get("type") != _CLOSED:
            raise ReplayFixtureError("fixture is missing its close record")
        close_data = events[-1]["data"]
        if (
            set(close_data) != {"contract_version", "complete", "exchange_count"}
            or type(close_data.get("contract_version")) is not int
            or close_data.get("contract_version") != 1
            or close_data.get("complete") is not True
            or type(close_data.get("exchange_count")) is not int
        ):
            raise ReplayFixtureError("fixture is incomplete or has an unsupported version")

        exchanges: list[tuple[str, dict[str, object], dict[str, object]]] = []
        for sequence, event in enumerate(events[1:-1]):
            data = event["data"]
            if (
                event.get("type") != _EXCHANGE
                or set(data)
                != {"contract_version", "boundary", "sequence", "request", "response"}
                or type(data.get("contract_version")) is not int
                or data.get("contract_version") != 1
            ):
                raise ReplayFixtureError("fixture contains an unsupported event")
            if type(data.get("sequence")) is not int or data.get("sequence") != sequence:
                raise ReplayFixtureError("fixture exchange sequence is invalid")
            boundary = data.get("boundary")
            fields = declared.get(boundary) if isinstance(boundary, str) else None
            if fields is None:
                raise ReplayFixtureError("fixture uses an undeclared boundary")
            try:
                request = _allowed_values(
                    data.get("request"), fields.request, label="fixture request"  # type: ignore[arg-type]
                )
                response = _allowed_values(
                    data.get("response"), fields.response, label="fixture response"  # type: ignore[arg-type]
                )
            except ReplayPrivacyError as error:
                raise ReplayFixtureError("fixture contains fields outside its allowlist") from error
            exchanges.append((boundary, request, response))
        if close_data.get("exchange_count") != len(exchanges):
            raise ReplayFixtureError("fixture exchange count does not match its close record")
        return cls(exchanges, declared, redactor)

    @property
    def remaining(self) -> int:
        return len(self._exchanges) - self._cursor

    def call(self, boundary: str, request: Mapping[str, object]) -> dict[str, object]:
        if self._cursor >= len(self._exchanges):
            raise ReplayDivergenceError("replay made an unexpected boundary call after fixture exhaustion")
        expected_boundary, expected_request, response = self._exchanges[self._cursor]
        if boundary != expected_boundary:
            raise ReplayDivergenceError("replay boundary order differs from the fixture")
        fields = self._exchanges_fields(boundary)
        actual = _redacted_values(
            request, fields.request, boundary=boundary, side="request", redactor=self._redactor
        )
        if _canonical(actual) != _canonical(expected_request):
            raise ReplayDivergenceError("replay request differs from the recorded allowlisted fields")
        self._cursor += 1
        return json.loads(_canonical(response))

    def _exchanges_fields(self, boundary: str) -> _BoundaryFields:
        return self._allowlist[boundary]

    def finish(self) -> None:
        """Assert that the application consumed every recorded boundary exactly once."""
        if self.remaining:
            raise ReplayDivergenceError(f"replay finished with {self.remaining} unconsumed exchange(s)")


__all__ = [
    "ReplayRedactor",
    "ReplayRecorder",
    "ReplaySession",
    "ReplayFixtureError",
    "ReplayPrivacyError",
    "ReplayDivergenceError",
    "MAX_FIXTURE_BYTES",
    "MAX_FIELD_VALUE_BYTES",
]
