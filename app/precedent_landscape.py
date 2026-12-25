"""Auditable precedent landscape for authorities linked to a case issue."""
from .db import connect
from .decision_relationships import list_decision_relationships


def assess_issue_precedent_landscape(issue_id: int) -> dict:
    c = connect()
    try:
        issue = c.execute(
            "SELECT id,case_id,issue,legal_question FROM case_issues WHERE id=?",
            (issue_id,),
        ).fetchone()
        if not issue:
            return {"status": "issue_not_found", "issue_id": issue_id}
        links = c.execute(
            """SELECT l.id AS link_id,l.relation,l.relevance_basis,l.legal_basis,
                      l.assessment_status AS link_status,l.source_status AS link_source_status,
                      l.source_fingerprint AS linked_fingerprint,
                      d.id AS decision_id,d.title,d.decision_number,d.decision_date,
                      d.source_url,d.source_fingerprint AS current_fingerprint,
                      d.authenticity_status
               FROM case_issue_authorities l
               JOIN decisions d ON d.id=l.decision_id
               WHERE l.issue_id=? AND l.authority_kind='decision'
                 AND l.assessment_status<>'rejected'
               ORDER BY l.id""",
            (issue_id,),
        ).fetchall()
        candidates = []
        for raw in links:
            item = dict(raw)
            item["link_stale"] = item["linked_fingerprint"] != (item["current_fingerprint"] or "")
            authority = c.execute(
                """SELECT authority_class,legal_effect,binding_scope,assessment_status,
                          legal_basis,official_effect_source,decision_fingerprint,reviewed_at
                   FROM decision_authority_reviews
                   WHERE decision_id=? ORDER BY reviewed_at DESC,id DESC LIMIT 1""",
                (item["decision_id"],),
            ).fetchone()
            item["authority_assessment"] = dict(authority) if authority else None
            if authority:
                item["authority_assessment_current"] = (
                    authority["decision_fingerprint"] == (item["current_fingerprint"] or "")
                )
            else:
                item["authority_assessment_current"] = False
            graph = list_decision_relationships(item["decision_id"], "both")
            relationships = []
            for rel in graph.get("relationships", []):
                if rel["cited_decision_id"] == item["decision_id"]:
                    orientation = "later_decision_refers_to_candidate"
                else:
                    orientation = "candidate_refers_to_prior_decision"
                kind = rel["relationship_type"]
                if orientation == "later_decision_refers_to_candidate" and kind in {"applied", "followed"}:
                    signal = "later_application_or_following"
                elif orientation == "later_decision_refers_to_candidate" and kind == "distinguished":
                    signal = "later_distinguishing"
                elif orientation == "later_decision_refers_to_candidate" and kind in {"departed_from", "overruled"}:
                    signal = "later_departure_or_overruling"
                elif kind == "cited_only":
                    signal = "citation_without_recorded_treatment"
                else:
                    signal = "other_or_unclassified_treatment"
                relationships.append({
                    "relationship_id": rel["id"],
                    "citing_decision_id": rel["citing_decision_id"],
                    "citing_title": rel["citing_title"],
                    "cited_decision_id": rel["cited_decision_id"],
                    "cited_title": rel["cited_title"],
                    "relationship_type": kind,
                    "assessment_status": rel["assessment_status"],
                    "orientation": orientation,
                    "signal": signal,
                    "current_for_both_sources": rel["current_for_both_sources"],
                    "source_excerpt": rel["source_excerpt"],
                    "official_source_url": rel["official_source_url"],
                })
            item["relationships"] = relationships
            item["relationship_count"] = len(relationships)
            item["current_relationship_count"] = sum(x["current_for_both_sources"] for x in relationships)
            item["verified_relationship_count"] = sum(
                x["assessment_status"] == "verified" and x["current_for_both_sources"]
                for x in relationships
            )
            item["later_treatment_signals"] = {
                signal: sum(x["signal"] == signal for x in relationships)
                for signal in (
                    "later_application_or_following", "later_distinguishing",
                    "later_departure_or_overruling", "citation_without_recorded_treatment",
                    "other_or_unclassified_treatment",
                )
            }
            item["effective_link_status"] = "stale" if item["link_stale"] else item["link_status"]
            candidates.append(item)
        return {
            "status": "found",
            "issue": dict(issue),
            "candidate_count": len(candidates),
            "candidates": candidates,
            "notice": (
                "این خروجی نقشه سوابق استنادی و سیگنال‌های ثبت‌شده است، نه تعیین اعتبار نهایی رأی، "
                "نسخ یا عدول معتبر، وحدت موضوع، قانون حاکم یا نتیجه دعوا. رابطه provisional یا stale "
                "نباید به‌عنوان رویه احرازشده گزارش شود؛ هر رابطه باید با متن رأی لاحق و منبع رسمی بازبینی شود."
            ),
        }
    finally:
        c.close()
