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
 full_text TEXT NOT NULL, content_hash TEXT NOT NULL, retrieved_at TEXT NOT NULL,
 verification_status TEXT NOT NULL DEFAULT 'unverified',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_number ON decisions(decision_number);
CREATE INDEX IF NOT EXISTS idx_date ON decisions(decision_date);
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
def connect():
 Path(DATABASE_PATH).parent.mkdir(parents=True,exist_ok=True)
 c=sqlite3.connect(DATABASE_PATH); c.row_factory=sqlite3.Row; c.executescript(SCHEMA); return c
