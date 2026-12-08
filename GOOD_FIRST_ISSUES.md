# Contributor issue drafts and live entry points

The first four entries below are now published as GitHub Issues. Check an issue is still open before claiming it needs help. Remaining entries are draft ideas; confirm source-format versions and current code before publishing them. Keep sample traces synthetic or scrubbed of prompts, credentials, and personal data.

## Published issues

- [#1 — Add edge-case tests for empty and whitespace-only traces](https://github.com/lakhyach/chronotrace/issues/1) · `good first issue`, `tests`
- [#2 — Test CLI errors and non-zero process exit codes](https://github.com/lakhyach/chronotrace/issues/2) · `good first issue`, `tests`, `cli`
- [#3 — Add exact event-type filtering to `chronotrace inspect`](https://github.com/lakhyach/chronotrace/issues/3) · `help wanted`, `cli`, `enhancement`
- [#4 — Design an indexed reader for large JSONL traces](https://github.com/lakhyach/chronotrace/issues/4) · `hardcore-systems`, `help wanted`, `performance`

## Draft issues to validate before publishing

## good first issue

### Python setup documentation

**Suggested labels:** `good first issue`, `documentation`

Improve the Python writer's setup docs with exact Windows PowerShell and POSIX commands from a clean clone. The README has a general virtual-environment flow already, so first determine what remains unclear and avoid duplicating it.

**Acceptance criteria**

- Start from a fresh clone and Python 3.9+.
- Install `sdks/python` in editable mode and run the example.
- Validate the generated JSONL with the Rust CLI.
- Record the exact tested commands in the README or SDK documentation.

## help wanted

### 5. Specify and fixture a Claude session adapter

**Labels:** `help wanted`, `adapter`, `claude`

Start with a sanitized fixture set for one explicitly named, versioned Claude session export format. Map only fields that the source provides; retain native IDs and unknown extension data where possible.

**Acceptance criteria**

- Cite the exact source format and version in the adapter documentation.
- Include session start, user message, assistant message, tool call/result, and malformed or partial records where the format supports them.
- Preserve event order and do not invent timestamps, identifiers, model names, or outcomes.
- Add parser tests and a short CLI example.

### 6. Specify and fixture a Codex item-stream adapter

**Labels:** `help wanted`, `adapter`, `codex`

Add a fixture-driven adapter for one documented Codex JSONL/item-stream version. This issue is about a specific source contract, not every Codex log shape.

**Acceptance criteria**

- Name the source version and link to its schema or a sanitized source fixture.
- Preserve item IDs, source order, and incomplete/interrupted items without converting them into success events.
- Test valid, unknown, malformed, and partial records.
- Document unsupported source variants explicitly.

### 7. Add a trace event inventory command

**Labels:** `help wanted`, `cli`, `observability`

Add `chronotrace types <trace>` to summarize observed event types and counts. The command should report literal values from the file and avoid assigning semantics to unknown event types.

**Acceptance criteria**

- Count every parsed event exactly once and print deterministic output.
- Preserve the reader’s input bounds and error behavior.
- Test known, unknown, empty, and mixed event sets.
- Document that counts describe the supplied trace, not a conformance result.

### 8. Add CI validation for Go writer output

**Labels:** `help wanted`, `sdk`, `ci`

The Python and TypeScript examples are inspected by the Rust CLI in CI. Add the missing Go writer-to-reader validation path and a stable synthetic fixture so that Go envelope drift is caught as well.

**Acceptance criteria**

- Produce a small synthetic Go trace in the existing CI workflow.
- Validate its output with the Rust CLI.
- Compare canonical event fields while allowing documented JSON serialization differences.
- Keep credentials and live model/API calls out of the test suite.

## hardcore-systems

### 9. Build a requirement-mapped UAS reader-scope report

**Labels:** `hardcore-systems`, `help wanted`, `protocol`

Create a machine-readable mapping from the exact upstream UAS draft revision to the requirements the ChronoTrace reader implements, partially implements, or does not implement. This must remain scoped to the reader and must not imply full UAS class conformance.

**Acceptance criteria**

- Pin the source document revision/date and list applicable requirements by stable identifier or heading.
- Link each supported claim to a test or fixture.
- Report unsupported and unverified requirements separately.
- Make CI validate that every requirement marked supported has a test reference.

### 10. Design an indexed large-trace reader

**Labels:** `hardcore-systems`, `help wanted`, `performance`

Write a design proposal for indexed access to large JSONL traces before changing the parser. Define memory use, indexing cost, corruption handling, and compatibility with the current event order.

**Acceptance criteria**

- Include representative synthetic trace sizes and event-size distributions.
- Compare a full scan with at least one index/checkpoint approach using reproducible workloads.
- Specify behavior for truncated lines, invalid JSON, and an index that is stale or corrupt.
- Make no production performance claim until the implementation and benchmark are reviewed.
