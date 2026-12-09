# ADR 0005: Application-owned checkpoint references

- **Status:** Accepted for an experimental Python prototype
- **Date:** 2026-12-09

## Context

Recorded event prefixes do not contain enough information to restore application state. Process memory, database state, runtime versions, credentials, and external resources belong to the application and can carry sensitive data. Serializing or restoring them generically inside ChronoTrace would create misleading replay claims and an unsafe payload boundary.

## Decision

Add an opt-in Python contract for an application to serialize and restore its own opaque checkpoint bytes. Store checkpoint bytes outside the trace. Record only a versioned canonical reference with application identity/version, state schema version, a checkpoint identifier, the preceding trace-prefix event count, snapshot byte length, and SHA-256 digest. Validate identity, versions, size, and digest before calling the application's explicit restore hook.

The prototype limits snapshots to 64 MiB. Checkpoint data is never loaded from a path or URI supplied by a trace; callers retrieve bytes from their own store. The digest is an integrity check, not authentication or encryption, and may reveal equality or confirm guesses for low-entropy state. The application remains responsible for payload validation, signatures, encryption, access controls, retention, and semantic restore correctness.

## Consequences

- A fork can pair an event prefix with an application-owned checkpoint without claiming to rewind arbitrary process state.
- The trace remains a metadata-only pointer; checkpoint payloads do not enter the trace through this API.
- Each application owns its serializer, restore hook, schema migration policy, and storage lifecycle.
- Compatibility errors and digest mismatches are rejected before the restore callback executes.
- This API does not provide durable storage, automatic checkpoint scheduling, database snapshots, process snapshots, or a sandbox for restore callbacks.

## Alternatives considered

1. **Serialize application state directly into the trace.** Rejected because state may include secrets or personal data and a generic schema cannot define safe application semantics.
2. **Pickle or executable snapshots.** Rejected because deserialization can execute code and ties snapshots to runtime internals.
3. **Let the trace contain a file path or URI.** Rejected because paths leak host details and URI resolution could trigger unsafe or surprising storage access.
4. **Implement OS process snapshots.** Deferred because the project has no supported runtime/process contract, and those snapshots do not generalize across platforms or versions.

## Exit criteria

Before this prototype is called a supported checkpoint feature, a maintained application must demonstrate a durable external store, trust/authenticity controls, schema compatibility and migration policy, isolated restore and fork tests across documented versions, and clear recovery behavior when restore fails. The synthetic counter reference example does not close that gate.
