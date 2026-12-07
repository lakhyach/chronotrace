# Trace compatibility profile

ChronoTrace consumes the canonical event representation defined by the [Unified Agent Session Specification](https://github.github.com/gh-aw/specs/unified-agent-session-specification/). That document is a GitHub Agentic Workflows draft and may change. ChronoTrace does not claim full conformance to it.

## Canonical event envelope

Canonical events are an ordered JSON array or JSON Lines stream. Every event is a JSON object with:

- `type`: non-empty string identifying the event.
- `data`: object containing event-specific fields.
- Optional native fields such as `id`, `parentId`, `timestamp`, `nativeSequence`, or `provenance` are retained as provided.

ChronoTrace rejects malformed JSON, missing or incorrectly typed envelope fields, non-string timestamps, event records above 16 MiB, and traces above 256 MiB. These limits are implementation safeguards, not UAS requirements.

## Unified-session header

An `aw_session.jsonl` unified artifact begins with this collector-owned record:

```json
{"type":"session.format","data":{"version":1},"provenance":{"component":"collector","phase":"conclusion","path":"usage/aw_session.jsonl","index":0}}
```

The format version is a positive integer independent of the specification version. ChronoTrace currently accepts only version 1. It requires the stated provenance and rejects a timestamp on this header so it does not imply an observed source clock.

Parser-only canonical arrays and source `agent-session.jsonl` traces do not require this header. A source-native `session.format` event without collector provenance remains an ordinary event; it does not attest to the unified-file format.

## Scope and compatibility

The reader checks the canonical envelope and unified header. It does not validate every event-specific schema, account tokens, merge native sources, implement all engine parsers, redact content, or generate a formal UAS conformance report. New adapters should preserve unknown fields and explicitly document which source versions they support.
