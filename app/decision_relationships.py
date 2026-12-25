"""Auditable treatment links between citing and cited judicial decisions."""
from datetime import datetime, timezone
from urllib.parse import urlparse
from .db import connect

RELATIONSHIP_TYPES = {
    "applied", "followed", "distinguished", "departed_from",
    "overruled", "cited_only", "unknown",
}
ASSESSMENT_STATUSES = {"provisional", "verified", "rejected"}

def record_decision_relationship(
    citing_decision_id: int,
    cited_decision_id: int,
    relationship_type: str,
    source_excerpt: str,
    legal_basis: str,
    review_basis: str,
    assessment_status: str = "provisional",
    official_source_url: str = "",
) -> dict:
    if relationship_type not in RELATIONSHIP_TYPES:
        return {"status": "invalid_relationship_type", "allowed": sorted(RELATIONSHIP_TYPES)}
    if assessment_status not in ASSESSMENT_STATUSES:
        return {"status": "invalid_assessment_status", "allowed": sorted(ASSESSMENT_STATUSES)}
    if citing_decision_id == cited_decision_id:
        return {"status": "self_reference_not_allowed"}
    if not source_excerpt.strip() or not legal_basis.strip() or not review_basis.strip():
        return {"status": "excerpt_legal_basis_and_review_basis_required"}
    if assessment_status == "verified":
        parsed = urlparse(official_source_url.strip())
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            return {"status": "secure_official_source_required"}
    c = connect()
    try:
        ids = {row["id"]: dict(row) for row in c.execute(
            """SELECT id,source_url,source_fingerprint,authenticity_status
               FROM decisions WHERE id IN (?,?)""",
            (citing_decision_id,cited_decision_id),
        ).fetchall()}
        if citing_decision_id not in ids or cited_decision_id not in ids:
            return {"status": "decision_not_found"}
        citing, cited = ids[citing_decision_id], ids[cited_decision_id]
        if assessment_status == "verified":
            if citing["authenticity_status"] != "verified" or cited["authenticity_status"] != "verified":
                return {
                    "status": "both_decisions_must_be_authenticity_verified",
                    "citing_authenticity": citing["authenticity_status"],
                    "cited_authenticity": cited["authenticity_status"],
                }
        reviewed_at = datetime.now(timezone.utc).isoformat()
        cur = c.execute(
            """INSERT INTO decision_relationships
               (citing_decision_id,cited_decision_id,relationship_type,assessment_status,
                source_excerpt,legal_basis,review_basis,citing_fingerprint,cited_fingerprint,
                official_source_url,reviewed_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (
                citing_decision_id,cited_decision_id,relationship_type,assessment_status,
                source_excerpt.strip(),legal_basis.strip(),review_basis.strip(),
                citing["source_fingerprint"],cited["source_fingerprint"],
                official_source_url.strip(),reviewed_at,
            ),
        )
        c.commit()
        return {
            "status": "relationship_recorded",
            "relationship_id": cur.lastrowid,
            "citing_decision_id": citing_decision_id,
            "cited_decision_id": cited_decision_id,
            "relationship_type": relationship_type,
            "assessment_status": assessment_status,
            "reviewed_at": reviewed_at,
            "notice": "رابطه فقط با بررسی متن و مستند ثبت شده است؛ استخراج خودکار ارجاع به‌تنهایی نوع رابطه را اثبات نمی‌کند.",
        }
    finally:
        c.close()


def list_decision_relationships(decision_id: int, direction: str = "both") -> dict:
    if direction not in {"both", "citing", "cited"}:
        return {"status": "invalid_direction", "allowed": ["both","citing","cited"]}
    c = connect()
    try:
        exists = c.execute("SELECT 1 FROM decisions WHERE id=?", (decision_id,)).fetchone()
        if not exists:
            return {"status": "decision_not_found", "decision_id": decision_id}
        if direction == "citing":
            clause, args = "citing_decision_id=?", (decision_id,)
        elif direction == "cited":
            clause, args = "cited_decision_id=?", (decision_id,)
        else:
            clause, args = "(citing_decision_id=? OR cited_decision_id=?)", (decision_id,decision_id)
        rows = c.execute(
            f"""SELECT r.*,a.title AS citing_title,a.decision_number AS citing_number,
                       a.source_fingerprint AS current_citing_fingerprint,
                       a.authenticity_status AS citing_authenticity,
                       b.title AS cited_title,b.decision_number AS cited_number,
                       b.source_fingerprint AS current_cited_fingerprint,
                       b.authenticity_status AS cited_authenticity
                FROM decision_relationships r
                JOIN decisions a ON a.id=r.citing_decision_id
                JOIN decisions b ON b.id=r.cited_decision_id
                WHERE {clause} ORDER BY r.reviewed_at DESC,r.id DESC""",
            args,
        ).fetchall()
        relationships = []
        for row in rows:
            item = dict(row)
            item["current_for_both_sources"] = (
                item["citing_fingerprint"] == item["current_citing_fingerprint"]
                and item["cited_fingerprint"] == item["current_cited_fingerprint"]
            )
            relationships.append(item)
        return {
            "status": "found",
            "decision_id": decision_id,
            "direction": direction,
            "count": len(relationships),
            "relationships": relationships,
            "notice": "رابطه‌ای که fingerprint هر یک از دو رأی آن تغییر کرده باشد، برای استناد جاری نیازمند بازبینی مجدد است.",
        }
    finally:
        c.close()
