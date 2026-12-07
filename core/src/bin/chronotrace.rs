use chronotrace_core::{ReplayCursor, Trace, TraceError, unified_header};
use serde_json::{Value, json};
use std::env;
use std::fs::{self, File};
use std::io::{self, BufRead, Write};
use std::path::Path;
use std::process::ExitCode;

fn main() -> ExitCode {
    match run(
        env::args().skip(1).collect(),
        &mut io::stdout().lock(),
        &mut io::stderr().lock(),
    ) {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("chronotrace: {error}");
            ExitCode::FAILURE
        }
    }
}

fn run<W: Write, E: Write>(
    args: Vec<String>,
    out: &mut W,
    err: &mut E,
) -> Result<(), Box<dyn std::error::Error>> {
    let Some(command) = args.first().map(String::as_str) else {
        return usage(err);
    };
    match command {
        "demo" if args.len() == 2 => write_demo(Path::new(&args[1])),
        "validate" | "inspect" | "replay" if args.len() == 2 => {
            let trace = read_path(&args[1])?;
            match command {
                "validate" => writeln!(
                    out,
                    "valid trace: {} events{}",
                    trace.events().len(),
                    version_suffix(trace.format_version())
                )?,
                "inspect" => {
                    for (index, event) in trace.events().iter().enumerate() {
                        print_event(out, index, event)?;
                    }
                }
                "replay" => {
                    let mut cursor = trace.cursor();
                    while let Some(event) = cursor.step_forward().cloned() {
                        print_event(out, cursor.position() - 1, &event)?;
                    }
                    writeln!(
                        out,
                        "played {} recorded events in order",
                        trace.events().len()
                    )?;
                }
                _ => unreachable!(),
            }
            Ok(())
        }
        "play" if args.len() == 2 => {
            let trace = read_path(&args[1])?;
            Ok(play(&mut trace.cursor(), &mut io::stdin().lock(), out)?)
        }
        _ => usage(err),
    }
}

fn write_demo(path: &Path) -> Result<(), Box<dyn std::error::Error>> {
    let events = [
        unified_header(),
        json!({"type":"session.init","data":{"sourceEngine":"chronotrace-demo"}}),
        json!({"type":"user.message","data":{"content":"Find the current status of the example job."}}),
        json!({"type":"assistant.message","data":{"content":"The job completed successfully."}}),
        json!({"type":"session.result","data":{"status":"success"}}),
    ];
    let mut bytes = Vec::new();
    for event in events {
        serde_json::to_writer(&mut bytes, &event)?;
        bytes.push(b'\n');
    }
    let trace = Trace::parse(&bytes)?;
    let mut file = File::create(path)?;
    trace.write_jsonl(&mut file)?;
    file.sync_all()?;
    Ok(())
}

fn read_path(path: &str) -> Result<Trace, TraceError> {
    let bytes = fs::read(path)?;
    Trace::parse(&bytes)
}

fn print_event<W: Write>(out: &mut W, index: usize, event: &Value) -> io::Result<()> {
    let kind = event
        .get("type")
        .and_then(Value::as_str)
        .unwrap_or("unknown");
    let timestamp = event
        .get("timestamp")
        .and_then(Value::as_str)
        .unwrap_or("untimed");
    let data = serde_json::to_string(event.get("data").unwrap_or(&Value::Null))
        .unwrap_or_else(|_| "{}".to_owned());
    writeln!(out, "{index:06}  {timestamp:<30} {kind:<28} {data}")
}

fn play<W: Write, R: BufRead>(
    cursor: &mut ReplayCursor,
    input: &mut R,
    out: &mut W,
) -> io::Result<()> {
    writeln!(out, "ChronoTrace event navigator — {} events", cursor.len())?;
    writeln!(
        out,
        "Commands: n next, p previous, f fork consumed prefix, q quit"
    )?;
    let mut line = String::new();
    loop {
        write!(out, "[{}/{}] > ", cursor.position(), cursor.len())?;
        out.flush()?;
        line.clear();
        if input.read_line(&mut line)? == 0 {
            return Ok(());
        }
        match line.trim() {
            "n" => match cursor.step_forward().cloned() {
                Some(event) => print_event(out, cursor.position() - 1, &event)?,
                None => writeln!(out, "end of trace")?,
            },
            "p" => match cursor.step_backward().cloned() {
                Some(event) => print_event(out, cursor.position(), &event)?,
                None => writeln!(out, "start of trace")?,
            },
            "f" => {
                *cursor = cursor.fork();
                writeln!(out, "forked consumed prefix; cursor reset to 0")?;
            }
            "q" => return Ok(()),
            _ => writeln!(out, "use n, p, f, or q")?,
        }
    }
}

fn version_suffix(version: Option<u64>) -> String {
    version
        .map(|value| format!(" (unified-session format v{value})"))
        .unwrap_or_default()
}

fn usage<E: Write>(err: &mut E) -> Result<(), Box<dyn std::error::Error>> {
    writeln!(
        err,
        "ChronoTrace — agent-session trace inspector\n\nUsage:\n  chronotrace demo <trace.jsonl>\n  chronotrace validate <trace.jsonl>\n  chronotrace inspect <trace.jsonl>\n  chronotrace replay <trace.jsonl>\n  chronotrace play <trace.jsonl>"
    )?;
    Err("invalid command".into())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Cursor;

    #[test]
    fn demo_validate_inspect_replay_and_play() {
        let path =
            std::env::temp_dir().join(format!("chronotrace-{}-demo.jsonl", std::process::id()));
        write_demo(&path).unwrap();
        let mut out = Vec::new();
        let mut err = Vec::new();
        for command in ["validate", "inspect", "replay"] {
            run(
                vec![command.to_owned(), path.to_string_lossy().into_owned()],
                &mut out,
                &mut err,
            )
            .unwrap();
        }
        assert!(String::from_utf8_lossy(&out).contains("valid trace: 5 events"));
        assert!(String::from_utf8_lossy(&out).contains("played 5 recorded events"));
        let trace = read_path(&path.to_string_lossy()).unwrap();
        let mut cursor = trace.cursor();
        let mut input = Cursor::new(b"n\np\nn\nf\nq\n".to_vec());
        play(&mut cursor, &mut input, &mut out).unwrap();
        assert!(String::from_utf8_lossy(&out).contains("forked consumed prefix"));
        assert!(fs::remove_file(path).is_ok());
    }
}
