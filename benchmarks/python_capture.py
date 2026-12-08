#!/usr/bin/env python3
"""Compare a loopback HTTP operation with synchronous and queued JSONL capture."""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import sysconfig
import sys
import tempfile
import time
import tracemalloc
from dataclasses import asdict, dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from typing import Callable
from urllib.request import urlopen

from chronotrace import CaptureWriter, TraceWriter


class _HealthHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:
        body = b"fixture-ok"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args: object) -> None:
        pass


@dataclass
class Sample:
    operations_per_second: float
    p50_us: float
    p95_us: float
    p99_us: float
    bytes_written: int
    events_written: int
    dropped_events: int
    incomplete_operations: int


def _percentile(values: list[int], percentile: float) -> float:
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, int((len(ordered) - 1) * percentile + 0.999999)))
    return ordered[index] / 1_000


def _request(url: str) -> None:
    with urlopen(url, timeout=5) as response:
        body = response.read()
        if response.status != 200 or body != b"fixture-ok":
            raise RuntimeError("loopback fixture returned an unexpected response")


def _sync_operation(writer: TraceWriter, sequence: int, url: str) -> int:
    operation_id = f"op-{sequence // 2}"
    writer.record(
        "chronotrace.operation.started",
        {"capture_id": "python-http-benchmark", "source": "benchmark", "operation_id": operation_id, "operation": "http.get", "sequence": sequence},
    )
    started_ns = time.perf_counter_ns()
    _request(url)
    duration_ns = time.perf_counter_ns() - started_ns
    writer.record(
        "chronotrace.operation.completed",
        {"capture_id": "python-http-benchmark", "source": "benchmark", "operation_id": operation_id, "duration_ns": duration_ns, "sequence": sequence + 1},
    )
    return sequence + 2


def _run_sample(
    mode: str,
    url: str,
    path: Path,
    iterations: int,
    queue_capacity: int,
) -> Sample:
    latencies: list[int] = []
    sequence = 1
    writer: TraceWriter | None = None
    capture: CaptureWriter | None = None

    if mode == "sync_jsonl":
        writer = TraceWriter(path, unified=False)
        writer.record(
            "chronotrace.capture.started",
            {"capture_id": "python-http-benchmark", "source": "benchmark", "contract_version": 1, "sequence": 0},
        )
    elif mode == "bounded_capture":
        capture = CaptureWriter(
            path,
            capture_id="python-http-benchmark",
            source="benchmark",
            queue_capacity=queue_capacity,
        )

    wall_started = time.perf_counter_ns()
    try:
        for index in range(iterations):
            started_ns = time.perf_counter_ns()
            if writer is not None:
                sequence = _sync_operation(writer, sequence, url)
            elif capture is not None:
                with capture.operation("http.get"):
                    _request(url)
            else:
                _request(url)
            latencies.append(time.perf_counter_ns() - started_ns)
    finally:
        if writer is not None:
            writer.record(
                "chronotrace.capture.closed",
                {"capture_id": "python-http-benchmark", "source": "benchmark", "sequence": sequence, "complete": True, "incomplete_operation_count": 0},
            )
            writer.close()
        if capture is not None:
            stats = capture.close()
        else:
            stats = None
    wall_elapsed = time.perf_counter_ns() - wall_started

    raw = path.read_bytes() if path.exists() else b""
    events = [json.loads(line) for line in raw.splitlines()] if raw else []
    starts = sum(event.get("type") == "chronotrace.operation.started" for event in events)
    terminals = sum(
        event.get("type") in ("chronotrace.operation.completed", "chronotrace.operation.failed")
        for event in events
    )
    close_event = next(
        (event for event in reversed(events) if event.get("type") == "chronotrace.capture.closed"),
        None,
    )
    dropped = stats.dropped_events if stats is not None else 0
    incomplete = stats.unmatched_operations if stats is not None else 0

    if mode != "uninstrumented" and dropped == 0:
        if starts != iterations or terminals != iterations:
            raise RuntimeError(f"{mode} trace did not preserve all operation boundaries")
        if close_event is None or close_event["data"].get("complete") is not True:
            raise RuntimeError(f"{mode} trace did not close as complete")

    return Sample(
        operations_per_second=iterations / (wall_elapsed / 1_000_000_000),
        p50_us=_percentile(latencies, 0.50),
        p95_us=_percentile(latencies, 0.95),
        p99_us=_percentile(latencies, 0.99),
        bytes_written=len(raw),
        events_written=len(events),
        dropped_events=dropped,
        incomplete_operations=incomplete,
    )


def _peak_traced_bytes(mode: str, url: str, path: Path, iterations: int, queue_capacity: int) -> int:
    tracemalloc.start()
    tracemalloc.reset_peak()
    try:
        _run_sample(mode, url, path, iterations, queue_capacity)
        return tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


def _summarize(samples: list[Sample]) -> dict[str, float | int]:
    return {
        key: round(statistics.median(getattr(sample, key) for sample in samples), 3)
        for key in Sample.__dataclass_fields__
    }


def _processor_name() -> str:
    if sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
            ) as processor_key:
                return str(winreg.QueryValueEx(processor_key, "ProcessorNameString")[0]).strip()
        except OSError:
            pass
    return platform.processor() or "not reported by this platform"


def run(iterations: int, samples: int, queue_capacity: int, memory_iterations: int) -> dict[str, object]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _HealthHandler)
    server_thread = Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    url = f"http://127.0.0.1:{server.server_port}/health"
    modes = ("uninstrumented", "sync_jsonl", "bounded_capture")
    all_samples: dict[str, list[Sample]] = {mode: [] for mode in modes}
    try:
        for _ in range(20):
            _request(url)
        with tempfile.TemporaryDirectory(prefix="chronotrace-python-bench-") as temp:
            temp_path = Path(temp)
            for sample_index in range(samples):
                order = modes[sample_index % len(modes):] + modes[:sample_index % len(modes)]
                for mode in order:
                    output = temp_path / f"{mode}-{sample_index}.jsonl"
                    all_samples[mode].append(
                        _run_sample(mode, url, output, iterations, queue_capacity)
                    )
            peaks = {
                mode: _peak_traced_bytes(
                    mode,
                    url,
                    temp_path / f"memory-{mode}.jsonl",
                    memory_iterations,
                    queue_capacity,
                )
                for mode in modes
            }
    finally:
        server.shutdown()
        server.server_close()
        server_thread.join(timeout=5)

    return {
        "benchmark": "python_loopback_http_capture",
        "warning": "Local fixture benchmark only; not representative production traffic or a general overhead claim.",
        "environment": {
            "date": time.strftime("%Y-%m-%d"),
            "os": platform.platform(),
            "machine": platform.machine() or platform.uname().machine or sysconfig.get_platform(),
            "processor": _processor_name(),
            "logical_processors": os.cpu_count(),
            "python": sys.version.split()[0],
        },
        "configuration": {
            "iterations_per_sample": iterations,
            "timed_samples": samples,
            "warmup_requests": 20,
            "queue_capacity": queue_capacity,
            "allocation_profile_iterations": memory_iterations,
            "allocation_metric": "tracemalloc peak traced Python bytes in a separate untimed pass",
        },
        "median": {mode: _summarize(all_samples[mode]) for mode in modes},
        "peak_traced_bytes": peaks,
        "samples": {mode: [asdict(sample) for sample in all_samples[mode]] for mode in modes},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iterations", type=int, default=500)
    parser.add_argument("--samples", type=int, default=5)
    parser.add_argument("--queue-capacity", type=int, default=8192)
    parser.add_argument("--memory-iterations", type=int, default=100)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if min(args.iterations, args.samples, args.queue_capacity, args.memory_iterations) <= 0:
        parser.error("iterations, samples, queue-capacity, and memory-iterations must be positive")
    result = run(args.iterations, args.samples, args.queue_capacity, args.memory_iterations)
    rendered = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")


if __name__ == "__main__":
    main()
