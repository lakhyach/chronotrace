# Changelog

Notable changes are documented here for each release.

## [0.1.0] - 2026-12-08

Initial public foundation:

- Rust reader for canonical agent-session JSON and JSONL traces, including UAS v1 header validation.
- Rust replay cursor, step navigation, and consumed-prefix fork behavior.
- CLI demo, validate, inspect, ordered playback, and terminal navigation commands.
- Python, TypeScript, and Go JSONL event writers.
- Example Rust source adapter and contributor, compatibility, and architecture documentation.

### Run from source

Requires Rust and Cargo:

```sh
cargo run -p chronotrace-core --bin chronotrace -- demo agent.jsonl
cargo run -p chronotrace-core --bin chronotrace -- inspect agent.jsonl
```

This is a source release; it does not attach prebuilt binaries. The reader validates and inspects recorded events. It does not re-execute application code, claim full UAS conformance, or make a zero-overhead guarantee.
