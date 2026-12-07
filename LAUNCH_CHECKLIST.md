# First public release checklist

Repository files improve the first impression; they cannot force a recommendation feed or search rank. Complete these steps after choosing the GitHub owner and publishing the repository:

1. Confirm the GitHub repository name and owner; update project links, any future crates.io package metadata, and issue/discussion URLs before publishing.
2. Set the repository description to: `A portable trace contract and SDKs for replayable AI agent runs.`
3. Add topics such as `deterministic-replay`, `ai-agents`, `observability`, `trace-format`, `golang`, `python`, and `typescript`.
4. Enable Issues and Discussions. Pin one issue for format feedback and one for adapter requests.
5. Publish `v0.1.0` only after CI is green from a clean clone; attach CLI output and the trace protocol spec to release notes.
6. Record a short terminal demo showing the Python or TypeScript SDK creating a trace that the Rust CLI reads. Show the exact commands and the current replay limitation.
7. Open the ten scoped drafts in `GOOD_FIRST_ISSUES.md` as separate issues, then remove any that are no longer actionable.
8. Invite review from maintainers of agent frameworks and tracing tools with a specific interoperability question. Avoid mass issue creation, unsolicited promotion, or requests for stars.
9. Triage new issues and pull requests promptly. Close the loop with a reproduction, decision, and next step so first-time contributors know their work was read.

## Discovery limits

Google Chrome Discover, GitHub search, and social feeds choose what to show using systems ChronoTrace does not control. A repository can improve its metadata, clarity, usefulness, and community responsiveness; nobody can guarantee top placement or viral growth.
