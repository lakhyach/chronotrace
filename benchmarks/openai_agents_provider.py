#!/usr/bin/env python3
"""Measure a live OpenAI Agents inventory workflow with capture off/on.

This runner makes billable provider requests. It is opt-in and is never run by CI.
It provides a provider-backed SDK integration measurement, not a representative
application benchmark: it uses one synthetic deterministic tool, without service
persistence, retries, concurrency, or production traffic.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import platform
import sys
import tempfile
import time
from pathlib import Path

# The plugin is an editable package in its own project, while its trace writer
# is provided by this repository's separate Python SDK package.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sdks" / "python"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples" / "openai_agents"))

from agents import AsyncOpenAI, OpenAIChatCompletionsModel, RunConfig, Runner
from agents.tracing import set_trace_processors

from chronotrace_agents import AgentsTraceProcessor
from inventory_workflow import (
    EXPECTED_QUANTITY,
    EXPECTED_SKU,
    INVENTORY_REQUEST,
    create_inventory_agent,
)


async def run_mode(*, capture: bool, model_name: str, queue_capacity: int) -> dict[str, object]:
    client = AsyncOpenAI(api_key=os.environ["OPENAI_API_KEY"])
    model = OpenAIChatCompletionsModel(model=model_name, openai_client=client)
    agent = create_inventory_agent(model)
    trace_path = Path(tempfile.gettempdir()) / f"chronotrace-provider-capture-{os.getpid()}.jsonl"
    trace_path.unlink(missing_ok=True)
    processor = AgentsTraceProcessor(trace_path, queue_capacity=queue_capacity) if capture else None
    set_trace_processors([processor] if processor is not None else [])
    latency_ms = 0.0
    try:
        started = time.perf_counter_ns()
        result = await Runner.run(
            agent,
            INVENTORY_REQUEST,
            run_config=RunConfig(
                tracing_disabled=not capture,
                trace_include_sensitive_data=False,
                workflow_name="ChronoTrace provider comparison",
            ),
        )
        latency_ms = (time.perf_counter_ns() - started) / 1_000_000
        output = str(result.final_output)
        if EXPECTED_SKU not in output or str(EXPECTED_QUANTITY) not in output:
            raise RuntimeError("agent did not report the expected inventory fixture result")
        if processor is not None:
            processor.force_flush()
            processor.shutdown()
            stats = processor.stats
            raw = trace_path.read_bytes()
            events = [json.loads(line) for line in raw.splitlines()]
            if not events or events[-1]["type"] != "chronotrace.capture.closed":
                raise RuntimeError("captured provider workflow did not close cleanly")
            if events[-1]["data"].get("complete") is not True or stats.dropped_events:
                raise RuntimeError("provider capture was incomplete or dropped events")
            if INVENTORY_REQUEST.encode("utf-8") in raw:
                raise RuntimeError("trace unexpectedly contains the benchmark prompt")
            function_spans = [
                event for event in events
                if event["type"] == "chronotrace.openai_agents.span.started"
                and event["data"].get("span_type") == "function"
            ]
            if not function_spans:
                raise RuntimeError("captured trace does not include the inventory tool span")
            return {
                "latency_ms": round(latency_ms, 3),
                "events_written": stats.events_written,
                "bytes_written": len(raw),
                "dropped_events": stats.dropped_events,
                "capture_complete": True,
            }
        return {
            "latency_ms": round(latency_ms, 3),
            "events_written": 0,
            "bytes_written": 0,
            "dropped_events": 0,
            "capture_complete": True,
        }
    finally:
        if processor is not None:
            processor.shutdown()
        set_trace_processors([])
        await client.close()
        trace_path.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iterations", type=int, default=5)
    parser.add_argument("--model", required=True, help="Provider model ID enabled for your API account.")
    parser.add_argument("--queue-capacity", type=int, default=256)
    parser.add_argument("--output", type=Path, help="Optional path for a machine-readable result (contains no prompt or response).")
    args = parser.parse_args()
    if min(args.iterations, args.queue_capacity) < 1:
        parser.error("iterations and queue capacity must be positive")
    if not os.environ.get("OPENAI_API_KEY"):
        parser.error("set OPENAI_API_KEY; this command makes live, potentially billable provider requests")

    async def compare() -> dict[str, object]:
        # Alternate order to reduce systematic warm-up/order bias.
        results: dict[str, list[dict[str, object]]] = {"capture_off": [], "chronotrace_processor": []}
        for index in range(args.iterations):
            modes = (False, True) if index % 2 == 0 else (True, False)
            for capture in modes:
                key = "chronotrace_processor" if capture else "capture_off"
                results[key].append(await run_mode(
                    capture=capture, model_name=args.model,
                    queue_capacity=args.queue_capacity,
                ))
        return {
            "benchmark": "openai_agents_inventory_workflow_live_provider",
            "scope_warning": "Live provider-backed maintained example application with one local deterministic inventory tool. Each iteration runs once with capture off and once with capture on; provider request count may vary with model behavior. This is not a user production workload.",
            "environment": {"python": sys.version.split()[0], "platform": platform.platform(), "model": args.model, "iterations_per_mode": args.iterations, "queue_capacity": args.queue_capacity},
            "results": results,
        }

    result = asyncio.run(compare())
    rendered = json.dumps(result, indent=2) + "\n"
    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")


if __name__ == "__main__":
    main()
