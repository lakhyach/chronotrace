use chronotrace_core::{TraceAdapter, TraceError};
use serde_json::{Value, json};

/// Minimal example adapter for JSONL rows shaped as `{ "role": "user|assistant", "content": "..." }`.
pub struct RoleJsonlAdapter;

impl TraceAdapter for RoleJsonlAdapter {
    fn id(&self) -> &'static str {
        "role-jsonl"
    }

    fn parse(&self, source: &[u8]) -> Result<Vec<Value>, TraceError> {
        let input = std::str::from_utf8(source)
            .map_err(|error| TraceError::invalid(0, format!("input is not UTF-8: {error}")))?;
        let mut events = Vec::new();
        for (index, line) in input.lines().enumerate() {
            if line.trim().is_empty() {
                continue;
            }
            let row: Value = serde_json::from_str(line).map_err(|error| {
                TraceError::invalid(index + 1, format!("invalid source JSON: {error}"))
            })?;
            let role = row.get("role").and_then(Value::as_str).ok_or_else(|| {
                TraceError::invalid(index + 1, "source row requires string `role`")
            })?;
            let content = row.get("content").and_then(Value::as_str).ok_or_else(|| {
                TraceError::invalid(index + 1, "source row requires string `content`")
            })?;
            let event_type = match role {
                "user" => "user.message",
                "assistant" => "assistant.message",
                other => {
                    return Err(TraceError::invalid(
                        index + 1,
                        format!("unsupported role `{other}`"),
                    ));
                }
            };
            events.push(json!({ "type": event_type, "data": { "content": content } }));
        }
        Ok(events)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn maps_known_roles_without_trimming_or_making_up_timestamps() {
        let adapter = RoleJsonlAdapter;
        let events = adapter
            .parse(
                br#"{"role":"user","content":" hi "}
{"role":"assistant","content":"hello"}"#,
            )
            .unwrap();
        assert_eq!(adapter.id(), "role-jsonl");
        assert_eq!(events[0]["type"], "user.message");
        assert_eq!(events[0]["data"]["content"], " hi ");
        assert!(events[0].get("timestamp").is_none());
        assert_eq!(events[1]["type"], "assistant.message");
        assert!(chronotrace_core::Trace::from_events(events).is_ok());
    }

    #[test]
    fn rejects_unknown_roles() {
        let error = RoleJsonlAdapter
            .parse(br#"{"role":"system","content":"secret"}"#)
            .unwrap_err();
        assert!(error.to_string().contains("unsupported role"));
    }
}
