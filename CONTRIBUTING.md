# Contributing

ChronoTrace is an interoperability project. Preserve source evidence, make compatibility boundaries explicit, and prefer small adapters to changes in the canonical event envelope.

## Local setup

Install stable Rust/Cargo, Python 3.9+, Node.js 20+, and Go 1.23+ for the optional Go writer. From the repository root:

```sh
cargo fmt --all -- --check
cargo clippy --workspace --all-targets -- -D warnings
cargo test --workspace
cargo run -p chronotrace-core --bin chronotrace -- demo example.jsonl
cargo run -p chronotrace-core --bin chronotrace -- validate example.jsonl
cargo run -p chronotrace-core --example capture_workflow -- capture.jsonl
cargo run -p chronotrace-core --bin chronotrace -- inspect capture.jsonl
python -m unittest discover -s sdks/python/tests
python -m pip install -e sdks/python
python examples/python/main.py
cargo run -p chronotrace-core --bin chronotrace -- validate capture.jsonl
cargo run -p chronotrace-core --bin chronotrace -- inspect capture.jsonl
```

The Rust capture example makes a loopback HTTP request and wraps that operation explicitly; request and response bodies are omitted. It is an experimental prototype, not an automatic instrumentation agent. Call `CaptureRecorder::close()` to drain and flush; dropping the recorder intentionally avoids blocking and leaves the trace without a completion marker.

The Python capture example uses `CaptureWriter.operation()` around the same kind of loopback request. For async code, use `async with capture.async_operation("operation.name")`. Close the writer after wrapped work has stopped; queue overflows produce a truncation event and an incomplete close record. Capture names and source labels are metadata, so keep secrets and user data out of them.

For TypeScript, run `npm ci`, `npm run build`, and `npm run example` from `sdks/typescript`. For the Go SDK, run `go test -race ./...` from `sdks/go` on a Linux system with CGO and GCC available.

## Add a source adapter

1. Create a crate under `plugins/<source>` and depend on `chronotrace-core`.
2. Implement `TraceAdapter` with a stable `id()` and a parser that accepts untrusted bytes.
3. Return canonical events with a non-empty `type` and object `data`; retain useful native IDs and extension fields.
4. Do not invent timestamps, identifiers, token usage, model names, or outcomes when the source does not provide them.
5. Bound individual records and add redaction options before supporting publication of sensitive traces.
6. Add fixtures for complete, partial, malformed, and unknown source records. Preserve source order unless the source format explicitly defines another ordering contract.
7. Run `cargo fmt`, Clippy, and workspace tests; update compatibility documentation and `GOOD_FIRST_ISSUES.md` when useful.

The small `plugins/role-jsonl` crate is a complete adapter example. Dynamic library loading and FFI are outside the v0.1 scope; Rust adapters link through the trait at compile time.

## Pull requests

Describe the source format and version, state what information is preserved or omitted, and include sanitized fixtures. Do not commit real prompts, credentials, personal data, or production traces. Avoid claiming conformance to an entire UAS class unless each applicable requirement is tested.

## Community

Be kind and specific in review. Maintainers may ask to split a PR that mixes independent adapters or format changes. Follow the Contributor Covenant in `CODE_OF_CONDUCT.md`.
