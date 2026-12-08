# Benchmarks

Run from the repository root:

```sh
cargo bench -p chronotrace-core --bench trace_read
```

This smoke benchmark measures parsing for a two-event in-memory trace. It is not a production throughput claim.

The first capture baseline, its machine details, median comparison, and complete raw output are in [the 2026-12-08 result report](results/capture-overhead-2026-12-08.md).

## Capture overhead comparison

```sh
cargo bench -p chronotrace-core --bench capture_overhead -- --iterations 2000 --samples 5 --queue-capacities 64,256,1024,8192
```

The harness compares the same deterministic CPU operation in four scenarios: small serial input, larger serial input, failure-heavy serial input, and four concurrent producers. Modes are uninstrumented, synchronous buffered JSONL, and the asynchronous bounded recorder at each requested capacity. It reports per-operation p50/p99 latency, operations per second, output bytes, dropped events, failures, and a correctness checksum. Each emitted trace is parsed, checked for consistent close/loss markers and event counts where complete, then removed from the system temporary directory.

Run at least three samples on an otherwise idle machine. Save the complete stdout, exact command, `rustc --version`, OS/kernel, CPU model, and available processor count with any comparison. Do not compare results from different machines as if they were controlled experiments. The measured workload includes wrapper and JSONL write costs but not recorder construction; it does not model network latency, async runtimes, payload serialization, allocation counts, or durable `fsync`. Queue overflow can make a mode appear faster by dropping work, so always consider the `dropped` column before interpreting throughput. These numbers are not a zero-overhead or production performance claim.
