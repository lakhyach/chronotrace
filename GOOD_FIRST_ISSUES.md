# Contributor issue drafts

These are copy-ready issue drafts for the public repository. Confirm the current UAS/source-format versions and create the suggested labels before publishing. Keep sample traces synthetic or scrubbed of prompts, credentials, and personal data.

## good first issue

### 1. Define empty and whitespace-only trace behavior

**Labels:** `good first issue`, `tests`

`Trace::parse` currently accepts an empty input and skips blank JSONL lines, but those edge cases do not have dedicated tests. Specify the intended contract and lock it down with fixtures.

**Acceptance criteria**

- Cover empty bytes, whitespace-only input, an empty JSON array, blank lines between valid JSONL events, and a final JSONL record without a trailing newline.
- Assert accepted inputs produce zero or the expected number of events, in order.
- Document the behavior in `docs/PROTOCOL.md`.

### 2. Cover CLI argument and file errors

**Labels:** `good first issue`, `tests`

Add integration tests for the user-visible `chronotrace` command so malformed invocations and missing files return clear diagnostics and a failing process status.

**Acceptance criteria**

- Cover no command, an unknown command, missing command arguments, and a nonexistent trace path.
- Assert stdout/stderr and exit codes without depending on platform-specific absolute paths.
- Keep valid-command behavior covered by the existing CLI tests.

### 3. Add tested Python setup instructions for Windows and Linux

**Labels:** `good first issue`, `documentation`

Document a clean editable install for the Python writer in a new virtual environment. Include both PowerShell and POSIX activation/command syntax so users do not need a preconfigured global Python.

**Acceptance criteria**

- Start from a fresh clone and Python 3.9+.
- Install `sdks/python` in editable mode and run the example.
- Validate the generated JSONL with the Rust CLI.
- Record the exact tested commands in the README or SDK documentation.

### 4. Add an exact event-type filter to inspection

**Labels:** `good first issue`, `help wanted`, `cli`

Add an optional event-type filter to `chronotrace inspect` (for example, `--type tool.call`). The filter should only affect displayed rows; it must not rewrite, sort, or mutate trace data.

**Acceptance criteria**

- Preserve current output when no filter is supplied.
- Match event types exactly and support repeated `--type` values if that makes the CLI clearer.
- Test matching, no matches, and malformed arguments.
- Document the option in `--help` and the README.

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

### 8. Add cross-language writer fixture checks

**Labels:** `help wanted`, `sdk`, `ci`

Give the Rust reader a stable fixture from each SDK writer. The current examples are useful smoke tests; this issue adds fixtures that make envelope and metadata drift easier to catch.

**Acceptance criteria**

- Produce a small synthetic trace with Python, TypeScript, and Go.
- Validate each output with the Rust CLI in CI.
- Compare the canonical event fields while allowing documented language-specific JSON serialization differences.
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
