"""Integration checks for the maintained boundary replay application harness."""

from __future__ import annotations

import http.client
import io
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPOSITORY_ROOT))
sys.path.insert(0, str(REPOSITORY_ROOT / "sdks" / "python"))

from chronotrace import ReplayDivergenceError, ReplayRecorder, ReplaySession  # noqa: E402
from examples.python import replay_boundary  # noqa: E402


class ReplayApplicationIntegrationTests(unittest.TestCase):
    def test_harness_replays_redacted_dependency_without_live_fallback(self):
        fixture = io.BytesIO()
        redactor = replay_boundary.redact_fixture_value

        with ReplayRecorder(
            fixture,
            allowlist=replay_boundary.ALLOWLIST,
            redactor=redactor,
        ) as recorder:
            def record_lookup(sku: str) -> dict[str, int]:
                response = replay_boundary.lookup_inventory(sku)
                recorder.record(replay_boundary.BOUNDARY, {"sku": sku}, response)
                return response

            expected = replay_boundary.inventory_workflow(
                record_lookup, lambda: replay_boundary.FIXED_TIME
            )

        self.assertNotIn(b"CT-42", fixture.getvalue())
        session = ReplaySession.from_bytes(
            fixture.getvalue(), allowlist=replay_boundary.ALLOWLIST, redactor=redactor
        )

        def forbidden_live_lookup(_sku: str) -> dict[str, int]:
            raise AssertionError("replay attempted to call the live inventory dependency")

        # Guard both the app's live provider and the standard-library HTTP transport.
        with patch.object(replay_boundary, "lookup_inventory", forbidden_live_lookup):
            with patch.object(
                http.client.HTTPConnection,
                "connect",
                side_effect=AssertionError("replay attempted a live HTTP connection"),
            ):
                actual = replay_boundary.inventory_workflow(
                    lambda sku: replay_boundary.replay_inventory_lookup(session, sku),
                    lambda: replay_boundary.FIXED_TIME,
                )

        session.finish()
        self.assertEqual(actual, expected)

    def test_divergence_and_exhaustion_raise_without_live_dependency(self):
        fixture = io.BytesIO()
        with ReplayRecorder(fixture, allowlist=replay_boundary.ALLOWLIST) as recorder:
            recorder.record("inventory.lookup", {"sku": "CT-42"}, {"available": 17})

        def forbidden_live_lookup(_sku: str) -> dict[str, int]:
            raise AssertionError("replay attempted to call the live inventory dependency")

        session = ReplaySession.from_bytes(
            fixture.getvalue(), allowlist=replay_boundary.ALLOWLIST
        )
        with patch.object(replay_boundary, "lookup_inventory", forbidden_live_lookup):
            with self.assertRaises(ReplayDivergenceError):
                replay_boundary.replay_inventory_lookup(session, "CT-99")
            self.assertEqual(
                replay_boundary.replay_inventory_lookup(session, "CT-42"),
                {"available": 17},
            )
            with self.assertRaises(ReplayDivergenceError):
                replay_boundary.replay_inventory_lookup(session, "CT-42")
        session.finish()


if __name__ == "__main__":
    unittest.main()
