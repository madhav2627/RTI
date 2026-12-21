-- RTI – Requirement Traceability Intelligence
-- Normalized SQLite schema with foreign keys, per-browser owner isolation, and version snapshots.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS analyses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_token TEXT,
    project_name TEXT NOT NULL,
    original_request TEXT NOT NULL,
    project_summary TEXT NOT NULL DEFAULT '',
    conflict_notes TEXT NOT NULL DEFAULT '[]',
    model_used TEXT NOT NULL DEFAULT '',
    result_json TEXT NOT NULL DEFAULT '{}',
    current_version INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS requirements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    analysis_id INTEGER NOT NULL,
    requirement_code TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    classification TEXT NOT NULL CHECK (classification IN ('CONFIRMED', 'UNCLEAR', 'MISSING')),
    source_quote TEXT NOT NULL DEFAULT '',
    quote_verified INTEGER NOT NULL DEFAULT 0 CHECK (quote_verified IN (0, 1)),
    quote_status TEXT NOT NULL DEFAULT 'none' CHECK (quote_status IN ('verified', 'unverified', 'none')),
    source_start INTEGER,
    source_end INTEGER,
    possible_interpretations TEXT NOT NULL DEFAULT '[]',
    conflict_flag INTEGER NOT NULL DEFAULT 0 CHECK (conflict_flag IN (0, 1)),
    clarification_status TEXT NOT NULL DEFAULT 'Pending Clarification'
        CHECK (clarification_status IN ('Not Required', 'Pending Clarification', 'Clarified')),
    approval_status TEXT NOT NULL DEFAULT 'Pending Review'
        CHECK (approval_status IN ('Pending Review', 'Needs Clarification', 'Ready for Approval', 'Approved', 'Rejected')),
    approver_name TEXT NOT NULL DEFAULT '',
    decision_date TEXT NOT NULL DEFAULT '',
    approval_notes TEXT NOT NULL DEFAULT '',
    sort_order INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (analysis_id) REFERENCES analyses (id) ON DELETE CASCADE,
    UNIQUE (analysis_id, requirement_code)
);

CREATE TABLE IF NOT EXISTS deliverables (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    analysis_id INTEGER NOT NULL,
    requirement_id INTEGER,
    requirement_code TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL,
    completed INTEGER NOT NULL DEFAULT 0 CHECK (completed IN (0, 1)),
    status TEXT NOT NULL DEFAULT 'Confirmed Scope',
    dependency_note TEXT NOT NULL DEFAULT '',
    sort_order INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (analysis_id) REFERENCES analyses (id) ON DELETE CASCADE,
    FOREIGN KEY (requirement_id) REFERENCES requirements (id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS clarification_questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    analysis_id INTEGER NOT NULL,
    requirement_id INTEGER,
    requirement_code TEXT NOT NULL DEFAULT '',
    priority TEXT NOT NULL DEFAULT 'Medium' CHECK (priority IN ('High', 'Medium', 'Low')),
    question TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    recorded_by TEXT NOT NULL DEFAULT '',
    response_date TEXT NOT NULL DEFAULT '',
    response TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'Open' CHECK (status IN ('Open', 'Asked', 'Answered', 'Resolved')),
    sort_order INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (analysis_id) REFERENCES analyses (id) ON DELETE CASCADE,
    FOREIGN KEY (requirement_id) REFERENCES requirements (id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS analysis_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    analysis_id INTEGER NOT NULL,
    version_number INTEGER NOT NULL,
    snapshot_json TEXT NOT NULL,
    change_summary TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (analysis_id) REFERENCES analyses (id) ON DELETE CASCADE,
    UNIQUE (analysis_id, version_number)
);

CREATE INDEX IF NOT EXISTS idx_requirements_analysis ON requirements (analysis_id, sort_order);
CREATE INDEX IF NOT EXISTS idx_deliverables_analysis ON deliverables (analysis_id, sort_order);
CREATE INDEX IF NOT EXISTS idx_questions_analysis ON clarification_questions (analysis_id, sort_order);
CREATE INDEX IF NOT EXISTS idx_versions_analysis ON analysis_versions (analysis_id, version_number DESC);
