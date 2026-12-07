# ADR 0002: Rust core and language-native SDK writers

- Status: Accepted
- Date: 2026-12-08

## Context

ChronoTrace needs a small, portable reader and CLI. The format is JSON-based, while adapter parsing, bounds enforcement, and future high-throughput reads benefit from explicit ownership. The development environment has a stable Rust toolchain in WSL.

## Decision

Use Rust for the core parser, CLI, adapter trait, and replay cursor. Python, TypeScript, and Go SDKs write canonical JSONL directly rather than calling a local daemon or proprietary FFI.

## Consequences

Rust owns format validation and shared replay state. SDKs stay easy to embed and traces remain inspectable without ChronoTrace. The initial core favors explicit, bounded parsing; it makes no zero-overhead claim and does not re-execute application code.
