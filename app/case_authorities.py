"""Issue-to-authority links with provenance, temporal checks and stale detection."""
from datetime import date
from .db import connect

RELATIONS = {"direct", "analogous", "distinguishing", "contrary"}
STATUSES = {"candidate", "reviewed", "rejected"}


def link_issue_authority(issue_id: int, authority_kind: str, relation: str,
                         relevance_basis: str, legal_basis: str,
                         assessment_status: str = "candidate",
                         provision_id: int | None = None,
                         decision_id: int | None = None,
                         as_of: str = "", review_basis: str = "") -> dict:
    if authority_kind not in {"provision", "decision"}:
        return {"status": "invalid_authority_kind"}
    if relation not in RELATIONS:
        return {"status": "invalid_authority_relation", "allowed": sorted(RELATIONS)}
    if assessment_status not in STATUSES:
        return {"status": "invalid_assessment_status", "allowed": sorted(STATUSES)}
    if not relevance_basis.strip() or not legal_basis.strip():
        return {"status": "relevance_and_legal_basis_required"}
    if assessment_status == "reviewed" and not review_basis.strip():
        return {"status": "review_basis_required"}
    if (authority_kind == "provision" and (not provision_id or decision_id)) or (
        authority_kind == "decision" and (not decision_id or provision_id)
    ):
        return {"status": "exactly_one_matching_authority_required"}
    if authority_kind == "provision":
        try:
            date.fromisoformat(as_of)
        except (TypeError, ValueError):
            return {"status": "valid_as_of_date_required", "required_format": "YYYY-MM-DD"}
    elif as_of:
        return {"status": "as_of_date_only_applies_to_provision"}
    c = connect()
    try:
        issue = c.execute(
            "SELECT id,case_id FROM case_issues WHERE id=?", (issue_id,)
        ).fetchone()
        if not issue:
            return {"status": "issue_not_found"}
        fingerprint = ""
        source_status = "unverified"
        authority_effect = "unknown"
        authority_scope = "unknown"
        source_reference = ""
        if authority_kind == "provision":
            row = c.execute(
                """SELECT p.id,p.provision_type,p.provision_number,p.provision_text,
                          p.text_fingerprint,v.id AS version_id,v.source_url,v.source_authority,
                          v.source_verified_at,v.authenticity_status,v.temporal_evidence_status,
                          v.effective_from,v.valid_from,v.valid_to,v.text_fingerprint AS version_fingerprint,
                          i.canonical_title
                   FROM legal_provisions p
                   JOIN legal_instrument_versions v ON v.id=p.version_id
                   JOIN legal_instruments i ON i.id=v.instrument_id
                   WHERE p.id=?""", (provision_id,)
            ).fetchone()
            if not row:
                return {"status": "provision_not_found"}
            start = row["effective_from"] or row["valid_from"]
            if not start or start > as_of or (row["valid_to"] and row["valid_to"] < as_of):
                return {"status": "provision_not_valid_on_as_of_date",
                        "as_of": as_of, "valid_from": start, "valid_to": row["valid_to"]}
            source_status = ("verified" if row["authenticity_status"] == "verified"
                             and row["temporal_evidence_status"] == "verified"
                             and row["source_verified_at"] and row["source_url"] else "unverified")
            fingerprint = row["text_fingerprint"] or row["version_fingerprint"] or ""
            source_reference = row["source_url"]
            authority_effect = "legal_provision"
            authority_scope = "versioned"
            if assessment_status == "reviewed" and source_status != "verified":
                return {"status": "provision_source_or_temporal_status_not_verified",
                        "authenticity_status": row["authenticity_status"],
                        "temporal_evidence_status": row["temporal_evidence_status"]}
        else:
            row = c.execute(
                """SELECT id,title,decision_number,source_url,source_fingerprint,
                          authenticity_status FROM decisions WHERE id=?""", (decision_id,)
            ).fetchone()
            if not row:
                return {"status": "decision_not_found"}
            fingerprint = row["source_fingerprint"] or ""
            source_reference = row["source_url"]
            review = c.execute(
                """SELECT authority_class,legal_effect,binding_scope,assessment_status,
                          decision_fingerprint,official_effect_source
                   FROM decision_authority_reviews
                   WHERE decision_id=? AND decision_fingerprint=?
                   ORDER BY reviewed_at DESC,id DESC LIMIT 1""",
                (decision_id, fingerprint)
            ).fetchone()
            if row["authenticity_status"] == "verified" and review:
                source_status = ("verified" if review["assessment_status"] == "verified"
                                 and review["official_effect_source"] else "provisional")
                authority_effect = review["legal_effect"]
                authority_scope = review["binding_scope"]
            if assessment_status == "reviewed" and source_status != "verified":
                return {"status": "decision_authenticity_or_effect_not_verified",
                        "decision_authenticity_status": row["authenticity_status"],
                        "current_authority_review": dict(review) if review else None}
        cur = c.execute(
            """INSERT INTO case_issue_authorities
               (issue_id,authority_kind,provision_id,decision_id,relation,relevance_basis,
                legal_basis,review_basis,assessment_status,as_of,source_fingerprint,source_status,
                authority_effect,authority_scope,source_reference)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (issue_id, authority_kind, provision_id, decision_id, relation,
             relevance_basis.strip(), legal_basis.strip(), review_basis.strip(), assessment_status,
             as_of or None, fingerprint, source_status, authority_effect,
             authority_scope, source_reference)
        )
        c.commit()
        return {"status": "issue_authority_linked", "link_id": cur.lastrowid,
                "issue_id": issue_id, "authority_kind": authority_kind,
                "assessment_status": assessment_status, "source_status": source_status,
                "authority_effect": authority_effect, "authority_scope": authority_scope,
                "source_fingerprint": fingerprint,
                "notice": "پیوند موضوعی به‌تنهایی قانون حاکم یا الزام‌آوری رأی را اثبات نمی‌کند."}
    finally:
        c.close()


def list_issue_authorities(issue_id: int) -> dict:
    c = connect()
    try:
        issue = c.execute("SELECT id,case_id FROM case_issues WHERE id=?", (issue_id,)).fetchone()
        if not issue:
            return {"status": "issue_not_found", "issue_id": issue_id}
        rows = c.execute(
            """SELECT l.*,p.provision_type,p.provision_number,p.provision_text,
                      i.canonical_title AS law_title,v.version_label,
                      d.title AS decision_title,d.decision_number,d.decision_date,
                      d.authenticity_status AS decision_authenticity,
                      d.source_fingerprint AS current_decision_fingerprint
               FROM case_issue_authorities l
               LEFT JOIN legal_provisions p ON p.id=l.provision_id
               LEFT JOIN legal_instrument_versions v ON v.id=p.version_id
               LEFT JOIN legal_instruments i ON i.id=v.instrument_id
               LEFT JOIN decisions d ON d.id=l.decision_id
               WHERE l.issue_id=? ORDER BY l.id""", (issue_id,)
        ).fetchall()
        items = []
        for raw in rows:
            item = dict(raw)
            if item["authority_kind"] == "decision":
                current = item["current_decision_fingerprint"] or ""
                review = c.execute(
                    """SELECT assessment_status,legal_effect,binding_scope,decision_fingerprint
                       FROM decision_authority_reviews
                       WHERE decision_id=? ORDER BY reviewed_at DESC,id DESC LIMIT 1""",
                    (item["decision_id"],)
                ).fetchone()
                item["current_authority_review"] = dict(review) if review else None
                item["stale"] = current != item["source_fingerprint"] or (
                    item["assessment_status"] == "reviewed" and
                    (review is None or review["decision_fingerprint"] != current)
                )
            else:
                version = c.execute(
                    """SELECT p.text_fingerprint AS provision_fingerprint,v.text_fingerprint,v.authenticity_status,v.temporal_evidence_status,
                              v.source_verified_at,v.source_url
                       FROM legal_provisions p JOIN legal_instrument_versions v ON v.id=p.version_id
                       WHERE p.id=?""", (item["provision_id"],)
                ).fetchone()
                current_fp = ((version["provision_fingerprint"] or version["text_fingerprint"]) if version else "") or ""
                item["current_source_status"] = (
                    "verified" if version and version["authenticity_status"] == "verified"
                    and version["temporal_evidence_status"] == "verified"
                    and version["source_verified_at"] and version["source_url"] else "unverified"
                )
                item["stale"] = (not version or current_fp != item["source_fingerprint"]
                                 or item["current_source_status"] != item["source_status"])
            item["effective_status"] = "stale" if item["stale"] else item["assessment_status"]
            items.append(item)
        return {"status": "found", "issue_id": issue_id, "items": items,
                "count": len(items),
                "notice": "وضعیت reviewed صرفاً بازبینی ثبت‌شده درباره ارتباط است؛ اثر الزام‌آور و قانون قابل اعمال باید جداگانه احراز شوند."}
    finally:
        c.close()
