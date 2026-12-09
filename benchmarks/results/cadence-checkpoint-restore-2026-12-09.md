# Cadence same-version checkpoint restore and fork check

**Run date:** December 9, 2026

**Application:** [Cadence](https://github.com/lakhyach/Cadence), commit `12e32bdbb570d3ff286cfbd13f0eba32b93baf35`
**Sanitized run record:** [JSON result](cadence-checkpoint-restore-2026-12-09.json)

## What was exercised

The opt-in harness used Cadence's real local FastAPI routes with generated synthetic accounts and an isolated SQLite database. It created one synthetic intake, took an application-owned SQLite backup, stored the bytes in a temporary directory outside the trace, and wrote a ChronoTrace reference containing the app/schema identity, preceding event count, size, and digest.

ChronoTrace verified the reference before the Cadence restore hook copied the snapshot into a separate fork database. The restored app returned the original intake in its clinician queue. The fork then accepted a second intake; the source database still returned only its original intake. The trace was checked to ensure it did not contain the snapshot bytes. Temporary databases, uploads, trace, and snapshot were removed on process exit.

## Privacy boundary

Only fictional fixture values were used. Clinical AI was disabled, no hosted Cadence service or external provider was called, and output artifacts contain only aggregate counts and environment metadata. The SQLite checkpoint necessarily contains the synthetic application's database state while the harness runs; it is isolated in a temporary directory and deleted at exit. Never run this check against a real Cadence database or real patient/customer data.

## Result and limits

The same-version restore/fork check passed: one intake was present at the checkpoint, two in the branched database after a new intake, and one remained in the source. The snapshot was 102,400 bytes on this run. The result demonstrates application-hook restore and branch isolation for this synthetic SQLite setup, not production durability.

This does not test protected or encrypted storage, authentication of snapshot origin, crash recovery, schema migration, PostgreSQL, object storage, concurrent writers, clinical analysis, or application-wide deterministic replay. Cadence's development database is created from SQLAlchemy metadata rather than a versioned migration chain in this fixture, so cross-version compatibility remains unverified. The full checkpoint support gate remains open.

## Reproduction

From the ChronoTrace repository root, use a Python environment with the pinned Cadence backend requirements and the ChronoTrace Python SDK installed:

```powershell
python benchmarks/cadence_checkpoint_restore.py `
  --cadence-repo C:\path\to\Cadence `
  --output benchmarks\results\cadence-checkpoint-restore-YYYY-MM-DD.json
```

The harness fails closed on unexpected HTTP status, absent or duplicated workflow state, corrupt/mismatched checkpoint metadata, trace inclusion of snapshot bytes, or changes to the source database after branching. It makes no external network requests by design.
