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
CREATE TABLE IF NOT EXISTS accounts (
 id INTEGER PRIMARY KEY, name TEXT UNIQUE COLLATE NOCASE NOT NULL,
 password_hash TEXT NOT NULL, workspace TEXT UNIQUE NOT NULL
);
CREATE TABLE IF NOT EXISTS members (
 project INTEGER REFERENCES analyses ON DELETE CASCADE,
 account INTEGER REFERENCES accounts ON DELETE CASCADE,
 role TEXT CHECK(role IN ('Editor','Reviewer')), PRIMARY KEY(project,account)
);
CREATE TABLE IF NOT EXISTS assignments (
 project INTEGER, code TEXT, account INTEGER,
 PRIMARY KEY(project,code),
 FOREIGN KEY(project,account) REFERENCES members(project,account) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS review_links (
 project INTEGER PRIMARY KEY REFERENCES analyses ON DELETE CASCADE,
 digest TEXT UNIQUE NOT NULL, expires INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS activity (
 id INTEGER PRIMARY KEY, project INTEGER REFERENCES analyses ON DELETE CASCADE,
 actor TEXT NOT NULL, detail TEXT NOT NULL, stamp TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS project_activity ON activity(project,id);
CREATE TABLE IF NOT EXISTS project_submissions (
 project INTEGER REFERENCES analyses ON DELETE CASCADE,
 nonce TEXT NOT NULL,
 PRIMARY KEY (project, nonce)
);

-- Durable, owner-scoped idempotency receipts for creating briefs.
-- Only hashes and a short-lived lease are stored, never the client text.
CREATE TABLE IF NOT EXISTS brief_creation_requests (
    owner_digest TEXT NOT NULL,
    request_key TEXT NOT NULL,
    payload_digest TEXT NOT NULL,
    lease TEXT NOT NULL,
    expires_at BIGINT NOT NULL,
    analysis_id INTEGER REFERENCES analyses (id) ON DELETE CASCADE,
    PRIMARY KEY (owner_digest, request_key)
);
CREATE INDEX IF NOT EXISTS idx_brief_creation_expiry ON brief_creation_requests(expires_at);

-- Shared rolling-window quotas for AI calls across all serverless instances.
CREATE TABLE IF NOT EXISTS ai_request_events (
    scope_digest TEXT NOT NULL,
    hit_at BIGINT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ai_request_scope_time ON ai_request_events(scope_digest, hit_at);
CREATE INDEX IF NOT EXISTS idx_ai_request_time ON ai_request_events(hit_at);
