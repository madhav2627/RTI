"""SQLite database access layer with WAL hardening, owner isolation, and version snapshots."""

from __future__ import annotations

from services.impact import trace_changes

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"


def is_postgres(path):
    return path.startswith(("postgresql://", "postgres://"))


def utc_now_iso() -> str:
    """Return current UTC timestamp formatted in ISO-8601."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _ensure_parent_dir(db_path: str) -> None:
    if db_path and db_path != ":memory:":
        Path(db_path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)


def get_connection(db_path: str) -> sqlite3.Connection:
    """Open a hardened SQLite connection with Row factory, WAL mode, busy timeout, and FKs."""
    if is_postgres(db_path):
        from database.postgres import PostgresConnection
        return PostgresConnection(db_path)
    _ensure_parent_dir(db_path)
    conn = sqlite3.connect(db_path, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 15000;")
    if db_path != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA synchronous = NORMAL;")
    return conn


def init_db(db_path: str) -> None:
    """Initialize SQLite tables and safely migrate missing columns on existing databases."""
    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
    conn = get_connection(db_path)
    try:
        if is_postgres(db_path):
            conn.initialize(schema_sql)
            return
        conn.executescript(schema_sql)
        # SQLite requires rebuilding the table to extend its CHECK constraint.
        # Keep primary keys intact so questions and deliveries retain their links.
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.execute("BEGIN IMMEDIATE")
        ddl = conn.execute("SELECT sql FROM sqlite_master WHERE name='requirements'").fetchone()[0]
        if "'Rejected'" not in ddl:
            columns = ", ".join(row["name"] for row in conn.execute("PRAGMA table_info(requirements)"))
            definition = schema_sql.split("CREATE TABLE IF NOT EXISTS requirements (", 1)[1].split(";", 1)[0]
            conn.execute("CREATE TABLE requirements_next (" + definition)
            conn.execute(f"INSERT INTO requirements_next ({columns}) SELECT {columns} FROM requirements")
            conn.execute("DROP TABLE requirements")
            conn.execute("ALTER TABLE requirements_next RENAME TO requirements")
            conn.execute("CREATE INDEX idx_requirements_analysis ON requirements (analysis_id, sort_order)")
        fields = {row["name"] for row in conn.execute("PRAGMA table_info(clarification_questions)")}
        for field in ("response_date", "recorded_by"):
            if field not in fields:
                conn.execute(f"ALTER TABLE clarification_questions ADD COLUMN {field} TEXT NOT NULL DEFAULT ''")
        if conn.execute("PRAGMA foreign_key_check").fetchone():
            raise sqlite3.IntegrityError("Migration would leave broken project links")
        columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(analyses)").fetchall()
        }
        if "owner_token" not in columns:
            conn.execute("ALTER TABLE analyses ADD COLUMN owner_token TEXT;")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_analyses_owner ON analyses (owner_token, updated_at DESC);"
        )
        conn.commit()
    finally:
        conn.close()


def check_db_health(db_path: str) -> bool:
    """Run a trivial SELECT 1 query to verify SQLite responsiveness."""
    conn = None
    try:
        conn = get_connection(db_path)
        row = conn.execute("SELECT 1 AS ok").fetchone()
        return bool(row and row["ok"] == 1)
    except Exception:
        return False
    finally:
        if conn is not None:
            conn.close()


def _safe_json_loads(raw: Any, fallback: Any) -> Any:
    if isinstance(raw, (list, dict)):
        return raw
    if not raw or not isinstance(raw, str):
        return fallback
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return fallback


def _serialize_analysis_snapshot(analysis: Dict[str, Any]) -> Dict[str, Any]:
    """Build a clean JSON-serializable snapshot of the analysis state for version history."""
    return {
        "project_name": analysis["project_name"],
        "project_summary": analysis["project_summary"],
        "original_request": analysis["original_request"],
        "conflict_notes": analysis["conflict_notes"],
        "version_number": analysis["current_version"],
        "requirements": [
            {
                "requirement_code": r["requirement_code"],
                "title": r["title"],
                "description": r["description"],
                "classification": r["classification"],
                "source_quote": r["source_quote"],
                "quote_verified": bool(r["quote_verified"]),
                "quote_status": r["quote_status"],
                "possible_interpretations": r["possible_interpretations"],
                "conflict_flag": bool(r["conflict_flag"]),
                "clarification_status": r["clarification_status"],
                "approval_status": r["approval_status"],
                "approver_name": r["approver_name"],
                "decision_date": r["decision_date"],
                "approval_notes": r["approval_notes"],
            }
            for r in analysis["requirements"]
        ],
        "deliverables": [
            {
                "requirement_code": d["requirement_code"],
                "description": d["description"],
                "completed": bool(d["completed"]),
                "status": d["status"],
                "dependency_note": d["dependency_note"],
            }
            for d in analysis["deliverables"]
        ],
        "clarification_questions": [
            {
                "requirement_code": q["requirement_code"],
                "priority": q["priority"],
                "question": q["question"],
                "reason": q["reason"],
                "response": q["response"],
                "response_date": q["response_date"],
                "recorded_by": q["recorded_by"],
                "status": q["status"],
            }
            for q in analysis["clarification_questions"]
        ],
    }


def _hydrate_analysis(conn: sqlite3.Connection, row: sqlite3.Row) -> Dict[str, Any]:
    analysis_id = row["id"]

    req_rows = conn.execute(
        """
        SELECT * FROM requirements
        WHERE analysis_id = ?
        ORDER BY sort_order ASC, id ASC
        """,
        (analysis_id,),
    ).fetchall()

    del_rows = conn.execute(
        """
        SELECT * FROM deliverables
        WHERE analysis_id = ?
        ORDER BY sort_order ASC, id ASC
        """,
        (analysis_id,),
    ).fetchall()

    q_rows = conn.execute(
        """
        SELECT * FROM clarification_questions
        WHERE analysis_id = ?
        ORDER BY sort_order ASC, id ASC
        """,
        (analysis_id,),
    ).fetchall()

    ver_count_row = conn.execute(
        "SELECT COUNT(*) AS cnt FROM analysis_versions WHERE analysis_id = ?",
        (analysis_id,),
    ).fetchone()

    requirements = []
    for r in req_rows:
        requirements.append(
            {
                "id": r["id"],
                "analysis_id": r["analysis_id"],
                "requirement_code": r["requirement_code"],
                "title": r["title"],
                "description": r["description"],
                "classification": r["classification"],
                "source_quote": r["source_quote"],
                "quote_verified": bool(r["quote_verified"]),
                "quote_status": r["quote_status"],
                "source_start": r["source_start"],
                "source_end": r["source_end"],
                "possible_interpretations": _safe_json_loads(r["possible_interpretations"], []),
                "conflict_flag": bool(r["conflict_flag"]),
                "clarification_status": r["clarification_status"],
                "approval_status": r["approval_status"],
                "approver_name": r["approver_name"],
                "decision_date": r["decision_date"],
                "approval_notes": r["approval_notes"],
                "sort_order": r["sort_order"],
            }
        )

    deliverables = []
    for d in del_rows:
        deliverables.append(
            {
                "id": d["id"],
                "analysis_id": d["analysis_id"],
                "requirement_id": d["requirement_id"],
                "requirement_code": d["requirement_code"],
                "description": d["description"],
                "completed": bool(d["completed"]),
                "status": d["status"],
                "dependency_note": d["dependency_note"],
                "sort_order": d["sort_order"],
            }
        )

    questions = []
    for q in q_rows:
        questions.append(
            {
                "id": q["id"],
                "analysis_id": q["analysis_id"],
                "requirement_id": q["requirement_id"],
                "requirement_code": q["requirement_code"],
                "priority": q["priority"],
                "question": q["question"],
                "reason": q["reason"],
                "response": q["response"],
                "response_date": q["response_date"],
                "recorded_by": q["recorded_by"],
                "status": q["status"],
                "sort_order": q["sort_order"],
            }
        )

    counts = {
        "total": len(requirements),
        "confirmed": sum(1 for r in requirements if r["classification"] == "CONFIRMED"),
        "unclear": sum(1 for r in requirements if r["classification"] == "UNCLEAR"),
        "missing": sum(1 for r in requirements if r["classification"] == "MISSING"),
        "approved": sum(1 for r in requirements if r["approval_status"] == "Approved"),
        "deliverables_total": len(deliverables),
        "deliverables_completed": sum(1 for d in deliverables if d["completed"]),
        "questions_total": len(questions),
        "questions_answered": sum(1 for q in questions if q["response"].strip()),
        "conflicts": sum(1 for r in requirements if r["conflict_flag"]),
    }

    return {
        "id": row["id"],
        "project_name": row["project_name"],
        "original_request": row["original_request"],
        "project_summary": row["project_summary"],
        "conflict_notes": _safe_json_loads(row["conflict_notes"], []),
        "model_used": row["model_used"],
        "result_json": _safe_json_loads(row["result_json"], {}),
        "current_version": row["current_version"],
        "version_count": int(ver_count_row["cnt"]) if ver_count_row else 1,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "requirements": requirements,
        "deliverables": deliverables,
        "clarification_questions": questions,
        "counts": counts,
    }


def create_analysis(
    db_path: str,
    payload: Dict[str, Any],
    owner_token: str,
    *, connection=None,
) -> Dict[str, Any]:
    """Persist a new validated analysis in one atomic transaction with owner isolation."""
    if not owner_token or not owner_token.strip():
        raise ValueError("owner_token is required to create an analysis.")

    now = utc_now_iso()
    conn = connection or get_connection(db_path)
    try:
        cur = conn.execute(
            """
            INSERT INTO analyses (
                owner_token, project_name, original_request, project_summary,
                conflict_notes, model_used, result_json, current_version,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?) RETURNING id
            """,
            (
                owner_token.strip(),
                payload["project_name"],
                payload["original_request"],
                payload.get("project_summary", ""),
                json.dumps(payload.get("conflict_notes", []), ensure_ascii=False),
                payload.get("model_used", ""),
                json.dumps(payload.get("raw_validated_json", {}), ensure_ascii=False),
                now,
                now,
            ),
        )
        analysis_id = int(cur.fetchone()["id"])

        code_to_id: Dict[str, int] = {}
        for idx, req in enumerate(payload.get("requirements", [])):
            req_cur = conn.execute(
                """
                INSERT INTO requirements (
                    analysis_id, requirement_code, title, description, classification,
                    source_quote, quote_verified, quote_status, source_start, source_end,
                    possible_interpretations, conflict_flag, clarification_status,
                    approval_status, approver_name, approval_notes, sort_order
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id
                """,
                (
                    analysis_id,
                    req["requirement_code"],
                    req["title"],
                    req["description"],
                    req["classification"],
                    req.get("source_quote", ""),
                    1 if req.get("quote_verified") else 0,
                    req.get("quote_status", "none"),
                    req.get("source_start"),
                    req.get("source_end"),
                    json.dumps(req.get("possible_interpretations", []), ensure_ascii=False),
                    1 if req.get("conflict_flag") else 0,
                    req.get("clarification_status", "Pending Clarification"),
                    req.get("approval_status", "Pending Review"),
                    req.get("approver_name", ""),
                    req.get("approval_notes", ""),
                    idx,
                ),
            )
            code_to_id[req["requirement_code"]] = int(req_cur.fetchone()["id"])

        for idx, item in enumerate(payload.get("deliverables", [])):
            req_code = item.get("requirement_code", "")
            req_id = code_to_id.get(req_code)
            conn.execute(
                """
                INSERT INTO deliverables (
                    analysis_id, requirement_id, requirement_code, description,
                    completed, status, dependency_note, sort_order
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    analysis_id,
                    req_id,
                    req_code if req_id else "",
                    item["description"],
                    1 if item.get("completed") else 0,
                    item.get("status", "Confirmed Scope"),
                    item.get("dependency_note", ""),
                    idx,
                ),
            )

        for idx, q in enumerate(payload.get("clarification_questions", [])):
            req_code = q.get("requirement_code", "")
            req_id = code_to_id.get(req_code)
            conn.execute(
                """
                INSERT INTO clarification_questions (
                    analysis_id, requirement_id, requirement_code, priority,
                    question, reason, response, status, sort_order
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    analysis_id,
                    req_id,
                    req_code if req_id else "",
                    q.get("priority", "Medium"),
                    q["question"],
                    q.get("reason", ""),
                    q.get("response", ""),
                    q.get("status", "Open"),
                    idx,
                ),
            )

        row = conn.execute(
            "SELECT * FROM analyses WHERE id = ? AND owner_token = ?",
            (analysis_id, owner_token.strip()),
        ).fetchone()
        hydrated = _hydrate_analysis(conn, row)

        snapshot = _serialize_analysis_snapshot(hydrated)
        change_note = (
            "Loaded pre-generated sample brief (pending human review)"
            if payload.get("model_used") == "sample-data"
            else "Created manual brief" if payload.get("model_used") == "manual"
            else "Initial AI-assisted extraction (pending human review)"
        )
        conn.execute(
            """
            INSERT INTO analysis_versions (
                analysis_id, version_number, snapshot_json, change_summary, created_at
            ) VALUES (?, 1, ?, ?, ?)
            """,
            (
                analysis_id,
                json.dumps(snapshot, ensure_ascii=False),
                change_note,
                now,
            ),
        )
        hydrated["version_count"] = 1
        if connection is None:
            conn.commit()
        return hydrated
    except Exception:
        conn.rollback()
        raise
    finally:
        if connection is None:
            conn.close()


def get_analysis(
    db_path: str,
    analysis_id: int,
    owner_token: Optional[str],
) -> Optional[Dict[str, Any]]:
    """Fetch a complete analysis record owned by owner_token, or None if not found/unauthorized."""
    if not owner_token:
        return None
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            "SELECT * FROM analyses WHERE id = ? AND owner_token IS NOT NULL AND owner_token = ?",
            (analysis_id, owner_token),
        ).fetchone()
        if row is None:
            return None
        return _hydrate_analysis(conn, row)
    finally:
        conn.close()


def list_analyses(
    db_path: str,
    owner_token: Optional[str],
    limit: int = 50,
) -> List[Dict[str, Any]]:
    """List saved analyses belonging to owner_token, newest updated first."""
    if not owner_token:
        return []
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT
                a.id, a.project_name, a.original_request, a.project_summary,
                a.current_version, a.created_at, a.updated_at, a.model_used,
                SUM(CASE WHEN r.classification = 'CONFIRMED' THEN 1 ELSE 0 END) AS confirmed_count,
                SUM(CASE WHEN r.classification = 'UNCLEAR' THEN 1 ELSE 0 END) AS unclear_count,
                SUM(CASE WHEN r.classification = 'MISSING' THEN 1 ELSE 0 END) AS missing_count,
                COUNT(r.id) AS total_requirements
            FROM analyses a
            LEFT JOIN requirements r ON r.analysis_id = a.id
            WHERE a.owner_token IS NOT NULL AND a.owner_token = ?
            GROUP BY a.id
            ORDER BY a.updated_at DESC, a.id DESC
            LIMIT ?
            """,
            (owner_token, limit),
        ).fetchall()
        results = []
        for r in rows:
            snippet = r["original_request"][:160].strip()
            if len(r["original_request"]) > 160:
                snippet += "…"
            results.append(
                {
                    "id": r["id"],
                    "project_name": r["project_name"],
                    "request_snippet": snippet,
                    "project_summary": r["project_summary"],
                    "current_version": r["current_version"],
                    "created_at": r["created_at"],
                    "updated_at": r["updated_at"],
                    "model_used": r["model_used"],
                    "confirmed_count": int(r["confirmed_count"] or 0),
                    "unclear_count": int(r["unclear_count"] or 0),
                    "missing_count": int(r["missing_count"] or 0),
                    "total_requirements": int(r["total_requirements"] or 0),
                }
            )
        return results
    finally:
        conn.close()


class StaleVersion(Exception):
    pass


def save_analysis_edits(
    db_path: str,
    analysis_id: int,
    updates: Dict[str, Any],
    owner_token: Optional[str],
    *, connection=None, actor="Owner",
) -> Optional[Dict[str, Any]]:
    """Save user edits atomically without calling Gemini, preserving a new version snapshot."""
    if not owner_token:
        return None
    now = utc_now_iso()
    conn = connection or get_connection(db_path)
    try:
        if not connection:
            conn.execute("BEGIN IMMEDIATE")
        existing_row = conn.execute(
            "SELECT * FROM analyses WHERE id = ? AND owner_token IS NOT NULL AND owner_token = ?"
            + (" FOR UPDATE" if is_postgres(db_path) else ""),
            (analysis_id, owner_token),
        ).fetchone()
        if existing_row is None:
            return None

        existing = _hydrate_analysis(conn, existing_row)
        if updates.get("base_version", existing["current_version"]) != existing["current_version"]:
            raise StaleVersion
        impact = []
        changed_codes = set()
        existing_req_by_id = {r["id"]: r for r in existing["requirements"]}
        code_to_id = {r["requirement_code"]: r["id"] for r in existing["requirements"]}

        next_version = int(existing["current_version"]) + 1
        project_name = updates.get("project_name", existing["project_name"])
        project_summary = updates.get("project_summary", existing["project_summary"])
        conflict_notes = updates.get("conflict_notes", existing["conflict_notes"])
        change_summary = (updates.get("change_summary") or "").strip() or "Manual review and brief update"

        updated_reqs = updates.get("requirements")
        if isinstance(updated_reqs, list):
            for idx, req_in in enumerate(updated_reqs):
                req_id = req_in.get("id")
                if req_id and int(req_id) in existing_req_by_id:
                    target = existing_req_by_id[int(req_id)]
                    code = target["requirement_code"]
                    changed = any(req_in.get(k, target[k]) != target[k] for k in
                                  ("title", "description", "classification", "possible_interpretations"))
                    if changed or (target["approval_status"] == "Rejected") != (req_in["approval_status"] == "Rejected"):
                        changed_codes.add(code)
                    if changed and target["approval_status"] == req_in["approval_status"] == "Approved":
                        req_in.update(approval_status="Pending Review", approver_name="", approval_notes="")
                        impact.append(f"{code} needs fresh approval.")
                    if target["approval_status"] in ("Approved", "Rejected") and target["approval_status"] != req_in["approval_status"]:
                        for field in ("approver_name", "approval_notes"):
                            if req_in.get(field) == target[field]:
                                req_in[field] = ""
                    decision_date = ""
                    if req_in["approval_status"] in ("Approved", "Rejected"):
                        same = all(req_in.get(k, "") == target[k] for k in ("approval_status", "approver_name", "approval_notes"))
                        decision_date = target["decision_date"] if same else now
                    conn.execute(
                        """
                        UPDATE requirements
                        SET title = ?,
                            description = ?,
                            classification = ?,
                            possible_interpretations = ?,
                            clarification_status = ?,
                            approval_status = ?,
                            approver_name = ?,
                            approval_notes = ?, decision_date = ?,
                            sort_order = ?
                        WHERE id = ? AND analysis_id = ?
                        """,
                        (
                            req_in["title"],
                            req_in["description"],
                            req_in["classification"],
                            json.dumps(
                                req_in.get("possible_interpretations", target["possible_interpretations"]),
                                ensure_ascii=False,
                            ),
                            req_in["clarification_status"],
                            req_in["approval_status"],
                            req_in.get("approver_name", ""),
                            req_in.get("approval_notes", ""),
                            decision_date, idx,
                            int(req_id),
                            analysis_id,
                        ),
                    )
                elif req_in.get("is_new"):
                    new_code = req_in["requirement_code"]
                    changed_codes.add(new_code)
                    cur = conn.execute(
                        """
                        INSERT INTO requirements (
                            analysis_id, requirement_code, title, description, classification,
                            source_quote, quote_verified, quote_status, source_start, source_end,
                            possible_interpretations, conflict_flag, clarification_status,
                            approval_status, approver_name, approval_notes, sort_order
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id
                        """,
                        (
                            analysis_id,
                            new_code,
                            req_in["title"],
                            req_in["description"],
                            req_in["classification"],
                            req_in.get("source_quote", ""),
                            1 if req_in.get("quote_verified") else 0,
                            req_in.get("quote_status", "none"),
                            req_in.get("source_start"),
                            req_in.get("source_end"),
                            json.dumps(req_in.get("possible_interpretations", []), ensure_ascii=False),
                            1 if req_in.get("conflict_flag") else 0,
                            req_in.get("clarification_status", "Pending Clarification"),
                            req_in.get("approval_status", "Pending Review"),
                            req_in.get("approver_name", ""),
                            req_in.get("approval_notes", ""),
                            idx,
                        ),
                    )
                    code_to_id[new_code] = int(cur.fetchone()["id"])
                    if req_in.get("approval_status") in ("Approved", "Rejected"):
                        conn.execute("UPDATE requirements SET decision_date = ? WHERE id = ?", (now, code_to_id[new_code]))

        updated_deliverables = updates.get("deliverables")
        if isinstance(updated_deliverables, list):
            conn.execute("DELETE FROM deliverables WHERE analysis_id = ?", (analysis_id,))
            for idx, d_in in enumerate(updated_deliverables):
                req_code = (d_in.get("requirement_code") or "").strip().upper()
                req_id = code_to_id.get(req_code)
                conn.execute(
                    """
                    INSERT INTO deliverables (
                        analysis_id, requirement_id, requirement_code, description,
                        completed, status, dependency_note, sort_order
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        analysis_id,
                        req_id,
                        req_code if req_id else "",
                        d_in["description"],
                        1 if d_in.get("completed") else 0,
                        d_in.get("status", "Confirmed Scope"),
                        d_in.get("dependency_note", ""),
                        idx,
                    ),
                )

        updated_questions = updates.get("clarification_questions")
        if isinstance(updated_questions, list):
            conn.execute("DELETE FROM clarification_questions WHERE analysis_id = ?", (analysis_id,))
            previous = {q["id"]: q for q in existing["clarification_questions"]}
            for idx, q_in in enumerate(updated_questions):
                old = previous.get(q_in.get("id"), {})
                response = q_in.get("response", "")
                unchanged = response and response == old.get("response")
                date = old["response_date"] if unchanged else now if response else ""
                recorder = q_in.get("recorded_by") or (old.get("recorded_by") if unchanged else "")
                if response and not unchanged and not recorder:
                    recorder = "Unnamed reviewer"
                req_code = (q_in.get("requirement_code") or "").strip().upper()
                req_id = code_to_id.get(req_code)
                conn.execute(
                    """
                    INSERT INTO clarification_questions (
                        analysis_id, requirement_id, requirement_code, priority,
                        question, reason, response, status, sort_order, response_date, recorded_by
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        analysis_id,
                        req_id,
                        req_code if req_id else "",
                        q_in.get("priority", "Medium"),
                        q_in["question"],
                        q_in.get("reason", ""),
                        q_in.get("response", ""),
                        q_in.get("status", "Open"),
                        idx, date, recorder if response else "",
                    ),
                )

        conn.execute(
            """
            UPDATE analyses
            SET project_name = ?,
                project_summary = ?,
                conflict_notes = ?,
                current_version = ?,
                updated_at = ?
            WHERE id = ? AND owner_token = ?
            """,
            (
                project_name,
                project_summary,
                json.dumps(conflict_notes, ensure_ascii=False),
                next_version,
                now,
                analysis_id,
                owner_token,
            ),
        )

        updated_row = conn.execute(
            "SELECT * FROM analyses WHERE id = ? AND owner_token = ?",
            (analysis_id, owner_token),
        ).fetchone()
        hydrated = _hydrate_analysis(conn, updated_row)

        linked = changed_codes.intersection(d["requirement_code"] for d in hydrated["deliverables"])
        if linked:
            impact.append("Review linked deliverables for " + ", ".join(sorted(linked)) + ".")
        impact.extend(trace_changes(existing, hydrated, changed_codes))
        decisions = []
        for req in hydrated["requirements"]:
            old = existing_req_by_id.get(req["id"], {})
            if req["approval_status"] != old.get("approval_status"):
                decisions.append(req["requirement_code"] + " " + req["approval_status"])
        detail = " · ".join([f"v{next_version}", change_summary, *decisions, *sorted(changed_codes)])
        conn.execute("INSERT INTO activity(project,actor,detail,stamp) VALUES(?,?,?,?)",
                     (analysis_id, actor, detail, now))
        hydrated["impact"] = impact
        snapshot = _serialize_analysis_snapshot(hydrated)
        snapshot["impact"] = impact
        snapshot["changed_codes"] = sorted(changed_codes)
        snapshot["edited_by"] = updates.get("edited_by", "")
        snapshot["change_source"] = updates.get("change_source", "")
        conn.execute(
            "UPDATE analyses SET result_json = ? WHERE id = ? AND owner_token = ?",
            (json.dumps(snapshot, ensure_ascii=False), analysis_id, owner_token),
        )
        hydrated["result_json"] = snapshot

        conn.execute(
            """
            INSERT INTO analysis_versions (
                analysis_id, version_number, snapshot_json, change_summary, created_at
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (
                analysis_id,
                next_version,
                json.dumps(snapshot, ensure_ascii=False),
                change_summary,
                now,
            ),
        )
        hydrated["version_count"] += 1
        if not connection:
            conn.commit()
        return hydrated
    except Exception:
        conn.rollback()
        raise
    finally:
        if not connection:
            conn.close()


def toggle_deliverable(
    db_path: str,
    analysis_id: int,
    deliverable_id: int,
    completed: bool,
    owner_token: Optional[str],
    status: Optional[str] = None,
    base_version: Optional[int] = None,
) -> Optional[Dict[str, Any]]:
    """Update a deliverable atomically and create a revision only when it changes."""
    if not owner_token:
        return None
    now = utc_now_iso()
    conn = get_connection(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        lock = " FOR UPDATE" if is_postgres(db_path) else ""
        owner_row = conn.execute(
            "SELECT * FROM analyses WHERE id = ? AND owner_token IS NOT NULL AND owner_token = ?" + lock,
            (analysis_id, owner_token),
        ).fetchone()
        if owner_row is None:
            return None
        if base_version is not None and base_version != owner_row["current_version"]:
            raise StaleVersion
        row = conn.execute("SELECT * FROM deliverables WHERE id=? AND analysis_id=?",
                           (deliverable_id, analysis_id)).fetchone()
        if row is None:
            return None
        next_status = status if status else row["status"]
        changed = bool(row["completed"]) != completed or row["status"] != next_status
        version = owner_row["current_version"]
        if changed:
            version += 1
            conn.execute("UPDATE deliverables SET completed=?,status=? WHERE id=? AND analysis_id=?",
                         (int(completed), next_status, deliverable_id, analysis_id))
            conn.execute("UPDATE analyses SET updated_at=?,current_version=? WHERE id=? AND owner_token=?",
                         (now, version, analysis_id, owner_token))
            saved_row = conn.execute("SELECT * FROM analyses WHERE id=? AND owner_token=?",
                                     (analysis_id, owner_token)).fetchone()
            hydrated = _hydrate_analysis(conn, saved_row)
            snapshot = _serialize_analysis_snapshot(hydrated)
            # Preserve scope-impact history; a completion checkbox is not a scope change.
            metadata = hydrated.get("result_json", {})
            snapshot["impact"] = metadata.get("impact", [])
            snapshot["changed_codes"] = metadata.get("changed_codes", [])
            summary = f"Deliverable {'completed' if completed else 'reopened'}: {row['description']}"
            conn.execute("""INSERT INTO analysis_versions
                            (analysis_id,version_number,snapshot_json,change_summary,created_at)
                            VALUES(?,?,?,?,?)""",
                         (analysis_id, version, json.dumps(snapshot, ensure_ascii=False), summary, now))
            conn.execute("INSERT INTO activity(project,actor,detail,stamp) VALUES(?,?,?,?)",
                         (analysis_id, "Owner", f"v{version} · {summary}", now))
        updated = conn.execute("SELECT * FROM deliverables WHERE id=? AND analysis_id=?",
                               (deliverable_id, analysis_id)).fetchone()
        conn.commit()
        return {"id": updated["id"], "analysis_id": updated["analysis_id"],
                "requirement_code": updated["requirement_code"], "description": updated["description"],
                "completed": bool(updated["completed"]), "status": updated["status"],
                "dependency_note": updated["dependency_note"], "current_version": version}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_version_history(
    db_path: str,
    analysis_id: int,
    owner_token: Optional[str],
) -> List[Dict[str, Any]]:
    """Retrieve all saved version snapshots for an analysis owned by owner_token."""
    if not owner_token:
        return []
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT v.id, v.analysis_id, v.version_number, v.snapshot_json,
                   v.change_summary, v.created_at
            FROM analysis_versions v
            INNER JOIN analyses a ON a.id = v.analysis_id
            WHERE v.analysis_id = ? AND a.owner_token IS NOT NULL AND a.owner_token = ?
            ORDER BY v.version_number DESC
            """,
            (analysis_id, owner_token),
        ).fetchall()
        history = []
        for r in rows:
            history.append(
                {
                    "id": r["id"],
                    "analysis_id": r["analysis_id"],
                    "version_number": r["version_number"],
                    "snapshot": _safe_json_loads(r["snapshot_json"], {}),
                    "change_summary": r["change_summary"],
                    "created_at": r["created_at"],
                }
            )
        return history
    finally:
        conn.close()


def delete_analysis(
    db_path: str,
    analysis_id: int,
    owner_token: Optional[str],
) -> bool:
    """Delete an analysis owned by owner_token and all cascading child records."""
    if not owner_token:
        return False
    conn = get_connection(db_path)
    try:
        cur = conn.execute(
            "DELETE FROM analyses WHERE id = ? AND owner_token IS NOT NULL AND owner_token = ?",
            (analysis_id, owner_token),
        )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()
