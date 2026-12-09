# Application-owned checkpoint references

ChronoTrace can record where an application-owned snapshot belongs relative to an event prefix. It does not serialize arbitrary process state, inspect databases, or restore a runtime by itself.

## Contract v1

The Python SDK's `Checkpointable` protocol asks the application for opaque serialized bytes and an explicit restore hook. `CheckpointReference` emits a canonical event with this shape:

```json
{
  "type": "chronotrace.checkpoint.reference",
  "data": {
    "contract_version": 1,
    "checkpoint_id": "counter-checkpoint-1",
    "application_id": "chronotrace.example.counter",
    "application_version": "0.1.0",
    "state_schema_version": 1,
    "trace_prefix_count": 2,
    "snapshot_size_bytes": 11,
    "snapshot_sha256": "<64 lowercase hexadecimal characters>"
  }
}
```

The reference carries no checkpoint bytes or storage URI. `trace_prefix_count` is the number of event records before the reference marker; it tells the application which consumed prefix the snapshot follows. The application stores the snapshot separately under its own `checkpoint_id` policy.

Before invoking the application's restore hook, `restore_checkpoint()` checks application ID, application version, state schema version, byte limit (64 MiB), byte length, and SHA-256 digest. The application restore hook remains responsible for validating its own payload schema and applying state. A mismatched or corrupted snapshot is rejected before that hook runs.

## Data flow

```mermaid
sequenceDiagram
  participant App as Application runtime
  participant SDK as ChronoTrace Python SDK
  participant Trace as Event trace
  participant Store as Application snapshot store
  App->>SDK: create_checkpoint() -> opaque bytes
  SDK->>Store: application persists snapshot bytes (application-owned)
  SDK->>Trace: checkpoint reference (identity, versions, prefix count, size, digest)
  App->>SDK: restore_checkpoint(reference, snapshot bytes)
  SDK->>SDK: validate versions, size, digest
  SDK->>App: restore_checkpoint(bytes)
```

## Privacy and durability rules

- Checkpointing is opt-in and explicit. ChronoTrace never captures a checkpoint automatically.
- Snapshot bytes are never placed into the trace by this API. The application selects fields, serializer, storage location, encryption, access control, retention, and deletion policy.
- A digest detects accidental mismatch or corruption; it does not encrypt, authenticate, or prove who created a snapshot. A public digest can also reveal equality or confirm guesses for low-entropy state. If snapshot contents are sensitive, encrypt them in the application before referencing the stored ciphertext, and use application-controlled signatures or authenticated storage when tampering is in scope.
- Do not persist credentials, personal information, health information, or production state without an application-specific privacy and security review. The counter example and Cadence integration check use synthetic values; the Cadence database snapshot exists only in a temporary local directory and is deleted at process exit.
- Snapshot restore can execute application code. Only restore a snapshot from a trusted application-controlled store after checking compatibility and integrity. ChronoTrace does not execute instructions from the trace.
- The API validates only identity/version metadata and byte integrity. It does not sandbox a restore hook or verify semantic correctness.

## Current status and limits

The SDK reference API, synthetic counter example, and [Cadence same-version check](../benchmarks/results/cadence-checkpoint-restore-2026-12-09.md) demonstrate pairing and independent fork behavior. The Cadence check restores one temporary local SQLite snapshot into a separate database using synthetic state. This is not process time travel. No OS memory, scheduler state, open socket, thread, external service, or arbitrary application is restored. The full roadmap gate remains open until a supported application demonstrates protected durable snapshot storage, restore/fork correctness, failure recovery, and compatibility across documented application/schema versions in an isolated harness.
