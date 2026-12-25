import os
import sqlite3
from pathlib import Path
from .config import DATABASE_PATH

SCHEMA = '''
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS decisions (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 source_url TEXT NOT NULL UNIQUE, source_site TEXT NOT NULL, source_record_id TEXT,
 title TEXT, decision_number TEXT, case_number TEXT, decision_date TEXT,
 authority TEXT, branch TEXT, judge TEXT, subject TEXT, group_name TEXT,
 decision_type TEXT NOT NULL DEFAULT 'unknown', legal_citations TEXT, keywords TEXT,
 full_text TEXT NOT NULL, content_hash TEXT NOT NULL, source_fingerprint TEXT NOT NULL DEFAULT '',
 retrieved_at TEXT NOT NULL,
 verification_status TEXT NOT NULL DEFAULT 'unverified',
 authenticity_status TEXT NOT NULL DEFAULT 'unverified',
 legal_status TEXT NOT NULL DEFAULT 'unknown',
 binding_effect TEXT NOT NULL DEFAULT 'unknown',
 legal_basis TEXT NOT NULL DEFAULT '',
 verified_at TEXT,
 reviewed_fingerprint TEXT,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_number ON decisions(decision_number);
CREATE INDEX IF NOT EXISTS idx_date ON decisions(decision_date);
CREATE TABLE IF NOT EXISTS decision_references (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 decision_id INTEGER NOT NULL,
 reference_type TEXT NOT NULL,
 reference_number TEXT NOT NULL,
 reference_suffix TEXT NOT NULL DEFAULT '',
 law_name TEXT NOT NULL DEFAULT '',
 canonical_law_title TEXT NOT NULL DEFAULT '',
 law_match_status TEXT NOT NULL DEFAULT 'unresolved',
 law_match_method TEXT NOT NULL DEFAULT 'none',
 law_source_status TEXT NOT NULL DEFAULT 'not_verified',
 law_catalog_version TEXT NOT NULL DEFAULT '',
 citation_text TEXT NOT NULL,
 context TEXT NOT NULL DEFAULT '',
 UNIQUE(decision_id,reference_type,reference_number,reference_suffix,law_name)
);
CREATE INDEX IF NOT EXISTS idx_reference_number ON decision_references(reference_number);
CREATE INDEX IF NOT EXISTS idx_reference_law ON decision_references(law_name);
CREATE INDEX IF NOT EXISTS idx_type ON decisions(decision_type);
CREATE VIRTUAL TABLE IF NOT EXISTS decisions_fts USING fts5(
 title,decision_number,authority,branch,subject,legal_citations,keywords,full_text,
 content='decisions',content_rowid='id',tokenize='unicode61'
);
CREATE TRIGGER IF NOT EXISTS decisions_ai AFTER INSERT ON decisions BEGIN
 INSERT INTO decisions_fts(rowid,title,decision_number,authority,branch,subject,legal_citations,keywords,full_text)
 VALUES(new.id,new.title,new.decision_number,new.authority,new.branch,new.subject,new.legal_citations,new.keywords,new.full_text);
END;
CREATE TRIGGER IF NOT EXISTS decisions_ad AFTER DELETE ON decisions BEGIN
 INSERT INTO decisions_fts(decisions_fts,rowid,title,decision_number,authority,branch,subject,legal_citations,keywords,full_text)
 VALUES('delete',old.id,old.title,old.decision_number,old.authority,old.branch,old.subject,old.legal_citations,old.keywords,old.full_text);
END;
CREATE TRIGGER IF NOT EXISTS decisions_au AFTER UPDATE ON decisions BEGIN
 INSERT INTO decisions_fts(decisions_fts,rowid,title,decision_number,authority,branch,subject,legal_citations,keywords,full_text)
 VALUES('delete',old.id,old.title,old.decision_number,old.authority,old.branch,old.subject,old.legal_citations,old.keywords,old.full_text);
 INSERT INTO decisions_fts(rowid,title,decision_number,authority,branch,subject,legal_citations,keywords,full_text)
 VALUES(new.id,new.title,new.decision_number,new.authority,new.branch,new.subject,new.legal_citations,new.keywords,new.full_text);
END;
'''

REFERENCE_MIGRATIONS = {
 "canonical_law_title": "TEXT NOT NULL DEFAULT ''",
 "law_match_status": "TEXT NOT NULL DEFAULT 'unresolved'",
 "law_match_method": "TEXT NOT NULL DEFAULT 'none'",
 "law_source_status": "TEXT NOT NULL DEFAULT 'not_verified'",
 "law_catalog_version": "TEXT NOT NULL DEFAULT ''",
}

MIGRATIONS = {
 "authenticity_status": "TEXT NOT NULL DEFAULT 'unverified'",
 "legal_status": "TEXT NOT NULL DEFAULT 'unknown'",
 "binding_effect": "TEXT NOT NULL DEFAULT 'unknown'",
 "legal_basis": "TEXT NOT NULL DEFAULT ''",
 "verified_at": "TEXT",
 "reviewed_fingerprint": "TEXT",
 "source_fingerprint": "TEXT NOT NULL DEFAULT ''",
}

def connect():
 path = os.getenv("DATABASE_PATH", DATABASE_PATH)
 Path(path).parent.mkdir(parents=True, exist_ok=True)
 c = sqlite3.connect(path)
 c.row_factory = sqlite3.Row
 c.executescript(SCHEMA)
 existing_refs = {row["name"] for row in c.execute("PRAGMA table_info(decision_references)")}
 for name, definition in REFERENCE_MIGRATIONS.items():
  if name not in existing_refs:
   c.execute(f"ALTER TABLE decision_references ADD COLUMN {name} {definition}")
 existing = {row["name"] for row in c.execute("PRAGMA table_info(decisions)")}
 for name, definition in MIGRATIONS.items():
  if name not in existing:
   c.execute(f"ALTER TABLE decisions ADD COLUMN {name} {definition}")
 c.executescript("""
 CREATE INDEX IF NOT EXISTS idx_authenticity ON decisions(authenticity_status);
 CREATE INDEX IF NOT EXISTS idx_legal_status ON decisions(legal_status);
 CREATE INDEX IF NOT EXISTS idx_binding_effect ON decisions(binding_effect);
 CREATE INDEX IF NOT EXISTS idx_reference_canonical_law
   ON decision_references(canonical_law_title,law_match_status,reference_number);
 """)
 c.commit()
 return c
