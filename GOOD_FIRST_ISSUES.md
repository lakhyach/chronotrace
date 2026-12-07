# Draft contributor issues

Publish these as separate issues after checking the upstream specification version and repository labels. Suggested labels are shown; create them in GitHub before applying them.

## good first issue

1. **Add fixtures for empty and whitespace-only canonical traces** — Define and test the reader behavior for empty arrays, blank JSONL lines, and a final line without LF.
2. **Add CLI tests for invalid arguments** — Cover missing file paths, unknown commands, and readable help output.
3. **Document the Python SDK from a clean virtual environment** — Add tested setup steps for Windows and Linux.
4. **Add a canonical event search option** — Filter inspection output by exact event type without changing source events.

## help wanted

5. **Add the first Claude JSONL adapter fixture set** — Begin with sanitized session/init, user, assistant, and tool events; document the supported source version.
6. **Add the first Codex item-stream adapter fixture set** — Preserve native item IDs, incomplete tool calls, and source order.
7. **Build a UAS event-type inventory command** — Summarize observed event types and unknown extensions without inferring meaning.
8. **Add cross-language writer fixtures** — Verify the same Python, TypeScript, and Go event files with the Rust reader in CI.

## hardcore-systems

9. **Generate an ID-mapped UAS reader conformance report** — Map each claimed requirement to fixtures and report unsupported requirements without claiming full class conformance.
10. **Design an indexed large-trace reader** — Specify checkpoint, corruption-recovery, and memory behavior before benchmarking an index implementation.
