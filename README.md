# ChronoTrace

**Inspect and exchange AI-agent session traces without inventing another trace format.** ChronoTrace is a Rust CLI and a small set of Python, TypeScript, and Go writers built around the canonical event envelope used by GitHub's draft Unified Agent Session Specification (UAS).

[Project site](https://lakhyach.github.io/chronotrace/) · [GitHub repository](https://github.com/lakhyach/chronotrace)

[![CI](https://github.com/lakhyach/chronotrace/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/lakhyach/chronotrace/actions/workflows/ci.yml) [![MIT License](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

> Early project: ChronoTrace validates the `{type, data}` event envelope and the UAS v1 unified-session header. It does not claim conformance to a UAS conformance class and does not re-execute application code.

## Why this exists

Agent teams already emit traces in many native formats. Building another private format adds another conversion boundary. ChronoTrace focuses on reading and validating canonical session events, with adapters that can retain native IDs and extension fields so tools can exchange useful trace data.

The UAS document is a GitHub Agentic Workflows draft, not a W3C standard. ChronoTrace consumes its canonical representation and header contract; it does not implement the full engine parser, accounting, merger, and rendering requirements in that specification.

## Quickstart in 60 seconds

Requires stable Rust and Cargo.

```sh
cargo run -p chronotrace-core --bin chronotrace -- demo agent.jsonl
cargo run -p chronotrace-core --bin chronotrace -- validate agent.jsonl
cargo run -p chronotrace-core --bin chronotrace -- inspect agent.jsonl
cargo run -p chronotrace-core --bin chronotrace -- play agent.jsonl
```

`play` is a line-oriented terminal navigator: `n` next, `p` previous, `f` fork the consumed prefix, `q` quit. `replay` walks recorded events in order; it does not run application code.

## SDK examples

Python (create and activate a virtual environment first):

```sh
python -m pip install -e sdks/python
python examples/python/main.py
cargo run -p chronotrace-core --bin chronotrace -- inspect agent.jsonl
```

On Windows, use `.venv\Scripts\python` instead of `python` when running these commands; on macOS/Linux, use `.venv/bin/python`.

TypeScript:

```sh
cd sdks/typescript
npm install
npm run build
npm run example
cd ../..
cargo run -p chronotrace-core --bin chronotrace -- inspect sdks/typescript/agent.jsonl
```

The SDKs preserve the source event data and do not fabricate timestamps or identifiers. Review traces before sharing; they may contain prompts, responses, tool arguments, and private data.

## Architecture

```mermaid
flowchart LR
  Native[Native engine logs] --> Adapter[TraceAdapter plugin]
  Adapter --> Canonical[UAS canonical events]
  Python[Python writer] --> Canonical
  TypeScript[TypeScript writer] --> Canonical
  Go[Go writer] --> Canonical
  Canonical --> Reader[Rust bounded reader]
  Reader --> CLI[validate / inspect / play]
  Reader --> Cursor[step / fork cursor]
```

The event model is an ordered JSON array or JSON Lines stream. Events have a string `type` and object `data`; optional native fields remain intact. Unified files begin with a collector-owned `session.format` v1 header. See [the compatibility profile](docs/PROTOCOL.md) and the [upstream UAS draft](https://github.github.com/gh-aw/specs/unified-agent-session-specification/).

## Project status

- [x] Rust core with bounded JSON/JSONL parsing and envelope validation
- [x] UAS v1 unified-session header check and canonical array/JSONL input
- [x] Cross-language Python, TypeScript, and Go event writers
- [x] Example role/content JSONL adapter using a strict Rust trait
- [x] CLI validation, inspection, ordered playback, terminal stepping, and prefix forks
- [x] Cross-language SDK examples read by the Rust CLI in CI
- [ ] UAS requirement-mapped conformance reports for a declared reader scope
- [ ] Import adapters for Claude, Codex, Gemini, and OpenAI event streams
- [ ] Trace diffing with evidence-preserving redaction
- [ ] Checkpoint verification and large-trace index support
- [ ] Real workload benchmarks before any performance claim

## v0.1 scope

The original ChronoTrace concept included deterministic application replay, binary traces, lock-free event capture, and language bindings over FFI or gRPC. Those capabilities are not in this release. v0.1 is an interoperability foundation: bounded JSON/JSONL reading, validation, ordered event navigation, prefix cursor forks, a compile-time Rust adapter trait, and Python, TypeScript, and Go JSONL writers. The benchmark is a reproducible smoke baseline, not evidence of zero overhead. See [the architecture and trade-offs](ARCHITECTURE.md) before treating the project as a production replay debugger.

## Contributing

Start with [CONTRIBUTING.md](CONTRIBUTING.md), [ARCHITECTURE.md](ARCHITECTURE.md), and [GOOD_FIRST_ISSUES.md](GOOD_FIRST_ISSUES.md). Add source-specific parsing as an adapter crate under `plugins/`; keep normalization and privacy rules documented and tested.

See the [v0.1 request audit](docs/REQUIREMENTS_AUDIT.md) for implemented capabilities and the original debugger features that remain deferred.

## Discovery

No repository can control Chrome Discover, GitHub search, or social-feed ranking. A clear README, working examples, accurate standards claims, useful issues, reliable releases, and responsive review make a project easier to evaluate and contribute to; top placement and viral growth cannot be guaranteed. See [LAUNCH_CHECKLIST.md](LAUNCH_CHECKLIST.md).

The [project homepage](https://lakhyach.github.io/chronotrace/) maps the working SDKs, reader, adapter contract, format profile, and planned imports. Planned cards describe roadmap items, not available integrations.

## License

MIT. See [LICENSE](LICENSE).
