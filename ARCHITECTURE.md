# Architecture

## Mental model

ChronoTrace treats an agent session as ordered source evidence. Adapters map native records to the canonical `{type, data}` event envelope; the Rust core bounds input, validates the envelope and optional unified-session header, and exposes a read-only cursor for stepping and forking consumed prefixes. Python, TypeScript, and Go writers emit the same JSONL representation.

The project builds on the draft Unified Agent Session Specification rather than defining a private trace envelope. The reader implements a narrow subset and does not claim formal conformance to UAS parser, reader, merger, accounting, or full-pipeline classes.

## Components

- `core`: bounded JSON/JSONL parser, event/header validation, writer, `TraceAdapter` trait, replay cursor, and the experimental `capture` module.
- `core/src/capture.rs`: opt-in explicit operation wrapper. A bounded MPSC queue feeds one JSONL writer; payloads are omitted, queue overflow is counted, and `close()` reports sink failures and incomplete operations. Dropping without `close()` leaves the trace incomplete.
- `core/src/bin/chronotrace.rs`: demo, validate, inspect, ordered playback, and terminal navigator commands.
- `plugins/role-jsonl`: example Rust adapter from a small role/content transcript to canonical message events.
- `plugins/openai-agents-python`: optional Python `TracingProcessor` that exports safe span lifecycle metadata through bounded JSONL output; it is separate from native session-file import adapters.
- `sdks/python`, `sdks/typescript`, `sdks/go`: language-native JSONL writers.
- `examples`: runnable SDK event producers.

## Data flow

```mermaid
sequenceDiagram
  participant Native as Native trace
  participant Adapter as Rust TraceAdapter
  participant Event as Canonical UAS event
  participant Core as Rust reader
  participant CLI
  Native->>Adapter: native source bytes
  Adapter->>Event: preserve or normalize event fields
  Event->>Core: JSON array / JSONL
  Core->>Core: bound file and event sizes; validate envelope
  CLI->>Core: inspect, navigate, or fork consumed prefix
  Core-->>CLI: original ordered events
```

The capture prototype is a separate opt-in path: an application wraps a specific operation with `CaptureRecorder::record_operation`, which emits metadata-only start and terminal events. It does not intercept network, clock, scheduler, or model-provider activity. See the [capture contract](docs/CAPTURE_CONTRACT.md) and [capture example](core/examples/capture_workflow.rs).

## Invariants

1. Every canonical event has a non-empty string `type` and object `data`.
2. Event order is preserved; the reader does not sort or synthesize timestamps.
3. A unified file that starts with a collector-owned `session.format` record must use supported format version 1 and the required header provenance.
4. Native extension fields remain present in the parsed JSON value.
5. The core bounds traces to 256 MiB and individual events to 16 MiB.
6. Replay cursors clone their event data; forks contain only the consumed prefix and start at position zero.
7. Capture producers never wait for sink I/O; a bounded queue drops newest records on overflow and makes loss visible on orderly close.

## Plugin contract

Implement `chronotrace_core::TraceAdapter` in a separate crate. Give each adapter a stable identifier, accept untrusted source bytes, and return canonical events or a line-specific error. Do not silently invent timestamps, IDs, tool outcomes, token counts, or model names. Keep source-specific parsing out of `core` and document the supported source-version matrix.

The `role-jsonl` plugin is intentionally small and serves as the adapter template. Dynamic shared-library loading and FFI are not part of v0.1; Rust trait implementations link at compile time.

## Security and privacy

Traces may contain prompts, personal data, credentials, and tool arguments. The core does not redact, encrypt, or authenticate files. Adapters should offer explicit redaction policies before publication. The reader enforces size bounds but does not treat structurally valid content as trustworthy.

## Performance strategy

The Rust reader uses bounded inputs and preserves unknown event data. The initial benchmark is a smoke baseline, not a performance claim. Future results should report CPU, compiler, OS, input size, throughput, and allocations. No zero-overhead or lock-free claim is made.
