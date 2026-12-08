# Capture overhead prototype baseline

**Purpose:** exploratory baseline for the explicit Rust capture prototype. These synthetic results validate the harness and expose queue-loss behavior; they are not production performance claims.

## Environment and command

- Date: 2026-12-08
- OS: Ubuntu under WSL2, Linux `6.6.114.1-microsoft-standard-WSL2`
- CPU: Intel Core 5 210H, 4 cores / 8 logical CPUs
- Memory visible to WSL: about 7.8 GiB
- Rust: `rustc 1.100.1 (20ddd0171 2026-11-25)`
- Command: `cargo bench -p chronotrace-core --bench capture_overhead -- --iterations 1000 --samples 3 --queue-capacities 64,256,1024,8192`
- Complete stdout: [raw results](capture-overhead-2026-12-08.txt)

Each case uses the same deterministic hash operation with 32-byte or 4-KiB input, or a 50% error rate. The four-thread case uses 256-byte input. Modes are uninstrumented, synchronous buffered JSONL, and the bounded capture prototype with each queue capacity. Timing excludes recorder construction, but includes queued-event drain and flush on close. The harness validates JSONL, completion/loss markers, operation/failure counts, and checksums.

## Median throughput across three samples

Operations per second; capture values below use capacity 8192, which recorded every attempted event in these runs.

| Scenario | Uninstrumented | Synchronous JSONL | Bounded capture, q=8192 | Drops at q=256 (median event count) |
| --- | ---: | ---: | ---: | ---: |
| Small serial | 4,077,738 | 439,294 | 234,910 | 1,161 / 2,000 |
| Large serial | 259,996 | 170,037 | 97,651 | 0 / 2,000 |
| Failure-heavy serial | 1,839,794 | 402,699 | 186,175 | 1,131 / 2,000 |
| Four concurrent producers | 1,962,285 | 105,808 | 546,001 | 1,455 / 2,000 |

The bounded capture path has measurable cost in every serial case. In the concurrent case it outperformed this synchronous reference, whose shared writer mutex serializes producer writes; that result is specific to this harness. At q=256, the incomplete cases can look faster because many event records were dropped. They are not valid same-work comparisons.

## What this establishes

- Queue overflow is observable and materially affects completeness at the prototype's default capacity of 256 for bursty small, failure-heavy, and concurrent traces.
- A capacity of 8192 avoided drops for these 1,000-operation synthetic cases, at the cost of a larger pending-event bound. This does not establish a recommended default or safe memory bound for arbitrary payloads.
- The capture wrapper is not zero-overhead. This harness provides no basis for a general overhead percentage, production SLO, or comparison with real application traffic.
- The three samples and short runs show noticeable timing variation, especially at p99. Run longer samples on idle, representative machines before changing the default or making performance claims.

## Limitations and next measurement

No external HTTP/model provider, real SDK, async runtime, payload serialization, allocation profile, RSS measurement, or durable `fsync` is included. The example's local HTTP request is not the benchmark workload. The synchronous reference uses a mutex-protected shared writer, and setup time is excluded. Next, benchmark one maintained SDK integration with a representative operation and record allocations, peak queue memory, p50/p99, throughput, bytes, and loss. Revisit ADR 0003 and the default queue capacity only with that evidence.
