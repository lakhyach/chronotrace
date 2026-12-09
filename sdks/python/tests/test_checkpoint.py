from __future__ import annotations

import unittest
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from chronotrace import checkpoint

from chronotrace import (
    CheckpointCompatibilityError,
    CheckpointError,
    CheckpointReference,
    create_checkpoint_reference,
    restore_checkpoint,
)


class CounterRuntime:
    application_id = "chronotrace.example.counter"
    application_version = "0.1.0"
    state_schema_version = 1

    def __init__(self, value: int = 0) -> None:
        self.value = value
        self.restore_calls = 0

    def create_checkpoint(self) -> bytes:
        return f"counter:{self.value}".encode("ascii")

    def restore_checkpoint(self, snapshot: bytes) -> None:
        self.restore_calls += 1
        self.value = int(snapshot.decode("ascii").split(":", 1)[1])


class CheckpointReferenceTests(unittest.TestCase):
    def test_checkpoint_restores_through_explicit_application_hook(self) -> None:
        source = CounterRuntime(7)
        reference, payload = create_checkpoint_reference(
            source, checkpoint_id="counter-fork-1", trace_prefix_count=12
        )
        event = reference.to_event()
        restored_reference = CheckpointReference.from_event(event)

        self.assertNotIn(payload.decode("ascii"), str(event))
        self.assertEqual(restored_reference.trace_prefix_count, 12)

        branch = CounterRuntime()
        restore_checkpoint(branch, restored_reference, payload)
        self.assertEqual(branch.value, 7)
        self.assertEqual(branch.restore_calls, 1)

    def test_modified_snapshot_is_rejected_before_restore(self) -> None:
        source = CounterRuntime(7)
        reference, payload = create_checkpoint_reference(
            source, checkpoint_id="counter-fork-1", trace_prefix_count=0
        )
        branch = CounterRuntime()

        with self.assertRaises(CheckpointError):
            restore_checkpoint(branch, reference, payload + b"-tampered")
        self.assertEqual(branch.restore_calls, 0)

    def test_application_or_schema_mismatch_is_rejected_before_restore(self) -> None:
        source = CounterRuntime(7)
        reference, payload = create_checkpoint_reference(
            source, checkpoint_id="counter-fork-1", trace_prefix_count=2
        )
        incompatible = CounterRuntime()
        incompatible.application_version = "0.2.0"

        with self.assertRaises(CheckpointCompatibilityError):
            restore_checkpoint(incompatible, reference, payload)
        self.assertEqual(incompatible.restore_calls, 0)

    def test_bad_reference_contract_and_negative_prefix_are_rejected(self) -> None:
        reference, _ = create_checkpoint_reference(
            CounterRuntime(), checkpoint_id="counter-fork-1", trace_prefix_count=1
        )
        malformed = reference.to_event()
        malformed["data"]["contract_version"] = 2  # type: ignore[index]
        with self.assertRaises(CheckpointError):
            CheckpointReference.from_event(malformed)
        with self.assertRaises(CheckpointError):
            CheckpointReference.from_snapshot(
                b"state",
                checkpoint_id="counter-fork-1",
                application_id="counter",
                application_version="1",
                state_schema_version=1,
                trace_prefix_count=-1,
            )

    def test_snapshot_size_limit_is_enforced(self) -> None:
        with patch.object(checkpoint, "MAX_CHECKPOINT_BYTES", 4):
            with self.assertRaises(CheckpointError):
                CheckpointReference.from_snapshot(
                    b"12345",
                    checkpoint_id="counter-fork-1",
                    application_id="counter",
                    application_version="1",
                    state_schema_version=1,
                    trace_prefix_count=0,
                )


if __name__ == "__main__":
    unittest.main()
