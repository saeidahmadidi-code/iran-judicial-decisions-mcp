"""Auditable amendment history and provision-level text comparison."""
import difflib
from datetime import datetime, timezone
from .db import connect
from .legal_dates import normalize_legal_date

EVENT_KINDS = {"amendment", "repeal", "correction", "interpretation", "suspension", "annulment", "other"}
CHANGE_KINDS = {"added", "modified", "repealed", "renumbered", "unclassified"}

def record_amendment_event(instrument_id: int, event_kind: str, change_kind: str,
                           source_url: str, source_authority: str,
                           effective_date: str = "", calendar: str = "jalali",
                           prior_provision_id: int | None = None,
                           resulting_provision_id: int | None = None,
                           description: str = "", source_document_id: str = "") -> dict:
    if event_kind not in EVENT_KINDS:
        return {"status": "invalid_event_kind", "allowed": sorted(EVENT_KINDS)}
    if change_kind not in CHANGE_KINDS:
        return {"status": "invalid_change_kind", "allowed": sorted(CHANGE_KINDS)}
    if not source_url.strip() or not source_authority.strip():
        return {"status": "missing_source_provenance",
                "required": ["source_url", "source_authority"]}
    normalized = None
    if effective_date:
        try:
            normalized = normalize_legal_date(effective_date, calendar)
        except (ValueError, RuntimeError) as exc:
            return {"status": "invalid_effective_date", "detail": str(exc)}
    c = connect()
    try:
        if not c.execute("SELECT 1 FROM legal_instruments WHERE id=?", (instrument_id,)).fetchone():
            return {"status": "instrument_not_found", "instrument_id": instrument_id}
        for provision_id in (prior_provision_id, resulting_provision_id):
            if provision_id is not None:
                row = c.execute("""SELECT v.instrument_id FROM legal_provisions p
                                  JOIN legal_instrument_versions v ON v.id=p.version_id
                                  WHERE p.id=?""", (provision_id,)).fetchone()
                if not row or row["instrument_id"] != instrument_id:
                    return {"status": "provision_instrument_mismatch", "provision_id": provision_id}
        cur = c.execute("""INSERT INTO legal_amendment_events
          (instrument_id,event_kind,change_kind,effective_date,effective_date_original,date_calendar,
           prior_provision_id,resulting_provision_id,description,source_url,source_authority,source_document_id)
          VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
          (instrument_id,event_kind,change_kind,
           normalized["normalized_gregorian"] if normalized else None,
           effective_date,calendar if effective_date else "unknown",
           prior_provision_id,resulting_provision_id,description.strip(),source_url.strip(),
           source_authority.strip(),source_document_id.strip()))
        c.commit()
        return {"status": "recorded_unverified", "event_id": cur.lastrowid,
                "effective_date": normalized,
                "notice": "ثبت رویداد به معنی احراز اصالت منبع یا تاریخ اثرگذاری نیست."}
    finally:
        c.close()

def review_amendment_event(event_id: int, authenticity_status: str,
                           temporal_evidence_status: str, review_basis: str) -> dict:
    if authenticity_status not in {"verified", "unverified", "rejected"}:
        return {"status": "invalid_authenticity_status"}
    if temporal_evidence_status not in {"verified", "unknown", "rejected"}:
        return {"status": "invalid_temporal_status"}
    if not review_basis.strip():
        return {"status": "review_basis_required"}
    c = connect()
    try:
        row = c.execute("SELECT id,source_url,source_authority,effective_date FROM legal_amendment_events WHERE id=?",
                        (event_id,)).fetchone()
        if not row:
            return {"status": "not_found", "event_id": event_id}
        if temporal_evidence_status == "verified" and not row["effective_date"]:
            return {"status": "effective_date_evidence_required",
                    "notice": "بدون تاریخ اثرگذاری ثبت‌شده، تأیید ادله زمانی مجاز نیست."}
        verified_at = (datetime.now(timezone.utc).isoformat()
                       if authenticity_status == "verified" and temporal_evidence_status == "verified"
                       else None)
        c.execute("""UPDATE legal_amendment_events SET authenticity_status=?,
                     temporal_evidence_status=?,source_verified_at=?,review_basis=? WHERE id=?""",
                  (authenticity_status,temporal_evidence_status,verified_at,review_basis.strip(),event_id))
        c.commit()
        return {"status": "reviewed", "event_id": event_id,
                "source_verified_at": verified_at,
                "notice": "تأیید صرفاً بر مبنای بررسی ثبت‌شده است؛ مبنای بررسی باید قابل ممیزی باشد."}
    finally:
        c.close()

def list_amendment_events(instrument_id: int, include_unverified: bool = True) -> dict:
    c = connect()
    try:
        sql = "SELECT * FROM legal_amendment_events WHERE instrument_id=?"
        args = [instrument_id]
        if not include_unverified:
            sql += " AND authenticity_status='verified' AND temporal_evidence_status='verified'"
        sql += " ORDER BY COALESCE(effective_date,'9999-12-31'),id"
        rows = [dict(x) for x in c.execute(sql,args).fetchall()]
        return {"instrument_id": instrument_id, "events": rows, "count": len(rows)}
    finally:
        c.close()

def compare_legal_provisions(prior_provision_id: int, resulting_provision_id: int) -> dict:
    c = connect()
    try:
        rows = c.execute("""SELECT p.id,v.instrument_id,p.provision_type,p.provision_number,p.provision_suffix,
                   p.provision_text,p.text_fingerprint,v.version_label,v.effective_from,
                   v.authenticity_status,v.temporal_evidence_status,v.source_url
                   FROM legal_provisions p JOIN legal_instrument_versions v ON v.id=p.version_id
                   WHERE p.id IN (?,?)""", (prior_provision_id,resulting_provision_id)).fetchall()
        by_id = {r["id"]: dict(r) for r in rows}
        if prior_provision_id not in by_id or resulting_provision_id not in by_id:
            return {"status": "provision_not_found"}
        before, after = by_id[prior_provision_id], by_id[resulting_provision_id]
        if before["instrument_id"] != after["instrument_id"]:
            return {"status": "different_legal_instruments", "before": before, "after": after}
        if before["provision_type"] != after["provision_type"]:
            return {"status": "incomparable_provision_types", "before": before, "after": after}
        diff = list(difflib.unified_diff(before["provision_text"].splitlines(),
                    after["provision_text"].splitlines(),fromfile="prior",tofile="resulting",lineterm=""))
        return {"status": "compared", "before": before, "after": after,
                "text_changed": before["provision_text"] != after["provision_text"],
                "unified_diff": diff,
                "both_versions_verified": all(x["authenticity_status"] == "verified"
                    and x["temporal_evidence_status"] == "verified" and x["source_url"]
                    for x in (before,after)),
                "notice": "این مقایسه صرفاً اختلاف لفظی متن را نشان می‌دهد؛ تشخیص اثر حقوقی تغییر نیازمند تحلیل مستقل است."}
    finally:
        c.close()
