#!/usr/bin/env python3
"""Exercise an application-owned SQLite checkpoint with synthetic Cadence data.

The fixture uses Cadence's real local FastAPI routes and a temporary SQLite
database. Snapshot bytes stay in a temporary application-owned store and are
never written to the trace. Clinical AI and external network calls are disabled.
This is a same-version restore/fork check, not a production backup recipe.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from chronotrace import (
    CheckpointReference,
    TraceWriter,
    create_checkpoint_reference,
    restore_checkpoint,
)

from cadence_application import (
    SYNTHETIC_CASE,
    SYNTHETIC_CLINICIAN_EMAIL,
    SYNTHETIC_CLINICIAN_NAME,
    SYNTHETIC_PASSWORD,
    SYNTHETIC_PATIENT_EMAIL,
    SYNTHETIC_PATIENT_NAME,
    _login,
    _register,
)


class CadenceDatabaseCheckpoint:
    """Application-owned SQLite file snapshot and restore hook for this fixture."""

    application_id = "cadence.health-api"
    application_version = "1.0.2"
    state_schema_version = 1

    def __init__(
        self,
        source: Path,
        target: Path,
        database_module: Any,
        application_version: str,
    ) -> None:
        self.source = source
        self.target = target
        self.database_module = database_module
        self.application_version = application_version

    def create_checkpoint(self) -> bytes:
        return self.source.read_bytes()

    def restore_checkpoint(self, snapshot: bytes) -> None:
        self.target.write_bytes(snapshot)
        self._bind(self.target)

    def bind_source(self) -> None:
        self._bind(self.source)

    def _bind(self, path: Path) -> None:
        from sqlalchemy import create_engine

        previous = self.database_module.engine
        previous.dispose()
        engine = create_engine(
            f"sqlite:///{path.as_posix()}",
            future=True,
            connect_args={"check_same_thread": False},
        )
        self.database_module.engine = engine
        self.database_module.SessionLocal.configure(bind=engine)


def _queue_total(client: Any, email: str) -> int:
    clinician = _login(client, email)
    response = clinician.get("/triage/queue")
    if response.status_code != 200:
        raise RuntimeError(f"queue read failed with HTTP {response.status_code}")
    payload = response.json()
    if not isinstance(payload, dict) or type(payload.get("total")) is not int:
        raise RuntimeError("Cadence queue response did not contain an integer total")
    return payload["total"]


def _run(cadence_repo: Path) -> dict[str, object]:
    app_root = cadence_repo / "backend"
    if not (app_root / "cadence" / "main.py").is_file():
        raise ValueError("--cadence-repo must point to a Cadence checkout")
    commit = subprocess.run(
        ["git", "-C", str(cadence_repo), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()

    with tempfile.TemporaryDirectory(prefix="chronotrace-cadence-checkpoint-") as temporary:
        root = Path(temporary)
        source_db = root / "cadence-source.sqlite3"
        fork_db = root / "cadence-fork.sqlite3"
        store = root / "application-checkpoints" / "cadence-checkpoint-1.sqlite3"
        store.parent.mkdir()
        trace_path = root / "workflow.jsonl"
        storage_path = root / "uploads"
        storage_path.mkdir()
        os.environ.update(
            {
                "CADENCE_ENV": "development",
                "DATABASE_URL": f"sqlite:///{source_db.as_posix()}",
                "CORS_ORIGINS": "http://localhost:3000",
                "COOKIE_SECURE": "false",
                "STORAGE_BACKEND": "local",
                "STORAGE_DIR": str(storage_path),
                "CLINICAL_AI_ENABLED": "false",
                "CLINICAL_AI_ENDPOINT": "",
                "CLINICAL_AI_API_TOKEN": "",
                "REDIS_URL": "",
                "RATE_LIMIT_AUTH": "100000",
                "RATE_LIMIT_UPLOAD": "100000",
                "RATE_LIMIT_DEFAULT": "100000",
            }
        )
        sys.path.insert(0, str(app_root))
        try:
            from fastapi.testclient import TestClient
            from cadence.database import init_db
            from cadence import database
            from cadence.main import app

            init_db()
            with TestClient(app) as client:
                _register(client, SYNTHETIC_PATIENT_EMAIL, SYNTHETIC_PATIENT_NAME, "patient")
                _register(client, SYNTHETIC_CLINICIAN_EMAIL, SYNTHETIC_CLINICIAN_NAME, "physician")
                patient = _login(client, SYNTHETIC_PATIENT_EMAIL)
                response = patient.post("/consultations", json_body=SYNTHETIC_CASE)
                if response.status_code != 201:
                    raise RuntimeError(f"synthetic intake failed with HTTP {response.status_code}")
                source_queue_total = _queue_total(client, SYNTHETIC_CLINICIAN_EMAIL)
                if source_queue_total != 1:
                    raise RuntimeError("source workflow did not create exactly one synthetic intake")

            database.engine.dispose()
            source_connection = sqlite3.connect(source_db)
            destination_connection = sqlite3.connect(store)
            try:
                source_connection.backup(destination_connection)
            finally:
                destination_connection.close()
                source_connection.close()

            checkpointable = CadenceDatabaseCheckpoint(source_db, fork_db, database, app.version)
            reference, checkpoint_bytes = create_checkpoint_reference(
                checkpointable,
                checkpoint_id="cadence-checkpoint-1",
                trace_prefix_count=1,
            )
            store.write_bytes(checkpoint_bytes)
            with TraceWriter(trace_path, unified=False) as writer:
                writer.record("cadence.workflow.completed", {"synthetic": True})
                event = reference.to_event()
                writer.record(event["type"], event["data"])

            trace_events = [json.loads(line) for line in trace_path.read_text(encoding="utf-8").splitlines()]
            decoded = CheckpointReference.from_event(trace_events[1])
            if decoded.trace_prefix_count != 1:
                raise RuntimeError("checkpoint marker does not identify the preceding trace prefix")
            if checkpoint_bytes in trace_path.read_bytes():
                raise RuntimeError("checkpoint snapshot bytes were copied into the trace")

            # The callback writes the snapshot only to the isolated fork database.
            checkpointable = CadenceDatabaseCheckpoint(source_db, fork_db, database, app.version)
            restore_checkpoint(checkpointable, decoded, store.read_bytes())
            with TestClient(app) as client:
                restored_total = _queue_total(client, SYNTHETIC_CLINICIAN_EMAIL)
                if restored_total != 1:
                    raise RuntimeError("fork did not restore the source workflow state")
                patient = _login(client, SYNTHETIC_PATIENT_EMAIL)
                branch = patient.post("/consultations", json_body=SYNTHETIC_CASE)
                if branch.status_code != 201:
                    raise RuntimeError("fork branch could not append a new synthetic intake")
                fork_total = _queue_total(client, SYNTHETIC_CLINICIAN_EMAIL)
                if fork_total != 2:
                    raise RuntimeError("fork branch did not evolve independently")

            checkpointable.bind_source()
            with TestClient(app) as client:
                source_after_fork = _queue_total(client, SYNTHETIC_CLINICIAN_EMAIL)
            database.engine.dispose()
            if source_after_fork != 1:
                raise RuntimeError("branch writes changed the original application database")

            return {
                "application": {
                    "repository": "https://github.com/lakhyach/Cadence",
                    "commit": commit,
                    "version": app.version,
                    "state_schema_version": checkpointable.state_schema_version,
                },
                "scope": "same-version Cadence SQLite application-owned backup restored to an isolated local fork using synthetic data",
                "workflow": {
                    "source_intakes_before_checkpoint": source_queue_total,
                    "fork_intakes_after_branch": fork_total,
                    "source_intakes_after_fork": source_after_fork,
                    "fork_isolated": source_after_fork == 1 and fork_total == 2,
                },
                "checkpoint": {
                    "trace_prefix_count": decoded.trace_prefix_count,
                    "snapshot_bytes": len(checkpoint_bytes),
                    "snapshot_stored_outside_trace": True,
                    "snapshot_persisted_only_in_temporary_application_store": True,
                    "trace_contains_snapshot_bytes": False,
                    "store_encryption_or_authentication": False,
                    "schema_migration_tested": False,
                },
                "privacy": {
                    "synthetic_data_only": True,
                    "clinical_ai_enabled": False,
                    "hosted_service_or_external_provider_calls": 0,
                    "temporary_database_and_snapshot_removed_at_exit": True,
                },
                "environment": {
                    "python": sys.version.split()[0],
                    "platform": platform.platform(),
                    "sqlite": sqlite3.sqlite_version,
                },
                "limits": [
                    "Same-version local SQLite restore only; no schema migration or crash recovery was evaluated.",
                    "The temporary snapshot contains synthetic Cadence database state and is deleted at process exit.",
                    "This is not a protected durable-storage recipe or authorization to checkpoint real patient data.",
                ],
            }
        finally:
            if "database" in locals():
                database.engine.dispose()
            sys.path.remove(str(app_root))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cadence-repo", type=Path, required=True)
    parser.add_argument("--output", type=Path, help="optional sanitized JSON report path")
    args = parser.parse_args()
    cadence_repo = args.cadence_repo.resolve()
    if not (cadence_repo / ".git").exists():
        parser.error("--cadence-repo must be a Git checkout")
    report = _run(cadence_repo)
    rendered = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")


if __name__ == "__main__":
    main()
