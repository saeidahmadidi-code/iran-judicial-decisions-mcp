CREATE TABLE IF NOT EXISTS decisions (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 source_url TEXT NOT NULL UNIQUE, source_site TEXT NOT NULL, source_record_id TEXT,
 title TEXT, decision_number TEXT, case_number TEXT, decision_date TEXT,
 authority TEXT, branch TEXT, judge TEXT, subject TEXT, group_name TEXT,
 decision_type TEXT NOT NULL DEFAULT 'unknown', legal_citations TEXT, keywords TEXT,
 full_text TEXT NOT NULL, content_hash TEXT NOT NULL, retrieved_at TEXT NOT NULL,
 verification_status TEXT NOT NULL DEFAULT 'unverified',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_decisions_number ON decisions(decision_number);
CREATE INDEX IF NOT EXISTS idx_decisions_date ON decisions(decision_date);
CREATE INDEX IF NOT EXISTS idx_decisions_type ON decisions(decision_type);
CREATE INDEX IF NOT EXISTS idx_decisions_authority ON decisions(authority);
CREATE INDEX IF NOT EXISTS idx_decisions_group ON decisions(group_name);
CREATE TABLE IF NOT EXISTS sync_runs (
 id INTEGER PRIMARY KEY AUTOINCREMENT, started_at TEXT NOT NULL, finished_at TEXT NOT NULL,
 status TEXT NOT NULL, discovered INTEGER NOT NULL DEFAULT 0,
 ingested INTEGER NOT NULL DEFAULT 0, errors INTEGER NOT NULL DEFAULT 0, note TEXT
);
