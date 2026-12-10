use serde_json::Value;
use std::error::Error;
use std::fmt;
use std::io::{self, Write};

pub mod capture;

pub const UAS_FORMAT_VERSION: u64 = 1;
pub const MAX_TRACE_BYTES: usize = 256 * 1024 * 1024;
pub const MAX_EVENT_BYTES: usize = 16 * 1024 * 1024;
const HEADER_PATH: &str = "usage/aw_session.jsonl";

#[derive(Debug)]
pub enum TraceError {
    Io(io::Error),
    Invalid { line: usize, message: String },
}

impl TraceError {
    pub fn invalid(line: usize, message: impl Into<String>) -> Self {
        Self::Invalid {
            line,
            message: message.into(),
        }
    }
}

impl fmt::Display for TraceError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Io(error) => write!(f, "{error}"),
            Self::Invalid { line, message } => write!(f, "line {line}: {message}"),
        }
    }
}

impl Error for TraceError {}

impl From<io::Error> for TraceError {
    fn from(value: io::Error) -> Self {
        Self::Io(value)
    }
}

#[derive(Clone, Debug, PartialEq)]
pub struct Trace {
    events: Vec<Value>,
    format_version: Option<u64>,
}

impl Trace {
    pub fn parse(input: &[u8]) -> Result<Self, TraceError> {
        if input.len() > MAX_TRACE_BYTES {
            return Err(invalid(0, format!("trace exceeds {MAX_TRACE_BYTES} bytes")));
        }
        let source = std::str::from_utf8(input)
            .map_err(|error| invalid(0, format!("trace is not UTF-8: {error}")))?;
        let mut events = if source.trim_start().starts_with('[') {
            let value: Value = serde_json::from_str(source)
                .map_err(|error| invalid(0, format!("invalid JSON array: {error}")))?;
            value
                .as_array()
                .cloned()
                .ok_or_else(|| invalid(0, "top-level JSON must be an array"))?
        } else {
            let mut values = Vec::new();
            for (index, line) in source.lines().enumerate() {
                if line.trim().is_empty() {
                    continue;
                }
                if line.len() > MAX_EVENT_BYTES {
                    return Err(invalid(
                        index + 1,
                        format!("event exceeds {MAX_EVENT_BYTES} bytes"),
                    ));
                }
                let value: Value = serde_json::from_str(line)
                    .map_err(|error| invalid(index + 1, format!("invalid JSON event: {error}")))?;
                values.push(value);
            }
            values
        };

        if events.is_empty() {
            return Ok(Self {
                events,
                format_version: None,
            });
        }
        if events.len() > 10_000_000 {
            return Err(invalid(0, "trace has too many events"));
        }
        let first_is_header = event_type(&events[0]) == Some("session.format")
            && events[0].get("provenance").is_some();
        let format_version = if first_is_header {
            Some(validate_header(&events[0], 1)?)
        } else {
            None
        };

        for (index, event) in events.iter().enumerate() {
            let encoded = serde_json::to_vec(event)
                .map_err(|error| invalid(index + 1, format!("serialize event: {error}")))?;
            if encoded.len() > MAX_EVENT_BYTES {
                return Err(invalid(
                    index + 1,
                    format!("event exceeds {MAX_EVENT_BYTES} bytes"),
                ));
            }
            if index == 0 && first_is_header {
                continue;
            }
            validate_event(event, index + 1)?;
        }
        Ok(Self {
            events: std::mem::take(&mut events),
            format_version,
        })
    }

    pub fn events(&self) -> &[Value] {
        &self.events
    }
    pub fn format_version(&self) -> Option<u64> {
        self.format_version
    }
    pub fn cursor(&self) -> ReplayCursor {
        ReplayCursor::new(&self.events)
    }

    pub fn from_events(events: Vec<Value>) -> Result<Self, TraceError> {
        if events.len() > 10_000_000 {
            return Err(invalid(0, "trace has too many events"));
        }
        for (index, event) in events.iter().enumerate() {
            let encoded = serde_json::to_vec(event)
                .map_err(|error| invalid(index + 1, format!("serialize event: {error}")))?;
            if encoded.len() > MAX_EVENT_BYTES {
                return Err(invalid(
                    index + 1,
                    format!("event exceeds {MAX_EVENT_BYTES} bytes"),
                ));
            }
            validate_event(event, index + 1)?;
        }
        Ok(Self {
            events,
            format_version: None,
        })
    }

    pub fn write_jsonl<W: Write>(&self, mut writer: W) -> Result<(), TraceError> {
        for event in &self.events {
            serde_json::to_writer(&mut writer, event)
                .map_err(|error| invalid(0, format!("serialize event: {error}")))?;
            writer.write_all(b"\n")?;
        }
        Ok(())
    }
}

pub fn unified_header() -> Value {
    serde_json::json!({
        "type": "session.format",
        "data": { "version": UAS_FORMAT_VERSION },
        "provenance": {
            "component": "collector",
            "phase": "conclusion",
            "path": HEADER_PATH,
            "index": 0
        }
    })
}

pub fn validate_event(event: &Value, line: usize) -> Result<(), TraceError> {
    let object = event
        .as_object()
        .ok_or_else(|| invalid(line, "event must be a JSON object"))?;
    object
        .get("type")
        .and_then(Value::as_str)
        .filter(|value| !value.is_empty())
        .ok_or_else(|| invalid(line, "event requires a non-empty string `type`"))?;
    if !object.get("data").is_some_and(Value::is_object) {
        return Err(invalid(line, "event requires an object `data`"));
    }
    if let Some(timestamp) = object.get("timestamp")
        && !timestamp.is_string()
    {
        return Err(invalid(line, "`timestamp` must be a string when present"));
    }
    Ok(())
}

/// Source adapters normalize native records to canonical UAS events before rendering.
pub trait TraceAdapter: Send + Sync {
    fn id(&self) -> &'static str;
    fn parse(&self, source: &[u8]) -> Result<Vec<Value>, TraceError>;
}

fn validate_header(event: &Value, line: usize) -> Result<u64, TraceError> {
    validate_event_envelope(event, line)?;
    let version = event
        .get("data")
        .and_then(|data| data.get("version"))
        .and_then(Value::as_u64)
        .filter(|version| *version > 0)
        .ok_or_else(|| {
            invalid(
                line,
                "session.format requires a positive integer `data.version`",
            )
        })?;
    if version != UAS_FORMAT_VERSION {
        return Err(invalid(
            line,
            format!("unsupported UAS file format version {version}"),
        ));
    }
    if event.get("timestamp").is_some() {
        return Err(invalid(
            line,
            "session.format header must not have a fabricated timestamp",
        ));
    }
    let provenance = event
        .get("provenance")
        .ok_or_else(|| invalid(line, "session.format requires collector provenance"))?;
    if provenance.get("component").and_then(Value::as_str) != Some("collector")
        || provenance.get("phase").and_then(Value::as_str) != Some("conclusion")
        || provenance.get("path").and_then(Value::as_str) != Some(HEADER_PATH)
        || provenance.get("index").and_then(Value::as_u64) != Some(0)
    {
        return Err(invalid(
            line,
            "session.format provenance does not match the unified-session header contract",
        ));
    }
    Ok(version)
}

fn validate_event_envelope(event: &Value, line: usize) -> Result<(), TraceError> {
    if !event.is_object() {
        return Err(invalid(line, "event must be a JSON object"));
    }
    if event
        .get("type")
        .and_then(Value::as_str)
        .is_none_or(str::is_empty)
    {
        return Err(invalid(line, "event requires a non-empty string `type`"));
    }
    if !event.get("data").is_some_and(Value::is_object) {
        return Err(invalid(line, "event requires an object `data`"));
    }
    Ok(())
}

fn event_type(event: &Value) -> Option<&str> {
    event.get("type").and_then(Value::as_str)
}
fn invalid(line: usize, message: impl Into<String>) -> TraceError {
    TraceError::invalid(line, message)
}

#[derive(Clone, Debug)]
pub struct ReplayCursor {
    events: Vec<Value>,
    position: usize,
}

impl ReplayCursor {
    pub fn new(events: &[Value]) -> Self {
        Self {
            events: events.to_vec(),
            position: 0,
        }
    }
    pub fn len(&self) -> usize {
        self.events.len()
    }
    pub fn is_empty(&self) -> bool {
        self.events.is_empty()
    }
    pub fn position(&self) -> usize {
        self.position
    }
    pub fn step_forward(&mut self) -> Option<&Value> {
        let event = self.events.get(self.position)?;
        self.position += 1;
        Some(event)
    }
    pub fn step_backward(&mut self) -> Option<&Value> {
        if self.position == 0 {
            return None;
        }
        self.position -= 1;
        self.events.get(self.position)
    }
    pub fn fork(&self) -> Self {
        Self::new(&self.events[..self.position])
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reads_uas_jsonl_and_array_without_reordering_or_fabricating_time() {
        let input = format!(
            "{}\n{{\"type\":\"user.message\",\"data\":{{\"content\":\"hi\"}}}}\n",
            unified_header()
        );
        let trace = Trace::parse(input.as_bytes()).unwrap();
        assert_eq!(trace.format_version(), Some(1));
        assert_eq!(trace.events().len(), 2);
        assert!(trace.events()[1].get("timestamp").is_none());
        assert_eq!(trace.events()[1]["data"]["content"], "hi");

        let array = r#"[{"type":"assistant.message","data":{"content":"ok"}}]"#;
        let parsed = Trace::parse(array.as_bytes()).unwrap();
        assert_eq!(parsed.format_version(), None);
        assert_eq!(parsed.events().len(), 1);
    }

    #[test]
    fn rejects_bad_envelopes_versions_and_header_provenance() {
        for input in [
            r#"{"type":"assistant.message"}"#,
            r#"{"type":"","data":{}}"#,
            r#"{"type":"assistant.message","data":[],"timestamp":23}"#,
            r#"{"type":"session.format","data":{"version":9},"provenance":{}}"#,
        ] {
            assert!(Trace::parse(input.as_bytes()).is_err(), "accepted {input}");
        }
        let mut header = unified_header();
        header["provenance"]["index"] = serde_json::json!(1);
        assert!(Trace::parse(format!("{header}\n").as_bytes()).is_err());
    }

    #[test]
    fn cursor_steps_forks_and_preserves_original_events() {
        let trace = Trace::parse(br#"[{"type":"user.message","data":{"content":"a"}},{"type":"assistant.message","data":{"content":"b"}}]"#).unwrap();
        let mut cursor = trace.cursor();
        assert_eq!(cursor.step_forward().unwrap()["type"], "user.message");
        let fork = cursor.fork();
        assert_eq!(fork.len(), 1);
        assert_eq!(fork.position(), 0);
        assert_eq!(cursor.step_backward().unwrap()["data"]["content"], "a");
        assert_eq!(trace.events().len(), 2);
    }

    #[test]
    fn parses_empty_traces_without_a_format_header() {
        for input in ["", " \t\r\n\n", "[]"] {
            let trace = Trace::parse(input.as_bytes()).unwrap();
            assert!(trace.events().is_empty(), "input: {input:?}");
            assert_eq!(trace.format_version(), None);
        }
    }

    #[test]
    fn parses_jsonl_with_blank_lines_and_an_unterminated_last_record() {
        let first = serde_json::json!({"type": "user.message", "data": {"content": "first"}});
        let last = serde_json::json!({"type": "assistant.message", "data": {"content": "last"}});
        let input = format!("\n{first}\n \t\n{last}");
        let trace = Trace::parse(input.as_bytes()).unwrap();
        assert_eq!(trace.events(), &[first, last]);
    }

    #[test]
    fn rejects_a_malformed_final_record_after_a_blank_line() {
        let input = b"{\"type\":\"user.message\",\"data\":{}}\n\n{";
        assert!(matches!(
            Trace::parse(input),
            Err(TraceError::Invalid { line: 3, .. })
        ));
    }

    #[test]
    fn writes_jsonl_round_trip() {
        let trace = Trace::parse(format!("{}\n", unified_header()).as_bytes()).unwrap();
        let mut bytes = Vec::new();
        trace.write_jsonl(&mut bytes).unwrap();
        assert_eq!(Trace::parse(&bytes).unwrap(), trace);
    }
}
