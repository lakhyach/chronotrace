# Runtime roadmap

ChronoTrace v0.1.0 is an event-envelope reader and a set of small JSONL writers. It can inspect recorded events, move a cursor through them, and fork a consumed event prefix. It does not record a running application or reproduce its execution.

## Recommendation

Do not try to ship live capture, a binary format, lock-free buffering, deterministic re-execution, process time travel, language bindings, several production adapters, and performance claims as one milestone. These features depend on contracts that do not exist yet. Building them together would make it difficult to define correctness, diagnose losses, protect captured secrets, and measure the actual overhead.

Build one useful vertical slice at a time. Keep the current JSONL path readable throughout development, and make every new capability opt-in until its privacy and failure behavior are documented.

## Proposed sequence

### 1. Define the capture contract

**Prototype implemented:** the Rust [capture module](../core/src/capture.rs) records explicit operation boundaries with metadata-only events, a bounded queue, and visible truncation on overflow. The [capture contract](CAPTURE_CONTRACT.md) specifies the envelope, ordering, clocks, privacy defaults, and loss behavior. [ADR 0003](adr/0003-bounded-capture-queue-and-jsonl-durability.md) remains proposed pending broader workload and durability evidence.

- Keep payloads excluded until field allowlists and redaction controls are designed for the first real integration.
- Review and accept or revise the queue/durability proposal after representative workload measurements; the current default capacity is only a prototype setting.
- The Rust example and maintained Python SDK now exercise one real, explicit, opt-in loopback HTTP boundary with payloads omitted. The Python SDK has sync `close()` and async `aclose()` lifecycle paths; neither automatically hooks I/O. Keep arbitrary network I/O, operating-system time, and scheduler capture out of scope.

**Exit gate:** captured fixtures can be validated and inspected by the current Rust CLI, and failure/overflow behavior is observable.

### 2. Measure capture before optimizing it

**Synthetic baseline complete:** [method and results](../benchmarks/results/capture-overhead-2026-12-08.md) compare the uninstrumented operation, synchronous JSONL, and several bounded-queue capacities. This validates the harness and confirms non-zero overhead, but it is not a real application workload and does not justify the default queue size.

- **Local workflow baseline complete:** the maintained Python SDK's explicit loopback HTTP operation is measured uninstrumented, with synchronous JSONL, and with bounded capture. The [method and results](../benchmarks/results/python-http-capture-2026-12-08.md) include latency percentiles, throughput, output bytes, drop counts, and a separate Python allocation profile. This is a local fixture, not a representative workload.
- **Scripted SDK benchmark complete:** the [OpenAI Agents SDK tool-workflow harness](../benchmarks/openai_agents_processor.py) compares the same two-turn, one-tool operation with tracing disabled and with the ChronoTrace processor, verifies trace lifecycle and payload omission, and records timing, throughput, bytes, drops, and peak traced memory in a [machine-specific result](../benchmarks/results/openai-agents-scripted-2026-12-08.json). It uses `ScriptedModel` and makes no provider requests, so it is a controlled SDK diagnostic rather than representative production performance evidence.
- **Current gate:** run the recorder inside a maintained provider-backed agent application workflow and compare the same operation with capture off and on. A loopback HTTP fixture or scripted SDK flow, even with more iterations, does not satisfy this gate.
- **Maintained provider-backed example ready:** [`inventory_workflow.py`](../examples/openai_agents/inventory_workflow.py) is a small inventory agent app with a deterministic local tool. [`openai_agents_provider.py`](../benchmarks/openai_agents_provider.py) compares the same workflow with tracing disabled and with the ChronoTrace processor, alternates order, and checks the function-span lifecycle, trace completeness, drops, and prompt omission. It requires an explicit `OPENAI_API_KEY` and model ID, is excluded from CI because calls may incur charges, and has not yet been run against a provider. Its synthetic tool and dataset also mean it is not representative user production evidence. The gate remains open until a live run is reviewed and a representative application workload is measured.
- **Integration prototype implemented:** the [OpenAI Agents SDK trace-processor interface](https://openai.github.io/openai-agents-python/tracing/#custom-tracing-processors) is implemented in the [optional Python plugin](../plugins/openai-agents-python/README.md). Its regression tests use the SDK's [scripted, provider-free model](https://openai.github.io/openai-agents-python/testing/), require no API key, and verify that prompts and responses are absent from exported traces. This validates API compatibility and event mapping, not performance.
- Expand representative small, large, concurrent, and failure-heavy cases; record throughput, latency percentiles, allocations, peak memory, bytes written, and dropped-event behavior.
- Do not tune queue capacity or publish general performance claims until the representative workload is measured.
- Introduce a bounded queue first. Choose a lock-free ring only if the measured contention and ownership model justify its extra complexity.

**Exit gate:** benchmark artifacts include commands, inputs, machine/runtime details, repeated samples, and a correctness check for every captured event.

### 3. Add a versioned binary container only for a measured need

- Preserve JSONL as the inspectable interchange and debugging format.
- If traces need materially lower size or faster reads, design a versioned binary container around explicit framing, length bounds, checksums, truncation recovery, and forward-compatible metadata.
- Keep codec compatibility fixtures and fuzz malformed/truncated input before making the format a default.

**Exit gate:** documented format specification, cross-version fixtures, corruption tests, and benchmark evidence that justifies maintaining a second format.

### 4. Build replay for a declared execution boundary

- Replay recorded inputs into a controlled application harness with explicit clock and network substitutes.
- Define which sources are deterministic, mocked, or unsupported, and how divergence is reported.
- Treat deterministic re-execution as language/runtime-specific. A generic trace cursor cannot recreate an arbitrary asynchronous microservice.

**Exit gate:** the same fixture produces the same declared outputs repeatedly, with divergence tests and clear unsupported-operation behavior.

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
| Compact binary traces | Not implemented; JSONL is the current format | After measurements demonstrate a size or speed need |
| Lock-free ring buffer | Not implemented; the prototype uses a bounded synchronous channel | Only after measuring a bounded queue under real contention |
| Deterministic application re-execution | Not implemented; `replay` walks recorded events | After a supported runtime harness defines deterministic boundaries |
| Process-state time travel | Not implemented; cursor forks copy event prefixes | Later, through application-owned checkpoints rather than arbitrary process rewind |
| FFI/gRPC SDK bindings | Not implemented; SDKs write JSONL independently | After interface stability and a concrete embedding/daemon use case |
| PostgreSQL/Redis production adapters | Not implemented | One adapter at a time after capture semantics and redaction exist |
| OpenAI Agents SDK processor | Experimental optional Python plugin; bounded asynchronous writer, payloads omitted, IDs omitted by default; supports `openai-agents` 0.26.2; scripted tool workflow benchmarked | Validate against a maintained provider-backed workflow and report compatibility and workload measurements |
| Comparative real-workload benchmarks | Synthetic capture and scripted SDK comparisons exist; a Python loopback HTTP example exists, but no representative provider-backed application workload has been measured | Benchmark the same maintained agent application workflow before tuning defaults or making general performance claims |

This plan narrows scope deliberately. It avoids promising zero overhead or general-purpose deterministic replay until the project can demonstrate those properties for a specific supported runtime and workload.
