# Runtime roadmap

ChronoTrace v0.1.0 is an event-envelope reader and a set of small JSONL writers. It can inspect recorded events, move a cursor through them, and fork a consumed event prefix. It does not record a running application or reproduce its execution.

## Recommendation

Do not try to ship live capture, a binary format, lock-free buffering, deterministic re-execution, process time travel, language bindings, several production adapters, and performance claims as one milestone. These features depend on contracts that do not exist yet. Building them together would make it difficult to define correctness, diagnose losses, protect captured secrets, and measure the actual overhead.

Build one useful vertical slice at a time. Keep the current JSONL path readable throughout development, and make every new capability opt-in until its privacy and failure behavior are documented.

## Proposed sequence

### 1. Define the capture contract

**Design drafts complete:** [capture contract proposal](CAPTURE_CONTRACT.md) specifies the event envelope, identity and ordering, clocks, partial traces, privacy defaults, and failure visibility. [ADR 0003](adr/0003-bounded-capture-queue-and-jsonl-durability.md) proposes bounded queue, loss, and flush semantics. Both remain proposals; no capture runtime is implemented.

- Validate and accept or revise the proposals using a small slow-sink/full-queue prototype before starting the recorder.
- Define redaction controls and document that prompts, responses, queries, and tool arguments may contain secrets or personal data.
- Add a recorder API that accepts explicit request/result/error events and writes through the existing JSONL format.
- Start with one instrumented SDK or workflow. Do not claim automatic capture of arbitrary network I/O, operating-system time, or scheduler decisions.

**Exit gate:** captured fixtures can be validated and inspected by the current Rust CLI, and failure/overflow behavior is observable.

### 2. Measure capture before optimizing it

- Add reproducible workloads for small, large, concurrent, and failure-heavy traces.
- Compare uninstrumented execution, JSONL recording, and the proposed buffering path on the same machine and workload.
- Record throughput, latency percentiles, allocations, bytes written, and dropped-event behavior.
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

| Capability | v0.1.0 status | Recommended timing |
| --- | --- | --- |
| Live nondeterministic event capture | Not implemented; writers accept caller-supplied events | Start after the capture contract and privacy model |
| Compact binary traces | Not implemented; JSONL is the current format | After measurements demonstrate a size or speed need |
| Lock-free ring buffer | Not implemented; no capture queue exists | Only after measuring a bounded queue under real contention |
| Deterministic application re-execution | Not implemented; `replay` walks recorded events | After a supported runtime harness defines deterministic boundaries |
| Process-state time travel | Not implemented; cursor forks copy event prefixes | Later, through application-owned checkpoints rather than arbitrary process rewind |
| FFI/gRPC SDK bindings | Not implemented; SDKs write JSONL independently | After interface stability and a concrete embedding/daemon use case |
| PostgreSQL/Redis production adapters | Not implemented | One adapter at a time after capture semantics and redaction exist |
| Comparative real-workload benchmarks | Not implemented; the current benchmark is a smoke baseline | Begin alongside the recorder prototype; publish claims only after repeatable results |

This plan narrows scope deliberately. It avoids promising zero overhead or general-purpose deterministic replay until the project can demonstrate those properties for a specific supported runtime and workload.
