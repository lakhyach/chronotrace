# ADR 0004: Defer a binary trace container

- Status: Accepted for the current roadmap cycle
- Date: 2026-12-08

## Context

The original project concept proposed compact binary traces. ChronoTrace currently reads and writes JSON/JSONL, and that format is easy to inspect, exchange, and use in fixtures. A second format would add framing, versioning, checksums, truncation recovery, compatibility tests, and another reader/writer path to maintain.

A five-pair live OpenAI Agents SDK benchmark captured a synthetic inventory workflow. Each complete metadata-only trace held 16 events in 3,560 bytes with no drops. Provider latency varied widely, and the test did not measure large traces, parser throughput, or a user application's storage pressure. This evidence does not establish a need for a binary format.

## Decision

Keep JSONL as the only trace storage format for the current roadmap cycle. Do not add a binary codec or change the default format based on this benchmark.

Reopen this decision only when a representative, privacy-reviewed workload demonstrates a material storage-size or read/write throughput problem. Any proposal must compare JSONL with a bounded, versioned binary prototype on the same corpus and include malformed-input, truncation, compatibility, and recovery tests.

## Consequences

- The core and SDKs retain one portable, inspectable interchange format.
- The project avoids maintaining a second format without evidence that users need it.
- Large-trace performance remains uncharacterized; this decision does not claim JSONL is optimal for every workload.
- The provider-backed inventory benchmark is an integration diagnostic, not evidence for a general storage or performance conclusion.

## References

- [Runtime roadmap](../ROADMAP.md)
- [Live provider benchmark report](../../benchmarks/results/openai-agents-inventory-live-2026-12-08.md)
