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
- **Local application workflow measured:** [`cadence_application.py`](../benchmarks/cadence_application.py) exercises the real Cadence patient-intake and clinician-queue API routes with generated accounts and isolated SQLite, comparing capture off/on. The [reviewed report](../benchmarks/results/cadence-local-application-2026-12-09.md) records 30 paired runs, content-exclusion checks, complete six-event traces, and zero drops. This is privacy-reviewed synthetic local data, not production data or representative traffic.
- **Representative workload gate remains open:** Cadence's in-process `TestClient` and SQLite omit network, production database, Redis, object storage, concurrency, and real traffic; it is not ChronoTrace's supported adapter. Use its result as integration and policy evidence only. Do not claim a general performance percentage. A maintainer-approved representative workload and infrastructure profile are still required to close this gate.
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

**Privacy-policy slice measured; broader exit gate remains open:** the experimental [Cadence application check](../benchmarks/results/cadence-local-application-2026-12-09.md) exercises a real application's disabled clinical-AI boundary. It blocks the HTTP transport, records only the `provider_configured`, `available`, and `provider` status projection under a strict allowlist, and replays it offline. It intentionally excludes images, patient identifiers, findings, triage, and recommendations. This verifies that narrow unavailable-state substitution only; it is not authorization to capture real health data and does not replay clinical work or the application. The fixture API remains experimental, and it cannot sandbox unrelated application I/O. A broader approved integration policy and fail-closed guard are still needed.

### 5. Add snapshots only through an application contract

- **Reference contract prototype implemented:** the Python SDK's [`Checkpointable` contract](CHECKPOINT_CONTRACT.md) asks the application to serialize and restore opaque state. A trace reference records application and schema versions, the event-prefix count, byte size, and SHA-256 digest; checkpoint bytes remain in application-owned storage. The [`checkpoint_fork.py`](../examples/python/checkpoint_fork.py) synthetic example restores a separate counter instance and branches it without altering the original.
- **Same-version application restore/fork check complete:** [`cadence_checkpoint_restore.py`](../benchmarks/cadence_checkpoint_restore.py) uses Cadence's real local API routes and synthetic-only SQLite data. It stores a database backup outside the trace, restores it through the checkpoint hook into a separate local database, adds a new intake to that branch, and verifies that the source database remains unchanged. The [method and result](../benchmarks/results/cadence-checkpoint-restore-2026-12-09.md) are recorded. This is a temporary local store, not protected durable storage.
- Keep restore opt-in and run only after application identity/version, schema version, size, and digest checks pass. The application's own restore hook validates its payload and state semantics.
- Specify durable storage, authenticity/encryption, compatibility migration, and recovery semantics before recommending snapshots for real application data.

**Prototype implemented; support gate remains open:** the synthetic counter and Cadence workflow demonstrate integrity-checked same-version restore and independent branching. Protected durable storage, crash recovery, and restore/fork tests across documented application and schema versions remain unverified.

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
| Application-owned checkpoints | Experimental Python reference metadata; synthetic counter and same-version Cadence SQLite restore/fork checks; checkpoint bytes stay outside traces | Validate protected durable storage, crash recovery, and a maintained application's versioned restore contract |
| Process-state time travel | Not implemented; cursor forks copy event prefixes and app-owned checkpoints restore only state the application serializes | No generic process rewind is planned; use runtime-specific application checkpoint hooks |
| FFI/gRPC SDK bindings | Not implemented; SDKs write JSONL independently | After interface stability and a concrete embedding/daemon use case |
| PostgreSQL/Redis production adapters | Not implemented | One adapter at a time after capture semantics and redaction exist |
| OpenAI Agents SDK processor | Experimental optional Python plugin; bounded asynchronous writer, payloads omitted, IDs omitted by default; supports `openai-agents` 0.26.2; scripted and five-pair live synthetic-tool workflows measured | Validate in a representative, privacy-reviewed user application before performance tuning or broad claims |
| Comparative real-workload benchmarks | A live provider-backed synthetic inventory workflow is measured; no representative user application workload has been measured | Benchmark the same privacy-reviewed real application workflow before tuning defaults or making general performance claims |

This plan narrows scope deliberately. It avoids promising zero overhead or general-purpose deterministic replay until the project can demonstrate those properties for a specific supported runtime and workload.
