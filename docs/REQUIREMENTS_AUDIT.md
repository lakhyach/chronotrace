# v0.1 request audit

This audit compares the original ChronoTrace request with the public v0.1.0 source release. “Deferred” means the capability is not present and must not be described as shipped. The project intentionally narrowed the initial deterministic replay debugger idea into an interoperability-first foundation; see [ADR 0002](adr/0002-rust-core.md) and the [architecture guide](../ARCHITECTURE.md).

## Product and systems requirements

| Request | v0.1 status | Evidence and limit |
| --- | --- | --- |
| ChronoTrace focused on agent traces | Implemented, with reduced scope | Rust reader, CLI, SDK writers, canonical JSON/JSONL events. It does not capture live application execution. |
| Rust or Go core | Implemented | `core/` is a Rust Cargo crate. |
| Zero-overhead deterministic recording and replay | Deferred | No recording hooks or application re-execution exist. The benchmark is a smoke baseline, not an overhead claim. |
| Network, clock, scheduler, and LLM event capture | Deferred | There are no runtime instrumentation hooks. SDKs write events supplied by callers. |
| Custom compact binary trace serialization | Deferred | v0.1 reads/writes JSON and JSON Lines. |
| Lock-free ring buffer capture | Deferred | There is no live capture queue. |
| Deterministic state-machine replay | Partial foundation | The CLI walks recorded events in source order. A read cursor can step and fork its consumed prefix; this does not reproduce an application state machine. |
| Time-travel stepping and local forks | Partial foundation | Cursor navigation and prefix forks are implemented; no process snapshots or execution-state forks are made. |
| Functional CLI and terminal inspector | Implemented, small surface | Demo, validate, inspect, ordered playback, and line-oriented next/previous/fork navigation are in `core/src/bin/chronotrace.rs`. |
| Python and TypeScript bindings over FFI/gRPC | Deferred | Python, TypeScript, and Go are independent JSONL writers. They do not call the Rust core over FFI or gRPC. |
| Strict plugin boundary | Implemented for Rust adapters | `TraceAdapter` is a compile-time Rust trait; `plugins/role-jsonl` is the reference adapter. Dynamic loading and cross-language plugin ABI are deferred. |
| PostgreSQL, Redis, HTTP, Anthropic, and OpenAI instrumentation | Deferred | No production source adapters are shipped. The homepage labels proposed source imports as planned. |

## Repository and community requirements

| Request | Status | Evidence |
| --- | --- | --- |
| Monorepo with core, SDKs, plugins, docs, and benchmarks | Implemented | See the repository tree below. |
| Architecture decisions, Mermaid diagrams, and protocol profile | Implemented | `docs/adr/`, Mermaid in `README.md` and `ARCHITECTURE.md`, `docs/PROTOCOL.md`. |
| Reproducible performance benchmarks | Partial | `core/benches/trace_read.rs` is a runnable smoke benchmark. It is not a comparative overhead study and supports no zero-overhead claim. |
| README value proposition, problem, diagram, quickstart, roadmap | Implemented | `README.md`. |
| Contributor and architecture guidance with plugin steps | Implemented | `CONTRIBUTING.md`, `ARCHITECTURE.md`. |
| Bug, feature, and pull request templates; CI | Implemented | `.github/ISSUE_TEMPLATE/`, `.github/PULL_REQUEST_TEMPLATE.md`, `.github/workflows/ci.yml`. |
| Ten immediately actionable issue drafts by label | Implemented as drafts | `GOOD_FIRST_ISSUES.md`; the drafts are not published GitHub Issues. |
| Working core, CLI, and SDK-to-reader example | Implemented | Python and TypeScript examples produce JSONL consumed by the Rust CLI; CI exercises the paths. |
| Comprehensive test suite | Partial | Rust unit tests, Python tests, a concurrent Go race test, and CI builds exist. The test surface is not comprehensive for a production replay debugger: there is no runtime capture, state-machine replay, FFI/gRPC, binary codec, or real source-adapter integration suite to test. |
| No TODOs in core critical path | Verified for v0.1 source | Search the core and plugin source before each release; unfinished capabilities above are explicitly scoped, not hidden behind stubs. |

## Repository tree

```text
.
├── .github/                 issue/PR templates and CI
├── benchmarks/              benchmark instructions
├── core/                    Rust library, CLI, tests, and benchmark
├── docs/                    homepage, protocol, ADRs, requirements audit
├── examples/                Python and TypeScript event writers
├── plugins/role-jsonl/       compile-time Rust adapter example
├── sdks/go/                 Go JSONL writer and race test
├── sdks/python/             Python writer and tests
├── sdks/typescript/         TypeScript writer and lockfile
├── ARCHITECTURE.md
├── CONTRIBUTING.md
├── GOOD_FIRST_ISSUES.md
└── README.md
```

The tree intentionally leaves out directories named `runtime`, `ffi`, or `capture`: those systems are not part of v0.1. The only plugin shipped is an example adapter, and the only trace storage format is JSON/JSONL.

The staged implementation recommendation and exit criteria for deferred runtime capabilities are maintained in [the runtime roadmap](ROADMAP.md). The project should not describe the full original debugger concept as implemented until each capability has evidence at its stated scope.

## Release checks

The source release is [v0.1.0](https://github.com/lakhyach/chronotrace/releases/tag/v0.1.0). Local Rust, Go CGO race, Python, and TypeScript checks passed during release preparation. GitHub Actions checks Rust on Ubuntu, Windows, and macOS plus all three SDKs. The latest check on the homepage commit should be inspected in Actions before treating that commit as fully verified; a queued or cancelled runner is not a passing check.
