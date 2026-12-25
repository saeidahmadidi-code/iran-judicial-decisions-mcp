"""Versioned legal instruments with conservative temporal resolution.

No law text or date is treated as verified merely because it was entered.
A version is eligible for date resolution only when both its source and its
temporal evidence have been independently verified.
"""
from datetime import date
from .db import connect
from .legal_text import normalize_persian


def search_legal_instruments(query: str = "", limit: int = 20) -> dict:
    c = connect()
    try:
        if query.strip():
            q = "%" + normalize_persian(query) + "%"
            rows = c.execute(
                """SELECT id,canonical_title,official_title,instrument_type,issuer,
                          adopted_date,published_date,effective_date,current_status,
                          authenticity_status,temporal_evidence_status,official_source_url
                   FROM legal_instruments
                   WHERE lower(canonical_title) LIKE ? OR lower(official_title) LIKE ?
                   ORDER BY canonical_title LIMIT ?""", (q, q, max(1, min(int(limit), 100)))
            ).fetchall()
        else:
            rows = c.execute(
                """SELECT id,canonical_title,official_title,instrument_type,issuer,
                          adopted_date,published_date,effective_date,current_status,
                          authenticity_status,temporal_evidence_status,official_source_url
                   FROM legal_instruments ORDER BY canonical_title LIMIT ?""",
                (max(1, min(int(limit), 100)),)
            ).fetchall()
        return {"items": [dict(r) for r in rows], "count": len(rows)}
    finally:
        c.close()


def get_legal_instrument(instrument_id: int) -> dict:
    c = connect()
    try:
        row = c.execute("SELECT * FROM legal_instruments WHERE id=?", (instrument_id,)).fetchone()
        if not row:
            return {"error": "not_found"}
        versions = c.execute(
            """SELECT id,version_label,text_fingerprint,valid_from,valid_to,published_at,
                      effective_from,repealed_at,source_url,source_authority,
                      source_verified_at,authenticity_status,temporal_evidence_status
               FROM legal_instrument_versions WHERE instrument_id=? ORDER BY effective_from,id""",
            (instrument_id,)
        ).fetchall()
        result = dict(row)
        result["versions"] = [dict(v) for v in versions]
        return result
    finally:
        c.close()


def get_legal_provision(instrument_id: int, provision_number: str,
                        provision_type: str = "ماده", as_of: str = "") -> dict:
    if as_of:
        try:
            date.fromisoformat(as_of)
        except (TypeError, ValueError):
            return {"status": "invalid_as_of_date", "as_of": as_of,
                    "required_format": "YYYY-MM-DD", "items": [], "count": 0}
    c = connect()
    try:
        sql = """SELECT p.provision_type,p.provision_number,p.provision_suffix,p.provision_text,
                        p.source_start,p.source_end,p.text_fingerprint,
                        v.id AS version_id,v.version_label,v.effective_from,v.valid_to,
                        v.published_at,v.source_url,v.source_authority,
                        v.authenticity_status,v.temporal_evidence_status
                 FROM legal_provisions p
                 JOIN legal_instrument_versions v ON v.id=p.version_id
                 WHERE v.instrument_id=? AND p.provision_number=? AND p.provision_type=?"""
        args = [instrument_id, str(provision_number), provision_type]
        if as_of:
            sql += " AND COALESCE(v.effective_from,v.valid_from)<=? AND (v.valid_to IS NULL OR v.valid_to>=?)"
            args += [as_of, as_of]
        rows = c.execute(sql + " ORDER BY v.effective_from DESC,v.id DESC", args).fetchall()
        return {"items": [dict(r) for r in rows], "count": len(rows),
                "notice": "متن ماده فقط با وضعیت منبع و زمان‌مندی همان نسخه قابل اتکاست."}
    finally:
        c.close()


def resolve_applicable_law(instrument_id: int, as_of: str) -> dict:
    """Resolve only versions with verified source, authenticity and temporal evidence."""
    try:
        date.fromisoformat(as_of)
    except (TypeError, ValueError):
        return {"status": "invalid_as_of_date", "instrument_id": instrument_id,
                "as_of": as_of, "required_format": "YYYY-MM-DD"}
    c = connect()
    try:
        instrument = c.execute(
            "SELECT id,canonical_title,official_title FROM legal_instruments WHERE id=?",
            (instrument_id,)
        ).fetchone()
        if not instrument:
            return {"status": "not_found", "instrument_id": instrument_id, "as_of": as_of}
        rows = c.execute(
            """SELECT id,version_label,effective_from,valid_from,valid_to,published_at,
                      repealed_at,source_url,source_authority,source_verified_at,
                      authenticity_status,temporal_evidence_status,text_fingerprint
               FROM legal_instrument_versions WHERE instrument_id=?""", (instrument_id,)
        ).fetchall()
        eligible = []
        for row in rows:
            r = dict(row)
            start = r["effective_from"] or r["valid_from"]
            if (r["authenticity_status"] == "verified"
                    and r["temporal_evidence_status"] == "verified"
                    and r["source_verified_at"] and r["source_url"] and start and start <= as_of
                    and (r["valid_to"] is None or r["valid_to"] >= as_of)):
                eligible.append(r)
        base = {"instrument_id": instrument_id, "canonical_title": instrument["canonical_title"],
                "as_of": as_of, "candidate_versions": len(eligible)}
        if len(eligible) == 1:
            return {**base, "status": "resolved", "version": eligible[0]}
        if len(eligible) > 1:
            return {**base, "status": "ambiguous_temporal_evidence",
                    "versions": eligible,
                    "warning": "بیش از یک نسخه با بازه زمانی هم‌پوشان و مدارک احراز‌شده وجود دارد."}
        return {**base, "status": "insufficient_temporal_evidence",
                "known_versions": [dict(r) for r in rows],
                "warning": "هیچ نسخه‌ای هم‌زمان اصالت منبع و تاریخ اثرگذاری/اعتبار زمانی احراز‌شده ندارد؛ تعیین قانون حاکم ممکن نیست."}
    finally:
        c.close()
