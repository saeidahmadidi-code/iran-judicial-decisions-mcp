"""Conservative conflict-of-laws screening; never auto-selects the governing rule."""
import json
from datetime import date
from .db import connect

PRINCIPLES = {
 "hierarchy": "تقدم قاعده بالادست بر قاعده فروتر؛ احراز صلاحیت وضع، حدود تفویض و موضوع تعارض لازم است.",
 "speciality": "احتمال تقدم حکم خاص بر حکم عام در قلمرو خاص؛ وحدت موضوع، قلمرو و عدم نسخ/تخصیص بعدی باید احراز شود.",
 "later_in_time": "احتمال اثرگذاری قاعده مؤخر؛ تاریخ تصویب به‌تنهایی کافی نیست و تاریخ انتشار و لازم‌الاجرا شدن باید احراز شود.",
 "competence": "احتمال خروج مرجع واضع از حدود صلاحیت؛ مستلزم بررسی قانون تفویض‌کننده و حدود اختیار است.",
 "express_repeal": "نسخ صریح فقط با مستند صریح و قابل احراز قابل ثبت است.",
 "implicit_repeal": "نسخ ضمنی استنباطی استثنایی و نیازمند ناسازگاری غیرقابل جمع و بررسی قصد/ساختار قانون‌گذار است.",
}

def assess_conflict_candidates(version_a_id: int, version_b_id: int) -> dict:
    c = connect()
    try:
        rows = c.execute("""SELECT v.id AS version_id,v.instrument_id,v.version_label,
                   v.effective_from,v.valid_from,v.valid_to,v.published_at,v.repealed_at,
                   v.source_url,v.source_authority,v.source_verified_at,v.authenticity_status,
                   v.temporal_evidence_status,i.canonical_title,i.instrument_type,i.issuer,
                   i.approval_number,i.adopted_date,i.published_date,i.effective_date
                   FROM legal_instrument_versions v JOIN legal_instruments i ON i.id=v.instrument_id
                   WHERE v.id IN (?,?)""",(version_a_id,version_b_id)).fetchall()
        by_id = {r["version_id"]:dict(r) for r in rows}
        if version_a_id not in by_id or version_b_id not in by_id:
            return {"status":"version_not_found","requested":[version_a_id,version_b_id]}
        a,b=by_id[version_a_id],by_id[version_b_id]
        if a["version_id"] == b["version_id"]:
            return {"status":"same_version"}
        def verified(x):
            return (x["authenticity_status"]=="verified" and
                    x["temporal_evidence_status"]=="verified" and
                    bool(x["source_verified_at"]) and bool(x["source_url"]))
        flags=[]
        if a["instrument_id"] == b["instrument_id"]:
            flags.append({"principle":"same_instrument_versions",
                          "finding":"دو نسخه از یک سند تقنینی انتخاب شده‌اند؛ بررسی توالی اصلاحات و تاریخ اثرگذاری مقدم است.",
                          "status":"needs_timeline_review"})
        else:
            flags.append({"principle":"hierarchy","finding":PRINCIPLES["hierarchy"],"status":"requires_legal_review"})
            flags.append({"principle":"speciality","finding":PRINCIPLES["speciality"],"status":"requires_scope_comparison"})
            flags.append({"principle":"later_in_time","finding":PRINCIPLES["later_in_time"],"status":"requires_temporal_verification"})
            flags.append({"principle":"competence","finding":PRINCIPLES["competence"],"status":"requires_competence_review"})
        for x in (a,b):
            x["version_verified"] = verified(x)
        dates = {}
        for label,x in (("a",a),("b",b)):
            start=x["effective_from"] or x["valid_from"] or x["effective_date"]
            published=x["published_at"] or x["published_date"]
            dates[label]={"effective_start":start,"publication_date":published,
                          "repealed_at":x["repealed_at"],"valid_to":x["valid_to"]}
        overlap=None
        if dates["a"]["effective_start"] and dates["b"]["effective_start"]:
            overlap = not (dates["a"]["valid_to"] and dates["a"]["valid_to"] < dates["b"]["effective_start"] or
                           dates["b"]["valid_to"] and dates["b"]["valid_to"] < dates["a"]["effective_start"])
        return {"status":"screened_not_decided","candidates":[a,b],
                "both_versions_verified":verified(a) and verified(b),
                "temporal_data":dates,"temporal_overlap_possible":overlap,
                "principle_flags":flags,
                "not_assessed":["موضوع و قلمرو حکم","عام یا خاص بودن واقعی دو قاعده",
                    "اعتبار و حدود صلاحیت مرجع واضع","نسخ صریح یا ضمنی","قواعد انتقالی",
                    "تفسیر رسمی و آرای لازم‌الاتباع مرتبط"],
                "conclusion":None,
                "warning":"این خروجی غربالگری تعارض است، نه تعیین قانون حاکم. هیچ اصل تقدم به‌صورت خودکار اعمال نشده است."}
    finally:
        c.close()

def record_conflict_review(version_a_id: int, version_b_id: int, outcome: str,
                           legal_basis: str, reasoning: str) -> dict:
    allowed={"a_preferred","b_preferred","cumulative","harmonized","no_conflict","unresolved"}
    if outcome not in allowed:
        return {"status":"invalid_outcome","allowed":sorted(allowed)}
    if not legal_basis.strip() or not reasoning.strip():
        return {"status":"legal_basis_and_reasoning_required"}
    c=connect()
    try:
        ids={r["id"] for r in c.execute("SELECT id FROM legal_instrument_versions WHERE id IN (?,?)",
                                        (version_a_id,version_b_id)).fetchall()}
        if ids!={version_a_id,version_b_id}:
            return {"status":"version_not_found"}
        cur=c.execute("""INSERT INTO legal_conflict_assessments
          (version_a_id,version_b_id,outcome,legal_basis,reasoning)
          VALUES(?,?,?,?,?)""",(version_a_id,version_b_id,outcome,legal_basis.strip(),reasoning.strip()))
        c.commit()
        return {"status":"review_recorded","assessment_id":cur.lastrowid,
                "notice":"نتیجه تحلیل انسانی ثبت شد؛ ثبت نتیجه به‌تنهایی مرجعیت یا صحت مبنای استنادی را احراز نمی‌کند."}
    finally:
        c.close()

def get_conflict_review(assessment_id: int) -> dict:
    c=connect()
    try:
        row=c.execute("SELECT * FROM legal_conflict_assessments WHERE id=?",(assessment_id,)).fetchone()
        return {"status":"found","assessment":dict(row)} if row else {"status":"not_found"}
    finally:
        c.close()
