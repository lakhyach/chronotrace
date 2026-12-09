"""Demonstrate a synthetic application-owned checkpoint paired with a trace prefix.

The example keeps snapshot bytes in memory. A real application must choose and
secure its own durable snapshot store before sharing or persisting checkpoint data.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path

from chronotrace import (
    CheckpointReference,
    TraceWriter,
    create_checkpoint_reference,
    restore_checkpoint,
)


@dataclass
class CounterApplication:
    value: int = 0
    application_id = "chronotrace.example.counter"
    application_version = "0.1.0"
    state_schema_version = 1

    def increment(self, amount: int = 1) -> None:
        self.value += amount

    def create_checkpoint(self) -> bytes:
        return json.dumps({"value": self.value}, separators=(",", ":")).encode("utf-8")

    def restore_checkpoint(self, snapshot: bytes) -> None:
        state = json.loads(snapshot)
        if not isinstance(state, dict) or set(state) != {"value"}:
            raise ValueError("counter checkpoint schema is invalid")
        value = state["value"]
        if type(value) is not int or value < 0:
            raise ValueError("counter checkpoint value is invalid")
        self.value = value


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", nargs="?", default="checkpoint-demo.jsonl")
    args = parser.parse_args()
    trace_path = Path(args.trace)

    live = CounterApplication()
    with TraceWriter(trace_path, unified=False) as writer:
        writer.record("counter.incremented", {"value": live.value})
        live.increment()
        writer.record("counter.incremented", {"value": live.value})
        live.increment()

        # This count is the number of event records before the checkpoint marker.
        prefix_count = 2
        reference, snapshot_bytes = create_checkpoint_reference(
            live,
            checkpoint_id="counter-checkpoint-1",
            trace_prefix_count=prefix_count,
        )
        checkpoint_event = reference.to_event()
        writer.record(checkpoint_event["type"], checkpoint_event["data"])

        live.increment()
        writer.record("counter.incremented", {"value": live.value})

    events = [json.loads(line) for line in trace_path.read_text(encoding="utf-8").splitlines()]
    marker_index = next(
        index
        for index, event in enumerate(events)
        if event["type"] == "chronotrace.checkpoint.reference"
    )
    restored_reference = CheckpointReference.from_event(events[marker_index])
    if restored_reference.trace_prefix_count != marker_index:
        raise SystemExit("checkpoint reference does not point to its recorded event prefix")
    prefix = events[:restored_reference.trace_prefix_count]

    branch = CounterApplication()
    restore_checkpoint(branch, restored_reference, snapshot_bytes)
    branch.increment(10)
    if live.value != 3 or branch.value != 12:
        raise SystemExit("forked application state did not evolve independently")

    fork_path = trace_path.with_name(f"{trace_path.stem}-fork{trace_path.suffix}")
    with TraceWriter(fork_path, unified=False) as fork_writer:
        for event in prefix:
            fork_writer.record(event["type"], event["data"])
        fork_writer.record(events[marker_index]["type"], events[marker_index]["data"])
        fork_writer.record("counter.branch", {"value": branch.value})

    print(f"Trace prefix events: {restored_reference.trace_prefix_count}")
    print(f"Checkpoint bytes kept outside the trace: {len(snapshot_bytes)}")
    print(f"Original state after checkpoint: {live.value}")
    print(f"Forked state after restore and branch: {branch.value}")
    print(f"Trace: {trace_path}")
    print(f"Fork trace: {fork_path}")


if __name__ == "__main__":
    main()
