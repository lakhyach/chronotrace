# Replay contract: experimental Python slice

**Status:** experimental implementation for manually wrapped, allowlisted Python function boundaries. The fixture format is not yet a stable public protocol. It does not replay an entire application.

ChronoTrace currently preserves event metadata and intentionally omits model prompts, tool arguments, and results. Those traces are useful for inspection, but they do not contain enough information to re-execute an application. Replay needs a separate contract for what data may be recorded and which execution boundary ChronoTrace can control.

## Initial supported boundary

The implemented slice supports an explicitly named Python function or agent tool boundary inside a local test harness. The application owner records the request and response at that boundary. During replay the harness substitutes the recorded response while application code around it runs again. The maintained example injects a fixed clock and checks that the same application output is produced repeatedly.

The first target will not replay provider requests, arbitrary HTTP traffic, operating-system calls, thread scheduling, wall-clock reads, database state, or a whole service process. The OpenAI Agents provider benchmark is not a replay fixture: its model request and response are not stored.

## Record and replay shape

An opt-in replay fixture should store an ordered exchange for each wrapped boundary:

```json
{
  "type": "chronotrace.replay.exchange",
  "data": {
    "contract_version": 1,
    "boundary": "inventory.lookup",
    "sequence": 0,
    "request": {"sku": "CT-42"},
    "response": {"available": 17}
  }
}
```

The existing canonical JSONL envelope remains unchanged. The experimental [`ReplayRecorder`](../sdks/python/chronotrace/replay.py) requires a boundary-specific request and response allowlist. It accepts only top-level JSON scalars, rejects undeclared fields and nested values before serialization, limits strings to 1 MiB, and enforces per-event and total fixture size bounds. An optional caller-supplied `redactor(boundary, side, field, value)` transforms each allowlisted scalar before it is written; pass the same deterministic policy to `ReplaySession` so live replay requests are transformed before comparison. If the policy raises or returns an unsupported value, the recorder latches an incomplete fixture and emits a value-free error. The fixture version and event family remain experimental, not a stable interchange contract.

The redactor is a hook, not automatic secret detection or a safety guarantee. The caller owns the policy, must review its behavior, keep it deterministic and side-effect-free, and must still avoid allowlisting credentials or sensitive data. A policy that returns its input unchanged does not redact it. Use synthetic fixtures by default and review any fixture before sharing.

During replay, a harness substitutes [`ReplaySession.call()`](../sdks/python/chronotrace/replay.py) for the external dependency. It verifies the next boundary name and canonicalized allowlisted request, returns the recorded response, and advances exactly one exchange. It reports a value-free divergence for a changed request, unexpected call, missing call, or exhausted fixture. It has no network client and never falls back to a live dependency.

The maintained [`replay_boundary.py`](../examples/python/replay_boundary.py) example exposes a replay-only `replay_inventory_lookup()` adapter with no live-dependency parameter. The Python integration test runs the example workflow through this seam, denies standard-library HTTP connections, replaces its live lookup with a failure sentinel, and checks both successful replay and divergence/exhaustion. This proves fail-closed substitution for that declared boundary. It does not block unrelated I/O elsewhere in an application or prove safety for other transports and integrations.

## Determinism and completeness

- Replay accepts only a complete fixture with a supported contract version and no truncation or unmatched exchanges.
- Order comes from the fixture's sequence, not timestamps. No cross-process causal order is inferred.
- Any clock read that can affect the supported code path must be injected by the harness. The first version should use fixed test values; automatic clock interception is out of scope.
- The harness must disable or replace every external dependency reachable from the test. Undeclared I/O is unsupported and must fail the test rather than reach a live service.
- Replay asserts the declared application outputs. It does not claim to restore process memory or reproduce scheduler behavior.
- Error responses and exceptions need explicit fixture variants and tests before they are supported.

## Privacy and fixture handling

Replay payload capture is a separate, explicit API. The existing metadata-only `CaptureWriter` and OpenAI Agents processor remain payload-free by default. Fixtures should be synthetic, stored locally, reviewed before sharing, and excluded from public traces if they contain user data or secrets. The optional redactor executes before bytes enter the file and is repeated on replay requests; policy failures make the fixture incomplete. The application remains responsible for selecting safe fields and verifying that its policy actually removes sensitive values.

The contract does not make arbitrary production traces safe to share. It does not define encryption-at-rest or key management; sensitive fixtures must not be committed as repository examples.

## Application policy check: Cadence

ChronoTrace's opt-in [Cadence harness](../benchmarks/cadence_application.py) validates one deliberately narrow dependency status against Cadence's documented synthetic-only local test posture. Separate from the timed intake/queue route workflow, it disables the clinical-AI provider and patches the HTTP transport to fail if called. The fixture allowlist stores only `provider_configured: false` on the request and the `{available, provider}` status projection on the response. Offline `ReplaySession` consumption must return the identical projection. The check also rejects image bytes and clinical-result field names in the fixture.

This checks the documented *unavailable* behavior when clinical AI is disabled; it says nothing about a configured provider, clinical output correctness, triage, patient workflows in production, or whole-app replay. The application routes benchmark creates synthetic users and symptom strings in a per-run temporary SQLite database, and its capture trace contains only two fixed operation names and boundary lifecycle metadata. Raw benchmark reports contain environment and timing data, not application response bodies or account identifiers. Keep this harness synthetic; no real health, customer, or production data was used or is permitted by the procedure.

## Exit gate for implementation

Before calling the first replay slice complete, the implementation must provide:

1. A stable Python boundary adapter with payload capture disabled unless the caller supplies an explicit allowlist and redaction policy. The current experimental API now has both controls, but its fixture contract is not stable.
2. A synthetic JSONL fixture that is consumed without provider or network access.
3. Repeated application-harness runs that produce the same declared output and consume every exchange exactly once. The example currently demonstrates this narrow condition with a fixed injected clock.
4. Tests for request divergence, extra and missing calls, unsupported versions, malformed/truncated files, incomplete captures, size limits, and redaction failure. The current slice covers these at its API boundary; broader integration failure paths remain open.
5. An integration test proving the maintained inventory boundary cannot fall through to its live dependency. The current test exercises that example seam and standard-library HTTP; each future integration needs its own equivalent guard. It cannot sandbox unrelated application I/O.
6. Documentation that distinguishes boundary replay from process rewind and general deterministic execution.

Until these conditions pass for a real supported application, ChronoTrace cursor stepping and prefix forks continue to operate on recorded events only; they do not replay an application.
