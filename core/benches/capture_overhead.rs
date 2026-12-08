use chronotrace_core::Trace;
use chronotrace_core::capture::{CaptureConfig, CaptureRecorder};
use serde_json::{Value, json};
use std::fs::{self, File};
use std::hint::black_box;
use std::io::{self, BufWriter, Write};
use std::path::PathBuf;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::Instant;

#[derive(Clone, Copy)]
struct Scenario {
    name: &'static str,
    threads: usize,
    payload_bytes: usize,
    fail_every: usize,
}

#[derive(Clone, Copy)]
enum Mode {
    Uninstrumented,
    SynchronousJsonl,
    BoundedCapture(usize),
}

impl Mode {
    fn name(self) -> String {
        match self {
            Self::Uninstrumented => "uninstrumented".to_owned(),
            Self::SynchronousJsonl => "sync-jsonl".to_owned(),
            Self::BoundedCapture(capacity) => format!("capture-q{capacity}"),
        }
    }
}

struct ThreadStats {
    latencies_ns: Vec<u64>,
    successes: usize,
    failures: usize,
    checksum: u64,
}

struct SyncTraceWriter {
    writer: BufWriter<File>,
    sequence: u64,
    operation_sequence: AtomicU64,
    capture_id: String,
    source: &'static str,
}

impl SyncTraceWriter {
    fn new(path: &PathBuf, capture_id: String) -> io::Result<Self> {
        let file = File::create(path)?;
        let mut trace = Self {
            writer: BufWriter::new(file),
            sequence: 0,
            operation_sequence: AtomicU64::new(1),
            capture_id,
            source: "capture-benchmark",
        };
        trace.event("chronotrace.capture.started", json!({"contract_version":1}))?;
        Ok(trace)
    }

    fn start(&self) -> (String, Instant) {
        let id = format!(
            "op-{}",
            self.operation_sequence.fetch_add(1, Ordering::Relaxed)
        );
        (id, Instant::now())
    }

    fn operation_event(
        &mut self,
        event_type: &str,
        operation_id: &str,
        duration_ns: u64,
    ) -> io::Result<()> {
        let mut data = json!({
            "operation_id": operation_id,
            "operation": "bench.operation"
        });
        if event_type != "chronotrace.operation.started" {
            data["duration_ns"] = json!(duration_ns);
            if event_type == "chronotrace.operation.failed" {
                data["error"] = json!({"kind":"application_error"});
            }
        }
        self.event(event_type, data)
    }

    fn event(&mut self, event_type: &str, mut data: Value) -> io::Result<()> {
        data["capture_id"] = json!(self.capture_id);
        data["source"] = json!(self.source);
        data["sequence"] = json!(self.sequence);
        serde_json::to_writer(&mut self.writer, &json!({"type":event_type,"data":data}))?;
        self.writer.write_all(b"\n")?;
        self.sequence += 1;
        Ok(())
    }

    fn close(mut self) -> io::Result<()> {
        self.event(
            "chronotrace.capture.closed",
            json!({"complete":true,"incomplete_operation_count":0}),
        )?;
        self.writer.flush()
    }
}

fn main() -> io::Result<()> {
    let (iterations, samples, capacities) = parse_args()?;
    let scenarios = [
        Scenario {
            name: "serial-small",
            threads: 1,
            payload_bytes: 32,
            fail_every: 0,
        },
        Scenario {
            name: "serial-large",
            threads: 1,
            payload_bytes: 4096,
            fail_every: 0,
        },
        Scenario {
            name: "serial-failure-heavy",
            threads: 1,
            payload_bytes: 64,
            fail_every: 2,
        },
        Scenario {
            name: "concurrent-4",
            threads: 4,
            payload_bytes: 256,
            fail_every: 0,
        },
    ];

    println!(
        "config iterations={iterations} samples={samples} capacities={capacities:?} os={} arch={} rustc={}",
        std::env::consts::OS,
        std::env::consts::ARCH,
        option_env!("RUSTC_VERSION").unwrap_or("record `rustc --version` separately")
    );
    println!(
        "case mode sample operations elapsed_ms ops_per_sec p50_us p99_us bytes dropped failures checksum"
    );

    for scenario in scenarios {
        for sample in 0..samples {
            run_and_print(scenario, Mode::Uninstrumented, iterations, sample)?;
            run_and_print(scenario, Mode::SynchronousJsonl, iterations, sample)?;
            for capacity in &capacities {
                run_and_print(
                    scenario,
                    Mode::BoundedCapture(*capacity),
                    iterations,
                    sample,
                )?;
            }
        }
    }
    Ok(())
}

fn run_and_print(
    scenario: Scenario,
    mode: Mode,
    iterations: usize,
    sample: usize,
) -> io::Result<()> {
    let mode_name = mode.name();
    let capture_id = format!("bench-{}-{mode_name}-{sample}", scenario.name);
    let path = std::env::temp_dir().join(format!(
        "chronotrace-bench-{}-{}-{mode_name}-{sample}.jsonl",
        std::process::id(),
        scenario.name
    ));
    let payload: Vec<u8> = (0..scenario.payload_bytes)
        .map(|index| ((index * 31 + 7) % 251) as u8)
        .collect();

    let synchronous = match mode {
        Mode::SynchronousJsonl => Some(Arc::new(Mutex::new(SyncTraceWriter::new(
            &path,
            capture_id.clone(),
        )?))),
        _ => None,
    };
    let capture = match mode {
        Mode::BoundedCapture(capacity) => {
            let mut config = CaptureConfig::new(&capture_id, "capture-benchmark");
            config.queue_capacity = capacity;
            Some(Arc::new(CaptureRecorder::new(
                config,
                BufWriter::new(File::create(&path)?),
            )?))
        }
        _ => None,
    };

    let total_started = Instant::now();
    let mut joins = Vec::with_capacity(scenario.threads);
    for worker_index in 0..scenario.threads {
        let count = iterations / scenario.threads
            + usize::from(worker_index < iterations % scenario.threads);
        let payload = payload.clone();
        let synchronous = synchronous.clone();
        let capture = capture.clone();
        joins.push(thread::spawn(move || {
            run_worker(count, scenario, &payload, synchronous, capture)
        }));
    }

    let mut aggregate = ThreadStats {
        latencies_ns: Vec::with_capacity(iterations),
        successes: 0,
        failures: 0,
        checksum: 0,
    };
    for join in joins {
        let stats = join
            .join()
            .map_err(|_| io::Error::other("benchmark worker panicked"))?;
        aggregate.latencies_ns.extend(stats.latencies_ns);
        aggregate.successes += stats.successes;
        aggregate.failures += stats.failures;
        aggregate.checksum = aggregate.checksum.wrapping_add(stats.checksum);
    }

    let capture_stats = if let Some(recorder) = capture {
        let recorder = Arc::try_unwrap(recorder)
            .map_err(|_| io::Error::other("capture recorder still shared after workers joined"))?;
        Some(
            recorder
                .close()
                .map_err(|error| io::Error::other(error.to_string()))?,
        )
    } else {
        None
    };
    if let Some(writer) = synchronous {
        let writer = Arc::try_unwrap(writer).map_err(|_| {
            io::Error::other("synchronous writer still shared after workers joined")
        })?;
        writer
            .into_inner()
            .map_err(|_| io::Error::other("synchronous writer lock poisoned"))?
            .close()?;
    }
    let elapsed = total_started.elapsed();

    let mut trace_event_count = None;
    let bytes = if path.exists() {
        let size = fs::metadata(&path)?.len();
        let raw = fs::read(&path)?;
        let trace = Trace::parse(&raw).map_err(|error| io::Error::other(error.to_string()))?;
        trace_event_count = Some(trace.events().len());
        if let Some(stats) = capture_stats {
            let complete = trace
                .events()
                .last()
                .and_then(|event| event["data"]["complete"].as_bool());
            let expected_complete = stats.dropped_events == 0 && stats.unmatched_operations == 0;
            let has_loss_marker = trace.events().iter().any(|event| {
                event["type"] == "chronotrace.capture.truncated"
                    && event["data"]["dropped_count"].as_u64() == Some(stats.dropped_events)
            });
            if stats.events_written != trace.events().len() as u64
                || complete != Some(expected_complete)
                || stats.dropped_events > 0 && !has_loss_marker
                || stats.dropped_events == 0 && trace.events().len() != 2 + iterations * 2
            {
                return Err(io::Error::other(
                    "capture output failed benchmark integrity checks",
                ));
            }
        } else if trace
            .events()
            .last()
            .and_then(|event| event["data"]["complete"].as_bool())
            != Some(true)
        {
            return Err(io::Error::other(
                "synchronous trace was not marked complete",
            ));
        }
        fs::remove_file(&path)?;
        size
    } else {
        0
    };

    let mut latencies = aggregate.latencies_ns;
    latencies.sort_unstable();
    let p50 = percentile(&latencies, 50);
    let p99 = percentile(&latencies, 99);
    let operations = aggregate.successes + aggregate.failures;
    let expected_failures = if scenario.fail_every == 0 {
        0
    } else {
        (0..iterations)
            .filter(|index| index % scenario.fail_every == 0)
            .count()
    };
    if operations != iterations || aggregate.failures != expected_failures {
        return Err(io::Error::other(
            "benchmark operation counts do not match the scenario",
        ));
    }
    if !matches!(mode, Mode::Uninstrumented) {
        let expected_events = 2 + operations * 2;
        if matches!(mode, Mode::SynchronousJsonl) && trace_event_count != Some(expected_events) {
            return Err(io::Error::other(
                "synchronous trace event count is incomplete",
            ));
        }
    }
    let throughput = operations as f64 / elapsed.as_secs_f64();
    let dropped = capture_stats.map_or(0, |stats| stats.dropped_events);
    println!(
        "{} {} {} {} {:.3} {:.1} {:.3} {:.3} {} {} {} {}",
        scenario.name,
        mode_name,
        sample + 1,
        operations,
        elapsed.as_secs_f64() * 1000.0,
        throughput,
        p50 as f64 / 1000.0,
        p99 as f64 / 1000.0,
        bytes,
        dropped,
        aggregate.failures,
        aggregate.checksum
    );
    black_box(aggregate.checksum);
    Ok(())
}

fn run_worker(
    count: usize,
    scenario: Scenario,
    payload: &[u8],
    synchronous: Option<Arc<Mutex<SyncTraceWriter>>>,
    capture: Option<Arc<CaptureRecorder>>,
) -> ThreadStats {
    let mut stats = ThreadStats {
        latencies_ns: Vec::with_capacity(count),
        successes: 0,
        failures: 0,
        checksum: 0,
    };
    for index in 0..count {
        let should_fail = scenario.fail_every != 0 && index % scenario.fail_every == 0;
        let started = Instant::now();
        let result = if let Some(recorder) = &capture {
            recorder.record_operation("bench.operation", || run_operation(payload, should_fail))
        } else if let Some(writer) = &synchronous {
            let (operation_id, _) = writer.lock().unwrap().start();
            writer
                .lock()
                .unwrap()
                .operation_event("chronotrace.operation.started", &operation_id, 0)
                .expect("write synchronous start event");
            let result = run_operation(payload, should_fail);
            let elapsed_ns = u64::try_from(started.elapsed().as_nanos()).unwrap_or(u64::MAX);
            let event_type = if result.is_ok() {
                "chronotrace.operation.completed"
            } else {
                "chronotrace.operation.failed"
            };
            writer
                .lock()
                .unwrap()
                .operation_event(event_type, &operation_id, elapsed_ns)
                .expect("write synchronous terminal event");
            result
        } else {
            run_operation(payload, should_fail)
        };
        stats
            .latencies_ns
            .push(u64::try_from(started.elapsed().as_nanos()).unwrap_or(u64::MAX));
        match result {
            Ok(value) => {
                stats.successes += 1;
                stats.checksum = stats.checksum.wrapping_add(value);
            }
            Err(_) => stats.failures += 1,
        }
    }
    stats
}

fn run_operation(payload: &[u8], fail: bool) -> Result<u64, &'static str> {
    let mut hash = 0xcbf29ce484222325_u64;
    for byte in payload {
        hash ^= u64::from(black_box(*byte));
        hash = hash.wrapping_mul(0x100000001b3);
    }
    black_box(if fail {
        Err("operation failed")
    } else {
        Ok(hash)
    })
}

fn percentile(values: &[u64], percentile: usize) -> u64 {
    if values.is_empty() {
        return 0;
    }
    let index = values.len().saturating_mul(percentile).div_ceil(100);
    values[index.saturating_sub(1).min(values.len() - 1)]
}

fn parse_args() -> io::Result<(usize, usize, Vec<usize>)> {
    let mut iterations = 2_000;
    let mut samples = 5;
    let mut capacities = vec![64, 256, 1024, 8192];
    let mut args = std::env::args().skip(1);
    while let Some(argument) = args.next() {
        if argument == "--bench" {
            continue;
        }
        let value = args
            .next()
            .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidInput, "missing option value"))?;
        match argument.as_str() {
            "--iterations" => iterations = parse_positive(&argument, &value)?,
            "--samples" => samples = parse_positive(&argument, &value)?,
            "--queue-capacities" => {
                capacities = value
                    .split(',')
                    .map(|item| parse_positive("--queue-capacities", item))
                    .collect::<io::Result<Vec<_>>>()?;
                if capacities.is_empty() {
                    return Err(io::Error::new(
                        io::ErrorKind::InvalidInput,
                        "no queue capacities supplied",
                    ));
                }
            }
            _ => {
                return Err(io::Error::new(
                    io::ErrorKind::InvalidInput,
                    format!("unknown option {argument}"),
                ));
            }
        }
    }
    if iterations < 100 || samples < 3 {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "use at least 100 iterations and 3 samples",
        ));
    }
    Ok((iterations, samples, capacities))
}

fn parse_positive(option: &str, value: &str) -> io::Result<usize> {
    value
        .parse::<usize>()
        .ok()
        .filter(|value| *value > 0)
        .ok_or_else(|| {
            io::Error::new(
                io::ErrorKind::InvalidInput,
                format!("{option} requires a positive integer"),
            )
        })
}
