# Cadence local application workflow: capture and replay policy check

**Run date:** December 9, 2026  
**Application:** [Cadence](https://github.com/lakhyach/Cadence), commit `12e32bdbb570d3ff286cfbd13f0eba32b93baf35`  
**Raw samples:** [cadence-local-application-2026-12-09.json](cadence-local-application-2026-12-09.json)

## What was exercised

This was an opt-in local run of Cadence's real FastAPI routes: synthetic patient intake (`POST /consultations`) followed by a clinician queue read (`GET /triage/queue`). Each sample used newly generated accounts and a fresh temporary SQLite database. The app setup, account registration, password hashing, and login were excluded from the timed interval. Capture close and flush were included when enabled.

Thirty capture-off and thirty capture-on samples ran in alternating order. Each successful request returned HTTP 201 and each queue read returned HTTP 200 with the intake visible. Each captured trace closed complete with six events, 1,156 bytes, no unmatched operations, and zero dropped events. Trace review rejects the synthetic emails, complaint and symptom strings, and clinical-result field names.

## Measurements

| Mode | Median workflow latency | p95, nearest rank |
| --- | ---: | ---: |
| Capture disabled | 37.065 ms | 43.783 ms |
| Metadata capture enabled | 38.106 ms | 47.390 ms |

The observed median difference was 1.041 ms (2.81%). Treat this as a measurement of these local runs only. The small in-process workload and visible sample variation do not support a stable general overhead estimate, nor a claim about recorder performance under network, concurrency, persistence, or provider load.

**Environment:** Windows 11 Home Single Language, build 26300; Intel Core 5 210H; Python 3.11.15; SQLite 3.53.1. Cadence was tested from a clean local checkout at the commit above. Its own privacy policy and test configuration require fictional test data and disable clinical AI for this run.

## Replay and privacy-policy check

The app's clinical-AI provider was disabled. The harness patched the HTTP transport to raise on any attempted provider request, then called Cadence's actual `analyze_image` adapter with opaque synthetic bytes. Cadence returned its documented unavailable status without network I/O.

The temporary 409-byte replay fixture stored only `provider_configured: false` as request metadata and the `{available, provider}` status projection as response metadata. The same HTTP-deny patch was active during fixture replay; replay returned the recorded projection, consumed the exchange, and completed. The fixture contained no image bytes, findings, recommendation, patient identifier, or account identity. Fixture and SQLite files were confined to temporary directories and removed when the process exited.

This is a narrow replay-policy integration check. It does **not** record or replay triage decisions, clinical AI output, images, the surrounding application, or process state. It does not evaluate a configured provider and must not be used with real health, customer, or production data.

## Reproduction

Install Cadence's pinned backend requirements in an isolated Python environment, install the ChronoTrace Python SDK into that environment, clone Cadence, and run from the ChronoTrace repository root:

```powershell
python benchmarks/cadence_application.py --cadence-repo C:\path\to\Cadence --iterations 30 --output benchmarks/results/cadence-local-application-YYYY-MM-DD.json
```

The harness starts a fresh worker process and SQLite database for each sample. It does not call the Cadence hosted site, a model provider, or any external service.

## What this does and does not close

This provides application-route, data-exclusion, no-provider-fallback, and offline status-substitution evidence for one synthetic local workflow. It is more representative than ChronoTrace's isolated recorder microbenchmarks, but it is not a deployed user workload or an implemented Cadence adapter. In-process `TestClient` and SQLite omit real network behavior, PostgreSQL, Redis, object storage, browser work, concurrent users, retries, and real-world traffic. The representative performance gate and broad application replay-policy gate remain open. See the [runtime roadmap](../../docs/ROADMAP.md) and [replay contract](../../docs/REPLAY_CONTRACT.md).
