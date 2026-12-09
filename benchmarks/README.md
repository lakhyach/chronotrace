# Benchmarks

Run from the repository root:

```sh
cargo bench -p chronotrace-core --bench trace_read
```

This smoke benchmark measures parsing for a two-event in-memory trace. It is not a production throughput claim.

The first capture baseline, its machine details, median comparison, and complete raw output are in [the 2026-12-08 result report](results/capture-overhead-2026-12-08.md).

## Capture overhead comparison

```sh
cargo bench -p chronotrace-core --bench capture_overhead -- --iterations 2000 --samples 5 --queue-capacities 64,256,1024,8192
```

The harness compares the same deterministic CPU operation in four scenarios: small serial input, larger serial input, failure-heavy serial input, and four concurrent producers. Modes are uninstrumented, synchronous buffered JSONL, and the asynchronous bounded recorder at each requested capacity. It reports per-operation p50/p99 latency, operations per second, output bytes, dropped events, failures, and a correctness checksum. Each emitted trace is parsed, checked for consistent close/loss markers and event counts where complete, then removed from the system temporary directory.

Run at least three samples on an otherwise idle machine. Save the complete stdout, exact command, `rustc --version`, OS/kernel, CPU model, and available processor count with any comparison. Do not compare results from different machines as if they were controlled experiments. The measured workload includes wrapper and JSONL write costs but not recorder construction; it does not model network latency, async runtimes, payload serialization, allocation counts, or durable `fsync`. Queue overflow can make a mode appear faster by dropping work, so always consider the `dropped` column before interpreting throughput. These numbers are not a zero-overhead or production performance claim.

## Python loopback HTTP capture comparison

The Python harness runs the same successful loopback HTTP request without capture, with synchronous JSONL records, and with `CaptureWriter`'s bounded queue. It uses only the Python standard library plus the local ChronoTrace SDK. Run it from the repository root after installing the editable package:

```sh
python -m pip install -e sdks/python
python benchmarks/python_capture.py --iterations 500 --samples 5 --queue-capacity 8192 --memory-iterations 100 --output benchmarks/results/python-http-capture-YYYY-MM-DD.json
```

The command prints a machine-readable JSON report and writes the same report to `--output`. It includes per-operation p50/p95/p99 latency, end-to-end throughput including queue drain/flush, serialized bytes, event/drop counts, and a separate untimed `tracemalloc` peak pass. Constructor setup is outside timed intervals. Use the results at [python-http-capture-2026-12-08.md](results/python-http-capture-2026-12-08.md) alongside the raw samples. This loopback fixture is useful for comparing instrumentation overhead at a local boundary; it is not a representative application workload and does not justify general performance or queue-capacity claims. Keep the machine idle and run multiple rounds before comparing code changes.

## OpenAI Agents SDK scripted workflow comparison

Run the provider-free tool workflow benchmark after installing both packages:

```sh
python -m pip install -e sdks/python
python -m pip install -e plugins/openai-agents-python
python benchmarks/openai_agents_processor.py --iterations 100 --samples 5 --warmup 10 --queue-capacity 512 --memory-iterations 20 --output benchmarks/results/openai-agents-scripted-YYYY-MM-DD.json
```

It compares the same OpenAI Agents SDK workflow with tracing disabled and with the ChronoTrace processor installed. The workflow makes two scripted model turns around one real SDK tool dispatch and a deterministic local tool function. `ScriptedModel` makes no provider calls. The harness reports per-workflow p50/p95/p99 latency, throughput, trace bytes/events, queue drops, completeness, and a separate peak `tracemalloc` profile. It verifies the returned answer, expected trace count, matching span starts/completions, no drops, and absence of prompt, tool-key, and result content in the trace. Processor construction and installation cost are outside the timed region.

This is a controlled SDK-path diagnostic, not a representative application workload or a claim about provider-backed agents. Its short deterministic operations are sensitive to scheduler and machine noise; interpret small apparent gains or losses as noise until the same run is measured in a maintained agent service with capture disabled and enabled. This benchmark does not close the real-workload gate in [the roadmap](../docs/ROADMAP.md).

## Live OpenAI Agents provider comparison

`openai_agents_provider.py` runs the maintained [`inventory_workflow.py`](../examples/openai_agents/inventory_workflow.py) example with tracing disabled and with the ChronoTrace processor. The agent queries a deterministic local inventory tool while using a live provider for orchestration. The captured run must contain a function-span lifecycle and close cleanly with no dropped events; the prompt, tool arguments, tool result, and provider output are not written to the trace or result file.

This is opt-in because each iteration runs the workflow twice and may make multiple live provider requests, which may incur usage charges. It is a maintained, provider-backed example application, but not a representative user workload: the local tool and dataset are synthetic, and it excludes service persistence, retries, concurrency, and production traffic. Do not compare results from different models, providers, or machines as if they were controlled overhead measurements. The first five-pair run and its limits are documented in the [live result report](results/openai-agents-inventory-live-2026-12-08.md) with [raw JSON](results/openai-agents-inventory-live-2026-12-08.json).

Install the local SDK and optional processor before running the benchmark:

```sh
python -m pip install -e sdks/python
python -m pip install -e plugins/openai-agents-python
```

```powershell
$env:OPENAI_API_KEY = "<your-key>"
python benchmarks/openai_agents_provider.py --iterations 5 --model YOUR_MODEL_ID --output provider-result.json
```

The command is deliberately excluded from CI. Store the generated artifact only after reviewing it for environment details and sharing permissions. It reports each run's latency, written bytes, lifecycle counts, drop count, model name, and runtime/platform details, but not prompts or model responses. The provider-backed example check has been run; see the [reviewed live report](results/openai-agents-inventory-live-2026-12-08.md). The representative real-workload gate remains open because that example uses synthetic local data.

## Cadence synthetic application workflow

The opt-in [`cadence_application.py`](cadence_application.py) harness runs the real Cadence FastAPI patient-intake and clinician-queue routes from a local checkout. It creates isolated synthetic accounts and SQLite data for each sample, compares capture disabled/enabled, verifies queue visibility and trace completeness, and scans output for synthetic identifiers and clinical fields. A separate replay-policy check calls Cadence's clinical-AI adapter with the provider disabled, blocks the HTTP transport, records only an allowlisted unavailable-status projection, and replays it offline with the same transport block.

Use a local Cadence checkout with its dependencies installed and the ChronoTrace Python SDK available to that interpreter:

```powershell
python benchmarks/cadence_application.py --cadence-repo C:\path\to\Cadence --iterations 30 --output benchmarks/results/cadence-local-application-YYYY-MM-DD.json
```

Each sample starts a fresh subprocess and temporary database. The measured interval includes the intake and queue routes plus trace close/flush when capture is enabled; app startup, registration, password hashing, and login are excluded. The [2026-12-09 report](results/cadence-local-application-2026-12-09.md) and [raw result](results/cadence-local-application-2026-12-09.json) record the exact app commit and environment.

This is a local synthetic integration-style application workflow, not production traffic, a clinical evaluation, or a supported ChronoTrace adapter. SQLite and FastAPI's in-process TestClient omit network, Redis, PostgreSQL, object storage, browser, and provider costs. The narrow replay check verifies only the disabled-provider status projection; it does not replay triage, clinical analysis, or application execution. The result is useful privacy and harness evidence but does not close the representative performance or broader replay-policy gates.

## Cadence same-version checkpoint restore/fork check

The opt-in [`cadence_checkpoint_restore.py`](cadence_checkpoint_restore.py) harness creates one synthetic intake through Cadence's local API, takes a SQLite backup into a temporary application-owned store, and writes only a ChronoTrace checkpoint reference to the trace. It verifies SDK integrity checks, restores into a separate database, appends another synthetic intake to the fork, and confirms that the source database remains unchanged. Clinical AI and external provider calls are disabled; all temporary state is removed at exit.

```powershell
python benchmarks/cadence_checkpoint_restore.py `
  --cadence-repo C:\path\to\Cadence `
  --output benchmarks\results\cadence-checkpoint-restore-YYYY-MM-DD.json
```

Use the Cadence backend environment and install the ChronoTrace Python SDK into that interpreter. The [result report](results/cadence-checkpoint-restore-2026-12-09.md) documents same-version local SQLite behavior and its privacy limits. It does not validate protected durable storage, encryption/authentication, crash recovery, schema migration, PostgreSQL, or production data.
