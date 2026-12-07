# Benchmarks

Run from the repository root:

```sh
cargo bench -p chronotrace-core --bench trace_read
```

This smoke benchmark measures parsing for a two-event in-memory trace over a one-second window. It is not a production throughput or instrumentation-overhead claim. Record Rust version, OS, CPU, command, and raw output when comparing revisions. Future benchmarks should include trace size distribution, allocations, p50/p99, and malformed-input behavior.
