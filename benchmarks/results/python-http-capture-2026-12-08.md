# Python loopback HTTP capture baseline

**Purpose:** compare one maintained Python SDK operation without instrumentation, with synchronous JSONL writes, and with the bounded `CaptureWriter`. This is a local fixture benchmark, not representative application traffic or a general performance claim.

## Reproduction

Run from the repository root with the local Python package installed:

```sh
python -m pip install -e sdks/python
python benchmarks/python_capture.py --iterations 500 --samples 5 --queue-capacity 8192 --memory-iterations 100 --output benchmarks/results/python-http-capture-2026-12-08.json
```

The script warms up with 20 local requests, rotates mode order between samples, checks each response, validates the event counts and close marker for complete captures, and writes every sample to the linked [raw JSON results](python-http-capture-2026-12-08.json). Recorder construction is excluded from timed intervals; bounded-queue drain and flush are included in wall-clock throughput. The separate `tracemalloc` pass is untimed and runs 100 operations per mode.

## Environment

- Date: 2026-12-08
- OS: Windows 10, build 26300
- CPU: Intel Core 5 210H, 12 logical processors
- Python: 3.11.15, 64-bit Windows (`AMD64`)
- Capture queue capacity: 8,192 pending events
- Timed work: 500 successful loopback HTTP requests per sample, 5 samples per mode

## Median results

| Mode | Operations/s | p50 latency | p95 latency | p99 latency | Bytes written | Events written | Dropped events | Peak traced bytes* |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Uninstrumented | 96.3 | 13.90 ms | 23.49 ms | 25.03 ms | 0 | 0 | 0 | 38,053 |
| Synchronous JSONL | 109.5 | 11.48 ms | 22.36 ms | 26.10 ms | 170,680 | 1,002 | 0 | 295,186 |
| Bounded capture | 92.9 | 13.98 ms | 23.30 ms | 25.33 ms | 170,788 | 1,002 | 0 | 306,044 |

`*` Peak live Python allocations traced by `tracemalloc` in the separate untimed pass. This is not process RSS and excludes allocations outside Python's tracing hooks.

All five samples in each instrumented mode emitted the expected 1,002 events and reported zero drops. Throughput varied substantially across samples: 70.2–104.8 ops/s uninstrumented, 70.8–120.6 ops/s synchronous JSONL, and 69.1–106.0 ops/s bounded capture. That variability is large enough that this run does not support a reliable ranking or overhead percentage. The synchronous result being faster than the uninstrumented median is a clear sign that local scheduling noise dominates this measurement.

## Interpretation and limits

- The capture path added approximately 170.8 KB for 500 short operations, or about 342 bytes per operation including session markers. The synchronous JSONL path wrote a similar volume.
- The selected queue capacity avoided loss for these sequential requests; this does not establish a safe default for concurrent producers or arbitrary event sizes.
- The endpoint runs on the same machine and creates one local HTTP connection per request. Server scheduling and socket setup dominate the measured latency.
- This run does not represent a production application workload, external service latency, async framework behavior, failure-heavy traffic, large request metadata, durable `fsync`, or cross-platform performance.
- Do not infer “zero overhead,” a production SLO, or a queue-capacity recommendation from these results. Repeat on an idle machine and then add a representative instrumented application workload before making general claims.
