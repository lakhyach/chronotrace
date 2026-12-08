import asyncio
import io
import json
import sys
import threading
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "sdks" / "python"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(ROOT / "benchmarks"))
sys.path.insert(0, str(ROOT / "examples" / "openai_agents"))

from agents import Agent, RunConfig, Runner, set_trace_processors  # noqa: E402
from agents.testing import ScriptedModel, assistant_message, function_call  # noqa: E402
from chronotrace_agents import AgentsTraceProcessor  # noqa: E402
from openai_agents_processor import run as run_benchmark  # noqa: E402
from inventory_workflow import (  # noqa: E402
    EXPECTED_QUANTITY,
    EXPECTED_SKU,
    INVENTORY_REQUEST,
    create_inventory_agent,
)


class AgentsTraceProcessorTests(unittest.TestCase):
    def test_exports_metadata_only_and_flush_does_not_close_processor(self):
        output = io.BytesIO()
        processor = AgentsTraceProcessor(output, queue_capacity=8)
        trace = SimpleNamespace(trace_id="private-trace-id")
        span = SimpleNamespace(
            trace_id="private-trace-id",
            span_id="private-span-id",
            parent_id=None,
            span_data=SimpleNamespace(type="generation", input="private prompt", output="private answer"),
            started_at=datetime(2026, 12, 8, tzinfo=timezone.utc),
            ended_at=datetime(2026, 12, 8, 0, 0, 1, tzinfo=timezone.utc),
        )

        processor.on_trace_start(trace)
        processor.on_span_start(span)
        processor.on_span_end(span)
        processor.force_flush()
        processor.on_trace_end(trace)
        processor.shutdown()

        text = output.getvalue().decode("utf-8")
        events = [json.loads(line) for line in text.splitlines()]
        self.assertIn("chronotrace.openai_agents.span.completed", [item["type"] for item in events])
        self.assertNotIn("private-trace-id", text)
        self.assertNotIn("private-span-id", text)
        self.assertNotIn("private prompt", text)
        self.assertNotIn("private answer", text)
        self.assertTrue(events[-1]["data"]["complete"])
        self.assertEqual(processor.stats.dropped_events, 0)

    def test_scripted_agents_workflow_exports_completed_spans_without_credentials(self):
        output = io.BytesIO()
        processor = AgentsTraceProcessor(output, queue_capacity=64)
        set_trace_processors([processor])
        model = ScriptedModel([[assistant_message("private scripted response")]])
        agent = Agent(name="ChronoTrace adapter test", model=model)

        async def run_workflow():
            return await Runner.run(
                agent,
                "private scripted prompt",
                run_config=RunConfig(
                    tracing_disabled=False,
                    trace_include_sensitive_data=False,
                    workflow_name="processor regression",
                ),
            )

        result = asyncio.run(run_workflow())
        model.assert_complete()
        self.assertEqual(result.final_output, "private scripted response")
        processor.force_flush()
        processor.shutdown()

        text = output.getvalue().decode("utf-8")
        events = [json.loads(line) for line in text.splitlines()]
        self.assertTrue(any(item["type"] == "chronotrace.openai_agents.span.completed" for item in events))
        self.assertNotIn("private scripted prompt", text)
        self.assertNotIn("private scripted response", text)
        self.assertTrue(events[-1]["data"]["complete"])

    def test_maintained_inventory_workflow_runs_tool_and_exports_only_span_type(self):
        output = io.BytesIO()
        processor = AgentsTraceProcessor(output, queue_capacity=64)
        model = ScriptedModel(
            [
                [function_call("lookup_inventory", {"sku": EXPECTED_SKU}, call_id="inventory-call")],
                [assistant_message(f"{EXPECTED_SKU}: {EXPECTED_QUANTITY} units")],
            ]
        )
        set_trace_processors([processor])

        async def run_workflow():
            return await Runner.run(
                create_inventory_agent(model),
                INVENTORY_REQUEST,
                run_config=RunConfig(
                    tracing_disabled=False,
                    trace_include_sensitive_data=False,
                    workflow_name="inventory workflow regression",
                ),
            )

        try:
            result = asyncio.run(run_workflow())
            model.assert_complete()
            self.assertEqual(result.final_output, f"{EXPECTED_SKU}: {EXPECTED_QUANTITY} units")
            processor.force_flush()
        finally:
            processor.shutdown()
            set_trace_processors([])

        text = output.getvalue().decode("utf-8")
        events = [json.loads(line) for line in text.splitlines()]
        function_spans = [
            event for event in events
            if event["type"] == "chronotrace.openai_agents.span.started"
            and event["data"].get("span_type") == "function"
        ]
        self.assertTrue(function_spans)
        self.assertNotIn(EXPECTED_SKU, text)
        self.assertNotIn(INVENTORY_REQUEST, text)
        self.assertTrue(events[-1]["data"]["complete"])

    def test_queue_overflow_is_written_as_an_incomplete_trace(self):
        class SlowStream(io.BytesIO):
            def __init__(self):
                super().__init__()
                self.write_started = threading.Event()
                self.release_write = threading.Event()
                self._first = True

            def write(self, data):
                if self._first:
                    self._first = False
                    self.write_started.set()
                    self.release_write.wait(timeout=2)
                return super().write(data)

        output = SlowStream()
        processor = AgentsTraceProcessor(output, queue_capacity=1)
        try:
            processor.on_trace_start(SimpleNamespace(trace_id="trace"))
            self.assertTrue(output.write_started.wait(timeout=1))
            for _ in range(8):
                processor.on_trace_start(SimpleNamespace(trace_id="trace"))
            self.assertGreater(processor.dropped_events, 0)
        finally:
            output.release_write.set()
            processor.shutdown()

        events = [json.loads(line) for line in output.getvalue().decode().splitlines()]
        truncated = [item for item in events if item["type"] == "chronotrace.capture.truncated"]
        self.assertEqual(len(truncated), 1)
        self.assertEqual(truncated[0]["data"]["dropped_count"], processor.stats.dropped_events)
        self.assertFalse(events[-1]["data"]["complete"])

    def test_sink_failure_is_reported_by_flush_and_shutdown(self):
        class BrokenStream(io.BytesIO):
            def write(self, data):
                raise OSError("disk unavailable")

        processor = AgentsTraceProcessor(BrokenStream(), queue_capacity=4)
        processor.on_trace_start(SimpleNamespace(trace_id="trace"))

        with self.assertRaisesRegex(OSError, "trace export failed"):
            processor.force_flush()
        with self.assertRaisesRegex(OSError, "trace export failed"):
            processor.shutdown()

    def test_scripted_tool_workflow_benchmark_checks_capture_integrity(self):
        result = run_benchmark(
            iterations=2,
            samples=1,
            warmup=1,
            queue_capacity=32,
            memory_iterations=1,
        )

        self.assertEqual(result["benchmark"], "openai_agents_scripted_tool_workflow")
        self.assertIn("not a real provider", result["scope_warning"])
        captured = result["median"]["chronotrace_processor"]
        self.assertTrue(captured["complete"])
        self.assertEqual(captured["dropped_events"], 0)
        self.assertGreater(captured["events_written"], 0)
        self.assertGreater(captured["bytes_written"], 0)


if __name__ == "__main__":
    unittest.main()
