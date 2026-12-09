#!/usr/bin/env python3
"""Compare metadata-only capture in Cadence's local synthetic intake workflow.

This opt-in benchmark imports a pinned checkout of the user's Cadence application.
It runs the real FastAPI intake and clinician-queue routes with an isolated SQLite
database and synthetic accounts. It never calls the hosted service or a model.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from chronotrace import CaptureWriter, ReplayRecorder, ReplaySession

WORKFLOW_NAMES = ("cadence.intake.create", "cadence.clinician.queue.read")
REPLAY_BOUNDARY = "cadence.clinical_ai.unavailable"
REPLAY_ALLOWLIST = {
    REPLAY_BOUNDARY: {
        "request": ("provider_configured",),
        "response": ("available", "provider"),
    }
}
SYNTHETIC_CASE = {
    "chief_complaint": "Synthetic fixture intake",
    "symptoms": "cough, fever",
}
SYNTHETIC_PATIENT_NAME = "Synthetic Patient"
SYNTHETIC_CLINICIAN_NAME = "Synthetic Clinician"
SYNTHETIC_PATIENT_EMAIL = "patient@chronotrace.example.com"
SYNTHETIC_CLINICIAN_EMAIL = "clinician@chronotrace.example.com"
SYNTHETIC_PASSWORD = "LocalSyntheticOnly-NotARealCredential-42"


def _csrf(client: Any) -> str:
    response = client.get("/auth/csrf")
    if response.status_code != 200:
        raise RuntimeError(f"CSRF initialization failed with HTTP {response.status_code}")
    return str(response.json()["csrf_token"])


def _register(client: Any, email: str, full_name: str, role: str) -> None:
    token = _csrf(client)
    response = client.post(
        "/auth/register",
        json={"email": email, "password": SYNTHETIC_PASSWORD, "full_name": full_name, "role": role},
        headers={"X-CSRF-Token": token},
    )
    client.cookies.clear()
    if response.status_code != 201:
        raise RuntimeError(f"synthetic {role} registration failed with HTTP {response.status_code}")


class _AuthenticatedClient:
    def __init__(self, client: Any, session: str, csrf: str) -> None:
        self._client = client
        self._session = session
        self._csrf = csrf

    def get(self, path: str) -> Any:
        return self._client.get(
            path,
            cookies={"cadence_session": self._session, "cadence_csrf": self._csrf},
        )

    def post(self, path: str, *, json_body: dict[str, str]) -> Any:
        return self._client.post(
            path,
            json=json_body,
            cookies={"cadence_session": self._session, "cadence_csrf": self._csrf},
            headers={"X-CSRF-Token": self._csrf},
        )


def _login(client: Any, email: str) -> _AuthenticatedClient:
    token = _csrf(client)
    response = client.post(
        "/auth/login",
        data={"username": email, "password": SYNTHETIC_PASSWORD},
        headers={"X-CSRF-Token": token},
    )
    if response.status_code != 200:
        raise RuntimeError(f"synthetic account login failed with HTTP {response.status_code}")
    session = client.cookies.get("cadence_session")
    csrf = response.json().get("csrf_token")
    client.cookies.clear()
    if not session or not csrf:
        raise RuntimeError("Cadence did not issue its expected local session and CSRF values")
    return _AuthenticatedClient(client, session, str(csrf))


def _worker(args: argparse.Namespace) -> dict[str, object]:
    cadence_repo = args.cadence_repo.resolve()
    app_root = cadence_repo / "backend"
    if not (app_root / "cadence" / "main.py").is_file():
        raise SystemExit("--cadence-repo must point to a Cadence checkout")

    worker_root = Path(args.worker_dir).resolve()
    worker_root.mkdir(parents=True, exist_ok=True)
    db_path = worker_root / "cadence.sqlite3"
    storage_path = worker_root / "storage"
    storage_path.mkdir(parents=True, exist_ok=True)

    os.environ.update(
        {
            "CADENCE_ENV": "development",
            "DATABASE_URL": f"sqlite:///{db_path.as_posix()}",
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

    from fastapi.testclient import TestClient

    from cadence.database import init_db
    from cadence.main import app

    init_db()

    with TestClient(app) as client:
        _register(client, SYNTHETIC_PATIENT_EMAIL, SYNTHETIC_PATIENT_NAME, "patient")
        _register(client, SYNTHETIC_CLINICIAN_EMAIL, SYNTHETIC_CLINICIAN_NAME, "physician")
        patient = _login(client, SYNTHETIC_PATIENT_EMAIL)
        clinician = _login(client, SYNTHETIC_CLINICIAN_EMAIL)

        trace_path = worker_root / "capture.jsonl"
        capture = None
        if args.capture:
            capture = CaptureWriter(
                trace_path,
                capture_id="cadence-local-benchmark",
                source="cadence-local-synthetic-workflow",
            )

        started_ns = time.perf_counter_ns()
        if capture is None:
            intake = patient.post("/consultations", json_body=SYNTHETIC_CASE)
        else:
            with capture.operation(WORKFLOW_NAMES[0]):
                intake = patient.post("/consultations", json_body=SYNTHETIC_CASE)
        if intake.status_code != 201:
            if capture is not None:
                capture.close()
            raise RuntimeError(f"synthetic intake failed with HTTP {intake.status_code}")

        if capture is None:
            queue = clinician.get("/triage/queue")
        else:
            with capture.operation(WORKFLOW_NAMES[1]):
                queue = clinician.get("/triage/queue")
        if queue.status_code != 200:
            if capture is not None:
                capture.close()
            raise RuntimeError(f"synthetic clinician queue read failed with HTTP {queue.status_code}")

        queue_payload = queue.json()
        if not isinstance(queue_payload, dict) or queue_payload.get("total", 0) < 1:
            if capture is not None:
                capture.close()
            raise RuntimeError("intake was not visible in the clinician queue")

        stats = capture.close() if capture is not None else None
        elapsed_ms = (time.perf_counter_ns() - started_ns) / 1_000_000

    trace_bytes = 0
    trace_event_count = 0
    if args.capture:
        raw = trace_path.read_bytes()
        forbidden_values = (
            SYNTHETIC_PATIENT_EMAIL.encode(),
            SYNTHETIC_CLINICIAN_EMAIL.encode(),
            SYNTHETIC_PATIENT_NAME.encode(),
            SYNTHETIC_CLINICIAN_NAME.encode(),
            SYNTHETIC_CASE["chief_complaint"].encode(),
            SYNTHETIC_CASE["symptoms"].encode(),
            b"triage_level",
            b"patient_id",
            b"treatment_plan",
            b"ai_assessment",
        )
        if any(value in raw for value in forbidden_values):
            raise RuntimeError("capture trace contains a forbidden synthetic identifier or clinical field")
        events = [json.loads(line) for line in raw.splitlines()]
        if not events or events[-1]["type"] != "chronotrace.capture.closed":
            raise RuntimeError("capture trace did not close cleanly")
        if events[-1]["data"].get("complete") is not True:
            raise RuntimeError("capture trace is incomplete")
        if any(
            event["type"] == "chronotrace.operation.started"
            and event["data"].get("operation") not in WORKFLOW_NAMES
            for event in events
        ):
            raise RuntimeError("capture trace contains an unexpected operation name")
        if stats is None or stats.dropped_events != 0 or stats.unmatched_operations != 0:
            raise RuntimeError("capture dropped events or left operations unmatched")
        trace_bytes = len(raw)
        trace_event_count = len(events)

    return {
        "capture": args.capture,
        "latency_ms": round(elapsed_ms, 3),
        "http_statuses": [intake.status_code, queue.status_code],
        "queue_nonempty": True,
        "trace_complete": args.capture,
        "events_written": stats.events_written if stats else 0,
        "dropped_events": stats.dropped_events if stats else 0,
        "trace_events": trace_event_count,
        "trace_bytes": trace_bytes,
    }


def _measure_one(cadence_repo: Path, *, capture: bool) -> dict[str, object]:
    with tempfile.TemporaryDirectory(prefix="chronotrace-cadence-bench-") as work_dir:
        command = [
            sys.executable,
            str(Path(__file__).resolve()),
            "--worker",
            "--cadence-repo",
            str(cadence_repo),
            "--worker-dir",
            work_dir,
        ]
        if capture:
            command.append("--capture")
        completed = subprocess.run(
            command,
            cwd=cadence_repo,
            check=False,
            capture_output=True,
            text=True,
            timeout=120,
        )
        if completed.returncode != 0:
            raise RuntimeError(
                f"Cadence worker failed (exit {completed.returncode}): "
                f"{completed.stderr[-2000:]}"
            )
        try:
            return json.loads(completed.stdout)
        except json.JSONDecodeError as error:
            raise RuntimeError("Cadence worker did not return a JSON result") from error


def _replay_policy_check() -> dict[str, object]:
    from cadence import ai_provider

    def forbid_external_provider(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("disabled/replay path attempted external clinical AI I/O")

    with tempfile.TemporaryDirectory(prefix="chronotrace-cadence-replay-") as work_dir:
        fixture_path = Path(work_dir) / "unavailable-fixture.jsonl"
        request = {"provider_configured": False}
        image_bytes = b"synthetic opaque test bytes; never stored in the fixture"
        # Patch the provider transport so the unavailable path must remain offline.
        from unittest.mock import patch

        with patch.object(ai_provider.httpx, "post", side_effect=forbid_external_provider):
            result = ai_provider.analyze_image(image_bytes, "image/png")
        if result.available or result.provider != "clinical-ai":
            raise RuntimeError("Cadence did not return its documented disabled-provider status")

        response = {"available": result.available, "provider": result.provider}
        with ReplayRecorder(fixture_path, allowlist=REPLAY_ALLOWLIST) as recorder:
            recorder.record(REPLAY_BOUNDARY, request, response)

        raw = fixture_path.read_bytes()
        if image_bytes in raw or b"image_type" in raw or b"findings" in raw or b"recommendation" in raw:
            raise RuntimeError("replay fixture contains image or clinical-result fields")
        if b"Synthetic Patient" in raw or SYNTHETIC_PATIENT_EMAIL.encode() in raw:
            raise RuntimeError("replay fixture contains a synthetic account identifier")

        session = ReplaySession.from_path(fixture_path, allowlist=REPLAY_ALLOWLIST)
        with patch.object(ai_provider.httpx, "post", side_effect=forbid_external_provider):
            replayed = session.call(REPLAY_BOUNDARY, request)
        session.finish()
        if replayed != response:
            raise RuntimeError("offline unavailable-state replay differed from the recorded projection")

        return {
            "boundary": REPLAY_BOUNDARY,
            "provider_enabled": False,
            "external_calls": 0,
            "fixture_complete": True,
            "fixture_bytes": len(raw),
            "fields_recorded": {"request": ["provider_configured"], "response": ["available", "provider"]},
            "image_and_findings_recorded": False,
            "scope_warning": "replays only Cadence's disabled-provider status projection; it does not replay clinical analysis or application execution",
        }


def _percentile(values: list[float], pct: float) -> float:
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round((len(ordered) - 1) * pct))))
    return round(ordered[index], 3)


def _platform_label() -> str:
    if os.name == "nt":
        version = sys.getwindowsversion()
        return f"Windows NT {version.major}.{version.minor} build {version.build}"
    return platform.platform()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cadence-repo", type=Path, required=True, help="path to a local Cadence checkout")
    parser.add_argument("--iterations", type=int, default=10, help="paired samples per mode (default: 10)")
    parser.add_argument("--output", type=Path, help="optional path for the JSON report")
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--worker-dir", help=argparse.SUPPRESS)
    parser.add_argument("--capture", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()

    if args.worker:
        if not args.worker_dir:
            parser.error("internal worker requires --worker-dir")
        print(json.dumps(_worker(args), sort_keys=True))
        return

    if args.iterations < 3:
        parser.error("use at least 3 paired iterations")
    cadence_repo = args.cadence_repo.resolve()
    if not (cadence_repo / ".git").exists():
        parser.error("--cadence-repo must be a Git checkout so its commit can be recorded")
    backend_path = cadence_repo / "backend"
    if not (backend_path / "cadence" / "ai_provider.py").is_file():
        parser.error("Cadence checkout is missing backend/cadence/ai_provider.py")
    sys.path.insert(0, str(backend_path))
    commit = subprocess.run(
        ["git", "-C", str(cadence_repo), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()

    results: dict[str, list[dict[str, object]]] = {"capture_off": [], "capture_on": []}
    for index in range(args.iterations):
        order = (False, True) if index % 2 == 0 else (True, False)
        for capture in order:
            sample = _measure_one(cadence_repo, capture=capture)
            results["capture_on" if capture else "capture_off"].append(sample)

    off_ms = [float(sample["latency_ms"]) for sample in results["capture_off"]]
    on_ms = [float(sample["latency_ms"]) for sample in results["capture_on"]]
    replay = _replay_policy_check()
    report = {
        "benchmark": "cadence_synthetic_patient_intake_and_clinician_queue",
        "scope": "real Cadence backend routes in an in-process FastAPI TestClient with isolated SQLite and generated synthetic accounts; no hosted API, external provider, patient/customer record, or model call",
        "application": {
            "repository": "https://github.com/lakhyach/Cadence",
            "commit": commit,
            "privacy_policy": "Cadence docs/PRIVACY.md requires fictional data and the local test config disables clinical AI",
        },
        "environment": {
            "python": sys.version.split()[0],
            "platform": _platform_label(),
            "cpu": platform.processor(),
            "sqlite": sqlite3.sqlite_version,
            "iterations_per_mode": args.iterations,
            "workflow_operations": list(WORKFLOW_NAMES),
            "setup_excluded_from_timing": True,
            "trace_flush_included_in_capture_timing": True,
        },
        "summary": {
            "capture_off_ms": {"median": round(statistics.median(off_ms), 3), "p95_nearest_rank": _percentile(off_ms, 0.95)},
            "capture_on_ms": {"median": round(statistics.median(on_ms), 3), "p95_nearest_rank": _percentile(on_ms, 0.95)},
            "median_delta_ms": round(statistics.median(on_ms) - statistics.median(off_ms), 3),
            "median_delta_percent": round((statistics.median(on_ms) / statistics.median(off_ms) - 1) * 100, 2) if statistics.median(off_ms) else None,
            "capture_trace_events": sorted({int(sample["trace_events"]) for sample in results["capture_on"]}),
            "capture_trace_bytes": sorted({int(sample["trace_bytes"]) for sample in results["capture_on"]}),
            "dropped_events": sorted({int(sample["dropped_events"]) for sample in results["capture_on"]}),
        },
        "replay_policy": replay,
        "samples": results,
        "limitations": [
            "This is a local synthetic portfolio-app code path, not representative production traffic or a clinical performance claim.",
            "SQLite and in-process TestClient exclude PostgreSQL, network, browser, Redis, object storage, and clinical-provider costs.",
            "The replay fixture substitutes only the disabled-provider status projection. It does not replay clinical analysis, triage decisions, or application execution.",
            "Do not use real patient, customer, or production data with this benchmark.",
        ],
    }
    rendered = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")


if __name__ == "__main__":
    main()
