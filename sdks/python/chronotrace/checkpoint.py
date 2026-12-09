"""Opt-in references for application-owned, externally stored checkpoints.

ChronoTrace stores checkpoint metadata only. The application owns snapshot
serialization, storage, privacy controls, compatibility, and restoration.
"""

from __future__ import annotations

import hashlib
import hmac
import re
from dataclasses import dataclass
from typing import Protocol

CHECKPOINT_EVENT = "chronotrace.checkpoint.reference"
CHECKPOINT_CONTRACT_VERSION = 1
MAX_CHECKPOINT_BYTES = 64 * 1024 * 1024
_DIGEST = re.compile(r"^[0-9a-f]{64}$")


class CheckpointError(ValueError):
    """A checkpoint reference or application snapshot is invalid."""


class CheckpointCompatibilityError(CheckpointError):
    """The snapshot does not match the application's declared version."""


class Checkpointable(Protocol):
    """Application-owned serialization hooks for an explicit checkpoint."""

    @property
    def application_id(self) -> str: ...

    @property
    def application_version(self) -> str: ...

    @property
    def state_schema_version(self) -> int: ...

    def create_checkpoint(self) -> bytes: ...

    def restore_checkpoint(self, snapshot: bytes) -> None: ...


def _bounded_text(value: object, label: str, limit: int = 256) -> str:
    if not isinstance(value, str) or not value.strip():
        raise CheckpointError(f"{label} must be a non-empty string")
    try:
        size = len(value.encode("utf-8"))
    except UnicodeEncodeError as error:
        raise CheckpointError(f"{label} must be valid UTF-8") from error
    if size > limit:
        raise CheckpointError(f"{label} exceeds {limit} UTF-8 bytes")
    return value


def _schema_version(value: object) -> int:
    if type(value) is not int or value < 1 or value > 2**31 - 1:
        raise CheckpointError("state_schema_version must be a positive 32-bit integer")
    return value


def _prefix_count(value: object) -> int:
    if type(value) is not int or value < 0 or value > 2**63 - 1:
        raise CheckpointError("trace_prefix_count must be a non-negative 64-bit integer")
    return value


def _snapshot_bytes(snapshot: object) -> bytes:
    if not isinstance(snapshot, bytes):
        raise CheckpointError("application checkpoint must be serialized to bytes")
    if len(snapshot) > MAX_CHECKPOINT_BYTES:
        raise CheckpointError(f"checkpoint exceeds {MAX_CHECKPOINT_BYTES} bytes")
    return snapshot


@dataclass(frozen=True)
class CheckpointReference:
    """Versioned metadata binding an opaque application snapshot to a trace prefix."""

    checkpoint_id: str
    application_id: str
    application_version: str
    state_schema_version: int
    trace_prefix_count: int
    snapshot_size_bytes: int
    snapshot_sha256: str
    contract_version: int = CHECKPOINT_CONTRACT_VERSION

    def __post_init__(self) -> None:
        _bounded_text(self.checkpoint_id, "checkpoint_id")
        _bounded_text(self.application_id, "application_id")
        _bounded_text(self.application_version, "application_version")
        _schema_version(self.state_schema_version)
        _prefix_count(self.trace_prefix_count)
        if (
            type(self.snapshot_size_bytes) is not int
            or not 0 <= self.snapshot_size_bytes <= MAX_CHECKPOINT_BYTES
        ):
            raise CheckpointError("snapshot_size_bytes is outside the supported range")
        if not isinstance(self.snapshot_sha256, str) or not _DIGEST.fullmatch(self.snapshot_sha256):
            raise CheckpointError("snapshot_sha256 must be a lowercase SHA-256 digest")
        if (
            type(self.contract_version) is not int
            or self.contract_version != CHECKPOINT_CONTRACT_VERSION
        ):
            raise CheckpointError("unsupported checkpoint contract version")

    @classmethod
    def from_snapshot(
        cls,
        snapshot: bytes,
        *,
        checkpoint_id: str,
        application_id: str,
        application_version: str,
        state_schema_version: int,
        trace_prefix_count: int,
    ) -> "CheckpointReference":
        payload = _snapshot_bytes(snapshot)
        return cls(
            checkpoint_id=checkpoint_id,
            application_id=application_id,
            application_version=application_version,
            state_schema_version=state_schema_version,
            trace_prefix_count=trace_prefix_count,
            snapshot_size_bytes=len(payload),
            snapshot_sha256=hashlib.sha256(payload).hexdigest(),
        )

    @classmethod
    def from_event(cls, event: object) -> "CheckpointReference":
        if not isinstance(event, dict) or set(event) != {"type", "data"}:
            raise CheckpointError("checkpoint reference must be a canonical event")
        if event.get("type") != CHECKPOINT_EVENT or not isinstance(event.get("data"), dict):
            raise CheckpointError("event is not a checkpoint reference")
        data = event["data"]
        expected = {
            "contract_version",
            "checkpoint_id",
            "application_id",
            "application_version",
            "state_schema_version",
            "trace_prefix_count",
            "snapshot_size_bytes",
            "snapshot_sha256",
        }
        if set(data) != expected:
            raise CheckpointError("checkpoint reference fields do not match the contract")
        return cls(**data)

    def to_event(self) -> dict[str, object]:
        return {
            "type": CHECKPOINT_EVENT,
            "data": {
                "contract_version": self.contract_version,
                "checkpoint_id": self.checkpoint_id,
                "application_id": self.application_id,
                "application_version": self.application_version,
                "state_schema_version": self.state_schema_version,
                "trace_prefix_count": self.trace_prefix_count,
                "snapshot_size_bytes": self.snapshot_size_bytes,
                "snapshot_sha256": self.snapshot_sha256,
            },
        }

    def verify_snapshot(
        self,
        snapshot: bytes,
        *,
        application_id: str,
        application_version: str,
        state_schema_version: int,
    ) -> None:
        payload = _snapshot_bytes(snapshot)
        application_id = _bounded_text(application_id, "application_id")
        application_version = _bounded_text(application_version, "application_version")
        state_schema_version = _schema_version(state_schema_version)
        if (
            application_id != self.application_id
            or application_version != self.application_version
            or state_schema_version != self.state_schema_version
        ):
            raise CheckpointCompatibilityError(
                "checkpoint does not match the application's declared version"
            )
        digest = hashlib.sha256(payload).hexdigest()
        if len(payload) != self.snapshot_size_bytes or not hmac.compare_digest(
            digest, self.snapshot_sha256
        ):
            raise CheckpointError("checkpoint bytes do not match the recorded size and digest")


def create_checkpoint_reference(
    application: Checkpointable,
    *,
    checkpoint_id: str,
    trace_prefix_count: int,
) -> tuple[CheckpointReference, bytes]:
    """Ask an application to serialize its state and return bytes plus a safe reference."""
    snapshot = _snapshot_bytes(application.create_checkpoint())
    reference = CheckpointReference.from_snapshot(
        snapshot,
        checkpoint_id=checkpoint_id,
        application_id=application.application_id,
        application_version=application.application_version,
        state_schema_version=application.state_schema_version,
        trace_prefix_count=trace_prefix_count,
    )
    return reference, snapshot


def restore_checkpoint(
    application: Checkpointable,
    reference: CheckpointReference,
    snapshot: bytes,
) -> None:
    """Verify compatibility and integrity before invoking the application's restore hook."""
    reference.verify_snapshot(
        snapshot,
        application_id=application.application_id,
        application_version=application.application_version,
        state_schema_version=application.state_schema_version,
    )
    application.restore_checkpoint(snapshot)


__all__ = [
    "CHECKPOINT_EVENT",
    "CHECKPOINT_CONTRACT_VERSION",
    "MAX_CHECKPOINT_BYTES",
    "CheckpointError",
    "CheckpointCompatibilityError",
    "Checkpointable",
    "CheckpointReference",
    "create_checkpoint_reference",
    "restore_checkpoint",
]
