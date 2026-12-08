# First public release checklist

## Repository setup completed

- [x] Created `lakhyach/chronotrace` as a public MIT-licensed repository on `main`.
- [x] Added an accurate description, ten focused topics, and the deployed project homepage.
- [x] Enabled Issues and Discussions and prepared labels for the contributor issue drafts.
- [x] Published the architecture, protocol profile, security policy, contributor guide, and project site.
- [x] Added cross-platform Rust checks and Python, TypeScript, and Go SDK checks to GitHub Actions.
- [x] Added a repository social preview and custom SVG favicon.
- [x] Rebuilt the project homepage around an integration flow, searchable directory, category filters, contributor CTA, and responsive footer.

## Release and community work

- [x] Published the `v0.1.0` source release with the compatibility profile and replay limitations in its release notes: <https://github.com/lakhyach/chronotrace/releases/tag/v0.1.0>.
- [x] Confirm the current source commit passes the Linux, Windows, macOS, and SDK jobs. Commit [`d66e711`](https://github.com/lakhyach/chronotrace/commit/d66e7116bed9b84d434899720adca40b17b6b3b2) passed CI run [#29](https://github.com/lakhyach/chronotrace/actions/runs/48051597694); its GitHub Pages deployment [#26](https://github.com/lakhyach/chronotrace/actions/runs/48051594999) also succeeded.
- [x] Verify the deployed homepage, engineering note, project sitemap, and `llms.txt` return HTTP 200.
- [ ] Record a short terminal demo showing a Python or TypeScript SDK writing a trace that the Rust CLI inspects.
- [ ] Review the ten issue drafts in `GOOD_FIRST_ISSUES.md` and publish the ones that are still actionable.
- [ ] Pin a format-feedback issue and an adapter-request Discussion after those posts exist.
- [ ] Ask a small number of agent-framework and tracing maintainers for specific interoperability feedback; avoid mass promotion or requests for stars.
- [ ] Triage new issues and pull requests promptly, with a reproduction, decision, and next step.

## Scope boundary

The initial request described a deterministic replay debugger with binary storage, lock-free capture, and FFI/gRPC SDK bindings. The published v0.1 release is intentionally a smaller JSON/JSONL interoperability foundation: it does not re-execute application code, claim zero overhead, or implement binary traces, lock-free capture, or FFI/gRPC. The homepage and README now state this boundary directly. The gap is a roadmap decision, not completed v0.1 functionality.

## Discovery limits

Google Chrome Discover, GitHub search, and social feeds choose what to show using systems ChronoTrace does not control. Good metadata, a clear demo, accurate claims, useful issues, reliable releases, and responsive review make the project easier to evaluate. They cannot guarantee top placement or viral growth.
