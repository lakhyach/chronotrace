"""Record and replay one synthetic Python tool boundary without network access."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Callable

from chronotrace import ReplayRecorder, ReplaySession

BOUNDARY = "inventory.lookup"
ALLOWLIST = {
    BOUNDARY: {
        "request": ("sku",),
        "response": ("available",),
    }
}


def lookup_inventory(sku: str) -> dict[str, int]:
    """Return a synthetic inventory response for the local example."""
    return {"available": 17 if sku == "CT-42" else 0}


def inventory_workflow(lookup: Callable[[str], dict[str, int]]) -> dict[str, int]:
    return lookup("CT-42")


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

    request = {"sku": "CT-42"}
    with ReplayRecorder(path, allowlist=ALLOWLIST) as recorder:
        response = lookup_inventory(**request)
        recorder.record(BOUNDARY, request, response)

    session = ReplaySession.from_path(path, allowlist=ALLOWLIST)
    replayed = inventory_workflow(
        lambda sku: session.call(BOUNDARY, {"sku": sku})
    )
    session.finish()
    if replayed != response:
        raise SystemExit("replayed output differed from the recorded output")

    print(f"Recorded and replayed {BOUNDARY}: {replayed}")
    print(f"Fixture: {path}")


if __name__ == "__main__":
    main()
