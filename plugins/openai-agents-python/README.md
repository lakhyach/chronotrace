# ChronoTrace processor for OpenAI Agents SDK

An opt-in trace processor that exports OpenAI Agents SDK trace and span lifecycle metadata as ChronoTrace JSON Lines. It uses the SDK's supported `TracingProcessor` extension point; it does not intercept model requests or replay the workflow.

## Privacy defaults

The processor records trace/span lifecycle, span type, and source timestamps. It never reads span names, prompts, model inputs or outputs, tool arguments or results, trace metadata, or custom span data. Correlation identifiers are disabled by default because applications may supply identifiers that contain private values. Enable them only when your ID policy guarantees that they are safe to persist.

The callback path enqueues compact records into a bounded queue and returns without waiting for disk I/O. Queue overflow drops the newest event, increments `dropped_events`, and writes an incomplete-close marker with a truncation record when the writer shuts down. Sink failures are raised from `force_flush()` or `shutdown()`; SDK callback errors are never used to replace an agent result.

## Install from the ChronoTrace checkout

```bash
python -m pip install -e sdks/python
python -m pip install -e plugins/openai-agents-python
```

## Use with an agent application

Register the processor before creating traces. Replacing the default processor list means no OpenAI trace exporter is retained; add other processors explicitly if your application needs them.

```python
from agents import Agent, Runner, set_trace_processors
from chronotrace_agents import AgentsTraceProcessor

processor = AgentsTraceProcessor("agent-session.jsonl")
set_trace_processors([processor])

try:
    agent = Agent(name="Support assistant", instructions="Help the user clearly.")
    result = await Runner.run(agent, "How do I reset my password?")
    print(result.final_output)
    processor.force_flush()
finally:
    processor.shutdown()
```

This captures SDK trace metadata, not the model request/response body. `force_flush()` flushes events already accepted by the processor; `shutdown()` writes final completeness metadata and must run after agent workflows stop.

## Verify the adapter offline

The test suite uses OpenAI Agents SDK's `ScriptedModel`; it makes no provider request and needs no API key:

```bash
python -m unittest discover -s plugins/openai-agents-python/tests -v
```

The complete offline example writes an inspectable trace and needs no API key:

```bash
python examples/openai_agents/main.py
cargo run -p chronotrace-core --bin chronotrace -- inspect openai-agent.jsonl
```

Scripted workflow tests establish API compatibility and event mapping. They are not representative performance measurements. See the [runtime roadmap](../../docs/ROADMAP.md) for the remaining real-workload benchmark gate.

The reproducible [scripted tool-workflow benchmark](../../benchmarks/README.md#openai-agents-sdk-scripted-workflow-comparison) compares the SDK path with tracing off and with the ChronoTrace processor. It validates trace completeness and payload omission while reporting local timing; it does not replace measurement in a maintained provider-backed application.

The maintained [inventory workflow](../../examples/openai_agents/inventory_workflow.py) has also been run against a live provider in five capture-off/on pairs. See the [method and results](../../benchmarks/results/openai-agents-inventory-live-2026-12-08.md) and [raw measurements](../../benchmarks/results/openai-agents-inventory-live-2026-12-08.json). This uses a synthetic tool and dataset, so it remains integration evidence rather than a representative production workload benchmark. The opt-in runner can incur provider charges and is excluded from CI.
