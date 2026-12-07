# Security policy

## Reporting a vulnerability

Do not open a public issue for a suspected security vulnerability. Use GitHub's private vulnerability reporting for this repository when enabled. If private reporting is unavailable, contact the repository owner through their GitHub profile and include a concise reproduction and impact summary.

## Trace data

Trace files may include credentials, private prompts, personal data, and internal service responses. Treat traces as sensitive unless reviewed and redacted. The core does not encrypt or redact data; adapters must implement and test redaction before publication workflows use them.

## Supported releases

Security fixes target the latest tagged release. Pre-release versions are provided without a security response-time guarantee.
