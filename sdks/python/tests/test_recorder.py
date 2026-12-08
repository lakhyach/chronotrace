import io
import asyncio
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from chronotrace import (  # noqa: E402
    CaptureCloseError,
    CaptureWriter,
    ReplayDivergenceError,
    ReplayFixtureError,
    ReplayPrivacyError,
    ReplayRecorder,
    ReplaySession,
    TraceWriter,
    UNIFIED_HEADER,
)


class TraceWriterTests(unittest.TestCase):
    def test_writes_spec_header_and_canonical_events(self):
        output = io.BytesIO()
        with TraceWriter(output) as writer:
            writer.record("user.message", {"content": "hello 雪"}, id="native-1")
        lines = output.getvalue().decode("utf-8").splitlines()
        self.assertEqual(json.loads(lines[0]), UNIFIED_HEADER)
        event = json.loads(lines[1])
        self.assertEqual(event, {"type": "user.message", "id": "native-1", "data": {"content": "hello 雪"}})
        self.assertNotIn("timestamp", event)

    def test_canonical_mode_and_validation(self):
        output = io.BytesIO()
        writer = TraceWriter(output, unified=False)
        writer.record("assistant.message", {"content": "ok"})
        with self.assertRaises(ValueError):
            writer.record("", {})
        writer.close()
        with self.assertRaises(ValueError):
            writer.record("user.message", {})
        self.assertEqual(len(output.getvalue().splitlines()), 1)

    def test_enforces_event_size_bound(self):
        writer = TraceWriter(io.BytesIO(), unified=False)
        with self.assertRaises(ValueError):
            writer.record("user.message", {"content": "x" * (16 * 1024 * 1024)})


class CaptureWriterTests(unittest.TestCase):
    def test_records_sync_success_and_failure_without_private_values(self):
        output = io.BytesIO()
        capture = CaptureWriter(
            output, capture_id="capture-test", source="unit-test", queue_capacity=16
        )
        with capture.operation("http.get"):
            private_response = "private response"
        self.assertEqual(private_response, "private response")

        private_error = ValueError("private exception detail")
        with self.assertRaises(ValueError) as raised:
            with capture.operation("model.request"):
                raise private_error
        self.assertIs(raised.exception, private_error)
        stats = capture.close()

        events = [json.loads(line) for line in output.getvalue().decode().splitlines()]
        self.assertEqual(stats.dropped_events, 0)
        self.assertTrue(events[-1]["data"]["complete"])
        self.assertEqual(
            [event["data"]["sequence"] for event in events], list(range(len(events)))
        )
        self.assertIn("chronotrace.operation.completed", [event["type"] for event in events])
        failure = next(event for event in events if event["type"] == "chronotrace.operation.failed")
        self.assertEqual(failure["data"]["error"]["kind"], "application_error")
        trace_text = output.getvalue().decode()
        self.assertNotIn("private response", trace_text)
        self.assertNotIn("private exception detail", trace_text)

    def test_async_operation_uses_same_canonical_event_contract(self):
        output = io.BytesIO()
        capture = CaptureWriter(
            output, capture_id="capture-async", source="async-test", queue_capacity=8
        )

        async def run_operation():
            async with capture.async_operation("agent.step"):
                await asyncio.sleep(0)
                return "result stays with caller"

        self.assertEqual(asyncio.run(run_operation()), "result stays with caller")
        capture.close()
        events = [json.loads(line) for line in output.getvalue().decode().splitlines()]
        self.assertEqual(events[1]["type"], "chronotrace.operation.started")
        self.assertEqual(events[2]["type"], "chronotrace.operation.completed")
        self.assertTrue(events[-1]["data"]["complete"])

    def test_async_close_waits_for_active_operation_without_blocking_event_loop(self):
        output = io.BytesIO()
        capture = CaptureWriter(
            output, capture_id="capture-async-close", source="async-close-test", queue_capacity=8
        )

        async def run_operations():
            entered = asyncio.Event()
            release = asyncio.Event()

            async def operation():
                async with capture.async_operation("async-active"):
                    entered.set()
                    await release.wait()

            operation_task = asyncio.create_task(operation())
            await entered.wait()
            close_task = asyncio.create_task(capture.aclose())
            await asyncio.sleep(0)
            self.assertFalse(close_task.done())
            release.set()
            await operation_task
            return await close_task

        stats = asyncio.run(run_operations())
        events = [json.loads(line) for line in output.getvalue().decode().splitlines()]
        self.assertEqual(stats.unmatched_operations, 0)
        self.assertEqual(events[-1]["type"], "chronotrace.capture.closed")
        self.assertTrue(events[-1]["data"]["complete"])

    def test_full_queue_reports_drops_and_unmatched_operations(self):
        class SlowStream:
            def __init__(self):
                self.entered = threading.Event()
                self.release = threading.Event()
                self.output = io.BytesIO()
                self.first_write = True

            def write(self, payload):
                if self.first_write:
                    self.first_write = False
                    self.entered.set()
                    if not self.release.wait(timeout=5):
                        raise TimeoutError("test did not release the slow writer")
                return self.output.write(payload)

            def flush(self):
                return None

        stream = SlowStream()
        capture = CaptureWriter(
            stream, capture_id="capture-slow", source="slow-test", queue_capacity=1
        )
        self.assertTrue(stream.entered.wait(timeout=5))
        with capture.operation("first"):
            pass
        with capture.operation("second"):
            pass
        self.assertGreaterEqual(capture.dropped_events, 2)
        stream.release.set()
        stats = capture.close()

        events = [json.loads(line) for line in stream.output.getvalue().decode().splitlines()]
        self.assertGreaterEqual(stats.dropped_events, 2)
        self.assertGreaterEqual(stats.unmatched_operations, 1)
        self.assertEqual(events[-2]["type"], "chronotrace.capture.truncated")
        self.assertEqual(events[-1]["type"], "chronotrace.capture.closed")
        self.assertFalse(events[-1]["data"]["complete"])

    def test_sink_failure_does_not_change_wrapped_operation_result(self):
        class FailingStream:
            def write(self, _payload):
                raise OSError("injected sink failure")

            def flush(self):
                return None

        capture = CaptureWriter(
            FailingStream(), capture_id="capture-fail", source="failure-test", queue_capacity=4
        )
        with capture.operation("operation"):
            result = 42
        self.assertEqual(result, 42)
        with self.assertRaises(CaptureCloseError):
            capture.close()

    def test_close_waits_for_active_operations_and_rejects_new_ones(self):
        output = io.BytesIO()
        capture = CaptureWriter(
            output, capture_id="capture-close", source="close-test", queue_capacity=8
        )
        entered = threading.Event()
        release = threading.Event()

        def active_operation():
            with capture.operation("active"):
                entered.set()
                release.wait(timeout=5)

        worker = threading.Thread(target=active_operation)
        worker.start()
        self.assertTrue(entered.wait(timeout=5))
        closed = threading.Event()
        closer = threading.Thread(target=lambda: (capture.close(), closed.set()))
        closer.start()
        self.assertFalse(closed.wait(timeout=0.05))
        release.set()
        worker.join(timeout=5)
        closer.join(timeout=5)
        self.assertTrue(closed.is_set())
        with self.assertRaises(RuntimeError):
            with capture.operation("too-late"):
                pass

    def test_close_inside_wrapped_operation_fails_fast_without_deadlock(self):
        output = io.BytesIO()
        capture = CaptureWriter(
            output, capture_id="capture-reentrant-close", source="close-test", queue_capacity=8
        )
        with self.assertRaisesRegex(RuntimeError, "inside a wrapped operation"):
            with capture.operation("self-closing"):
                capture.close()
        stats = capture.close()
        self.assertEqual(stats.unmatched_operations, 0)


class ReplayTests(unittest.TestCase):
    ALLOWLIST = {
        "inventory.lookup": {
            "request": ("sku",),
            "response": ("available",),
        }
    }

    def fixture(self) -> bytes:
        output = io.BytesIO()
        with ReplayRecorder(output, allowlist=self.ALLOWLIST) as recorder:
            recorder.record("inventory.lookup", {"sku": "CT-42"}, {"available": 17})
        return output.getvalue()

    def test_replays_allowlisted_boundary_offline_and_consumes_fixture(self):
        session = ReplaySession.from_bytes(self.fixture(), allowlist=self.ALLOWLIST)
        result = session.call("inventory.lookup", {"sku": "CT-42"})
        session.finish()
        self.assertEqual(result, {"available": 17})
        self.assertEqual(session.remaining, 0)

    def test_replay_harness_repeats_with_an_injected_clock_and_no_live_fallback(self):
        fixed_time = "2030-01-02T03:04:05Z"
        output = io.BytesIO()
        allowlist = self.ALLOWLIST
        live_calls = []

        def live_lookup(sku: str) -> dict[str, int]:
            live_calls.append(sku)
            return {"available": 17}

        with ReplayRecorder(output, allowlist=allowlist) as recorder:
            response = live_lookup("CT-42")
            recorder.record("inventory.lookup", {"sku": "CT-42"}, response)

        recorded_output = {"sku": "CT-42", **response, "observed_at": fixed_time}
        live_calls.clear()
        replay_outputs = []
        for _ in range(2):
            session = ReplaySession.from_bytes(output.getvalue(), allowlist=allowlist)
            tool_result = session.call("inventory.lookup", {"sku": "CT-42"})
            replay_outputs.append(
                {"sku": "CT-42", **tool_result, "observed_at": fixed_time}
            )
            session.finish()

        self.assertEqual(replay_outputs, [recorded_output, recorded_output])
        self.assertEqual(live_calls, [])

    def test_rejects_out_of_order_boundary_calls(self):
        allowlist = {
            **self.ALLOWLIST,
            "inventory.reserve": {"request": ("sku",), "response": ("reserved",)},
        }
        output = io.BytesIO()
        with ReplayRecorder(output, allowlist=allowlist) as recorder:
            recorder.record("inventory.lookup", {"sku": "CT-42"}, {"available": 17})
            recorder.record("inventory.reserve", {"sku": "CT-42"}, {"reserved": True})
        session = ReplaySession.from_bytes(output.getvalue(), allowlist=allowlist)
        with self.assertRaises(ReplayDivergenceError):
            session.call("inventory.reserve", {"sku": "CT-42"})
        self.assertEqual(session.remaining, 2)

    def test_round_trips_a_local_fixture_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "replay.jsonl"
            with ReplayRecorder(path, allowlist=self.ALLOWLIST) as recorder:
                recorder.record("inventory.lookup", {"sku": "CT-42"}, {"available": 17})
            session = ReplaySession.from_path(path, allowlist=self.ALLOWLIST)
            self.assertEqual(session.call("inventory.lookup", {"sku": "CT-42"}), {"available": 17})
            session.finish()

    def test_rejects_unallowlisted_and_nested_values_before_serialization(self):
        output = io.BytesIO()
        recorder = ReplayRecorder(output, allowlist=self.ALLOWLIST)
        with self.assertRaises(ReplayPrivacyError):
            recorder.record(
                "inventory.lookup",
                {"sku": "CT-42", "authorization": "private-token"},
                {"available": 17},
            )
        with self.assertRaises(ReplayPrivacyError):
            recorder.record("inventory.lookup", {"sku": "CT-42"}, {"available": {"secret": 17}})
        with self.assertRaises(ReplayFixtureError):
            recorder.record("inventory.lookup", {"sku": "x" * (1024 * 1024 + 1)}, {"available": 17})
        recorder.close(complete=False)
        self.assertNotIn(b"private-token", output.getvalue())
        with self.assertRaises(ReplayFixtureError):
            ReplaySession.from_bytes(output.getvalue(), allowlist=self.ALLOWLIST)

    def test_redactor_runs_before_write_and_again_for_replay_requests(self):
        output = io.BytesIO()
        calls = []

        def redact(boundary, side, field, value):
            calls.append((boundary, side, field))
            return "[redacted]" if isinstance(value, str) else value

        with ReplayRecorder(output, allowlist=self.ALLOWLIST, redactor=redact) as recorder:
            recorder.record("inventory.lookup", {"sku": "private-sku"}, {"available": 17})

        fixture = output.getvalue()
        self.assertNotIn(b"private-sku", fixture)
        self.assertIn(b"[redacted]", fixture)
        session = ReplaySession.from_bytes(fixture, allowlist=self.ALLOWLIST, redactor=redact)
        self.assertEqual(session.call("inventory.lookup", {"sku": "private-sku"}), {"available": 17})
        session.finish()
        self.assertEqual(
            calls,
            [
                ("inventory.lookup", "request", "sku"),
                ("inventory.lookup", "response", "available"),
                ("inventory.lookup", "request", "sku"),
            ],
        )

    def test_redaction_failure_latches_fixture_incomplete_without_leaking_error(self):
        output = io.BytesIO()

        def broken_redactor(_boundary, _side, _field, _value):
            raise RuntimeError("private-token-must-not-escape")

        recorder = ReplayRecorder(output, allowlist=self.ALLOWLIST, redactor=broken_redactor)
        with self.assertRaises(ReplayPrivacyError) as raised:
            recorder.record("inventory.lookup", {"sku": "CT-42"}, {"available": 17})
        self.assertNotIn("private-token", str(raised.exception))
        recorder.close()
        self.assertNotIn(b"CT-42", output.getvalue())
        with self.assertRaises(ReplayFixtureError):
            ReplaySession.from_bytes(output.getvalue(), allowlist=self.ALLOWLIST)

    def test_invalid_redactor_output_fails_closed(self):
        output = io.BytesIO()
        recorder = ReplayRecorder(
            output,
            allowlist=self.ALLOWLIST,
            redactor=lambda _boundary, _side, _field, _value: {"nested": "value"},
        )
        with self.assertRaises(ReplayPrivacyError):
            recorder.record("inventory.lookup", {"sku": "CT-42"}, {"available": 17})
        recorder.close()
        with self.assertRaises(ReplayFixtureError):
            ReplaySession.from_bytes(output.getvalue(), allowlist=self.ALLOWLIST)

    def test_rejects_divergence_without_consuming_the_expected_exchange(self):
        session = ReplaySession.from_bytes(self.fixture(), allowlist=self.ALLOWLIST)
        with self.assertRaises(ReplayDivergenceError):
            session.call("inventory.lookup", {"sku": "CT-99"})
        self.assertEqual(session.remaining, 1)
        self.assertEqual(session.call("inventory.lookup", {"sku": "CT-42"}), {"available": 17})
        session.finish()

    def test_rejects_extra_calls_and_unconsumed_exchanges(self):
        session = ReplaySession.from_bytes(self.fixture(), allowlist=self.ALLOWLIST)
        with self.assertRaises(ReplayDivergenceError):
            session.finish()
        session.call("inventory.lookup", {"sku": "CT-42"})
        with self.assertRaises(ReplayDivergenceError):
            session.call("inventory.lookup", {"sku": "CT-42"})

    def test_rejects_incomplete_malformed_and_unsupported_fixtures(self):
        fixture = self.fixture()
        without_close = b"\n".join(fixture.splitlines()[:-1])
        with self.assertRaises(ReplayFixtureError):
            ReplaySession.from_bytes(without_close, allowlist=self.ALLOWLIST)
        with self.assertRaises(ReplayFixtureError):
            ReplaySession.from_bytes(fixture + b"{broken\n", allowlist=self.ALLOWLIST)
        unsupported = fixture.replace(b'"contract_version":1', b'"contract_version":2', 1)
        with self.assertRaises(ReplayFixtureError):
            ReplaySession.from_bytes(unsupported, allowlist=self.ALLOWLIST)
        duplicate_key = fixture.replace(
            b'"sku":"CT-42"', b'"sku":"CT-42","sku":"private-value"', 1
        )
        with self.assertRaises(ReplayFixtureError):
            ReplaySession.from_bytes(duplicate_key, allowlist=self.ALLOWLIST)
        bad_sequence = fixture.replace(b'"sequence":0', b'"sequence":2', 1)
        with self.assertRaises(ReplayFixtureError):
            ReplaySession.from_bytes(bad_sequence, allowlist=self.ALLOWLIST)
        nonstandard_number = fixture.replace(b'"available":17', b'"available":NaN', 1)
        with self.assertRaises(ReplayFixtureError):
            ReplaySession.from_bytes(nonstandard_number, allowlist=self.ALLOWLIST)

    def test_rejects_fixtures_above_the_size_limit_before_parsing(self):
        with patch("chronotrace.replay.MAX_FIXTURE_BYTES", 8):
            with self.assertRaisesRegex(ReplayFixtureError, "no larger than"):
                ReplaySession.from_bytes(b"{" * 9, allowlist=self.ALLOWLIST)


if __name__ == "__main__":
    unittest.main()
