# ADR 0001: Adopt an existing agent-session envelope

- Status: Accepted
- Date: 2026-12-08

## Context

Record/replay debuggers and observability tools are already a crowded category. Defining a new private trace envelope would add another conversion target. GitHub Agentic Workflows publishes the Unified Agent Session Specification, a draft with canonical event objects and a versioned unified artifact header.

## Decision

ChronoTrace consumes and emits the existing `{type, data}` event envelope and the UAS v1 unified header. It remains a separate implementation and labels its narrow supported scope honestly; it does not claim full UAS conformance.

## Consequences

Existing canonical events can be inspected without wrapping them in a ChronoTrace-specific event model. The upstream draft can change, so compatibility checks and fixture updates are an ongoing maintenance cost. Native engine parsing and full accounting remain adapter work rather than core responsibilities.
