"""Record and replay one synthetic Python tool boundary without network access."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Callable, Mapping

from chronotrace import ReplayRecorder, ReplayRedactor, ReplaySession

BOUNDARY = "inventory.lookup"
ALLOWLIST = {
    BOUNDARY: {
        "request": ("sku",),
        "response": ("available",),
    }
}
FIXED_TIME = "2030-01-02T03:04:05Z"


def redact_fixture_value(
    _boundary: str, _side: str, field: str, value: object
) -> object:
    """Mask the example SKU in the fixture; this is not general secret detection."""
    return "[redacted]" if field == "sku" else value


def lookup_inventory(sku: str) -> dict[str, int]:
    """Return a synthetic inventory response for the local example."""
    return {"available": 17 if sku == "CT-42" else 0}


def inventory_workflow(
    lookup: Callable[[str], Mapping[str, object]],
    clock: Callable[[], str],
) -> dict[str, object]:
    stock = lookup("CT-42")
    return {"sku": "CT-42", **stock, "observed_at": clock()}


def replay_inventory_lookup(session: ReplaySession, sku: str) -> dict[str, object]:
    """Resolve only from the fixture; there is deliberately no live fallback."""
    return session.call(BOUNDARY, {"sku": sku})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "trace",
        nargs="?",
        default="replay-fixture.jsonl",
        help="fixture path (default: replay-fixture.jsonl)",
    )
    args = parser.parse_args()
    path = Path(args.trace)

    redactor: ReplayRedactor = redact_fixture_value
    with ReplayRecorder(path, allowlist=ALLOWLIST, redactor=redactor) as recorder:
        def record_lookup(sku: str) -> dict[str, int]:
            response = lookup_inventory(sku)
            recorder.record(BOUNDARY, {"sku": sku}, response)
            return response

        recorded_output = inventory_workflow(record_lookup, lambda: FIXED_TIME)

    session = ReplaySession.from_path(path, allowlist=ALLOWLIST, redactor=redactor)
    replayed = inventory_workflow(
        lambda sku: replay_inventory_lookup(session, sku),
        lambda: FIXED_TIME,
    )
    session.finish()
    if replayed != recorded_output:
        raise SystemExit("replayed output differed from the recorded output")

    print(f"Recorded and replayed {BOUNDARY}: {replayed}")
    print(f"Fixture: {path}")


if __name__ == "__main__":
    main()
