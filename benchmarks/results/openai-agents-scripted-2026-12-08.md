# OpenAI Agents SDK scripted workflow benchmark

**Date:** 2026-12-08  
**Scope:** controlled local SDK diagnostic only; not a provider-backed or production workload.

## Reproduce

From the repository root, install the local SDK and optional plugin, then run:

```sh
python -m pip install -e sdks/python
python -m pip install -e plugins/openai-agents-python
python benchmarks/openai_agents_processor.py --iterations 100 --samples 5 --warmup 10 --queue-capacity 512 --memory-iterations 20 --output benchmarks/results/openai-agents-scripted-2026-12-08.json
```

The workflow performs two `ScriptedModel` turns around one real OpenAI Agents SDK tool dispatch and one deterministic local tool call. It returns a fixed response and makes no model-provider requests. Each mode performs 10 warmup and 100 measured workflows per sample, with five samples. Capture mode uses queue capacity 512. The output artifact includes all raw samples and environment details.

Each per-workflow latency measures `Runner.run` including synchronous SDK processor callbacks and queue enqueueing. The throughput measurement covers the 100 timed workflows plus the processor's final flush and shutdown. The trace byte/event totals include the 10 warmup workflows. The separate memory pass reports peak `tracemalloc` bytes. File output is flushed but not `fsync`'d.

## Result

Environment: Windows 10 build 26300, Intel Core 5 210H, 12 logical processors, Python 3.11.15, `openai-agents` 0.26.2.

| Mode | p50 / p95 / p99 workflow latency | Workflows/s incl. final drain | Output per sample | Peak traced Python bytes |
| --- | ---: | ---: | ---: | ---: |
| Tracing disabled | 2.422 / 3.006 / 3.448 ms | 402.824 | 0 bytes, 0 events | 218,659 |
| ChronoTrace processor | 2.647 / 3.406 / 3.860 ms | 369.425 | 276,016 bytes, 1,320 events | 518,627 |

The five-sample medians differ by about +9.3% p50 latency, +13.3% p95 latency, +11.9% p99 latency, and -8.3% throughput with the processor enabled. The processor trace was complete in every sample, with zero dropped events. Its output contained no prompt, tool argument, or tool result fixture values.

These percentages describe this run and harness only. Earlier repeated runs varied materially, and the short deterministic workflow is especially sensitive to host scheduling. Do not apply the values to provider-backed latency, production services, queue sizing, or general ChronoTrace overhead. The benchmark verifies instrumentation correctness and provides a reproducible SDK-path comparison; a maintained agent application's real-workload measurement remains the open roadmap gate.

Raw JSON with every sample and configuration: [openai-agents-scripted-2026-12-08.json](openai-agents-scripted-2026-12-08.json).
