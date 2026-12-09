# ChronoTrace

**Read and exchange AI-agent session traces without inventing another trace format.** ChronoTrace is an early open-source interoperability toolkit: a bounded Rust reader and CLI, Python/TypeScript/Go JSONL writers, and a small adapter contract for mapping native records into a portable event envelope.

[Project homepage](https://lakhyach.github.io/chronotrace/) · [Source repository](https://github.com/lakhyach/chronotrace) · [Engineering note: benchmark limits](https://lakhyach.github.io/chronotrace/engineering/capture-benchmark.html) · [Contributing guide](CONTRIBUTING.md) · [Good first issue drafts](GOOD_FIRST_ISSUES.md) · [Trace format feedback](https://github.com/lakhyach/chronotrace/discussions/5)

[![CI](https://github.com/lakhyach/chronotrace/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/lakhyach/chronotrace/actions/workflows/ci.yml) [![MIT License](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

> **Scope:** v0.1.0 validates the `{type, data}` event envelope and a bounded subset of the draft UAS v1 header. It does not claim a UAS conformance class, replay application code, capture live nondeterminism, or provide binary traces.

<video controls width="100%" poster="docs/assets/social-preview.png" preload="metadata">
  <source src="docs/media/chronotrace-homepage-walkthrough.mp4" type="video/mp4">
  Your browser does not support embedded video. [Open the MP4 walkthrough](docs/media/chronotrace-homepage-walkthrough.mp4).
</video>

[View the social preview image](docs/assets/social-preview.png)

## Why this exists

Agent tools produce session data in different shapes. A private trace format creates one more boundary to maintain, while a source importer that silently drops IDs or fabricates timestamps can make a trace misleading. ChronoTrace keeps the first release deliberately inspectable: preserve source fields, write ordered events, validate a declared envelope, and navigate recorded data.

The upstream Unified Agent Session Specification is a GitHub Agentic Workflows draft. ChronoTrace uses its canonical event shape and checks a limited header contract; it is not a full implementation of the specification’s parser, accounting, merger, or rendering requirements. Read the [compatibility profile](docs/PROTOCOL.md) before depending on a particular field.

## Quickstart in 60 seconds

Requires stable Rust and Cargo. From a fresh clone:

```sh
git clone https://github.com/lakhyach/chronotrace.git
cd chronotrace
cargo run -p chronotrace-core --bin chronotrace -- demo agent.jsonl
cargo run -p chronotrace-core --bin chronotrace -- validate agent.jsonl
cargo run -p chronotrace-core --bin chronotrace -- inspect agent.jsonl
cargo run -p chronotrace-core --bin chronotrace -- play agent.jsonl
```

`play` is a line-oriented terminal navigator: `n` next, `p` previous, `f` fork the consumed prefix, `q` quit. `replay` walks recorded events in order; it does not execute application code or rewind external systems.

## What works today

- Rust reader with bounded JSON/JSONL input, envelope checks, and an explicit UAS v1 header check.
- CLI commands for sample creation, validation, inspection, ordered playback, cursor stepping, and prefix forks.
- Python, TypeScript, and Go writers that emit JSON Lines events and preserve caller-supplied event data.
- A Rust `TraceAdapter` contract and a reference role/content JSONL adapter.
- An experimental opt-in Rust recorder for explicitly wrapped operation boundaries. It writes metadata-only JSONL through a bounded queue; it does not automatically hook network calls or record payloads by default.
- An experimental Python `CaptureWriter` for explicit synchronous and asynchronous operation boundaries. Its maintained example wraps a loopback HTTP request and keeps request/response bodies out of the trace.
- An experimental optional [OpenAI Agents SDK trace processor](plugins/openai-agents-python/README.md) that exports span lifecycle metadata through a bounded writer; prompts, tool payloads, and identifiers are excluded by default.
- A runnable offline OpenAI Agents SDK example that writes a JSONL trace for the Rust CLI to inspect without an API key.
- An experimental Python boundary replay fixture API. `ReplayRecorder` and `ReplaySession` substitute allowlisted scalar tool/function responses in a complete local fixture; integration tests deny the example's live lookup and standard-library HTTP fallback during replay. This does not sandbox unrelated application I/O or replay provider calls or whole applications.
- An experimental Python checkpoint-reference API for application-owned state. It stores only an application/version identity, trace-prefix count, snapshot size, and digest in the trace; snapshot bytes remain under the application's storage and restore policy. A synthetic counter example demonstrates an isolated fork; this is not process-state capture or a supported durable snapshot implementation.
- A same-version Cadence application restore/fork check using synthetic-only data. It backs up a temporary SQLite database outside the trace, restores it into an isolated fork, verifies branch independence through the app's routes, and deletes the temporary snapshot at exit. This does not test protected durable storage or schema migration; see the [method and result](benchmarks/results/cadence-checkpoint-restore-2026-12-09.md).
- A maintained synthetic inventory-agent workflow and a five-pair live-provider benchmark comparing capture off/on. Every captured sample was complete with no drops; the [report](benchmarks/results/openai-agents-inventory-live-2026-12-08.md) explains why this is still not production workload evidence.
- A browser-only homepage playground to validate sample JSONL, step through rows, and fork a local prefix. The playground does not send trace contents to a server or invoke the Rust binary.
- Cross-language examples and CI checks for the Rust workspace and SDKs. Rust CI on Linux, Windows, and macOS also runs the capture example, validates its trace, and inspects it through the CLI.

The homepage distinguishes the available-on-main OpenAI Agents SDK processor from proposed native source imports. Claude, Codex, Gemini, and OpenAI trace-file imports remain roadmap ideas; they are not implemented.

Try the capture prototype from the repository root:

```sh
cargo run -p chronotrace-core --example capture_workflow -- capture.jsonl
cargo run -p chronotrace-core --bin chronotrace -- inspect capture.jsonl
```

The example makes a real HTTP request to a local fixture server and wraps it explicitly. The request and response bodies stay out of the trace. Call `close()` to drain and flush the writer; a full queue drops newest events and marks the resulting trace incomplete. The capture prototype does not provide automatic capture or application replay. See the [capture contract](docs/CAPTURE_CONTRACT.md) and [ADR 0003](docs/adr/0003-bounded-capture-queue-and-jsonl-durability.md).

For async operations, use `async_operation()` and await `aclose()` so shutdown does not block the event loop:

```python
import asyncio
from chronotrace import CaptureWriter

capture = CaptureWriter("async-capture.jsonl", capture_id="example", source="agent")

async def main():
    async with capture.async_operation("agent.step"):
        await asyncio.sleep(0)
    await capture.aclose()

asyncio.run(main())
```

The experimental replay API is separate from metadata-only capture. It requires caller-owned allowlists and rejects undeclared fields, nested objects, and incomplete fixtures. Supply a deterministic redactor when fixture values need transformation; use the identical policy when replaying:

```python
from chronotrace import ReplayRecorder, ReplaySession

allowlist = {
    "inventory.lookup": {
        "request": ("sku",),
        "response": ("available",),
    }
}

def redact(boundary, side, field, value):
    # Example policy only. Replace with rules reviewed for your own data.
    if field == "sku":
        return "[redacted]"
    return value

# In a local test, record only synthetic values selected by the application.
with ReplayRecorder("inventory.fixture.jsonl", allowlist=allowlist, redactor=redact) as fixture:
    fixture.record("inventory.lookup", {"sku": "CT-42"}, {"available": 17})

# Inject the session instead of the external tool; there is no live fallback.
replay = ReplaySession.from_path("inventory.fixture.jsonl", allowlist=allowlist, redactor=redact)
result = replay.call("inventory.lookup", {"sku": "CT-42"})
replay.finish()
```

This is a boundary substitution fixture, not deterministic re-execution of the model, service, or process. A redactor transforms allowlisted scalar values before writing and request matching; policy failures leave the fixture incomplete. It is not secret detection: the caller must verify that its policy removes sensitive values. The format is experimental; use synthetic values and never allowlist credentials or private production data. See the [replay contract](docs/REPLAY_CONTRACT.md).

### Application-owned checkpoints (experimental)

The Python SDK can pair an event prefix with a checkpoint created by the application itself:

```python
from chronotrace import TraceWriter, create_checkpoint_reference, restore_checkpoint

reference, snapshot_bytes = create_checkpoint_reference(
    app_runtime,
    checkpoint_id="local-fork-1",
    trace_prefix_count=event_prefix_count,
)

with TraceWriter("fork.jsonl", unified=False) as trace:
    trace.record("chronotrace.checkpoint.reference", reference.to_event()["data"])

# Persist snapshot_bytes with the application's own storage/privacy controls.
# On restore, call restore_checkpoint(app_runtime, reference, snapshot_bytes).
```

The trace contains only app/schema versions, prefix count, byte size, and digest; the app owns snapshot storage and validation. This does not capture OS memory or rewind arbitrary process state. The digest is not encryption or authentication. See the [checkpoint contract](docs/CHECKPOINT_CONTRACT.md), [`checkpoint_fork.py`](examples/python/checkpoint_fork.py), and the [same-version Cadence restore/fork check](benchmarks/results/cadence-checkpoint-restore-2026-12-09.md).

## SDK examples

### Python

Create a virtual environment, install the local package, then run its example:

```sh
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
python -m pip install -e sdks/python
python examples/python/main.py
python examples/python/replay_boundary.py
python examples/python/checkpoint_fork.py
cargo run -p chronotrace-core --bin chronotrace -- inspect agent.jsonl
cargo run -p chronotrace-core --bin chronotrace -- validate replay-fixture.jsonl
cargo run -p chronotrace-core --bin chronotrace -- validate capture.jsonl
cargo run -p chronotrace-core --bin chronotrace -- inspect capture.jsonl
```

### TypeScript

```sh
cd sdks/typescript
npm ci
npm run build
npm run example
cd ../..
cargo run -p chronotrace-core --bin chronotrace -- inspect sdks/typescript/agent.jsonl
```

### Go

```sh
cd sdks/go
go test -race ./...
go run ./examples/basic
cd ../..
cargo run -p chronotrace-core --bin chronotrace -- inspect sdks/go/agent.jsonl
```

SDKs preserve source event data and do not invent timestamps or identifiers. Review traces before sharing: prompts, responses, tool arguments, and metadata can contain private information.

## Architecture

```mermaid
flowchart LR
  Native[Native agent/session records] --> Plugin[TraceAdapter plugin]
  Plugin --> Canonical[Canonical JSONL events]
  Python[Python writer] --> Canonical
  TypeScript[TypeScript writer] --> Canonical
  Go[Go writer] --> Canonical
  Canonical --> Reader[Bounded Rust reader]
  Reader --> CLI[validate · inspect · play]
  Reader --> Cursor[step · fork prefix]
  AppRuntime[Application checkpoint hook] -->|opaque snapshot bytes| Store[Application-owned storage]
  AppRuntime -->|version · prefix · size · digest| Canonical
  Browser[Local browser playground] -. separate demo implementation .-> Preview[validate · step · fork]
```

Events are ordered JSON objects with a string `type` and object `data`; optional source fields are retained. Unified files may begin with a collector-owned `session.format` version 1 header. See [the protocol profile](docs/PROTOCOL.md), [architecture and trade-offs](ARCHITECTURE.md), and [the request audit](docs/REQUIREMENTS_AUDIT.md).

## Repository map

- `core/` — Rust data model, bounded reader, cursor, adapter trait, CLI, and tests.
- `sdks/python/`, `sdks/typescript/`, `sdks/go/` — language-specific writers and examples; Python also includes experimental allowlisted boundary replay and application-owned checkpoint-reference APIs.
- `plugins/` — reference source adapter.
- `plugins/openai-agents-python/` — optional, experimental OpenAI Agents SDK trace processor.
- `docs/` — homepage, protocol and capture profiles, replay and [checkpoint contracts](docs/CHECKPOINT_CONTRACT.md), ADRs, and requirements audit.
- `benchmarks/` — reader smoke benchmark, capture comparison harness, provider-free and provider-backed OpenAI Agents SDK workflow reports, a [30-pair Cadence synthetic application-route comparison](benchmarks/results/cadence-local-application-2026-12-09.md), and a [Cadence same-version restore/fork check](benchmarks/results/cadence-checkpoint-restore-2026-12-09.md). These local Cadence checks use synthetic-only data; they are not production traffic or a supported adapter. No representative production workload results or general “zero overhead” claims are published.
- `.github/` — CI and contributor templates.

## Contributing

We welcome focused improvements to parser behavior, fixture quality, SDK parity, documentation, and accessibility. Start with [CONTRIBUTING.md](CONTRIBUTING.md), then choose a scoped entry from [GOOD_FIRST_ISSUES.md](GOOD_FIRST_ISSUES.md). When proposing an importer, include sanitized fixtures, source/version notes, mapping decisions, and a list of fields that remain untouched or unsupported.

The preferred local checks are:

```sh
cargo fmt --all -- --check
cargo clippy --workspace --all-targets -- -D warnings
cargo test --workspace
(cd sdks/go && go test -race ./...)
python -m unittest discover -s sdks/python/tests
python -m pip install -e sdks/python
python -m pip install -e plugins/openai-agents-python
python -m unittest discover -s plugins/openai-agents-python/tests -v
(cd sdks/typescript && npm ci && npm run build && npm run example)
```

## Project status and roadmap

- [x] Rust reader, validation, inspection, playback, stepping, and prefix fork.
- [x] Python, TypeScript, and Go JSONL writers.
- [x] Reference adapter and scoped UAS v1 header check.
- [x] Experimental explicit-boundary Rust and Python capture prototypes with bounded buffering and visible loss.
- [x] CI examples that feed SDK output into the Rust CLI.
- [x] Experimental Python checkpoint references with integrity checks, a synthetic counter fork, and a same-version Cadence SQLite restore/fork check; snapshot bytes remain outside the trace.
- [ ] Requirement-mapped compatibility and conformance reports for a stated scope.
- [ ] Versioned source import adapters for agent session formats.
- [ ] Trace diffing and evidence-preserving redaction.
- [ ] Protected durable application checkpoint storage, version migration, failure recovery, and a multi-version restore/fork matrix for a maintained application.
- [ ] Indexed access for large traces.
- [ ] Workload benchmarks before any performance claims.
- [x] Run the five-pair live-provider inventory workflow and publish method and raw measurements (synthetic example only).
- [ ] Measure a representative, privacy-reviewed application workload before closing the performance gate.

The original concept proposed deterministic application replay, binary traces, lock-free capture, native FFI/gRPC, and a general-purpose time-travel debugger. Those are future research areas, not v0.1 features. The current code does not promise zero overhead or deterministic execution replay.

See the [runtime roadmap](docs/ROADMAP.md) for the recommended order, correctness gates, and current status of these systems. The [capture contract](docs/CAPTURE_CONTRACT.md) defines event identity, ordering, privacy defaults, and visible capture loss. [ADR 0003](docs/adr/0003-bounded-capture-queue-and-jsonl-durability.md) proposes queue and flush semantics and remains open pending broader workload evidence. The current recorder is only an experimental explicit-boundary prototype; performance choices such as a binary format or lock-free queue still need measurements.

## Discovery and community

No repository can control Chrome Discover, GitHub search, or social-feed ranking. Good documentation, a reliable release, useful examples, honest claims, and responsive contribution review make the project easier to evaluate; ranking and viral growth cannot be guaranteed. See the [launch checklist](LAUNCH_CHECKLIST.md) and [community growth notes](docs/COMMUNITY_GROWTH.md) for practical, responsible outreach steps.

## License

MIT. See [LICENSE](LICENSE).
