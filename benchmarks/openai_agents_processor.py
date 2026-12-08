#!/usr/bin/env python3
"""Compare a deterministic OpenAI Agents tool workflow with capture off and on.

This isolates SDK orchestration and trace-processor overhead with ScriptedModel.
It does not contact an LLM provider and is not a representative production workload.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import platform
import statistics
import sys
import sysconfig
import tempfile
import time
import tracemalloc
from dataclasses import asdict, dataclass
from importlib.metadata import version
from pathlib import Path
from typing import Any

from agents import Agent, RunConfig, Runner
from agents.decorators import tool
from agents.testing import ScriptedModel, assistant_message, function_call
from agents.tracing import set_trace_processors

from chronotrace_agents import AgentsTraceProcessor


_EXPECTED_OUTPUT = "record-42 is ready"
_PRIVATE_PROMPT = "Look up the private record account-42"


@tool
def lookup_record(key: str) -> str:
    """Look up a deterministic fixture record by key."""
    if key != "account-42":
        raise ValueError("unexpected fixture key")
    return _EXPECTED_OUTPUT


@dataclass(frozen=True)
class Sample:
    workflows_per_second: float
    p50_ms: float
    p95_ms: float
    p99_ms: float
    bytes_written: int
    events_written: int
    dropped_events: int
    complete: bool


def _percentile(values: list[int], percentile: float) -> float:
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, int((len(ordered) - 1) * percentile + 0.999999)))
    return ordered[index] / 1_000_000


def _new_model(workflow_count: int) -> ScriptedModel:
    steps: list[list[Any]] = []
    for sequence in range(workflow_count):
        steps.extend(
            [
                [function_call("lookup_record", {"key": "account-42"}, call_id=f"call-{sequence}")],
                [assistant_message(_EXPECTED_OUTPUT)],
            ]
        )
    return ScriptedModel(steps)


async def _run_sample(
    *,
    capture: bool,
    destination: Path,
    iterations: int,
    warmup: int,
    queue_capacity: int,
) -> Sample:
    model = _new_model(iterations + warmup)
    agent = Agent(name="ChronoTrace benchmark assistant", model=model, tools=[lookup_record])
    processor = (
        AgentsTraceProcessor(destination, queue_capacity=queue_capacity)
        if capture
        else None
    )
    set_trace_processors([processor] if processor is not None else [])
    config = RunConfig(
        tracing_disabled=not capture,
        trace_include_sensitive_data=False,
        workflow_name="ChronoTrace scripted tool benchmark",
    )
    latencies: list[int] = []
    timed_started_ns = 0

    try:
        for _ in range(warmup):
            result = await Runner.run(agent, _PRIVATE_PROMPT, run_config=config)
            if result.final_output != _EXPECTED_OUTPUT:
                raise RuntimeError("scripted tool workflow returned an unexpected result")

        timed_started_ns = time.perf_counter_ns()
        for _ in range(iterations):
            workflow_started = time.perf_counter_ns()
            result = await Runner.run(agent, _PRIVATE_PROMPT, run_config=config)
            elapsed = time.perf_counter_ns() - workflow_started
            if result.final_output != _EXPECTED_OUTPUT:
                raise RuntimeError("scripted tool workflow returned an unexpected result")
            latencies.append(elapsed)
        model.assert_complete()
        if processor is not None:
            processor.force_flush()
    finally:
        if processor is not None:
            processor.shutdown()
        set_trace_processors([])
    workload_elapsed_ns = time.perf_counter_ns() - timed_started_ns

    raw = destination.read_bytes() if capture else b""
    events = [json.loads(line) for line in raw.splitlines()] if raw else []
    written = processor.stats.events_written if processor and processor.stats else 0
    dropped = processor.stats.dropped_events if processor and processor.stats else 0
    complete = bool(events) and events[-1]["type"] == "chronotrace.capture.closed" and events[-1]["data"].get("complete") is True

    if capture:
        traces_started = sum(event["type"] == "chronotrace.openai_agents.trace.started" for event in events)
        spans_started = sum(event["type"] == "chronotrace.openai_agents.span.started" for event in events)
        spans_completed = sum(event["type"] == "chronotrace.openai_agents.span.completed" for event in events)
        if traces_started != iterations + warmup or spans_started == 0 or spans_started != spans_completed:
            raise RuntimeError("capture did not preserve complete trace/span lifecycle events")
        if dropped != 0 or not complete:
            raise RuntimeError("capture trace is incomplete or contains dropped events")
        if _PRIVATE_PROMPT in raw.decode("utf-8") or "account-42" in raw.decode("utf-8") or _EXPECTED_OUTPUT in raw.decode("utf-8"):
            raise RuntimeError("benchmark trace unexpectedly contains private workflow payloads")

    return Sample(
        workflows_per_second=iterations / (workload_elapsed_ns / 1_000_000_000),
        p50_ms=_percentile(latencies, 0.50),
        p95_ms=_percentile(latencies, 0.95),
        p99_ms=_percentile(latencies, 0.99),
        bytes_written=len(raw),
        events_written=written,
        dropped_events=dropped,
        complete=complete if capture else True,
    )


async def _peak_memory(capture: bool, destination: Path, iterations: int, queue_capacity: int) -> int:
    tracemalloc.start()
    tracemalloc.reset_peak()
    try:
        await _run_sample(
            capture=capture,
            destination=destination,
            iterations=iterations,
            warmup=0,
            queue_capacity=queue_capacity,
        )
        return tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


def _processor_name() -> str:
    if sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
            ) as key:
                return str(winreg.QueryValueEx(key, "ProcessorNameString")[0]).strip()
        except OSError:
            pass
    return platform.processor() or "not reported by this platform"


def _summarize(samples: list[Sample]) -> dict[str, float | int | bool]:
    result: dict[str, float | int | bool] = {}
    for key in Sample.__dataclass_fields__:
        values = [getattr(sample, key) for sample in samples]
        if key == "complete":
            result[key] = all(values)
        else:
            result[key] = round(statistics.median(values), 3)
    return result


def run(
    iterations: int,
    samples: int,
    warmup: int,
    queue_capacity: int,
    memory_iterations: int,
) -> dict[str, object]:
    if min(iterations, samples, queue_capacity, memory_iterations) <= 0 or warmup < 0:
        raise ValueError("iterations, samples, queue capacity, and memory iterations must be positive; warmup cannot be negative")

    modes = (False, True)
    labels = {False: "capture_off", True: "chronotrace_processor"}
    samples_by_mode: dict[str, list[Sample]] = {labels[mode]: [] for mode in modes}

    with tempfile.TemporaryDirectory(prefix="chronotrace-openai-agents-bench-") as directory:
        root = Path(directory)
        for sample_index in range(samples):
            order = modes[sample_index % 2 :] + modes[: sample_index % 2]
            for capture in order:
                output = root / f"{labels[capture]}-{sample_index}.jsonl"
                measurement = asyncio.run(
                    _run_sample(
                        capture=capture,
                        destination=output,
                        iterations=iterations,
                        warmup=warmup,
                        queue_capacity=queue_capacity,
                    )
                )
                samples_by_mode[labels[capture]].append(measurement)

        peaks = {
            labels[capture]: asyncio.run(
                _peak_memory(
                    capture,
                    root / f"memory-{labels[capture]}.jsonl",
                    memory_iterations,
                    queue_capacity,
                )
            )
            for capture in modes
        }

    return {
        "benchmark": "openai_agents_scripted_tool_workflow",
        "scope_warning": "Provider-free ScriptedModel benchmark. It measures local SDK orchestration plus processor overhead; it is not a real provider, service, or production application workload.",
        "environment": {
            "date": time.strftime("%Y-%m-%d"),
            "os": platform.platform(),
            "machine": platform.machine() or sysconfig.get_platform(),
            "processor": _processor_name(),
            "logical_processors": os.cpu_count(),
            "python": sys.version.split()[0],
            "openai_agents": version("openai-agents"),
        },
        "configuration": {
            "iterations_per_sample": iterations,
            "timed_samples": samples,
            "warmup_workflows_per_sample": warmup,
            "queue_capacity": queue_capacity,
            "allocation_profile_workflows": memory_iterations,
            "allocation_metric": "tracemalloc peak traced Python bytes in a separate untimed pass",
            "trace_output_includes_warmup_workflows": True,
            "workflow": "Two scripted model turns, one real SDK tool dispatch, one deterministic local tool call, fixed final response.",
            "tool_argument_fixture": "account-42",
            "expected_result": _EXPECTED_OUTPUT,
        },
        "median": {mode: _summarize(mode_samples) for mode, mode_samples in samples_by_mode.items()},
        "peak_traced_bytes": peaks,
        "samples": {
            mode: [asdict(sample) for sample in mode_samples]
            for mode, mode_samples in samples_by_mode.items()
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iterations", type=int, default=100)
    parser.add_argument("--samples", type=int, default=5)
    parser.add_argument("--warmup", type=int, default=10)
    parser.add_argument("--queue-capacity", type=int, default=512)
    parser.add_argument("--memory-iterations", type=int, default=20)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        result = run(
            iterations=args.iterations,
            samples=args.samples,
            warmup=args.warmup,
            queue_capacity=args.queue_capacity,
            memory_iterations=args.memory_iterations,
        )
    except ValueError as error:
        parser.error(str(error))
    rendered = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")


if __name__ == "__main__":
    main()
