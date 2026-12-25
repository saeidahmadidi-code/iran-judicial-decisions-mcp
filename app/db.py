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
CREATE TABLE IF NOT EXISTS legal_instruments (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 canonical_title TEXT NOT NULL UNIQUE,
 official_title TEXT NOT NULL DEFAULT '',
 instrument_type TEXT NOT NULL DEFAULT 'unknown',
 issuer TEXT NOT NULL DEFAULT '',
 approval_number TEXT NOT NULL DEFAULT '',
 adopted_date TEXT,
 published_date TEXT,
 effective_date TEXT,
 current_status TEXT NOT NULL DEFAULT 'unknown',
 official_source_url TEXT NOT NULL DEFAULT '',
 source_authority TEXT NOT NULL DEFAULT '',
 source_verified_at TEXT,
 text_fingerprint TEXT NOT NULL DEFAULT '',
 authenticity_status TEXT NOT NULL DEFAULT 'unverified',
 temporal_evidence_status TEXT NOT NULL DEFAULT 'unknown',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS legal_instrument_versions (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 instrument_id INTEGER NOT NULL REFERENCES legal_instruments(id) ON DELETE CASCADE,
 version_label TEXT NOT NULL DEFAULT '',
 full_text TEXT NOT NULL DEFAULT '',
 text_fingerprint TEXT NOT NULL DEFAULT '',
 valid_from TEXT,
 valid_to TEXT,
 published_at TEXT,
 effective_from TEXT,
 repealed_at TEXT,
 amendment_instrument_id INTEGER REFERENCES legal_instruments(id),
 source_url TEXT NOT NULL DEFAULT '',
 source_authority TEXT NOT NULL DEFAULT '',
 source_verified_at TEXT,
 review_basis TEXT NOT NULL DEFAULT '',
 authenticity_status TEXT NOT NULL DEFAULT 'unverified',
 temporal_evidence_status TEXT NOT NULL DEFAULT 'unknown',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(instrument_id,version_label,text_fingerprint)
);
CREATE INDEX IF NOT EXISTS idx_legal_instrument_title ON legal_instruments(canonical_title);
CREATE INDEX IF NOT EXISTS idx_legal_version_temporal
 ON legal_instrument_versions(instrument_id,effective_from,valid_to,temporal_evidence_status);
CREATE TABLE IF NOT EXISTS legal_provisions (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 version_id INTEGER NOT NULL REFERENCES legal_instrument_versions(id) ON DELETE CASCADE,
 provision_type TEXT NOT NULL,
 provision_number TEXT NOT NULL,
 provision_suffix TEXT NOT NULL DEFAULT '',
 provision_text TEXT NOT NULL,
 source_start INTEGER,
 source_end INTEGER,
 text_fingerprint TEXT NOT NULL DEFAULT '',
 UNIQUE(version_id,provision_type,provision_number,provision_suffix)
);
CREATE INDEX IF NOT EXISTS idx_legal_provision_lookup
 ON legal_provisions(provision_type,provision_number,provision_suffix,version_id);
CREATE TABLE IF NOT EXISTS legal_amendment_events (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 instrument_id INTEGER NOT NULL REFERENCES legal_instruments(id) ON DELETE CASCADE,
 event_kind TEXT NOT NULL,
 change_kind TEXT NOT NULL DEFAULT 'unclassified',
 effective_date TEXT,
 effective_date_original TEXT NOT NULL DEFAULT '',
 date_calendar TEXT NOT NULL DEFAULT 'unknown',
 prior_provision_id INTEGER REFERENCES legal_provisions(id),
 resulting_provision_id INTEGER REFERENCES legal_provisions(id),
 description TEXT NOT NULL DEFAULT '',
 source_url TEXT NOT NULL,
 source_authority TEXT NOT NULL,
 source_document_id TEXT NOT NULL DEFAULT '',
 source_verified_at TEXT,
 authenticity_status TEXT NOT NULL DEFAULT 'unverified',
 temporal_evidence_status TEXT NOT NULL DEFAULT 'unknown',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 CHECK(event_kind IN ('amendment','repeal','correction','interpretation','suspension','annulment','other')),
 CHECK(change_kind IN ('added','modified','repealed','renumbered','unclassified'))
);
CREATE INDEX IF NOT EXISTS idx_legal_amendment_timeline
 ON legal_amendment_events(instrument_id,effective_date,id);
CREATE TABLE IF NOT EXISTS legal_conflict_assessments (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 version_a_id INTEGER NOT NULL REFERENCES legal_instrument_versions(id),
 version_b_id INTEGER NOT NULL REFERENCES legal_instrument_versions(id),
 outcome TEXT NOT NULL,
 legal_basis TEXT NOT NULL,
 reasoning TEXT NOT NULL,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 CHECK(outcome IN ('a_preferred','b_preferred','cumulative','harmonized','no_conflict','unresolved'))
);
CREATE INDEX IF NOT EXISTS idx_conflict_versions ON legal_conflict_assessments(version_a_id,version_b_id);
CREATE TABLE IF NOT EXISTS decision_authority_reviews (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 decision_id INTEGER NOT NULL REFERENCES decisions(id) ON DELETE CASCADE,
 authority_class TEXT NOT NULL,
 legal_effect TEXT NOT NULL DEFAULT 'unknown',
 binding_scope TEXT NOT NULL DEFAULT 'unknown',
 assessment_status TEXT NOT NULL DEFAULT 'provisional',
 legal_basis TEXT NOT NULL,
 review_basis TEXT NOT NULL,
 official_effect_source TEXT NOT NULL DEFAULT '',
 effective_from TEXT,
 effective_to TEXT,
 decision_fingerprint TEXT NOT NULL,
 reviewed_at TEXT NOT NULL,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 CHECK(authority_class IN ('supreme_unity','administrative_general_unity','administrative_norm_annulment','administrative_general_other','ordinary_branch','other_or_unknown')),
 CHECK(legal_effect IN ('generally_binding','binding_on_authorities','case_specific','persuasive','non_binding','unknown')),
 CHECK(binding_scope IN ('general','administrative_authorities','case_parties','persuasive_only','none','unknown')),
 CHECK(assessment_status IN ('provisional','verified','rejected'))
);
CREATE INDEX IF NOT EXISTS idx_decision_authority_history
 ON decision_authority_reviews(decision_id,reviewed_at,id);
CREATE TABLE IF NOT EXISTS decision_relationships (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 citing_decision_id INTEGER NOT NULL REFERENCES decisions(id) ON DELETE CASCADE,
 cited_decision_id INTEGER NOT NULL REFERENCES decisions(id) ON DELETE CASCADE,
 relationship_type TEXT NOT NULL,
 assessment_status TEXT NOT NULL DEFAULT 'provisional',
 source_excerpt TEXT NOT NULL,
 legal_basis TEXT NOT NULL,
 review_basis TEXT NOT NULL,
 citing_fingerprint TEXT NOT NULL,
 cited_fingerprint TEXT NOT NULL,
 official_source_url TEXT NOT NULL DEFAULT '',
 reviewed_at TEXT NOT NULL,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 CHECK(citing_decision_id <> cited_decision_id),
 CHECK(relationship_type IN ('applied','followed','distinguished','departed_from','overruled','cited_only','unknown')),
 CHECK(assessment_status IN ('provisional','verified','rejected'))
);
CREATE INDEX IF NOT EXISTS idx_decision_relationship_citing
 ON decision_relationships(citing_decision_id,reviewed_at,id);
CREATE INDEX IF NOT EXISTS idx_decision_relationship_cited
 ON decision_relationships(cited_decision_id,reviewed_at,id);

CREATE TABLE IF NOT EXISTS case_records (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 title TEXT NOT NULL,
 jurisdiction TEXT NOT NULL DEFAULT '',
 procedural_stage TEXT NOT NULL DEFAULT 'unknown',
 objective TEXT NOT NULL DEFAULT '',
 confidentiality_note TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS case_facts (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 case_id INTEGER NOT NULL REFERENCES case_records(id) ON DELETE CASCADE,
 statement TEXT NOT NULL,
 fact_status TEXT NOT NULL DEFAULT 'alleged',
 source_type TEXT NOT NULL DEFAULT 'party_assertion',
 event_date TEXT,
 date_original TEXT NOT NULL DEFAULT '',
 date_calendar TEXT NOT NULL DEFAULT 'unknown',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 CHECK(fact_status IN ('established','admitted','disputed','alleged','inferred','unknown')),
 CHECK(source_type IN ('party_assertion','admission','document','testimony','expert_opinion','official_record','court_finding','other'))
);
CREATE INDEX IF NOT EXISTS idx_case_facts_case ON case_facts(case_id,id);
CREATE TABLE IF NOT EXISTS case_evidence (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 case_id INTEGER NOT NULL REFERENCES case_records(id) ON DELETE CASCADE,
 evidence_type TEXT NOT NULL DEFAULT 'other',
 description TEXT NOT NULL,
 source_reference TEXT NOT NULL DEFAULT '',
 authenticity_status TEXT NOT NULL DEFAULT 'unverified',
 evidentiary_note TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 CHECK(authenticity_status IN ('verified','unverified','disputed','rejected'))
);
CREATE INDEX IF NOT EXISTS idx_case_evidence_case ON case_evidence(case_id,id);
CREATE TABLE IF NOT EXISTS fact_evidence_links (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 fact_id INTEGER NOT NULL REFERENCES case_facts(id) ON DELETE CASCADE,
 evidence_id INTEGER NOT NULL REFERENCES case_evidence(id) ON DELETE CASCADE,
 relation TEXT NOT NULL,
 explanation TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(fact_id,evidence_id,relation),
 CHECK(relation IN ('supports','contradicts','contextual','neutral'))
);
CREATE TABLE IF NOT EXISTS case_issues (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 case_id INTEGER NOT NULL REFERENCES case_records(id) ON DELETE CASCADE,
 issue TEXT NOT NULL,
 legal_question TEXT NOT NULL,
 governing_rule_status TEXT NOT NULL DEFAULT 'unresolved',
 legal_basis TEXT NOT NULL DEFAULT '',
 unresolved_points TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 CHECK(governing_rule_status IN ('verified','candidate','conflicted','unresolved'))
);
CREATE TABLE IF NOT EXISTS case_burden_assessments (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 case_id INTEGER NOT NULL REFERENCES case_records(id) ON DELETE CASCADE,
 issue_id INTEGER REFERENCES case_issues(id) ON DELETE SET NULL,
 responsible_party TEXT NOT NULL,
 burden_description TEXT NOT NULL,
 legal_basis TEXT NOT NULL,
 evidentiary_gap TEXT NOT NULL DEFAULT '',
 assessment_status TEXT NOT NULL DEFAULT 'provisional',
 review_basis TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 CHECK(assessment_status IN ('provisional','reviewed','unresolved'))
);

CREATE TABLE IF NOT EXISTS case_issue_elements (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 issue_id INTEGER NOT NULL REFERENCES case_issues(id) ON DELETE CASCADE,
 element_text TEXT NOT NULL,
 element_kind TEXT NOT NULL DEFAULT 'constituent',
 legal_basis TEXT NOT NULL DEFAULT '',
 assessment_status TEXT NOT NULL DEFAULT 'unassessed',
 review_basis TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 CHECK(element_kind IN ('constituent','procedural','defense','exception','remedy','other')),
 CHECK(assessment_status IN ('unassessed','provisionally_met','provisionally_unmet','disputed','reviewed_met','reviewed_unmet','unresolved'))
);
CREATE INDEX IF NOT EXISTS idx_case_issue_elements_issue ON case_issue_elements(issue_id,id);
CREATE TABLE IF NOT EXISTS fact_element_links (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 element_id INTEGER NOT NULL REFERENCES case_issue_elements(id) ON DELETE CASCADE,
 fact_id INTEGER NOT NULL REFERENCES case_facts(id) ON DELETE CASCADE,
 relation TEXT NOT NULL,
 explanation TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(element_id,fact_id,relation),
 CHECK(relation IN ('supports','contradicts','contextual','neutral'))
);
CREATE INDEX IF NOT EXISTS idx_fact_element_links_element ON fact_element_links(element_id,id);

CREATE TABLE IF NOT EXISTS case_evidence_conflict_reviews (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 case_id INTEGER NOT NULL REFERENCES case_records(id) ON DELETE CASCADE,
 fact_id INTEGER NOT NULL REFERENCES case_facts(id) ON DELETE CASCADE,
 evidence_a_id INTEGER NOT NULL REFERENCES case_evidence(id) ON DELETE CASCADE,
 evidence_b_id INTEGER NOT NULL REFERENCES case_evidence(id) ON DELETE CASCADE,
 outcome TEXT NOT NULL,
 reasoning TEXT NOT NULL,
 legal_or_evidentiary_basis TEXT NOT NULL DEFAULT '',
 review_basis TEXT NOT NULL,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 CHECK(evidence_a_id < evidence_b_id),
 CHECK(outcome IN ('apparent_conflict','reconciled','corroborating','inconclusive','irrelevant'))
);
CREATE INDEX IF NOT EXISTS idx_case_evidence_conflict_reviews_case
 ON case_evidence_conflict_reviews(case_id,fact_id,id);

CREATE TABLE IF NOT EXISTS case_arguments (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 issue_id INTEGER NOT NULL REFERENCES case_issues(id) ON DELETE CASCADE,
 side TEXT NOT NULL,
 argument_kind TEXT NOT NULL,
 proposition TEXT NOT NULL,
 reasoning TEXT NOT NULL DEFAULT '',
 legal_basis TEXT NOT NULL DEFAULT '',
 status TEXT NOT NULL DEFAULT 'candidate',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 CHECK(side IN ('claimant','respondent','third_party','court','other')),
 CHECK(argument_kind IN ('legal','factual','procedural','evidentiary','remedial','other')),
 CHECK(status IN ('candidate','supported','contested','unresolved','withdrawn'))
);
CREATE INDEX IF NOT EXISTS idx_case_arguments_issue ON case_arguments(issue_id,id);
CREATE TABLE IF NOT EXISTS case_argument_links (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 argument_id INTEGER NOT NULL REFERENCES case_arguments(id) ON DELETE CASCADE,
 element_id INTEGER REFERENCES case_issue_elements(id) ON DELETE CASCADE,
 fact_id INTEGER REFERENCES case_facts(id) ON DELETE CASCADE,
 evidence_id INTEGER REFERENCES case_evidence(id) ON DELETE CASCADE,
 relation TEXT NOT NULL,
 explanation TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 CHECK(relation IN ('supports','undermines','contextual','neutral')),
 CHECK((element_id IS NOT NULL)+(fact_id IS NOT NULL)+(evidence_id IS NOT NULL)=1)
);
CREATE INDEX IF NOT EXISTS idx_case_argument_links_argument ON case_argument_links(argument_id,id);
CREATE TABLE IF NOT EXISTS case_argument_reviews (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 argument_id INTEGER NOT NULL REFERENCES case_arguments(id) ON DELETE CASCADE,
 review_type TEXT NOT NULL,
 severity TEXT NOT NULL,
 challenge TEXT NOT NULL,
 response TEXT NOT NULL DEFAULT '',
 disposition TEXT NOT NULL,
 review_basis TEXT NOT NULL,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 CHECK(review_type IN ('adversarial','supportive')),
 CHECK(severity IN ('blocker','material','supplemental')),
 CHECK(disposition IN ('upheld','revised','withdrawn','unresolved'))
);
CREATE INDEX IF NOT EXISTS idx_case_argument_reviews_argument ON case_argument_reviews(argument_id,id);
CREATE TABLE IF NOT EXISTS case_analysis_reports (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 case_id INTEGER NOT NULL REFERENCES case_records(id) ON DELETE CASCADE,
 report_type TEXT NOT NULL DEFAULT 'full_case_strategy',
 scope TEXT NOT NULL DEFAULT 'case',
 issue_id INTEGER REFERENCES case_issues(id) ON DELETE SET NULL,
 analysis_version TEXT NOT NULL,
 input_fingerprint TEXT NOT NULL,
 report_payload TEXT NOT NULL,
 source_coverage TEXT NOT NULL DEFAULT '{}',
 status TEXT NOT NULL DEFAULT 'draft',
 review_basis TEXT NOT NULL DEFAULT '',
 reviewed_at TEXT,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 CHECK(status IN ('draft','reviewed','final'))
);
CREATE INDEX IF NOT EXISTS idx_case_analysis_reports_case
 ON case_analysis_reports(case_id,id);

CREATE TABLE IF NOT EXISTS case_issue_authorities (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 issue_id INTEGER NOT NULL REFERENCES case_issues(id) ON DELETE CASCADE,
 authority_kind TEXT NOT NULL,
 provision_id INTEGER REFERENCES legal_provisions(id) ON DELETE CASCADE,
 decision_id INTEGER REFERENCES decisions(id) ON DELETE CASCADE,
 relation TEXT NOT NULL,
 relevance_basis TEXT NOT NULL,
 legal_basis TEXT NOT NULL,
 review_basis TEXT NOT NULL DEFAULT '',
 assessment_status TEXT NOT NULL DEFAULT 'candidate',
 as_of TEXT,
 source_fingerprint TEXT NOT NULL,
 source_status TEXT NOT NULL DEFAULT 'unverified',
 authority_effect TEXT NOT NULL DEFAULT 'unknown',
 authority_scope TEXT NOT NULL DEFAULT 'unknown',
 source_reference TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 CHECK(authority_kind IN ('provision','decision')),
 CHECK(relation IN ('direct','analogous','distinguishing','contrary')),
 CHECK(assessment_status IN ('candidate','reviewed','rejected')),
 CHECK((authority_kind='provision' AND provision_id IS NOT NULL AND decision_id IS NULL)
    OR (authority_kind='decision' AND decision_id IS NOT NULL AND provision_id IS NULL))
);
CREATE INDEX IF NOT EXISTS idx_case_issue_authorities_issue
 ON case_issue_authorities(issue_id,id);


CREATE TABLE IF NOT EXISTS case_argument_precedent_assessments (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 argument_id INTEGER NOT NULL REFERENCES case_arguments(id) ON DELETE CASCADE,
 decision_id INTEGER NOT NULL REFERENCES decisions(id) ON DELETE CASCADE,
 relation TEXT NOT NULL,
 subject_comparison TEXT NOT NULL DEFAULT '',
 cause_comparison TEXT NOT NULL DEFAULT '',
 legal_issue_comparison TEXT NOT NULL DEFAULT '',
 rule_comparison TEXT NOT NULL DEFAULT '',
 issuing_body_comparison TEXT NOT NULL DEFAULT '',
 temporal_comparison TEXT NOT NULL DEFAULT '',
 material_distinctions TEXT NOT NULL DEFAULT '',
 holding_summary TEXT NOT NULL DEFAULT '',
 application_analysis TEXT NOT NULL DEFAULT '',
 assessment_status TEXT NOT NULL DEFAULT 'candidate',
 review_basis TEXT NOT NULL DEFAULT '',
 decision_fingerprint TEXT NOT NULL,
 authority_review_id INTEGER,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 CHECK(relation IN ('supports','contradicts','distinguishes','overruled','cited_only','unknown')),
 CHECK(assessment_status IN ('candidate','reviewed','rejected'))
);
CREATE INDEX IF NOT EXISTS idx_case_argument_precedent_argument
 ON case_argument_precedent_assessments(argument_id,id);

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

LEGAL_DATE_MIGRATIONS = {
 "date_calendar": "TEXT NOT NULL DEFAULT 'unknown'",
 "adopted_date_original": "TEXT",
 "published_date_original": "TEXT",
 "effective_date_original": "TEXT",
}

LEGAL_VERSION_DATE_MIGRATIONS = {
 "date_calendar": "TEXT NOT NULL DEFAULT 'unknown'",
 "valid_from_original": "TEXT",
 "valid_to_original": "TEXT",
 "published_at_original": "TEXT",
 "effective_from_original": "TEXT",
 "repealed_at_original": "TEXT",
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
 legal_cols = {row["name"] for row in c.execute("PRAGMA table_info(legal_instruments)")}
 for name, definition in LEGAL_DATE_MIGRATIONS.items():
  if name not in legal_cols:
   c.execute(f"ALTER TABLE legal_instruments ADD COLUMN {name} {definition}")
 version_cols = {row["name"] for row in c.execute("PRAGMA table_info(legal_instrument_versions)")}
 for name, definition in LEGAL_VERSION_DATE_MIGRATIONS.items():
  if name not in version_cols:
   c.execute(f"ALTER TABLE legal_instrument_versions ADD COLUMN {name} {definition}")
 amendment_cols = {row["name"] for row in c.execute("PRAGMA table_info(legal_amendment_events)")}
 if "review_basis" not in amendment_cols:
  c.execute("ALTER TABLE legal_amendment_events ADD COLUMN review_basis TEXT NOT NULL DEFAULT ''")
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
