//! Opt-in capture of explicit operation boundaries to bounded JSONL output.
//!
//! This prototype does not intercept I/O or make recorded operations replayable.

use serde_json::{Value, json};
use std::collections::HashSet;
use std::io::{self, Write};
use std::sync::Arc;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::mpsc::{self, SyncSender, TrySendError};
use std::thread::{self, JoinHandle};
use std::time::Instant;

const MAX_LABEL_BYTES: usize = 256;
const MAX_CAPTURE_ID_BYTES: usize = 128;

#[derive(Clone, Debug)]
pub struct CaptureConfig {
    /// Caller-chosen session identifier. Must not contain secrets or wall-clock data.
    pub capture_id: String,
    /// Caller-chosen source label. Must not contain secrets.
    pub source: String,
    /// Maximum number of pending records, including operation boundary records.
    pub queue_capacity: usize,
}

impl CaptureConfig {
    pub fn new(capture_id: impl Into<String>, source: impl Into<String>) -> Self {
        Self {
            capture_id: capture_id.into(),
            source: source.into(),
            queue_capacity: 256,
        }
    }
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct CaptureStats {
    pub events_written: u64,
    pub dropped_events: u64,
    pub unmatched_operations: u64,
}

#[derive(Debug)]
pub enum CaptureCloseError {
    Io(io::Error),
    WorkerPanicked,
}

impl std::fmt::Display for CaptureCloseError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::Io(error) => write!(f, "capture sink failed: {error}"),
            Self::WorkerPanicked => write!(f, "capture writer thread panicked"),
        }
    }
}

impl std::error::Error for CaptureCloseError {}

enum Command {
    Event(Value),
    Close { dropped_events: u64 },
}

/// Records explicitly wrapped operations without adding their payloads to the trace.
///
/// Producers use a bounded, non-blocking enqueue. Queue overflow drops the newest event.
/// Call [`close`](Self::close) to drain, flush, and learn whether capture was complete. Dropping
/// the recorder detaches the writer without blocking and therefore leaves the trace incomplete.
pub struct CaptureRecorder {
    sender: Option<SyncSender<Command>>,
    worker: Option<JoinHandle<io::Result<CaptureStats>>>,
    capture_id: String,
    source: String,
    next_operation: AtomicU64,
    dropped_events: Arc<AtomicU64>,
}

impl CaptureRecorder {
    /// Starts an opt-in recorder over an owned JSONL sink.
    pub fn new<W>(config: CaptureConfig, mut sink: W) -> io::Result<Self>
    where
        W: Write + Send + 'static,
    {
        validate_config(&config)?;
        if config.queue_capacity == 0 {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "capture queue capacity must be greater than zero",
            ));
        }

        let (sender, receiver) = mpsc::sync_channel(config.queue_capacity);
        let capture_id = config.capture_id;
        let source = config.source;
        let dropped_events = Arc::new(AtomicU64::new(0));
        let worker_id = capture_id.clone();
        let worker_source = source.clone();
        let worker = thread::Builder::new()
            .name("chronotrace-capture-writer".to_owned())
            .spawn(move || writer_loop(receiver, &mut sink, &worker_id, &worker_source))?;

        let recorder = Self {
            sender: Some(sender),
            worker: Some(worker),
            capture_id,
            source,
            next_operation: AtomicU64::new(1),
            dropped_events,
        };
        recorder
            .sender
            .as_ref()
            .expect("sender was just initialized")
            .send(Command::Event(json!({
                "type": "chronotrace.capture.started",
                "data": {
                    "capture_id": recorder.capture_id,
                    "contract_version": 1,
                    "source": recorder.source,
                    "sequence": 0
                }
            })))
            .map_err(|_| io::Error::new(io::ErrorKind::BrokenPipe, "capture writer stopped"))?;

        Ok(recorder)
    }

    /// Runs one explicitly selected operation and records its outcome.
    ///
    /// The closure's result is returned unchanged. Neither result data nor error text is
    /// recorded; failures include only the stable `application_error` kind. Operation labels
    /// should be short, non-sensitive names; invalid labels are replaced with a safe marker.
    pub fn record_operation<T, E, F>(&self, operation: &str, run: F) -> Result<T, E>
    where
        F: FnOnce() -> Result<T, E>,
    {
        let operation = if operation.trim().is_empty() {
            "unnamed-operation"
        } else if operation.len() > MAX_LABEL_BYTES {
            "operation-label-omitted"
        } else {
            operation
        };
        let operation_id = format!("op-{}", self.next_operation.fetch_add(1, Ordering::Relaxed));
        let started_at = Instant::now();
        self.enqueue(json!({
            "type": "chronotrace.operation.started",
            "data": {
                "capture_id": self.capture_id,
                "operation_id": operation_id,
                "source": self.source,
                "operation": operation,
            }
        }));

        let result = run();
        let duration_ns = u64::try_from(started_at.elapsed().as_nanos()).unwrap_or(u64::MAX);
        let terminal = match &result {
            Ok(_) => json!({
                "type": "chronotrace.operation.completed",
                "data": {
                    "capture_id": self.capture_id,
                    "operation_id": operation_id,
                    "source": self.source,
                    "duration_ns": duration_ns
                }
            }),
            Err(_) => json!({
                "type": "chronotrace.operation.failed",
                "data": {
                    "capture_id": self.capture_id,
                    "operation_id": operation_id,
                    "source": self.source,
                    "duration_ns": duration_ns,
                    "error": { "kind": "application_error" }
                }
            }),
        };
        self.enqueue(terminal);
        result
    }

    /// Returns the number of events rejected because the bounded queue was full.
    pub fn dropped_events(&self) -> u64 {
        self.dropped_events.load(Ordering::Relaxed)
    }

    /// Stops accepting events, drains accepted records, emits completion metadata, and flushes.
    pub fn close(mut self) -> Result<CaptureStats, CaptureCloseError> {
        self.shutdown()
    }

    fn enqueue(&self, event: Value) {
        let Some(sender) = &self.sender else {
            self.dropped_events.fetch_add(1, Ordering::Relaxed);
            return;
        };
        if let Err(error) = sender.try_send(Command::Event(event)) {
            match error {
                TrySendError::Full(_) | TrySendError::Disconnected(_) => {
                    self.dropped_events.fetch_add(1, Ordering::Relaxed);
                }
            }
        }
    }

    fn shutdown(&mut self) -> Result<CaptureStats, CaptureCloseError> {
        let Some(sender) = self.sender.take() else {
            return Ok(CaptureStats::default());
        };
        let dropped_events = self.dropped_events.load(Ordering::Relaxed);
        sender
            .send(Command::Close { dropped_events })
            .map_err(|_| {
                CaptureCloseError::Io(io::Error::new(
                    io::ErrorKind::BrokenPipe,
                    "capture writer stopped before close",
                ))
            })?;
        drop(sender);
        let Some(worker) = self.worker.take() else {
            return Err(CaptureCloseError::WorkerPanicked);
        };
        worker
            .join()
            .map_err(|_| CaptureCloseError::WorkerPanicked)?
            .map_err(CaptureCloseError::Io)
    }
}

fn validate_config(config: &CaptureConfig) -> io::Result<()> {
    if config.capture_id.trim().is_empty() || config.capture_id.len() > MAX_CAPTURE_ID_BYTES {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "capture_id must be non-empty and at most 128 bytes",
        ));
    }
    if config.source.trim().is_empty() || config.source.len() > MAX_LABEL_BYTES {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "source must be non-empty and at most 256 bytes",
        ));
    }
    Ok(())
}

fn writer_loop<W: Write>(
    receiver: mpsc::Receiver<Command>,
    sink: &mut W,
    capture_id: &str,
    source: &str,
) -> io::Result<CaptureStats> {
    let mut stats = CaptureStats::default();
    let mut sequence = 0_u64;
    let mut open_operations = HashSet::new();
    let mut sink_error = None;

    while let Ok(command) = receiver.recv() {
        match command {
            Command::Event(mut event) => {
                if sink_error.is_some() {
                    continue;
                }
                if let Some(data) = event.get_mut("data").and_then(Value::as_object_mut) {
                    data.insert("sequence".to_owned(), json!(sequence));
                }
                track_operation(&event, &mut open_operations);
                match write_event(sink, &event) {
                    Ok(()) => {
                        stats.events_written += 1;
                        sequence += 1;
                    }
                    Err(error) => sink_error = Some(error),
                }
            }
            Command::Close { dropped_events } => {
                stats.dropped_events = dropped_events;
                stats.unmatched_operations = open_operations.len() as u64;
                if sink_error.is_none() && dropped_events > 0 {
                    let truncated = json!({
                        "type": "chronotrace.capture.truncated",
                        "data": {
                            "capture_id": capture_id,
                            "source": source,
                            "sequence": sequence,
                            "dropped_count": dropped_events,
                            "reason": "queue_full"
                        }
                    });
                    if let Err(error) = write_event(sink, &truncated) {
                        sink_error = Some(error);
                    } else {
                        stats.events_written += 1;
                        sequence += 1;
                    }
                }
                if sink_error.is_none() {
                    let complete = dropped_events == 0 && open_operations.is_empty();
                    let close = json!({
                        "type": "chronotrace.capture.closed",
                        "data": {
                            "capture_id": capture_id,
                            "source": source,
                            "sequence": sequence,
                            "complete": complete,
                            "incomplete_operation_count": open_operations.len()
                        }
                    });
                    if let Err(error) = write_event(sink, &close) {
                        sink_error = Some(error);
                    } else {
                        stats.events_written += 1;
                    }
                    if sink_error.is_none()
                        && let Err(error) = sink.flush()
                    {
                        sink_error = Some(error);
                    }
                }
                if let Some(error) = sink_error {
                    return Err(error);
                }
                return Ok(stats);
            }
        }
    }
    Err(io::Error::new(
        io::ErrorKind::BrokenPipe,
        "capture channel disconnected without close",
    ))
}

fn track_operation(event: &Value, open: &mut HashSet<String>) {
    let Some(data) = event.get("data") else {
        return;
    };
    let Some(operation_id) = data.get("operation_id").and_then(Value::as_str) else {
        return;
    };
    match event.get("type").and_then(Value::as_str) {
        Some("chronotrace.operation.started") => {
            open.insert(operation_id.to_owned());
        }
        Some("chronotrace.operation.completed" | "chronotrace.operation.failed") => {
            open.remove(operation_id);
        }
        _ => {}
    }
}

fn write_event<W: Write>(sink: &mut W, event: &Value) -> io::Result<()> {
    serde_json::to_writer(&mut *sink, event).map_err(io::Error::other)?;
    sink.write_all(b"\n")
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::Trace;
    use std::io::Cursor;
    use std::sync::Mutex;
    use std::sync::mpsc::channel;

    struct SharedSink(Arc<Mutex<Vec<u8>>>);

    impl Write for SharedSink {
        fn write(&mut self, buffer: &[u8]) -> io::Result<usize> {
            self.0.lock().unwrap().extend_from_slice(buffer);
            Ok(buffer.len())
        }

        fn flush(&mut self) -> io::Result<()> {
            Ok(())
        }
    }

    #[test]
    fn records_explicit_success_and_failure_without_payloads_and_round_trips() {
        let bytes = Arc::new(Mutex::new(Vec::new()));
        let recorder = CaptureRecorder::new(
            CaptureConfig::new("cap-test", "test-worker"),
            SharedSink(Arc::clone(&bytes)),
        )
        .unwrap();
        let returned = recorder.record_operation("model.request", || {
            Ok::<_, &'static str>("private response")
        });
        assert_eq!(returned, Ok("private response"));
        let failure = recorder.record_operation("tool.call", || Err::<(), _>("private details"));
        assert_eq!(failure, Err("private details"));
        let stats = recorder.close().unwrap();
        assert_eq!(stats.dropped_events, 0);
        assert_eq!(stats.unmatched_operations, 0);

        let bytes = bytes.lock().unwrap().clone();
        let trace = Trace::parse(&bytes).unwrap();
        assert_eq!(trace.events().len(), 6);
        assert_eq!(trace.events()[0]["type"], "chronotrace.capture.started");
        assert_eq!(trace.events()[1]["data"]["sequence"], 1);
        assert_eq!(trace.events()[2]["type"], "chronotrace.operation.completed");
        assert_eq!(trace.events()[4]["type"], "chronotrace.operation.failed");
        assert_eq!(
            trace.events()[4]["data"]["error"]["kind"],
            "application_error"
        );
        assert_eq!(trace.events()[5]["data"]["complete"], true);
        let output = String::from_utf8(bytes).unwrap();
        assert!(!output.contains("private response"));
        assert!(!output.contains("private details"));
    }

    struct SlowSink {
        entered: Option<mpsc::Sender<()>>,
        release: mpsc::Receiver<()>,
        bytes: Arc<Mutex<Vec<u8>>>,
    }

    impl Write for SlowSink {
        fn write(&mut self, buffer: &[u8]) -> io::Result<usize> {
            if let Some(entered) = self.entered.take() {
                let _ = entered.send(());
                self.release.recv().map_err(io::Error::other)?;
            }
            let mut bytes = self.bytes.lock().unwrap();
            bytes.extend_from_slice(buffer);
            Ok(buffer.len())
        }

        fn flush(&mut self) -> io::Result<()> {
            Ok(())
        }
    }

    #[test]
    fn slow_sink_keeps_queue_bounded_and_marks_dropped_records_incomplete() {
        let (entered_tx, entered_rx) = channel();
        let (release_tx, release_rx) = channel();
        let bytes = Arc::new(Mutex::new(Vec::new()));
        let sink = SlowSink {
            entered: Some(entered_tx),
            release: release_rx,
            bytes: Arc::clone(&bytes),
        };
        let mut config = CaptureConfig::new("cap-slow", "slow-worker");
        config.queue_capacity = 1;
        let recorder = CaptureRecorder::new(config, sink).unwrap();
        entered_rx.recv().unwrap();

        assert_eq!(
            recorder.record_operation("first", || Ok::<_, &'static str>(())),
            Ok(())
        );
        assert_eq!(
            recorder.record_operation("second", || Ok::<_, &'static str>(())),
            Ok(())
        );
        assert!(recorder.dropped_events() >= 2);
        release_tx.send(()).unwrap();

        let stats = recorder.close().unwrap();
        assert!(stats.dropped_events >= 2);
        assert!(stats.unmatched_operations >= 1);
        let written = bytes.lock().unwrap().clone();
        let trace = Trace::parse(&written).unwrap();
        assert_eq!(trace.events().last().unwrap()["data"]["complete"], false);
        assert!(trace.events().iter().any(|event| {
            event["type"] == "chronotrace.capture.truncated"
                && event["data"]["dropped_count"].as_u64().unwrap() >= 2
        }));
    }

    struct FailingSink;

    impl Write for FailingSink {
        fn write(&mut self, _: &[u8]) -> io::Result<usize> {
            Err(io::Error::other("injected sink failure"))
        }

        fn flush(&mut self) -> io::Result<()> {
            Ok(())
        }
    }

    #[test]
    fn sink_failure_does_not_replace_operation_result_and_is_returned_on_close() {
        let recorder =
            CaptureRecorder::new(CaptureConfig::new("cap-fail", "test"), FailingSink).unwrap();
        let result = recorder.record_operation("operation", || Ok::<_, &'static str>(42));
        assert_eq!(result, Ok(42));
        assert!(matches!(recorder.close(), Err(CaptureCloseError::Io(_))));
    }

    #[test]
    fn unwinding_operation_is_reported_as_unmatched_on_normal_close() {
        let bytes = Arc::new(Mutex::new(Vec::new()));
        let recorder = CaptureRecorder::new(
            CaptureConfig::new("cap-unwind", "test-worker"),
            SharedSink(Arc::clone(&bytes)),
        )
        .unwrap();
        let panic_result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            let _: Result<(), io::Error> = recorder.record_operation("panicking-operation", || {
                panic!("simulated application panic")
            });
        }));
        assert!(panic_result.is_err());

        let stats = recorder.close().unwrap();
        assert_eq!(stats.unmatched_operations, 1);
        let trace = Trace::parse(&bytes.lock().unwrap()).unwrap();
        assert_eq!(trace.events().last().unwrap()["data"]["complete"], false);
        assert_eq!(
            trace.events().last().unwrap()["data"]["incomplete_operation_count"],
            1
        );
    }

    #[test]
    fn rejects_unbounded_or_invalid_queue_configuration() {
        let mut config = CaptureConfig::new("cap-invalid", "test");
        config.queue_capacity = 0;
        assert!(CaptureRecorder::new(config, Cursor::new(Vec::new())).is_err());
        assert!(
            CaptureRecorder::new(CaptureConfig::new("", "test"), Cursor::new(Vec::new())).is_err()
        );
    }
}
