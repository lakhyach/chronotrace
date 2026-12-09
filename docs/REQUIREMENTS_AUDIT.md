# v0.1 request audit

This audit compares the original ChronoTrace request with the public v0.1.0 source release. “Deferred” means the capability is not present and must not be described as shipped. The project intentionally narrowed the initial deterministic replay debugger idea into an interoperability-first foundation; see [ADR 0002](adr/0002-rust-core.md) and the [architecture guide](../ARCHITECTURE.md).

## Product and systems requirements

| Request | v0.1 status | Evidence and limit |
| --- | --- | --- |
| ChronoTrace focused on agent traces | Implemented, with reduced scope | Rust reader, CLI, SDK writers, canonical JSON/JSONL events, and experimental explicit-boundary capture prototypes in Rust and Python. It does not automatically capture live application execution. |
| Rust or Go core | Implemented | `core/` is a Rust Cargo crate. |
| Zero-overhead deterministic recording and replay | Partial foundation; core claim deferred | The experimental Python SDK can substitute explicitly allowlisted boundary responses from a complete local fixture. It does not re-execute arbitrary application behavior, and the benchmark is not an overhead claim. |
| Network, clock, scheduler, and LLM event capture | Mostly deferred | Rust and Python prototypes record explicitly wrapped operation boundaries only. They do not intercept network, clock, scheduler, or model-provider activity. |
| Custom compact binary trace serialization | Deferred | v0.1 reads/writes JSON and JSON Lines. |
| Lock-free ring buffer capture | Deferred | Experimental Rust and Python recorders use bounded queues; no lock-free ring buffer is implemented. |
| Deterministic state-machine replay | Partial foundation | The CLI walks recorded events in source order. A read cursor can step and fork its consumed prefix; this does not reproduce an application state machine. |
| Time-travel stepping and local forks | Experimental partial foundation | Cursor navigation and event-prefix forks are implemented. The Python SDK supports integrity-checked references to application-owned checkpoint bytes; a synthetic counter and a same-version Cadence SQLite fixture restore independent branches. It does not capture process state, provide general execution-state forks, or validate protected durable storage or schema migration. |
| Functional CLI and terminal inspector | Implemented, small surface | Demo, validate, inspect, ordered playback, and line-oriented next/previous/fork navigation are in `core/src/bin/chronotrace.rs`. |
| Python and TypeScript bindings over FFI/gRPC | Deferred | Python, TypeScript, and Go are independent JSONL writers. They do not call the Rust core over FFI or gRPC. |
| Strict plugin boundary | Implemented for Rust adapters | `TraceAdapter` is a compile-time Rust trait; `plugins/role-jsonl` is the reference adapter. The OpenAI Agents SDK uses its own Python callback interface. Dynamic loading and a shared cross-language plugin ABI are deferred. |
| PostgreSQL, Redis, HTTP, Anthropic, and OpenAI instrumentation | Partial | An experimental optional OpenAI Agents SDK trace processor is on `main`; it consumes the SDK's callback API, not provider-native files, and is not a production-certified source importer. Other integrations remain deferred. |

## Repository and community requirements

| Request | Status | Evidence |
| --- | --- | --- |
| Monorepo with core, SDKs, plugins, docs, and benchmarks | Implemented | See the repository tree below. |
| Architecture decisions, Mermaid diagrams, and protocol profile | Implemented | `docs/adr/`, Mermaid in `README.md` and `ARCHITECTURE.md`, `docs/PROTOCOL.md`. |
| Reproducible performance benchmarks | Partial | Reader and synthetic capture comparisons plus a five-pair live-provider inventory workflow are recorded. The provider example uses synthetic local data, not a representative user workload, and supports no general overhead claim. |
| README value proposition, problem, diagram, quickstart, roadmap | Implemented | `README.md`. |
| Contributor and architecture guidance with plugin steps | Implemented | `CONTRIBUTING.md`, `ARCHITECTURE.md`. |
| Bug, feature, and pull request templates; CI | Implemented | `.github/ISSUE_TEMPLATE/`, `.github/PULL_REQUEST_TEMPLATE.md`, `.github/workflows/ci.yml`. |
| Ten immediately actionable issue drafts by label | Implemented as drafts | `GOOD_FIRST_ISSUES.md`; the drafts are not published GitHub Issues. |
| Working core, CLI, and SDK-to-reader example | Implemented | Python and TypeScript examples produce JSONL consumed by the Rust CLI; CI exercises the paths. |
| Comprehensive test suite | Partial | Rust unit tests, Python tests, a concurrent Go race test, and CI builds exist. OpenAI processor tests and its scripted tool-workflow benchmark use the SDK's scripted model without provider requests. Tests do not cover production runtime capture, state-machine replay, FFI/gRPC, binary codecs, or representative real-workload overhead. |
| No TODOs in core critical path | Verified for v0.1 source | Search the core and plugin source before each release; unfinished capabilities above are explicitly scoped, not hidden behind stubs. |

## Repository tree

```text
.
├── .github/                 issue/PR templates and CI
├── benchmarks/              benchmark instructions
├── core/                    Rust library, CLI, capture prototype, tests, and benchmarks
├── docs/                    homepage, protocol, ADRs, requirements audit
├── examples/                Python and TypeScript event writers
├── plugins/role-jsonl/       compile-time Rust adapter example
├── plugins/openai-agents-python/ optional SDK trace processor
├── sdks/go/                 Go JSONL writer and race test
├── sdks/python/             Python writers, explicit capture prototype, and tests
├── sdks/typescript/         TypeScript writer and lockfile
├── ARCHITECTURE.md
├── CONTRIBUTING.md
├── GOOD_FIRST_ISSUES.md
└── README.md
```

There is no general runtime, FFI, or process-replay subsystem in v0.1; the explicit capture modules and OpenAI processor are experimental prototypes outside the release. JSON/JSONL remains the only trace storage format.

The staged implementation recommendation and exit criteria for deferred runtime capabilities are maintained in [the runtime roadmap](ROADMAP.md). The project should not describe the full original debugger concept as implemented until each capability has evidence at its stated scope.

## Release checks

The source release is [v0.1.0](https://github.com/lakhyach/chronotrace/releases/tag/v0.1.0). Commit [`60dd314`](https://github.com/lakhyach/chronotrace/commit/60dd31484598a0702af2685bad6ff2f4d95c3c4d) passed GitHub Actions run [#27](https://github.com/lakhyach/chronotrace/actions/runs/48049156488): Rust on Ubuntu, Windows, and macOS plus Go with the race detector, Python, and TypeScript. GitHub Pages deployment [#24](https://github.com/lakhyach/chronotrace/actions/runs/48049155877) succeeded. The local Python suite and SDK builds passed. The local Windows Rust command resolved Git's `usr/bin/link.exe` instead of Microsoft's linker, and local Go race testing had no GCC; the CI jobs provide the supported-platform verification for those toolchains.
