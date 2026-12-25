"""Human-reviewed classification of judicial authority and binding effect."""
from datetime import date, datetime, timezone
from urllib.parse import urlparse
from .db import connect

AUTHORITY_CLASSES = {
    "supreme_unity", "administrative_general_unity",
    "administrative_norm_annulment", "administrative_general_other",
    "ordinary_branch", "other_or_unknown",
}
LEGAL_EFFECTS = {
    "generally_binding", "binding_on_authorities", "case_specific",
    "persuasive", "non_binding", "unknown",
}
BINDING_SCOPES = {
    "general", "administrative_authorities", "case_parties",
    "persuasive_only", "none", "unknown",
}
ASSESSMENT_STATUSES = {"provisional", "verified", "rejected"}

def record_decision_authority_review(
    decision_id: int,
    authority_class: str,
    legal_effect: str,
    binding_scope: str,
    legal_basis: str,
    review_basis: str,
    assessment_status: str = "provisional",
    official_effect_source: str = "",
    effective_from: str = "",
    effective_to: str = "",
) -> dict:
    if authority_class not in AUTHORITY_CLASSES:
        return {"status": "invalid_authority_class", "allowed": sorted(AUTHORITY_CLASSES)}
    if legal_effect not in LEGAL_EFFECTS:
        return {"status": "invalid_legal_effect", "allowed": sorted(LEGAL_EFFECTS)}
    if binding_scope not in BINDING_SCOPES:
        return {"status": "invalid_binding_scope", "allowed": sorted(BINDING_SCOPES)}
    if assessment_status not in ASSESSMENT_STATUSES:
        return {"status": "invalid_assessment_status", "allowed": sorted(ASSESSMENT_STATUSES)}
    if not legal_basis.strip() or not review_basis.strip():
        return {"status": "legal_basis_and_review_basis_required"}
    for value in (effective_from, effective_to):
        if value:
            try:
                date.fromisoformat(value)
            except ValueError:
                return {"status": "invalid_effective_date", "value": value, "required_format": "YYYY-MM-DD"}
    if effective_from and effective_to and effective_to < effective_from:
        return {"status": "invalid_effective_range"}
    c = connect()
    try:
        decision = c.execute(
            "SELECT id,source_url,source_fingerprint,authenticity_status FROM decisions WHERE id=?",
            (decision_id,),
        ).fetchone()
        if not decision:
            return {"status": "decision_not_found", "decision_id": decision_id}
        if assessment_status == "verified":
            if decision["authenticity_status"] != "verified":
                return {
                    "status": "decision_authenticity_not_verified",
                    "notice": "طبقه‌بندی قطعی اثر رأی، مستلزم احراز قبلی اصالت متن رأی است.",
                }
            if not official_effect_source.strip():
                return {
                    "status": "official_effect_source_required",
                    "notice": "برای احراز اثر الزام‌آور، نشانی منبع رسمی مبنای اثر باید ثبت شود.",
                }
            parsed_source = urlparse(official_effect_source.strip())
            if parsed_source.scheme != "https" or not parsed_source.hostname or parsed_source.username or parsed_source.password:
                return {"status": "invalid_official_effect_source",
                        "notice": "منبع اثر باید نشانی HTTPS معتبر و فاقد اطلاعات ورود باشد."}
        expected_scope = {
            "generally_binding": "general",
            "binding_on_authorities": "administrative_authorities",
            "case_specific": "case_parties",
            "persuasive": "persuasive_only",
            "non_binding": "none",
            "unknown": "unknown",
        }[legal_effect]
        if binding_scope != expected_scope:
            return {"status": "inconsistent_binding_scope",
                    "expected_scope": expected_scope,
                    "received_scope": binding_scope}
        reviewed_at = datetime.now(timezone.utc).isoformat()
        cur = c.execute(
            """INSERT INTO decision_authority_reviews
               (decision_id,authority_class,legal_effect,binding_scope,assessment_status,
                legal_basis,review_basis,official_effect_source,effective_from,effective_to,
                decision_fingerprint,reviewed_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                decision_id, authority_class, legal_effect, binding_scope, assessment_status,
                legal_basis.strip(), review_basis.strip(), official_effect_source.strip(),
                effective_from or None, effective_to or None,
                decision["source_fingerprint"], reviewed_at,
            ),
        )
        c.commit()
        return {
            "status": "review_recorded",
            "review_id": cur.lastrowid,
            "decision_id": decision_id,
            "assessment_status": assessment_status,
            "authority_class": authority_class,
            "legal_effect": legal_effect,
            "binding_scope": binding_scope,
            "decision_fingerprint": decision["source_fingerprint"],
            "reviewed_at": reviewed_at,
            "notice": "این سابقه به متن فعلی رأی متصل است؛ با تغییر اثرانگشت منبع، بازبینی باید تکرار شود.",
        }
    finally:
        c.close()


def get_decision_authority_assessment(decision_id: int) -> dict:
    c = connect()
    try:
        decision = c.execute(
            "SELECT id,source_fingerprint,authenticity_status FROM decisions WHERE id=?",
            (decision_id,),
        ).fetchone()
        if not decision:
            return {"status": "decision_not_found", "decision_id": decision_id}
        rows = c.execute(
            """SELECT * FROM decision_authority_reviews
               WHERE decision_id=? ORDER BY reviewed_at DESC,id DESC""",
            (decision_id,),
        ).fetchall()
        history = [dict(row) for row in rows]
        current = next(
            (row for row in history
             if row["decision_fingerprint"] == decision["source_fingerprint"]),
            None,
        )
        return {
            "status": "found",
            "decision_id": decision_id,
            "decision_authenticity_status": decision["authenticity_status"],
            "current_source_fingerprint": decision["source_fingerprint"],
            "current_assessment": current,
            "history": history,
            "notice": "فقط ارزیابی متصل به اثرانگشت فعلی رأی، ارزیابی جاری محسوب می‌شود.",
        }
    finally:
        c.close()
