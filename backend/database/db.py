"""SQLite database operations for investigations and evaluation runs."""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from typing import Iterator, List, Optional

from backend.config import get_settings
from backend.models import EvaluationRunSummary, InvestigationRecord, InvestigationStatus, utc_now_iso

_LOCK = threading.Lock()


def _init_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS investigations (
            id TEXT PRIMARY KEY,
            repo_url TEXT NOT NULL,
            repo_name TEXT NOT NULL,
            bug_description TEXT NOT NULL,
            status TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS evaluation_runs (
            id TEXT PRIMARY KEY,
            mode TEXT NOT NULL,
            scenarios_tested INTEGER NOT NULL,
            root_cause_accuracy REAL NOT NULL,
            file_identification_accuracy REAL NOT NULL,
            retrieval_relevance REAL NOT NULL,
            citation_validity REAL NOT NULL,
            unsupported_claim_rate REAL NOT NULL,
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.commit()


@contextmanager
def get_connection() -> Iterator[sqlite3.Connection]:
    settings = get_settings()
    db_path = settings.resolved_db_path
    conn = sqlite3.connect(str(db_path), timeout=15.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        _init_schema(conn)
        yield conn
    finally:
        conn.close()


def save_investigation(record: InvestigationRecord) -> None:
    record.updated_at = utc_now_iso()
    payload = record.model_dump_json()
    with _LOCK, get_connection() as conn:
        conn.execute(
            """
            INSERT INTO investigations (
                id, repo_url, repo_name, bug_description, status, payload_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                status = excluded.status,
                payload_json = excluded.payload_json,
                updated_at = excluded.updated_at
            """,
            (
                record.id,
                record.repo_url,
                record.repo_name,
                record.bug_description,
                record.status.value if isinstance(record.status, InvestigationStatus) else str(record.status),
                payload,
                record.created_at,
                record.updated_at,
            ),
        )
        conn.commit()


def get_investigation(investigation_id: str) -> Optional[InvestigationRecord]:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT payload_json FROM investigations WHERE id = ?",
            (investigation_id,),
        ).fetchone()
    if not row:
        return None
    return InvestigationRecord.model_validate_json(row["payload_json"])


def list_investigations(limit: int = 50) -> List[InvestigationRecord]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT payload_json FROM investigations ORDER BY created_at DESC LIMIT ?",
            (max(1, min(limit, 200)),),
        ).fetchall()
    return [InvestigationRecord.model_validate_json(r["payload_json"]) for r in rows]


def delete_investigation(investigation_id: str) -> bool:
    with _LOCK, get_connection() as conn:
        cur = conn.execute("DELETE FROM investigations WHERE id = ?", (investigation_id,))
        conn.commit()
        return cur.rowcount > 0


def save_evaluation_run(summary: EvaluationRunSummary) -> None:
    payload = summary.model_dump_json()
    with _LOCK, get_connection() as conn:
        conn.execute(
            """
            INSERT INTO evaluation_runs (
                id, mode, scenarios_tested, root_cause_accuracy, file_identification_accuracy,
                retrieval_relevance, citation_validity, unsupported_claim_rate, payload_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                summary.id,
                summary.mode,
                summary.scenarios_tested,
                summary.root_cause_accuracy,
                summary.file_identification_accuracy,
                summary.retrieval_relevance,
                summary.citation_validity,
                summary.unsupported_claim_rate,
                payload,
                summary.created_at,
            ),
        )
        conn.commit()


def list_evaluation_runs(limit: int = 20) -> List[EvaluationRunSummary]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT payload_json FROM evaluation_runs ORDER BY created_at DESC LIMIT ?",
            (max(1, min(limit, 100)),),
        ).fetchall()
    return [EvaluationRunSummary.model_validate_json(r["payload_json"]) for r in rows]


def get_latest_evaluation_run() -> Optional[EvaluationRunSummary]:
    runs = list_evaluation_runs(limit=1)
    return runs[0] if runs else None
