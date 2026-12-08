# ADR 0003: Bounded capture queue and JSONL durability

- Status: Proposed
- Date: 2026-12-08

## Context

The first recorder must not let storage latency change an instrumented operation's result or block it forever. An unbounded queue would turn a slow sink into unbounded memory growth. A blocking bounded queue can still stall application threads. Silently dropping records would make an incomplete trace look trustworthy. The current JSONL reader is the compatibility path and should remain usable.

## Decision proposal

1. Use a bounded multi-producer, single-writer queue for the first asynchronous recorder. The writer task owns event serialization and file I/O. The experimental prototype uses an explicit, configurable default capacity of 256 records; this is a starting value, not a performance-tuned recommendation, and must be revisited with workload measurements.
2. Producers use a non-blocking enqueue. If the queue is full, drop the newest event and increment a per-capture loss counter. The writer assigns `sequence` to accepted records in the order they are persisted; dropped enqueue attempts do not consume sequence values, so the truncation record and loss counter—not sequence gaps—signal loss. Do not wait indefinitely or allocate an overflow queue.
3. On orderly close, stop accepting events, drain accepted records, append `chronotrace.capture.truncated` if the loss counter is nonzero, append `chronotrace.capture.closed` with `complete: false` when any event was lost, then flush. If there was no loss and all writes succeed, close with `complete: true`.
4. On serialization or sink failure, record the failure in the recorder result/counters and make a best-effort incomplete marker only if the sink remains usable. Do not replace the instrumented operation's result/error in the default fail-open mode. Return close/flush failure to the caller.
5. Define successful flush as the configured writer's flush completing (for a file this means data handed to the operating system). Do not claim stable-media durability. An optional `sync_all` durability mode is out of scope until a consumer requires it and its latency is measured.
6. If the process terminates before the close marker, readers treat the trace as incomplete. A final partial JSONL line is reported as a parse/incomplete condition, not silently discarded.
7. Keep the queue implementation behind an internal interface. Do not choose a lock-free ring buffer for v0.2 by default; compare a proven bounded channel against measured contention before adopting a specialized queue.

## Consequences

This policy makes backpressure bounded and trace loss explicit, while favoring application continuity for debugging. A full queue can lose event pairs, so readers must surface unmatched operations and incomplete sessions. The loss marker itself cannot be guaranteed after process crash or persistent sink failure; the missing close marker is the fallback signal. Flush is not a power-loss durability guarantee.

The proposed policy is unsuitable for compliance/audit capture where dropping is unacceptable. A future fail-closed mode would need explicit opt-in, documented application impact, and separate acceptance criteria. It must not be added implicitly to the debugging API.

## Validation required before acceptance

- Implement a small capture prototype and demonstrate behavior with a deliberately slow sink and a full queue.
- Verify queue memory remains bounded and producers do not wait on the sink.
- Verify loss counters, truncation markers, unmatched operation visibility, close/flush failures, abrupt termination, and partial final lines.
- Measure event throughput and application latency for representative workloads before setting a default capacity or claiming low overhead.
- Review privacy/redaction before any payload is enqueued.

## Prototype evidence (2026-12-08)

The synthetic comparison in [the capture benchmark report](../../benchmarks/results/capture-overhead-2026-12-08.md) confirms that the queue reports losses and that a larger queue can complete the tested 1,000-operation burst. At the proposed default of 256 events, the small, failure-heavy, and four-producer cases dropped many records. These short synthetic runs do not justify accepting the default capacity; the ADR remains proposed until a maintained SDK workflow, queue memory, and representative workload have been measured.
