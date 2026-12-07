use chronotrace_core::{Trace, unified_header};
use serde_json::json;
use std::hint::black_box;
use std::time::Instant;

fn main() {
    let mut source = Vec::new();
    for event in [
        unified_header(),
        json!({"type":"user.message","data":{"content":"benchmark"}}),
    ] {
        serde_json::to_writer(&mut source, &event).expect("serialize event");
        source.push(b'\n');
    }
    let started = Instant::now();
    let mut events = 0usize;
    while started.elapsed().as_secs_f64() < 1.0 {
        let trace = Trace::parse(black_box(&source)).expect("parse trace");
        events += trace.events().len();
    }
    println!(
        "parsed {events} events in {:.3}s",
        started.elapsed().as_secs_f64()
    );
}
