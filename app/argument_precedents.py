"""Structured, auditable comparability assessment between case arguments and precedents."""
from .db import connect

RELATIONS = {"supports", "contradicts", "distinguishes", "overruled", "cited_only", "unknown"}
STATUSES = {"candidate", "reviewed", "rejected"}
FIELDS = (
    "subject_comparison", "cause_comparison", "legal_issue_comparison",
    "rule_comparison", "issuing_body_comparison", "temporal_comparison",
    "material_distinctions", "holding_summary", "application_analysis",
)


def assess_argument_precedent(argument_id: int, decision_id: int, relation: str,
                               subject_comparison: str = "", cause_comparison: str = "",
                               legal_issue_comparison: str = "", rule_comparison: str = "",
                               issuing_body_comparison: str = "", temporal_comparison: str = "",
                               material_distinctions: str = "", holding_summary: str = "",
                               application_analysis: str = "", assessment_status: str = "candidate",
                               review_basis: str = "") -> dict:
    if relation not in RELATIONS:
        return {"status": "invalid_relation", "allowed": sorted(RELATIONS)}
    if assessment_status not in STATUSES:
        return {"status": "invalid_assessment_status", "allowed": sorted(STATUSES)}
    values = locals()
    if assessment_status == "reviewed":
        if not review_basis.strip():
            return {"status": "review_basis_required"}
        missing = [field for field in FIELDS if not values[field].strip()]
        if missing:
            return {"status": "comparability_matrix_incomplete", "missing_fields": missing}
    c = connect()
    try:
        arg = c.execute(
            """SELECT a.id,a.issue_id,i.case_id FROM case_arguments a
               JOIN case_issues i ON i.id=a.issue_id WHERE a.id=?""",
            (argument_id,),
        ).fetchone()
        if not arg:
            return {"status": "argument_not_found"}
        decision = c.execute(
            """SELECT id,source_fingerprint,authenticity_status,source_url
               FROM decisions WHERE id=?""", (decision_id,)
        ).fetchone()
        if not decision:
            return {"status": "decision_not_found"}
        linked = c.execute(
            """SELECT id FROM case_issue_authorities
               WHERE issue_id=? AND authority_kind='decision' AND decision_id=?
                 AND assessment_status<>'rejected' ORDER BY id DESC LIMIT 1""",
            (arg["issue_id"], decision_id),
        ).fetchone()
        if not linked:
            return {"status": "decision_not_linked_to_argument_issue"}
        authority = c.execute(
            """SELECT id,assessment_status,decision_fingerprint,official_effect_source
               FROM decision_authority_reviews
               WHERE decision_id=? ORDER BY reviewed_at DESC,id DESC LIMIT 1""",
            (decision_id,),
        ).fetchone()
        if assessment_status == "reviewed":
            if decision["authenticity_status"] != "verified":
                return {"status": "decision_authenticity_not_verified"}
            if (not authority or authority["assessment_status"] != "verified"
                    or authority["decision_fingerprint"] != (decision["source_fingerprint"] or "")
                    or not authority["official_effect_source"]):
                return {"status": "current_verified_authority_review_required"}
        cur = c.execute(
            """INSERT INTO case_argument_precedent_assessments
               (argument_id,decision_id,relation,subject_comparison,cause_comparison,
                legal_issue_comparison,rule_comparison,issuing_body_comparison,
                temporal_comparison,material_distinctions,holding_summary,
                application_analysis,assessment_status,review_basis,decision_fingerprint,
                authority_review_id)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (argument_id,decision_id,relation,subject_comparison.strip(),cause_comparison.strip(),
             legal_issue_comparison.strip(),rule_comparison.strip(),issuing_body_comparison.strip(),
             temporal_comparison.strip(),material_distinctions.strip(),holding_summary.strip(),
             application_analysis.strip(),assessment_status,review_basis.strip(),
             decision["source_fingerprint"] or "", authority["id"] if authority else None),
        )
        c.commit()
        return {"status":"argument_precedent_assessed","assessment_id":cur.lastrowid,
                "argument_id":argument_id,"decision_id":decision_id,"relation":relation,
                "assessment_status":assessment_status,
                "notice":"این ارزیابی، قیاس حقوقی ثبت‌شده است؛ شباهت موضوعی به‌تنهایی وحدت سبب، مبنا، موضوع یا قابلیت تسری رأی را اثبات نمی‌کند."}
    finally:
        c.close()


def list_argument_precedents(argument_id: int) -> dict:
    c = connect()
    try:
        arg = c.execute("SELECT id,issue_id FROM case_arguments WHERE id=?", (argument_id,)).fetchone()
        if not arg:
            return {"status":"argument_not_found"}
        rows = c.execute(
            """SELECT p.*,d.title AS decision_title,d.decision_number,d.decision_date,
                      d.authority,d.branch,d.authenticity_status,
                      d.source_fingerprint AS current_fingerprint
               FROM case_argument_precedent_assessments p
               JOIN decisions d ON d.id=p.decision_id
               WHERE p.argument_id=? ORDER BY p.id""", (argument_id,)
        ).fetchall()
        items=[]
        for raw in rows:
            item=dict(raw)
            item["stale"]=(item["decision_fingerprint"] or "") != (item["current_fingerprint"] or "")
            current=c.execute(
                """SELECT id,assessment_status,decision_fingerprint,official_effect_source
                   FROM decision_authority_reviews WHERE decision_id=?
                   ORDER BY reviewed_at DESC,id DESC LIMIT 1""",(item["decision_id"],)
            ).fetchone()
            item["authority_review_current"]=bool(
                item["authenticity_status"]=="verified"
                and current and current["assessment_status"]=="verified"
                and current["decision_fingerprint"]==(item["current_fingerprint"] or "")
                and current["official_effect_source"]
            )
            if item["stale"]:
                item["effective_status"]="stale"
            elif item["assessment_status"]=="reviewed" and not item["authority_review_current"]:
                item["effective_status"]="re_review_required"
            else:
                item["effective_status"]=item["assessment_status"]
            items.append(item)
        return {"status":"found","argument_id":argument_id,"count":len(items),"items":items,
                "notice":"تغییر متن رأی یا از اعتبار افتادن ارزیابی جاری مرجع، اتکای قبلی را نیازمند بازبینی می‌کند."}
    finally:
        c.close()
