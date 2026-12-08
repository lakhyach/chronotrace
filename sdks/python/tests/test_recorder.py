import io
import asyncio
import json
import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from chronotrace import (  # noqa: E402
    CaptureCloseError,
    CaptureWriter,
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


if __name__ == "__main__":
    unittest.main()
