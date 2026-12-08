use chronotrace_core::capture::{CaptureConfig, CaptureRecorder};
use std::fs::File;
use std::io;
use std::path::PathBuf;

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let path = std::env::args_os()
        .nth(1)
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from("capture.jsonl"));
    let sink = File::create(&path)?;
    let recorder = CaptureRecorder::new(
        CaptureConfig::new("capture-example-001", "example-agent"),
        sink,
    )?;

    // This models the explicit boundary around a tool call. No network hook is installed.
    let result = recorder.record_operation("inventory.lookup", || {
        let _private_result = "warehouse-7 has 12 items";
        Ok::<_, io::Error>(())
    });
    result?;

    let stats = recorder.close()?;
    println!(
        "wrote {} events ({} dropped) to {}",
        stats.events_written,
        stats.dropped_events,
        path.display()
    );
    Ok(())
}
