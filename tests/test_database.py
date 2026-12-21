"""Tests for SQLite persistence, WAL hardening, legacy migration, owner isolation, and snapshots."""

import sqlite3

from database.db import (
    check_db_health,
    create_analysis,
    delete_analysis,
    get_analysis,
    get_connection,
    get_version_history,
    init_db,
    list_analyses,
    save_analysis_edits,
    toggle_deliverable,
)

OWNER_A = "owner-a-token-0123456789abcdef"
OWNER_B = "owner-b-token-fedcba9876543210"


def _sample_payload():
    return {
        "project_name": "Online Bookstore",
        "original_request": (
            "Create an online bookstore. Users can register, log in, browse books, "
            "search by title, add books to the cart, pay using UPI and receive email "
            "order confirmation. Admins can add, edit and remove books."
        ),
        "project_summary": "An online bookstore with user accounts, cart, UPI payment, email confirmation, and admin book management.",
        "conflict_notes": [],
        "model_used": "gemini-3.8-flash",
        "raw_validated_json": {"ok": True},
        "requirements": [
            {
                "requirement_code": "REQ-001",
                "title": "UPI Payment",
                "description": "Users can pay using UPI.",
                "classification": "CONFIRMED",
                "source_quote": "pay using UPI",
                "quote_verified": True,
                "quote_status": "verified",
                "source_start": 108,
                "source_end": 121,
                "possible_interpretations": [],
                "conflict_flag": False,
                "clarification_status": "Not Required",
                "approval_status": "Pending Review",
            },
            {
                "requirement_code": "REQ-002",
                "title": "Shipping & Fulfillment Rules",
                "description": "Shipping charges, delivery timelines, and return policy are not specified.",
                "classification": "MISSING",
                "source_quote": "",
                "quote_verified": False,
                "quote_status": "none",
                "source_start": None,
                "source_end": None,
                "possible_interpretations": [],
                "conflict_flag": False,
                "clarification_status": "Pending Clarification",
                "approval_status": "Needs Clarification",
            },
        ],
        "deliverables": [
            {
                "requirement_code": "REQ-001",
                "description": "UPI checkout integration",
                "completed": False,
                "status": "Confirmed Scope",
                "dependency_note": "",
            },
            {
                "requirement_code": "REQ-002",
                "description": "Shipping fee rules configuration",
                "completed": False,
                "status": "Blocked by Missing Decision",
                "dependency_note": "Waiting on shipping policy",
            },
        ],
        "clarification_questions": [
            {
                "requirement_code": "REQ-002",
                "priority": "Medium",
                "question": "Will shipping charges be flat-rate, weight-based, or free?",
                "reason": "Required to finalize checkout totals.",
                "response": "",
                "status": "Open",
            }
        ],
    }


def test_create_retrieve_list_and_version_snapshots(tmp_path):
    db_path = str(tmp_path / "test.db")
    init_db(db_path)

    created = create_analysis(db_path, _sample_payload(), owner_token=OWNER_A)
    aid = created["id"]
    assert created["current_version"] == 1
    assert created["version_count"] == 1
    assert created["counts"]["confirmed"] == 1
    assert created["counts"]["missing"] == 1

    # Reopen saved record (owner matches)
    loaded = get_analysis(db_path, aid, owner_token=OWNER_A)
    assert loaded is not None
    assert loaded["project_name"] == "Online Bookstore"
    assert len(loaded["requirements"]) == 2
    assert len(loaded["deliverables"]) == 2
    assert len(loaded["clarification_questions"]) == 1

    # Different owner cannot see it
    assert get_analysis(db_path, aid, owner_token=OWNER_B) is None
    assert list_analyses(db_path, owner_token=OWNER_B) == []

    # List analyses for owner A
    items = list_analyses(db_path, owner_token=OWNER_A)
    assert len(items) == 1
    assert items[0]["confirmed_count"] == 1
    assert items[0]["missing_count"] == 1

    # Save manual edit -> should preserve v1 and create v2
    updated = save_analysis_edits(
        db_path,
        aid,
        {
            "project_name": "BookVerse Store",
            "project_summary": "Updated summary after client call.",
            "change_summary": "Recorded client shipping response",
            "requirements": [
                {
                    "id": loaded["requirements"][0]["id"],
                    "title": "UPI Payment",
                    "description": "Users can pay using UPI (Razorpay or PhonePe TBD).",
                    "classification": "CONFIRMED",
                    "clarification_status": "Not Required",
                    "approval_status": "Approved",
                    "approver_name": "Client",
                },
                {
                    "id": loaded["requirements"][1]["id"],
                    "title": "Shipping & Fulfillment Rules",
                    "description": "Flat ₹50 shipping below ₹500.",
                    "classification": "MISSING",
                    "clarification_status": "Clarified",
                    "approval_status": "Ready for Approval",
                },
            ],
            "clarification_questions": [
                {
                    "requirement_code": "REQ-002",
                    "priority": "Medium",
                    "question": "Will shipping charges be flat-rate, weight-based, or free?",
                    "reason": "Required to finalize checkout totals.",
                    "response": "Flat Rs 50 below Rs 500.",
                    "status": "Answered",
                }
            ],
        },
        owner_token=OWNER_A,
    )
    assert updated is not None
    assert updated["current_version"] == 2
    assert updated["version_count"] == 2
    assert updated["counts"]["approved"] == 1
    # Verify original customer quote wasn't lost or overwritten
    assert updated["requirements"][0]["source_quote"] == "pay using UPI"
    assert updated["requirements"][0]["quote_verified"] is True

    history = get_version_history(db_path, aid, owner_token=OWNER_A)
    assert [v["version_number"] for v in history] == [2, 1]
    assert history[1]["snapshot"]["project_name"] == "Online Bookstore"
    assert history[0]["snapshot"]["project_name"] == "BookVerse Store"
    assert history[0]["change_summary"] == "Recorded client shipping response"
    assert get_version_history(db_path, aid, owner_token=OWNER_B) == []


def test_deliverable_toggle_and_cascade_delete(tmp_path):
    db_path = str(tmp_path / "test_del.db")
    init_db(db_path)

    created = create_analysis(db_path, _sample_payload(), owner_token=OWNER_A)
    aid = created["id"]
    did = created["deliverables"][0]["id"]

    # Wrong owner cannot toggle or delete
    assert toggle_deliverable(db_path, aid, did, completed=True, owner_token=OWNER_B, status="Completed") is None
    assert delete_analysis(db_path, aid, owner_token=OWNER_B) is False

    toggled = toggle_deliverable(db_path, aid, did, completed=True, owner_token=OWNER_A, status="Completed")
    assert toggled is not None
    assert toggled["completed"] is True
    assert toggled["status"] == "Completed"

    reloaded = get_analysis(db_path, aid, owner_token=OWNER_A)
    assert reloaded["counts"]["deliverables_completed"] == 1

    assert delete_analysis(db_path, aid, owner_token=OWNER_A) is True
    assert get_analysis(db_path, aid, owner_token=OWNER_A) is None
    assert get_version_history(db_path, aid, owner_token=OWNER_A) == []
    assert delete_analysis(db_path, aid, owner_token=OWNER_A) is False


def test_legacy_migration_adds_owner_token_and_hides_null_rows(tmp_path):
    db_path = str(tmp_path / "legacy.db")
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE analyses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_name TEXT NOT NULL,
            original_request TEXT NOT NULL,
            project_summary TEXT NOT NULL DEFAULT '',
            conflict_notes_json TEXT NOT NULL DEFAULT '[]',
            raw_validated_json TEXT NOT NULL DEFAULT '{}',
            model_used TEXT NOT NULL DEFAULT '',
            current_version INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """
    )
    conn.execute(
        "INSERT INTO analyses (project_name, original_request, created_at, updated_at) VALUES (?, ?, ?, ?)",
        ("Legacy Brief", "Old pre-migration request text.", "2026-12-01 00:00:00 UTC", "2026-12-01 00:00:00 UTC"),
    )
    conn.commit()
    conn.close()

    init_db(db_path)

    # Column added and legacy row remains NULL and invisible to all callers
    check = get_connection(db_path)
    try:
        cols = {row["name"] for row in check.execute("PRAGMA table_info(analyses)").fetchall()}
        assert "owner_token" in cols
        legacy_row = check.execute("SELECT id, owner_token FROM analyses WHERE project_name = 'Legacy Brief'").fetchone()
        assert legacy_row is not None
        assert legacy_row["owner_token"] is None
        legacy_id = legacy_row["id"]

        journal_mode = check.execute("PRAGMA journal_mode;").fetchone()[0]
        assert str(journal_mode).lower() == "wal"
    finally:
        check.close()

    assert get_analysis(db_path, legacy_id, owner_token=OWNER_A) is None
    assert get_analysis(db_path, legacy_id, owner_token=None) is None
    assert list_analyses(db_path, owner_token=OWNER_A) == []
    assert delete_analysis(db_path, legacy_id, owner_token=OWNER_A) is False
    assert check_db_health(db_path) is True


def test_upgrade_preserves_old_requirement_links(tmp_path):
    from database.db import SCHEMA_PATH
    db = str(tmp_path / "previous.db")
    schema = SCHEMA_PATH.read_text(encoding="utf8").replace(", 'Rejected'", "")
    schema = "\n".join(line for line in schema.splitlines()
                       if not line.strip().startswith(("decision_date ", "recorded_by ", "response_date ")))
    with sqlite3.connect(db) as conn:
        conn.executescript(schema)
        conn.execute("INSERT INTO analyses (owner_token,project_name,original_request,created_at,updated_at) VALUES (?, 'Shop','Shop','old','old')", (OWNER_A,))
        conn.execute("INSERT INTO requirements (id, analysis_id, requirement_code, title, description, classification) VALUES (42,1,'REQ-001','Shop','Browse','CONFIRMED')")
        conn.execute("INSERT INTO deliverables (analysis_id,requirement_id,description) VALUES (1,42,'Catalog')")
        conn.execute("INSERT INTO clarification_questions (analysis_id,requirement_id,question) VALUES (1,42,'Which products?')")
    init_db(db)
    init_db(db)
    with sqlite3.connect(db) as conn:
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()
        for table in ("deliverables", "clarification_questions"):
            assert conn.execute("SELECT requirement_id FROM " + table).fetchone() == (42,)
        conn.execute("UPDATE requirements SET approval_status='Rejected' WHERE id=42")
    assert get_analysis(db, 1, OWNER_A)["requirements"][0]["approval_status"] == "Rejected"
