# Plugins

Plugins keep source-specific integration code outside the Rust reader and shared trace model.

- [`role-jsonl`](role-jsonl/) is a Rust example adapter for a small role/content JSONL transcript.
- [`openai-agents-python`](openai-agents-python/README.md) is an optional Python trace processor for the OpenAI Agents SDK. It writes lifecycle metadata through a bounded queue and omits payloads and identifiers by default.

Native session-file importers remain separate roadmap work. The OpenAI Agents plugin consumes the SDK's supported trace callback interface; it does not import provider-native trace files or implement application replay.
