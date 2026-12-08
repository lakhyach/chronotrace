# Replay contract proposal

**Status:** proposal for a deliberately narrow, opt-in Python boundary. No application execution replay is implemented by this proposal.

ChronoTrace currently preserves event metadata and intentionally omits model prompts, tool arguments, and results. Those traces are useful for inspection, but they do not contain enough information to re-execute an application. Replay needs a separate contract for what data may be recorded and which execution boundary ChronoTrace can control.

## Initial supported boundary

The first implementation target should be an explicitly wrapped Python function or agent tool call inside a local test harness. The harness will replay the wrapped boundary's recorded response while the application code around it runs again.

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

This is a proposal, not a stable protocol event. The existing canonical JSONL envelope remains unchanged. Inputs and outputs must be explicitly selected by the application owner; they must not be copied from arbitrary objects by default. A production implementation must apply field allowlists, redaction, and size limits before serialization or queueing. If safe serialization cannot be established, the exchange is omitted and the fixture is marked incomplete.

During replay, a harness substitutes the recorded boundary for the external dependency. It verifies the next boundary name and canonicalized allowlisted request, returns the recorded response, and advances exactly one exchange. It reports a redacted divergence for a changed request, unexpected call, missing call, or exhausted fixture. It never silently falls back to the network.

## Determinism and completeness

- Replay accepts only a complete fixture with a supported contract version and no truncation or unmatched exchanges.
- Order comes from the fixture's sequence, not timestamps. No cross-process causal order is inferred.
- Any clock read that can affect the supported code path must be injected by the harness. The first version should use fixed test values; automatic clock interception is out of scope.
- The harness must disable or replace every external dependency reachable from the test. Undeclared I/O is unsupported and must fail the test rather than reach a live service.
- Replay asserts the declared application outputs. It does not claim to restore process memory or reproduce scheduler behavior.
- Error responses and exceptions need explicit fixture variants and tests before they are supported.

## Privacy and fixture handling

Replay payload capture is a separate, explicit mode. The existing metadata-only recorder and OpenAI Agents processor remain payload-free by default. Fixtures should be synthetic whenever possible, stored locally, reviewed before sharing, and excluded from public traces if they contain user data or secrets. Redaction must happen before bytes enter a queue or file; a redaction failure makes the fixture incomplete and prevents replay.

The contract does not make arbitrary production traces safe to share. It does not define encryption-at-rest or key management; sensitive fixtures must not be committed as repository examples.

## Exit gate for implementation

Before calling the first replay slice complete, the implementation must provide:

1. A Python boundary adapter with payload capture disabled unless the caller supplies an explicit allowlist.
2. A synthetic JSONL fixture that is consumed without provider or network access.
3. Repeated runs that produce the same declared output and consume every exchange exactly once.
4. Tests for request divergence, extra and missing calls, unsupported versions, malformed/truncated files, incomplete captures, size limits, and redaction failure.
5. An integration test proving undeclared external calls cannot fall through to a live dependency.
6. Documentation that distinguishes boundary replay from process rewind and general deterministic execution.

Until these conditions pass, ChronoTrace cursor stepping and prefix forks continue to operate on recorded events only; they do not replay an application.
