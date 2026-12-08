# Runtime roadmap

ChronoTrace v0.1.0 is an event-envelope reader and a set of small JSONL writers. It can inspect recorded events, move a cursor through them, and fork a consumed event prefix. It does not record a running application or reproduce its execution.

## Recommendation

Do not try to ship live capture, a binary format, lock-free buffering, deterministic re-execution, process time travel, language bindings, several production adapters, and performance claims as one milestone. These features depend on contracts that do not exist yet. Building them together would make it difficult to define correctness, diagnose losses, protect captured secrets, and measure the actual overhead.

Build one useful vertical slice at a time. Keep the current JSONL path readable throughout development, and make every new capability opt-in until its privacy and failure behavior are documented.

## Proposed sequence

### 1. Define the capture contract

**Prototype implemented:** the Rust [capture module](../core/src/capture.rs) records explicit operation boundaries with metadata-only events, a bounded queue, and visible truncation on overflow. The [capture contract](CAPTURE_CONTRACT.md) specifies the envelope, ordering, clocks, privacy defaults, and loss behavior. [ADR 0003](adr/0003-bounded-capture-queue-and-jsonl-durability.md) remains proposed pending broader workload and durability evidence.

The CI gate now exercises the full local path on Linux, Windows, and macOS: generate a trace with the capture example, validate it, then inspect it with the Rust CLI. This verifies the prototype's supported path on those runners; it does not establish production capture performance or arbitrary application replay.

- Keep payloads excluded until field allowlists and redaction controls are designed for the first real integration.
- Review and accept or revise the queue/durability proposal after representative workload measurements; the current default capacity is only a prototype setting.
- The Rust example and maintained Python SDK now exercise one real, explicit, opt-in loopback HTTP boundary with payloads omitted. The Python SDK has sync `close()` and async `aclose()` lifecycle paths; neither automatically hooks I/O. Keep arbitrary network I/O, operating-system time, and scheduler capture out of scope.

**Exit gate:** captured fixtures can be validated and inspected by the current Rust CLI, and failure/overflow behavior is observable.

### 2. Measure capture before optimizing it

**Synthetic baseline complete:** [method and results](../benchmarks/results/capture-overhead-2026-12-08.md) compare the uninstrumented operation, synchronous JSONL, and several bounded-queue capacities. This validates the harness and confirms non-zero overhead, but it is not a real application workload and does not justify the default queue size.

- **Local workflow baseline complete:** the maintained Python SDK's explicit loopback HTTP operation is measured uninstrumented, with synchronous JSONL, and with bounded capture. The [method and results](../benchmarks/results/python-http-capture-2026-12-08.md) include latency percentiles, throughput, output bytes, drop counts, and a separate Python allocation profile. This is a local fixture, not a representative workload.
- **Scripted SDK benchmark complete:** the [OpenAI Agents SDK tool-workflow harness](../benchmarks/openai_agents_processor.py) compares the same two-turn, one-tool operation with tracing disabled and with the ChronoTrace processor, verifies trace lifecycle and payload omission, and records timing, throughput, bytes, drops, and peak traced memory in a [machine-specific result](../benchmarks/results/openai-agents-scripted-2026-12-08.json). It uses `ScriptedModel` and makes no provider requests, so it is a controlled SDK diagnostic rather than representative production performance evidence.
- **Provider-backed example check complete:** [`inventory_workflow.py`](../examples/openai_agents/inventory_workflow.py) is a small inventory agent app with a deterministic local tool. [`openai_agents_provider.py`](../benchmarks/openai_agents_provider.py) compares the same workflow with tracing disabled and with the ChronoTrace processor, alternates order, and checks the function-span lifecycle, trace completeness, drops, and prompt omission. Five pairs were run and reviewed in the [live benchmark report](../benchmarks/results/openai-agents-inventory-live-2026-12-08.md); each captured trace contained 16 events, 3,560 bytes, and no drops.
- **Representative workload gate remains open:** the example uses a synthetic local tool and dataset. Its provider latency is highly variable and the observed timing difference cannot isolate recorder overhead. Measure the same capture-off/on workflow in a real, privacy-reviewed agent application before closing this gate or publishing performance claims.
- **Integration prototype implemented:** the [OpenAI Agents SDK trace-processor interface](https://openai.github.io/openai-agents-python/tracing/#custom-tracing-processors) is implemented in the [optional Python plugin](../plugins/openai-agents-python/README.md). Its regression tests use the SDK's [scripted, provider-free model](https://openai.github.io/openai-agents-python/testing/), require no API key, and verify that prompts and responses are absent from exported traces. This validates API compatibility and event mapping, not performance.
- Expand representative small, large, concurrent, and failure-heavy cases; record throughput, latency percentiles, allocations, peak memory, bytes written, and dropped-event behavior.
- Do not tune queue capacity or publish general performance claims until the representative workload is measured.
- Introduce a bounded queue first. Choose a lock-free ring only if the measured contention and ownership model justify its extra complexity.

**Exit gate:** benchmark artifacts include commands, inputs, machine/runtime details, repeated samples, and a correctness check for every captured event.

### 3. Keep JSONL until workload evidence justifies another container

- Preserve JSONL as the inspectable interchange and debugging format.
- If traces need materially lower size or faster reads, design a versioned binary container around explicit framing, length bounds, checksums, truncation recovery, and forward-compatible metadata.
- Keep codec compatibility fixtures and fuzz malformed/truncated input before making the format a default.

**Current decision:** do not implement a binary container. The live example produced 3,560-byte metadata-only traces for 16 events, but that synthetic workload does not establish a size or read-throughput bottleneck. [ADR 0004](adr/0004-defer-binary-container.md) records the deferral and the evidence required to revisit it.

**Exit gate:** documented format specification, cross-version fixtures, corruption tests, and benchmark evidence that justifies maintaining a second format.

### 4. Build replay for a declared execution boundary

- **Controlled harness, redaction hook, and sample integration guard implemented:** [Replay contract](REPLAY_CONTRACT.md) documents the current `ReplayRecorder` and `ReplaySession`; [`replay_boundary.py`](../examples/python/replay_boundary.py) records and replays a synthetic local tool with an injected fixed clock. A replay-only dependency adapter has no live fallback parameter. An integration test runs the application workflow with its live lookup replaced by a failure sentinel and standard-library HTTP connections blocked; it checks the success, divergence, and exhaustion paths. The harness compares the same declared output after replay. It records only caller-allowlisted top-level scalar fields, rejects undeclared/nested values, optionally transforms values through the same caller-supplied redactor at record and request-match time, bounds fixture size, and validates complete ordered fixtures. Redactor errors or unsafe outputs latch the fixture incomplete. Python regression tests also cover repeated outputs, clock injection, malformed fixtures, and size limits. This only verifies the maintained example boundary; the hook is not secret detection, and replay remains experimental rather than whole-application re-execution.
- Replay recorded inputs into a controlled application harness with explicit clock and network substitutes.
- Define which sources are deterministic, mocked, or unsupported, and how divergence is reported.
- Treat deterministic re-execution as language/runtime-specific. A generic trace cursor cannot recreate an arbitrary asynchronous microservice.
- Keep replay fixture payloads opt-in and separate from the existing metadata-only default. Require allowlists and redaction before any serialized or queued payload.

**Exit gate remains open:** the API-level redaction hook and the maintained example's fail-closed integration test are implemented. The fixture contract is still experimental, and a synthetic example does not validate policy behavior in a real application. Before broader use, validate a reviewed policy and an equivalent no-fallback guard in a real supported integration. The current boundary API cannot sandbox unrelated I/O elsewhere in an application.

### 5. Add snapshots only through an application contract

- Let an instrumented runtime expose serializable checkpoints and restoration hooks.
- Fork those checkpoints alongside the event prefix; do not imply that ChronoTrace can rewind arbitrary operating-system process state.
- Specify snapshot size, compatibility, secret handling, and recovery semantics.

**Exit gate:** a supported application can restore and fork a checkpoint in an isolated test harness across documented versions.

### 6. Stabilize interfaces, then choose integrations

- Keep Python, TypeScript, and Go writers file/protocol based until the recorder and storage contracts are stable.
- Add FFI when embedded in-process use is required; add gRPC when a separately managed local service is required. Do not build both transport surfaces without demonstrated consumers.
- Add PostgreSQL, Redis, HTTP, or model-provider adapters individually, each with versioned fixtures, redaction, integration coverage, and an explicit support matrix.

**Exit gate:** each adapter has an owned compatibility range, failure semantics, privacy guidance, and an end-to-end fixture consumed by the core.

## Capability status

| Capability | Current status | Recommended timing |
| --- | --- | --- |
| Live nondeterministic event capture | Experimental Rust and Python explicit-boundary prototypes; no automatic hooks or payload capture | Validate with representative opt-in workflows |
| Compact binary traces | Deferred by [ADR 0004](adr/0004-defer-binary-container.md); JSONL remains the current format | Revisit only after representative large-trace workloads show a measured size or speed need |
| Lock-free ring buffer | Not implemented; the prototype uses a bounded synchronous channel | Only after measuring a bounded queue under real contention |
| Deterministic application re-execution | Experimental Python `ReplaySession` substitutes allowlisted boundary responses; no application harness or process replay | Complete the declared Python harness gate before expanding scope |
| Process-state time travel | Not implemented; cursor forks copy event prefixes | Later, through application-owned checkpoints rather than arbitrary process rewind |
| FFI/gRPC SDK bindings | Not implemented; SDKs write JSONL independently | After interface stability and a concrete embedding/daemon use case |
| PostgreSQL/Redis production adapters | Not implemented | One adapter at a time after capture semantics and redaction exist |
| OpenAI Agents SDK processor | Experimental optional Python plugin; bounded asynchronous writer, payloads omitted, IDs omitted by default; supports `openai-agents` 0.26.2; scripted and five-pair live synthetic-tool workflows measured | Validate in a representative, privacy-reviewed user application before performance tuning or broad claims |
| Comparative real-workload benchmarks | A live provider-backed synthetic inventory workflow is measured; no representative user application workload has been measured | Benchmark the same privacy-reviewed real application workflow before tuning defaults or making general performance claims |

This plan narrows scope deliberately. It avoids promising zero overhead or general-purpose deterministic replay until the project can demonstrate those properties for a specific supported runtime and workload.
