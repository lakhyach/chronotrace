# Capture contract (proposal)

**Status:** design proposal with experimental explicit-boundary recorders in Rust and Python, plus an optional OpenAI Agents SDK trace processor on `main`; none is part of the v0.1.0 release. Python exposes synchronous and asynchronous context managers plus `aclose()` for non-blocking async shutdown; Rust exposes an operation wrapper. The OpenAI plugin exports SDK span lifecycle metadata through its own bounded queue and excludes payloads and identifiers by default. None of these paths intercepts arbitrary application I/O or records/re-executes a running process. Other SDKs continue to write caller-supplied events.

## Goals and limits

The first recorders capture explicit operation boundaries from a supported workflow and produce ordinary ChronoTrace JSONL that the existing reader can inspect. They record metadata only, make queue losses visible, and return the application's result unchanged when capture fails under the default debugging policy.

A capture is an evidence log, not a promise that the application can be replayed. It does not observe arbitrary system calls, thread schedules, or external state. Re-execution requires a separately specified harness and deterministic boundary.

## Event envelope and event names

Every record remains a JSON object with the existing canonical envelope:

```json
{"type":"chronotrace.operation.started","data":{}}
```

`type` is a non-empty string and `data` is an object. Preserve unknown source fields. Do not reinterpret source-native identifiers or timestamps. The names below are a proposed ChronoTrace namespace; they are not part of the upstream UAS specification.

| Type | Meaning | Required data |
| --- | --- | --- |
| `chronotrace.capture.started` | Recorder opened a session | `capture_id`, `contract_version`, `source`, `sequence` |
| `chronotrace.operation.started` | An explicitly instrumented operation began | `capture_id`, `operation_id`, `source`, `operation`, `sequence` |
| `chronotrace.operation.completed` | An operation returned successfully | `capture_id`, `operation_id`, `source`, `sequence`; optionally sanitized `result` |
| `chronotrace.operation.failed` | An operation raised/returned an error | `capture_id`, `operation_id`, `source`, `sequence`, `error` |
| `chronotrace.capture.truncated` | Recorder could not preserve one or more events | `capture_id`, `source`, `sequence`, `dropped_count`, `reason` |
| `chronotrace.capture.closed` | Recorder closed normally | `capture_id`, `source`, `sequence`, `complete` |

`capture_id` identifies one recorder session. In the current prototype, the caller supplies it and must keep it unique for its capture scope; `operation_id` is generated once per operation from a per-recorder counter. A future API may generate capture IDs, but it must not depend on wall-clock time or payload content. These identifiers are recorder metadata, not source-native IDs. When a source already supplies a stable operation ID, retain it as a separate source field rather than overwriting it.

`sequence` is a non-negative integer, strictly increasing within one `capture_id` and `source`. It expresses the order in which the recorder writer persisted accepted records for that source only. It does not establish a global order across processes, prove causality, or replace a source-native sequence. Keep native sequence values in their original fields. Dropped enqueue attempts do not receive a persisted sequence; the truncation record and drop counter are authoritative loss signals. A future contract revision may define explicit `parent_operation_id` links; until then, do not infer parentage from adjacency or timestamps.

## Clock and duration rules

A recorder must not fabricate a `timestamp` or copy its own local wall clock into a field that appears source-observed. Preserve a source-provided timestamp exactly, including its original field and representation. If source timestamps have different clock domains, document those domains; do not compare them as a reliable global order.

If an instrumentor measures elapsed time, it may record `duration_ns` on the terminal event using a monotonic clock. This is an elapsed duration, not an absolute timestamp. Do not persist the monotonic clock origin. Events without a measured duration omit the field.

## Operation completion, errors, and partial traces

Each started operation should have exactly one terminal event (`completed` or `failed`) when the instrumentor remains able to write. This is a recorder invariant, not an exactly-once guarantee across process crash, power loss, or storage failure. A missing terminal event means the operation outcome is unknown; readers must not treat it as successful.

Error records should include a stable `kind` and sanitized, bounded `message` when allowed. The current Rust and Python prototypes emit only `application_error`; they do not store exception text. Stack traces and raw request/response bodies are opt-in. A capture ending without `capture.closed`, containing an unmatched start, or containing a truncation event is incomplete. Readers and UIs should surface that state rather than silently presenting the trace as complete.

A normal close writes `capture.closed` with `complete: true` only when all accepted events were persisted and no drops or serialization failures occurred. If capture loss occurred, write `capture.truncated` when storage is available and close with `complete: false`. If the process dies before either marker, absence of the close marker is itself an incomplete-session signal. JSONL append is not assumed atomic; readers must tolerate a final partial line and report it as malformed/incomplete rather than discard it without notice.

The Python recorder's synchronous `close()` waits for active operations and blocks the calling thread while the writer drains. Async applications should `await capture.aclose()` instead; it moves that wait off the event loop. Neither close method should be called from inside an operation managed by that same capture; it fails fast in that case.

## Privacy and redaction

Capture is opt-in. The default profile records operation names, source identifiers, sequence, status, and measured duration only. Request/response bodies, prompts, model output, tool arguments, SQL text/parameters, cookies, authorization headers, environment values, and stack traces are excluded unless the application explicitly enables them.

Redact before serialization and before data enters a queue or buffer. Provide field allowlists as the preferred control and configurable redaction rules as a second layer. Never persist credentials or secret-bearing headers. Bound string, collection, and total event sizes. If redaction fails, omit the sensitive payload, record a bounded redaction-failure indicator without including the value, and allow the application operation to continue under the default policy. Users must be able to inspect a trace locally before sharing it.

## Failure, buffering, and application behavior

The default debugging mode is fail-open: capture I/O, encoding, or redaction errors must not replace or mask the application's result/error. Capture failure must be observable through an error counter and an incomplete/truncation signal whenever the sink is still writable. Never silently claim a trace is complete after dropping data.

The recorder must have a documented memory bound. The proposed queue overflow, flush/close behavior, and durability boundary are in [ADR 0003](adr/0003-bounded-capture-queue-and-jsonl-durability.md), which remains proposed pending prototype evidence. Any policy that drops or rejects data must count it and make the trace incomplete. A recorder must not block the application indefinitely. A separate fail-closed mode may be considered for audit workflows, but it requires explicit API opt-in and its own documented semantics; it is not the default proposed here.

A successful write means accepted by the configured sink according to its documented flush policy; it does not imply crash-proof durability. The recorder API must expose close/flush errors to its caller even in fail-open operation. Do not claim exactly-once persistence across crashes.

## Example

The following illustrates shape only. Values are synthetic; the experimental Rust and Python recorders emit this event family, but behavior and stability remain under evaluation. The OpenAI Agents SDK plugin emits its own `chronotrace.openai_agents.*` metadata event family described in its [plugin guide](../plugins/openai-agents-python/README.md).

```jsonl
{"type":"chronotrace.capture.started","data":{"capture_id":"cap-example","contract_version":1,"source":"demo-worker","sequence":0}}
{"type":"chronotrace.operation.started","data":{"capture_id":"cap-example","operation_id":"op-1","source":"demo-worker","operation":"model.request","sequence":1}}
{"type":"chronotrace.operation.completed","data":{"capture_id":"cap-example","operation_id":"op-1","source":"demo-worker","sequence":2,"duration_ns":8123000,"result":{"status":"ok","payload":"[redacted]"}}}
{"type":"chronotrace.capture.closed","data":{"capture_id":"cap-example","source":"demo-worker","sequence":3,"complete":true}}
```

A trace with dropped events would include a `chronotrace.capture.truncated` record with a positive `dropped_count` and end with `complete: false`, if the sink remains writable.

## Versioning and implementation gate

This proposal uses `contract_version: 1` inside ChronoTrace capture events. Changes to required fields or their semantics need a versioned compatibility decision. The events remain readable as ordinary JSONL even when an older reader does not understand the capture-specific types.

Before treating the prototypes as stable, review this proposal and [ADR 0003](adr/0003-bounded-capture-queue-and-jsonl-durability.md), then accept or revise the ADR using workload evidence. The Python SDK example wraps a loopback HTTP request and keeps request/response bodies out of the trace. Verify drop counts, unmatched operations, truncation, partial final lines, and close errors with the Rust CLI before expanding integrations. Only after that vertical slice should the project compare buffering and storage formats.
