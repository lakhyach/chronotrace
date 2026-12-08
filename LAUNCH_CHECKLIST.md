# Public release and adoption checklist

This is the maintainer's source of truth for launch readiness. Update status from GitHub before each campaign; do not treat social reach or stars as a release-quality signal.

## Repository and release

- [x] Public MIT repository: [`lakhyach/chronotrace`](https://github.com/lakhyach/chronotrace).
- [x] `v0.1.0` source release published with the compatibility profile and replay limitations: [release page](https://github.com/lakhyach/chronotrace/releases/tag/v0.1.0). It is source-only; there are no prebuilt CLI assets.
- [x] Repository description, focused topics, homepage, Issues, Discussions, labels, social preview, and favicon are configured.
- [x] README, architecture, protocol profile, security policy, contributor guide, project site, sitemap, and `llms.txt` are published.
- [x] The site has an interactive trace playground, searchable integration directory, project walkthrough, and contributor paths.

## Current verification snapshot

CI snapshot checked 2026-12-09. The workflow pins the macOS leg to `macos-15`. The Rust/Linux, Rust/Windows, Rust/macOS, Go, Python, and TypeScript matrix passed on commit `71c58ee`; each Rust platform also runs the capture example, validates its output, and inspects it with the CLI. [CI run](https://github.com/lakhyach/chronotrace/actions/runs/48137966672).

- [x] Rust/Linux, Rust/Windows, Rust/macOS, Go, Python, and TypeScript jobs passed on [CI run 48137966672](https://github.com/lakhyach/chronotrace/actions/runs/48137966672).
- [x] Each Rust platform captures a local workflow trace, validates it, and inspects it through the CLI in CI.
- [x] Four verified contributor issues are public: [#1](https://github.com/lakhyach/chronotrace/issues/1), [#2](https://github.com/lakhyach/chronotrace/issues/2), [#3](https://github.com/lakhyach/chronotrace/issues/3), and [#4](https://github.com/lakhyach/chronotrace/issues/4). Remaining drafts are tracked in [`GOOD_FIRST_ISSUES.md`](GOOD_FIRST_ISSUES.md).
- [x] The v0.1.0 release is source-only. Users building the CLI need Rust; Python and TypeScript writers are available as SDKs.
- [ ] Capture a concise, real terminal walkthrough showing an SDK-created trace being inspected by the Rust CLI. The existing homepage walkthrough is a product-site recording, not a substitute for this terminal proof.

## Contributor activation

- [x] Recheck the issue set against `main` and publish four scoped issues with the configured labels.
- [x] Publish and pin [the adapter-import feedback Discussion](https://github.com/lakhyach/chronotrace/discussions/5); it asks for concrete source formats, required fields, public/sanitized fixtures, and partial-record behavior without claiming the importer exists.
- [ ] Pin a format-feedback issue after discussion identifies a concrete interoperability need.
- [x] Add a maintainer scope/response note to the pinned [General discussion](https://github.com/lakhyach/chronotrace/discussions/5), including the request for synthetic or sanitized examples.
- [ ] Review first-time issues and pull requests promptly; respond with a reproduction request, a decision, or a concrete next step.
- [ ] Ask a small number of relevant agent-framework and tracing maintainers for specific interoperability feedback after preparing the reproducible demo. Do not mass-message or ask for stars.

## Responsible discovery plan

Use [`docs/COMMUNITY_GROWTH.md`](docs/COMMUNITY_GROWTH.md) for channel-specific guidance and draft copy. The order is product proof, useful contribution paths, then distribution. Start with audiences already working on agent-session export formats, trace interchange, and SDK instrumentation.

- [ ] Publish a technically useful walkthrough from the maintainer's own experience, with an honest description of the v0.1 scope and a link to the source.
- [ ] Share it on one or two relevant channels where the maintainer already participates; adapt it to each community's rules and context.
- [ ] Do not promote ChronoTrace in r/opensource under its current moderator announcement: projects intended for AI are excluded. r/LLMDevs is a better fit; its moderator post permits free open-source project sharing, while banning disguised advertising. Recheck the community's rules at posting time.
- [ ] Hacker News requires the author to write the submission and comments personally; do not use assistant-generated post or comment text there.
- [ ] Before posting on Hacker News or Reddit, read current rules and norms. Hacker News submissions and comments must be written by the human author, not generated for them. Reddit communities may require moderator approval for project posts.
- [ ] Do not request or coordinate stars, votes, comments, follows, or forks. Invite independent evaluation and specific technical feedback instead.
- [x] A maintainer-disclosed r/LLMDevs post was removed by Reddit's automated filters after submission. It is not a published community post; check with moderators before attempting another submission.
- [x] Search Console has the ChronoTrace URL-prefix property. URL Inspection reports the homepage is on Google and served over HTTPS. The published sitemap was re-submitted on 2026-12-09 and Google accepted it; the previous fetch error remains visible while it reprocesses. The Performance report is still processing and has no ChronoTrace baseline yet.
- [ ] Review GitHub traffic, clone/referrer data, Search Console impressions/clicks, first successful quickstarts, and contributor conversations monthly. Do not add invasive tracking to the public site just to optimize vanity metrics.

## Scope boundary

The original concept described a deterministic application re-execution debugger with binary storage, lock-free capture, and FFI/gRPC bindings. The published v0.1 release is a smaller JSON/JSONL interoperability foundation. It does not re-execute application code, claim zero overhead, or implement binary traces, lock-free capture, or FFI/gRPC. Cursor navigation and prefix forks operate on recorded events. These are roadmap decisions, not completed v0.1 functionality.

## Discovery limits

Google Chrome Discover, Google Search, GitHub search, and social feeds rank content using systems ChronoTrace does not control. Relevant metadata, accurate product claims, a verifiable demo, useful contributor tasks, and responsive maintenance make the project easier to evaluate. They cannot guarantee ranking, stars, or viral growth.
