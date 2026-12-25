"""Structured, evidence-linked case dossier primitives.

This module records assertions and provenance; it does not decide disputed facts
or determine the governing law automatically.
"""
from .db import connect
from .legal_dates import normalize_legal_date

FACT_STATUSES={"established","admitted","disputed","alleged","inferred","unknown"}
FACT_SOURCES={"party_assertion","admission","document","testimony","expert_opinion","official_record","court_finding","other"}
EVIDENCE_STATUSES={"verified","unverified","disputed","rejected"}
EVIDENCE_RELATIONS={"supports","contradicts","contextual","neutral"}
RULE_STATUSES={"verified","candidate","conflicted","unresolved"}
BURDEN_STATUSES={"provisional","reviewed","unresolved"}

def create_case(title:str, jurisdiction:str="", procedural_stage:str="unknown",
                objective:str="", confidentiality_note:str="")->dict:
    if not title.strip():
        return {"status":"case_title_required"}
    c=connect()
    try:
        cur=c.execute("""INSERT INTO case_records
            (title,jurisdiction,procedural_stage,objective,confidentiality_note)
            VALUES(?,?,?,?,?)""",
            (title.strip(),jurisdiction.strip(),procedural_stage.strip() or "unknown",
             objective.strip(),confidentiality_note.strip()))
        c.commit()
        return {"status":"case_created","case_id":cur.lastrowid}
    finally:c.close()

def add_case_fact(case_id:int,statement:str,fact_status:str="alleged",
                  source_type:str="party_assertion",event_date:str="",
                  calendar:str="jalali")->dict:
    if fact_status not in FACT_STATUSES:return {"status":"invalid_fact_status","allowed":sorted(FACT_STATUSES)}
    if source_type not in FACT_SOURCES:return {"status":"invalid_source_type","allowed":sorted(FACT_SOURCES)}
    if not statement.strip():return {"status":"fact_statement_required"}
    normalized=None; original=""; used_calendar="unknown"
    if event_date:
        try:
            result=normalize_legal_date(event_date,calendar)
            normalized=result["normalized_gregorian"];original=result["source_date_original"];used_calendar=result["source_calendar"]
        except (ValueError,RuntimeError) as exc:
            return {"status":"invalid_event_date","detail":str(exc)}
    c=connect()
    try:
        if not c.execute("SELECT 1 FROM case_records WHERE id=?",(case_id,)).fetchone():
            return {"status":"case_not_found","case_id":case_id}
        cur=c.execute("""INSERT INTO case_facts
            (case_id,statement,fact_status,source_type,event_date,date_original,date_calendar)
            VALUES(?,?,?,?,?,?,?)""",
            (case_id,statement.strip(),fact_status,source_type,normalized,original,used_calendar))
        c.commit()
        return {"status":"fact_recorded","fact_id":cur.lastrowid,"event_date":normalized,
                "fact_status":fact_status,"source_type":source_type}
    finally:c.close()

def add_case_evidence(case_id:int,evidence_type:str,description:str,
                      source_reference:str="",authenticity_status:str="unverified",
                      evidentiary_note:str="")->dict:
    if authenticity_status not in EVIDENCE_STATUSES:
        return {"status":"invalid_evidence_status","allowed":sorted(EVIDENCE_STATUSES)}
    if not description.strip():return {"status":"evidence_description_required"}
    c=connect()
    try:
        if not c.execute("SELECT 1 FROM case_records WHERE id=?",(case_id,)).fetchone():
            return {"status":"case_not_found","case_id":case_id}
        cur=c.execute("""INSERT INTO case_evidence
            (case_id,evidence_type,description,source_reference,authenticity_status,evidentiary_note)
            VALUES(?,?,?,?,?,?)""",
            (case_id,evidence_type.strip() or "other",description.strip(),source_reference.strip(),
             authenticity_status,evidentiary_note.strip()))
        c.commit()
        return {"status":"evidence_recorded","evidence_id":cur.lastrowid,
                "authenticity_status":authenticity_status}
    finally:c.close()

def link_fact_evidence(fact_id:int,evidence_id:int,relation:str,explanation:str="")->dict:
    if relation not in EVIDENCE_RELATIONS:
        return {"status":"invalid_evidence_relation","allowed":sorted(EVIDENCE_RELATIONS)}
    c=connect()
    try:
        rows=c.execute("""SELECT f.case_id AS fact_case,e.case_id AS evidence_case
            FROM case_facts f JOIN case_evidence e ON e.id=? WHERE f.id=?""",
            (evidence_id,fact_id)).fetchone()
        if not rows:return {"status":"fact_or_evidence_not_found"}
        if rows["fact_case"]!=rows["evidence_case"]:return {"status":"cross_case_link_not_allowed"}
        cur=c.execute("""INSERT OR IGNORE INTO fact_evidence_links
            (fact_id,evidence_id,relation,explanation) VALUES(?,?,?,?)""",
            (fact_id,evidence_id,relation,explanation.strip()))
        c.commit()
        return {"status":"link_recorded","link_id":cur.lastrowid,
                "fact_id":fact_id,"evidence_id":evidence_id,"relation":relation}
    finally:c.close()

def add_case_issue(case_id:int,issue:str,legal_question:str,
                   governing_rule_status:str="unresolved",legal_basis:str="",
                   unresolved_points:str="")->dict:
    if governing_rule_status not in RULE_STATUSES:
        return {"status":"invalid_governing_rule_status","allowed":sorted(RULE_STATUSES)}
    if not issue.strip() or not legal_question.strip():return {"status":"issue_and_question_required"}
    if governing_rule_status=="verified" and not legal_basis.strip():
        return {"status":"verified_rule_requires_legal_basis"}
    c=connect()
    try:
        if not c.execute("SELECT 1 FROM case_records WHERE id=?",(case_id,)).fetchone():
            return {"status":"case_not_found","case_id":case_id}
        cur=c.execute("""INSERT INTO case_issues
            (case_id,issue,legal_question,governing_rule_status,legal_basis,unresolved_points)
            VALUES(?,?,?,?,?,?)""",
            (case_id,issue.strip(),legal_question.strip(),governing_rule_status,
             legal_basis.strip(),unresolved_points.strip()))
        c.commit()
        return {"status":"issue_recorded","issue_id":cur.lastrowid,
                "governing_rule_status":governing_rule_status}
    finally:c.close()

def record_burden_assessment(case_id:int,responsible_party:str,burden_description:str,
                             legal_basis:str,issue_id:int|None=None,evidentiary_gap:str="",
                             assessment_status:str="provisional",review_basis:str="")->dict:
    if assessment_status not in BURDEN_STATUSES:
        return {"status":"invalid_assessment_status","allowed":sorted(BURDEN_STATUSES)}
    if not responsible_party.strip() or not burden_description.strip() or not legal_basis.strip():
        return {"status":"party_burden_and_legal_basis_required"}
    if assessment_status=="reviewed" and not review_basis.strip():
        return {"status":"review_basis_required"}
    c=connect()
    try:
        if not c.execute("SELECT 1 FROM case_records WHERE id=?",(case_id,)).fetchone():
            return {"status":"case_not_found","case_id":case_id}
        if issue_id is not None:
            issue=c.execute("SELECT case_id FROM case_issues WHERE id=?",(issue_id,)).fetchone()
            if not issue:return {"status":"issue_not_found","issue_id":issue_id}
            if issue["case_id"]!=case_id:return {"status":"cross_case_issue_not_allowed"}
        cur=c.execute("""INSERT INTO case_burden_assessments
            (case_id,issue_id,responsible_party,burden_description,legal_basis,evidentiary_gap,
             assessment_status,review_basis) VALUES(?,?,?,?,?,?,?,?)""",
            (case_id,issue_id,responsible_party.strip(),burden_description.strip(),legal_basis.strip(),
             evidentiary_gap.strip(),assessment_status,review_basis.strip()))
        c.commit()
        return {"status":"burden_assessment_recorded","assessment_id":cur.lastrowid,
                "assessment_status":assessment_status}
    finally:c.close()

def get_case_dossier(case_id:int)->dict:
    c=connect()
    try:
        case=c.execute("SELECT * FROM case_records WHERE id=?",(case_id,)).fetchone()
        if not case:return {"status":"case_not_found","case_id":case_id}
        facts=[]
        for row in c.execute("SELECT * FROM case_facts WHERE case_id=? ORDER BY id",(case_id,)).fetchall():
            fact=dict(row)
            fact["evidence"]=[dict(x) for x in c.execute("""SELECT e.*,l.relation,l.explanation
                FROM fact_evidence_links l JOIN case_evidence e ON e.id=l.evidence_id
                WHERE l.fact_id=? ORDER BY e.id""",(fact["id"],)).fetchall()]
            facts.append(fact)
        evidence=[dict(x) for x in c.execute("SELECT * FROM case_evidence WHERE case_id=? ORDER BY id",(case_id,)).fetchall()]
        issues=[dict(x) for x in c.execute("SELECT * FROM case_issues WHERE case_id=? ORDER BY id",(case_id,)).fetchall()]
        burdens=[dict(x) for x in c.execute("SELECT * FROM case_burden_assessments WHERE case_id=? ORDER BY id",(case_id,)).fetchall()]
        return {"status":"found","case":dict(case),"facts":facts,"evidence":evidence,
                "issues":issues,"burden_assessments":burdens,
                "notice":"وضعیت‌های alleged و inferred به معنی امر اثبات‌شده نیستند؛ verified بودن منبع دلیل نیز به‌تنهایی دلالت آن بر واقعه را قطعی نمی‌کند."}
    finally:c.close()


ELEMENT_KINDS={"constituent","procedural","defense","exception","remedy","other"}
ELEMENT_ASSESSMENTS={"unassessed","provisionally_met","provisionally_unmet","disputed","reviewed_met","reviewed_unmet","unresolved"}

def add_issue_element(issue_id:int,element_text:str,element_kind:str="constituent",
                      legal_basis:str="",assessment_status:str="unassessed",
                      review_basis:str="")->dict:
    if element_kind not in ELEMENT_KINDS:
        return {"status":"invalid_element_kind","allowed":sorted(ELEMENT_KINDS)}
    if assessment_status not in ELEMENT_ASSESSMENTS:
        return {"status":"invalid_element_assessment","allowed":sorted(ELEMENT_ASSESSMENTS)}
    if not element_text.strip():return {"status":"element_text_required"}
    if assessment_status in {"reviewed_met","reviewed_unmet"} and not review_basis.strip():
        return {"status":"review_basis_required"}
    if assessment_status in {"provisionally_met","provisionally_unmet","reviewed_met","reviewed_unmet"} and not legal_basis.strip():
        return {"status":"element_assessment_requires_legal_basis"}
    c=connect()
    try:
        issue=c.execute("SELECT case_id FROM case_issues WHERE id=?",(issue_id,)).fetchone()
        if not issue:return {"status":"issue_not_found","issue_id":issue_id}
        cur=c.execute("""INSERT INTO case_issue_elements
            (issue_id,element_text,element_kind,legal_basis,assessment_status,review_basis)
            VALUES(?,?,?,?,?,?)""",
            (issue_id,element_text.strip(),element_kind,legal_basis.strip(),assessment_status,review_basis.strip()))
        c.commit()
        return {"status":"element_recorded","element_id":cur.lastrowid,"case_id":issue["case_id"]}
    finally:c.close()

def link_fact_to_element(element_id:int,fact_id:int,relation:str,explanation:str="")->dict:
    if relation not in EVIDENCE_RELATIONS:
        return {"status":"invalid_element_fact_relation","allowed":sorted(EVIDENCE_RELATIONS)}
    c=connect()
    try:
        rows=c.execute("""SELECT i.case_id AS issue_case,f.case_id AS fact_case
            FROM case_issue_elements e JOIN case_issues i ON i.id=e.issue_id
            JOIN case_facts f ON f.id=? WHERE e.id=?""",(fact_id,element_id)).fetchone()
        if not rows:return {"status":"element_or_fact_not_found"}
        if rows["issue_case"]!=rows["fact_case"]:return {"status":"cross_case_element_link_not_allowed"}
        cur=c.execute("""INSERT OR IGNORE INTO fact_element_links
            (element_id,fact_id,relation,explanation) VALUES(?,?,?,?)""",
            (element_id,fact_id,relation,explanation.strip()))
        c.commit()
        return {"status":"element_fact_link_recorded","link_id":cur.lastrowid,
                "element_id":element_id,"fact_id":fact_id,"relation":relation}
    finally:c.close()

def assess_issue_elements(issue_id:int)->dict:
    """Return an evidence map only; do not determine legal sufficiency or case outcome."""
    c=connect()
    try:
        issue=c.execute("SELECT * FROM case_issues WHERE id=?",(issue_id,)).fetchone()
        if not issue:return {"status":"issue_not_found","issue_id":issue_id}
        elements=[]
        for row in c.execute("SELECT * FROM case_issue_elements WHERE issue_id=? ORDER BY id",(issue_id,)).fetchall():
            element=dict(row)
            links=c.execute("""SELECT f.id AS fact_id,f.statement,f.fact_status,f.source_type,
                l.relation,l.explanation,
                (SELECT COUNT(*) FROM fact_evidence_links fel WHERE fel.fact_id=f.id AND fel.relation='supports') AS supporting_evidence_count,
                (SELECT COUNT(*) FROM fact_evidence_links fel WHERE fel.fact_id=f.id AND fel.relation='contradicts') AS contradicting_evidence_count
                FROM fact_element_links l JOIN case_facts f ON f.id=l.fact_id
                WHERE l.element_id=? ORDER BY f.id""",(element["id"],)).fetchall()
            mapped=[dict(x) for x in links]
            element["fact_links"]=mapped
            element["supporting_fact_count"]=sum(1 for x in mapped if x["relation"]=="supports")
            element["contradicting_fact_count"]=sum(1 for x in mapped if x["relation"]=="contradicts")
            element["admitted_or_established_support_count"]=sum(
                1 for x in mapped if x["relation"]=="supports" and x["fact_status"] in {"admitted","established"})
            element["evidentiary_warning"]=(
                "این نقشه فقط ارتباط ثبت‌شده میان عنصر و وقایع را نشان می‌دهد؛ کفایت دلیل، بار اثبات و تحقق عنصر باید با قانون حاکم و ارزیابی قضایی مستقل بررسی شود."
            )
            elements.append(element)
        return {"status":"found","issue":dict(issue),"elements":elements,
                "element_count":len(elements),
                "unmapped_element_count":sum(1 for x in elements if not x["fact_links"]),
                "elements_with_contradicting_facts":sum(1 for x in elements if x["contradicting_fact_count"]),
                "notice":"وجود واقعه مؤید یا دلیل ثبت‌شده به معنی اثبات قضایی عنصر نیست؛ وضعیت‌های reviewed فقط بازبینی انسانی ثبت‌شده را بازتاب می‌دهند."}
    finally:c.close()


EVIDENCE_CONFLICT_OUTCOMES={"apparent_conflict","reconciled","corroborating","inconclusive","irrelevant"}

def assess_case_evidence_conflicts(case_id:int)->dict:
    """Find explicitly recorded support/contradiction pairs; never infer credibility or truth."""
    c=connect()
    try:
        case=c.execute("SELECT id FROM case_records WHERE id=?",(case_id,)).fetchone()
        if not case:return {"status":"case_not_found","case_id":case_id}
        rows=c.execute("""SELECT f.id AS fact_id,f.statement AS fact_statement,
            f.fact_status,sa.id AS supporting_evidence_id,sa.description AS supporting_description,
            sa.source_reference AS supporting_source,sa.authenticity_status AS supporting_authenticity,
            ca.id AS contradicting_evidence_id,ca.description AS contradicting_description,
            ca.source_reference AS contradicting_source,ca.authenticity_status AS contradicting_authenticity
            FROM case_facts f
            JOIN fact_evidence_links ls ON ls.fact_id=f.id AND ls.relation='supports'
            JOIN case_evidence sa ON sa.id=ls.evidence_id
            JOIN fact_evidence_links lc ON lc.fact_id=f.id AND lc.relation='contradicts'
            JOIN case_evidence ca ON ca.id=lc.evidence_id
            WHERE f.case_id=? AND sa.id<>ca.id
            ORDER BY f.id,sa.id,ca.id""",(case_id,)).fetchall()
        pairs=[]
        seen=set()
        for row in rows:
            item=dict(row)
            key=(item["fact_id"],min(item["supporting_evidence_id"],item["contradicting_evidence_id"]),
                 max(item["supporting_evidence_id"],item["contradicting_evidence_id"]))
            if key in seen:continue
            seen.add(key)
            review=c.execute("""SELECT * FROM case_evidence_conflict_reviews
                WHERE case_id=? AND fact_id=? AND evidence_a_id=? AND evidence_b_id=?
                ORDER BY id DESC LIMIT 1""",(case_id,*key)).fetchone()
            item["review"]=dict(review) if review else None
            item["review_status"]="reviewed" if review else "pending_review"
            item["warning"]="این تعارض از روابطی استخراج شده که کاربر ثبت کرده است؛ سامانه درباره صدق واقعه، اعتبار ترجیحی دلیل یا نتیجه دعوا داوری نمی‌کند."
            pairs.append(item)
        return {"status":"found","case_id":case_id,"conflict_pair_count":len(pairs),
                "pending_review_count":sum(1 for x in pairs if x["review_status"]=="pending_review"),
                "pairs":pairs,
                "notice":"تعارض داده‌ای با تعارض حقوقی یا اثباتیِ حل‌نشده یکسان نیست. ارزیابی باید با توجه به منشأ، اصالت، زمان، دلالت، امکان جمع و سایر قرائن انجام شود."}
    finally:c.close()

def review_case_evidence_conflict(case_id:int,fact_id:int,evidence_a_id:int,evidence_b_id:int,
                                  outcome:str,reasoning:str,review_basis:str,
                                  legal_or_evidentiary_basis:str="")->dict:
    if outcome not in EVIDENCE_CONFLICT_OUTCOMES:
        return {"status":"invalid_conflict_review_outcome","allowed":sorted(EVIDENCE_CONFLICT_OUTCOMES)}
    if not reasoning.strip() or not review_basis.strip():
        return {"status":"reasoning_and_review_basis_required"}
    if evidence_a_id==evidence_b_id:return {"status":"same_evidence_not_a_conflict"}
    a,b=sorted((evidence_a_id,evidence_b_id))
    c=connect()
    try:
        rows=c.execute("""SELECT f.case_id AS fact_case,ea.case_id AS a_case,eb.case_id AS b_case
            FROM case_facts f JOIN case_evidence ea ON ea.id=?
            JOIN case_evidence eb ON eb.id=? WHERE f.id=?""",(a,b,fact_id)).fetchone()
        if not rows:return {"status":"fact_or_evidence_not_found"}
        if rows["fact_case"]!=case_id or rows["a_case"]!=case_id or rows["b_case"]!=case_id:
            return {"status":"cross_case_conflict_review_not_allowed"}
        links=c.execute("""SELECT evidence_id,relation FROM fact_evidence_links
            WHERE fact_id=? AND evidence_id IN (?,?)""",(fact_id,a,b)).fetchall()
        relations={x["evidence_id"]:x["relation"] for x in links}
        if len(relations)!=2 or set(relations.values())!={"supports","contradicts"}:
            return {"status":"evidence_pair_not_recorded_as_support_and_contradiction"}
        cur=c.execute("""INSERT INTO case_evidence_conflict_reviews
            (case_id,fact_id,evidence_a_id,evidence_b_id,outcome,reasoning,
             legal_or_evidentiary_basis,review_basis)
            VALUES(?,?,?,?,?,?,?,?)""",
            (case_id,fact_id,a,b,outcome,reasoning.strip(),legal_or_evidentiary_basis.strip(),review_basis.strip()))
        c.commit()
        return {"status":"conflict_review_recorded","review_id":cur.lastrowid,
                "outcome":outcome,"case_id":case_id,"fact_id":fact_id}
    finally:c.close()


ARGUMENT_SIDES={"claimant","respondent","third_party","court","other"}
ARGUMENT_KINDS={"legal","factual","procedural","evidentiary","remedial","other"}
ARGUMENT_STATUSES={"candidate","supported","contested","unresolved","withdrawn"}
ARGUMENT_LINK_RELATIONS={"supports","undermines","contextual","neutral"}
ARGUMENT_REVIEW_TYPES={"adversarial","supportive"}
ARGUMENT_REVIEW_SEVERITIES={"blocker","material","supplemental"}
ARGUMENT_REVIEW_DISPOSITIONS={"upheld","revised","withdrawn","unresolved"}

def add_case_argument(issue_id:int,side:str,argument_kind:str,proposition:str,
                      reasoning:str="",legal_basis:str="",status:str="candidate")->dict:
    if side not in ARGUMENT_SIDES:return {"status":"invalid_argument_side","allowed":sorted(ARGUMENT_SIDES)}
    if argument_kind not in ARGUMENT_KINDS:return {"status":"invalid_argument_kind","allowed":sorted(ARGUMENT_KINDS)}
    if status not in ARGUMENT_STATUSES:return {"status":"invalid_argument_status","allowed":sorted(ARGUMENT_STATUSES)}
    if not proposition.strip():return {"status":"argument_proposition_required"}
    if status=="supported" and (not reasoning.strip() or not legal_basis.strip()):
        return {"status":"supported_argument_requires_reasoning_and_basis"}
    c=connect()
    try:
        issue=c.execute("SELECT case_id FROM case_issues WHERE id=?",(issue_id,)).fetchone()
        if not issue:return {"status":"issue_not_found","issue_id":issue_id}
        cur=c.execute("""INSERT INTO case_arguments
            (issue_id,side,argument_kind,proposition,reasoning,legal_basis,status)
            VALUES(?,?,?,?,?,?,?)""",
            (issue_id,side,argument_kind,proposition.strip(),reasoning.strip(),legal_basis.strip(),status))
        c.commit()
        return {"status":"argument_recorded","argument_id":cur.lastrowid,
                "issue_id":issue_id,"case_id":issue["case_id"],"side":side}
    finally:c.close()

def link_case_argument(argument_id:int,relation:str,element_id:int|None=None,
                       fact_id:int|None=None,evidence_id:int|None=None,
                       explanation:str="")->dict:
    if relation not in ARGUMENT_LINK_RELATIONS:
        return {"status":"invalid_argument_link_relation","allowed":sorted(ARGUMENT_LINK_RELATIONS)}
    targets=[("element",element_id),("fact",fact_id),("evidence",evidence_id)]
    selected=[(kind,value) for kind,value in targets if value is not None]
    if len(selected)!=1:return {"status":"exactly_one_argument_link_target_required"}
    kind,target_id=selected[0]
    c=connect()
    try:
        arg=c.execute("""SELECT i.case_id FROM case_arguments a
            JOIN case_issues i ON i.id=a.issue_id WHERE a.id=?""",(argument_id,)).fetchone()
        if not arg:return {"status":"argument_not_found"}
        if kind=="element":
            row=c.execute("""SELECT i.case_id FROM case_issue_elements e
                JOIN case_issues i ON i.id=e.issue_id WHERE e.id=?""",(target_id,)).fetchone()
        else:
            row=c.execute("SELECT case_id FROM "+("case_facts" if kind=="fact" else "case_evidence")+" WHERE id=?",(target_id,)).fetchone()
        if not row:return {"status":"argument_link_target_not_found","target":kind}
        if row["case_id"]!=arg["case_id"]:return {"status":"cross_case_argument_link_not_allowed"}
        cols={"element":"element_id","fact":"fact_id","evidence":"evidence_id"}
        column=cols[kind]
        cur=c.execute(f"""INSERT INTO case_argument_links
            (argument_id,{column},relation,explanation) VALUES(?,?,?,?)""",
            (argument_id,target_id,relation,explanation.strip()))
        c.commit()
        return {"status":"argument_link_recorded","link_id":cur.lastrowid,
                "argument_id":argument_id,"target":kind,"target_id":target_id,"relation":relation}
    finally:c.close()

def review_case_argument(argument_id:int,review_type:str,severity:str,challenge:str,
                         disposition:str,review_basis:str,response:str="")->dict:
    if review_type not in ARGUMENT_REVIEW_TYPES:return {"status":"invalid_review_type","allowed":sorted(ARGUMENT_REVIEW_TYPES)}
    if severity not in ARGUMENT_REVIEW_SEVERITIES:return {"status":"invalid_review_severity","allowed":sorted(ARGUMENT_REVIEW_SEVERITIES)}
    if disposition not in ARGUMENT_REVIEW_DISPOSITIONS:return {"status":"invalid_review_disposition","allowed":sorted(ARGUMENT_REVIEW_DISPOSITIONS)}
    if not challenge.strip() or not review_basis.strip():
        return {"status":"challenge_and_review_basis_required"}
    c=connect()
    try:
        if not c.execute("SELECT 1 FROM case_arguments WHERE id=?",(argument_id,)).fetchone():
            return {"status":"argument_not_found"}
        cur=c.execute("""INSERT INTO case_argument_reviews
            (argument_id,review_type,severity,challenge,response,disposition,review_basis)
            VALUES(?,?,?,?,?,?,?)""",
            (argument_id,review_type,severity,challenge.strip(),response.strip(),
             disposition,review_basis.strip()))
        c.commit()
        return {"status":"argument_review_recorded","review_id":cur.lastrowid,
                "argument_id":argument_id,"disposition":disposition,"severity":severity}
    finally:c.close()

def get_case_argument_map(issue_id:int)->dict:
    c=connect()
    try:
        issue=c.execute("SELECT * FROM case_issues WHERE id=?",(issue_id,)).fetchone()
        if not issue:return {"status":"issue_not_found","issue_id":issue_id}
        args=[]
        for row in c.execute("SELECT * FROM case_arguments WHERE issue_id=? ORDER BY id",(issue_id,)).fetchall():
            item=dict(row)
            links=c.execute("""SELECT l.*,e.element_text,f.statement AS fact_statement,
                f.fact_status,ev.description AS evidence_description,ev.authenticity_status
                FROM case_argument_links l
                LEFT JOIN case_issue_elements e ON e.id=l.element_id
                LEFT JOIN case_facts f ON f.id=l.fact_id
                LEFT JOIN case_evidence ev ON ev.id=l.evidence_id
                WHERE l.argument_id=? ORDER BY l.id""",(item["id"],)).fetchall()
            item["links"]=[dict(x) for x in links]
            reviews=c.execute("SELECT * FROM case_argument_reviews WHERE argument_id=? ORDER BY id",(item["id"],)).fetchall()
            item["reviews"]=[dict(x) for x in reviews]
            item["latest_review"]=dict(reviews[-1]) if reviews else None
            args.append(item)
        sides={side:[x for x in args if x["side"]==side] for side in sorted(ARGUMENT_SIDES)}
        pending=sum(1 for x in args if not x["reviews"])
        unresolved=sum(1 for x in args if x["status"] in {"candidate","contested","unresolved"})
        blockers=sum(1 for x in args for rv in x["reviews"] if rv["severity"]=="blocker" and rv["disposition"]=="unresolved")
        return {"status":"found","issue":dict(issue),"arguments":args,"by_side":sides,
                "argument_count":len(args),"unreviewed_argument_count":pending,
                "unresolved_argument_count":unresolved,"unresolved_blocker_review_count":blockers,
                "notice":"این نقشه، استدلال‌ها و بازبینی‌های ثبت‌شده را سازمان‌دهی می‌کند؛ تولید استدلال حقوقی، احراز صحت مبانی، سنجش وزن دلیل و تعیین نتیجه دعوا به تحلیل مستند و بازبینی مستقل نیاز دارد."}
    finally:c.close()


# C-5: versioned case-analysis context and auditable reports.
import hashlib
import json

ANALYSIS_REPORT_SECTIONS = (
    "facts", "issues", "governing_rules", "evidence", "burdens",
    "arguments", "counterarguments", "unresolved_issues",
    "strategic_options", "risks", "missing_evidence",
)

def _case_analysis_snapshot(c, case_id:int)->dict:
    case=c.execute("SELECT * FROM case_records WHERE id=?",(case_id,)).fetchone()
    if not case:
        return {"status":"case_not_found","case_id":case_id}
    def rows(sql, params=(case_id,)):
        return [dict(x) for x in c.execute(sql,params).fetchall()]
    facts=rows("SELECT * FROM case_facts WHERE case_id=? ORDER BY id")
    evidence=rows("SELECT * FROM case_evidence WHERE case_id=? ORDER BY id")
    issues=rows("SELECT * FROM case_issues WHERE case_id=? ORDER BY id")
    burdens=rows("SELECT * FROM case_burden_assessments WHERE case_id=? ORDER BY id")
    elements=rows("""SELECT e.* FROM case_issue_elements e JOIN case_issues i ON i.id=e.issue_id
                     WHERE i.case_id=? ORDER BY e.id""")
    fact_evidence=rows("""SELECT l.* FROM fact_evidence_links l JOIN case_facts f ON f.id=l.fact_id
                          WHERE f.case_id=? ORDER BY l.id""")
    fact_elements=rows("""SELECT l.* FROM fact_element_links l JOIN case_issue_elements e ON e.id=l.element_id
                          JOIN case_issues i ON i.id=e.issue_id WHERE i.case_id=? ORDER BY l.id""")
    conflict_reviews=rows("SELECT * FROM case_evidence_conflict_reviews WHERE case_id=? ORDER BY id")
    arguments=rows("""SELECT a.* FROM case_arguments a JOIN case_issues i ON i.id=a.issue_id
                      WHERE i.case_id=? ORDER BY a.id""")
    argument_links=rows("""SELECT l.* FROM case_argument_links l JOIN case_arguments a ON a.id=l.argument_id
                           JOIN case_issues i ON i.id=a.issue_id WHERE i.case_id=? ORDER BY l.id""")
    argument_reviews=rows("""SELECT r.* FROM case_argument_reviews r JOIN case_arguments a ON a.id=r.argument_id
                             JOIN case_issues i ON i.id=a.issue_id WHERE i.case_id=? ORDER BY r.id""")
    issue_authorities=rows("""SELECT l.* FROM case_issue_authorities l
        JOIN case_issues i ON i.id=l.issue_id WHERE i.case_id=? ORDER BY l.id""")
    linked_decisions=rows("""SELECT d.* FROM decisions d
        WHERE EXISTS (SELECT 1 FROM case_issue_authorities l
          JOIN case_issues i ON i.id=l.issue_id
          WHERE i.case_id=? AND l.authority_kind='decision' AND l.decision_id=d.id)
        ORDER BY d.id""")
    linked_provisions=rows("""SELECT p.id AS provision_id,p.version_id,p.provision_type,
          p.provision_number,p.provision_text,p.text_fingerprint AS provision_fingerprint,
          v.version_label,v.valid_from,v.valid_to,v.effective_from,v.published_at,v.repealed_at,
          v.text_fingerprint AS version_fingerprint,v.authenticity_status,
          v.temporal_evidence_status,v.source_verified_at,v.source_url,
          i.canonical_title,i.instrument_type,i.issuer,i.approval_number,
          i.adopted_date,i.published_date,i.effective_date,i.current_status AS instrument_status
        FROM legal_provisions p JOIN legal_instrument_versions v ON v.id=p.version_id
        JOIN legal_instruments i ON i.id=v.instrument_id
        WHERE EXISTS (SELECT 1 FROM case_issue_authorities l
          JOIN case_issues ci ON ci.id=l.issue_id
          WHERE ci.case_id=? AND l.authority_kind='provision' AND l.provision_id=p.id)
        ORDER BY p.id""")
    decision_authority_reviews=rows("""SELECT r.* FROM decision_authority_reviews r
        WHERE EXISTS (SELECT 1 FROM case_issue_authorities l
          JOIN case_issues i ON i.id=l.issue_id
          WHERE i.case_id=? AND l.authority_kind='decision' AND l.decision_id=r.decision_id)
        ORDER BY r.id""")
    decision_relationships=rows("""SELECT r.* FROM decision_relationships r
        WHERE EXISTS (SELECT 1 FROM case_issue_authorities l
          JOIN case_issues i ON i.id=l.issue_id
          WHERE i.case_id=? AND l.authority_kind='decision'
          AND (l.decision_id=r.citing_decision_id OR l.decision_id=r.cited_decision_id))
        ORDER BY r.id""")
    related_decisions=rows("""SELECT d.* FROM decisions d
        WHERE EXISTS (SELECT 1 FROM decision_relationships r
          WHERE (r.citing_decision_id=d.id OR r.cited_decision_id=d.id)
          AND EXISTS (SELECT 1 FROM case_issue_authorities l
            JOIN case_issues i ON i.id=l.issue_id
            WHERE i.case_id=? AND l.authority_kind='decision'
            AND (l.decision_id=r.citing_decision_id OR l.decision_id=r.cited_decision_id)))
        ORDER BY d.id""")
    argument_precedent_assessments=rows("""SELECT p.* FROM case_argument_precedent_assessments p
        JOIN case_arguments a ON a.id=p.argument_id
        JOIN case_issues i ON i.id=a.issue_id WHERE i.case_id=? ORDER BY p.id""")
    payload={"case":dict(case),"facts":facts,"evidence":evidence,"issues":issues,
             "burden_assessments":burdens,"issue_elements":elements,
             "fact_evidence_links":fact_evidence,"fact_element_links":fact_elements,
             "evidence_conflict_reviews":conflict_reviews,"arguments":arguments,
             "argument_links":argument_links,"argument_reviews":argument_reviews,
             "issue_authorities":issue_authorities,
             "linked_decisions":linked_decisions,
             "related_decisions":related_decisions,
             "linked_provisions":linked_provisions,
             "decision_authority_reviews":decision_authority_reviews,
             "decision_relationships":decision_relationships,
             "argument_precedent_assessments":argument_precedent_assessments}
    canonical=json.dumps(payload,ensure_ascii=False,sort_keys=True,separators=(",",":"),default=str)
    fingerprint=hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    coverage={
        "fact_count":len(facts),"established_or_admitted_fact_count":sum(1 for x in facts if x["fact_status"] in {"established","admitted"}),
        "alleged_or_inferred_fact_count":sum(1 for x in facts if x["fact_status"] in {"alleged","inferred"}),
        "evidence_count":len(evidence),"verified_evidence_count":sum(1 for x in evidence if x["authenticity_status"]=="verified"),
        "issue_count":len(issues),"verified_rule_issue_count":sum(1 for x in issues if x["governing_rule_status"]=="verified"),
        "unresolved_rule_issue_count":sum(1 for x in issues if x["governing_rule_status"] in {"candidate","conflicted","unresolved"}),
        "burden_assessment_count":len(burdens),"argument_count":len(arguments),
        "unreviewed_argument_count":sum(1 for a in arguments if not any(r["argument_id"]==a["id"] for r in argument_reviews)),
    }
    return {"status":"found","context":payload,"input_fingerprint":fingerprint,
            "source_coverage":coverage,
            "notice":"این خروجی صرفاً زمینه داده‌ای پرونده است؛ هیچ واقعه، قاعده قانونی، وزن دلیل یا نتیجه دعوا را خودکار احراز نمی‌کند."}

def build_case_analysis_context(case_id:int)->dict:
    c=connect()
    try:
        result=_case_analysis_snapshot(c,case_id)
    finally:
        c.close()
    if result.get("status")!="found":
        return result

    # Attach live, status-aware authority and precedent views to the same case packet.
    from .case_authorities import list_issue_authorities
    from .precedent_landscape import assess_issue_precedent_landscape
    from .argument_precedents import list_argument_precedents
    context=result["context"]
    authorities={}
    precedent_landscapes={}
    for issue in context["issues"]:
        issue_id=issue["id"]
        authorities[str(issue_id)]=list_issue_authorities(issue_id)
        precedent_landscapes[str(issue_id)]=assess_issue_precedent_landscape(issue_id)
    argument_precedents={}
    for argument in context["arguments"]:
        argument_id=argument["id"]
        argument_precedents[str(argument_id)]=list_argument_precedents(argument_id)
    context["authorities_by_issue"]=authorities
    context["precedent_landscape_by_issue"]=precedent_landscapes
    context["precedent_comparisons_by_argument"]=argument_precedents
    result["source_coverage"].update({
        "issue_authority_link_count":sum(x.get("count",0) for x in authorities.values()),
        "stale_issue_authority_count":sum(
            1 for x in authorities.values() for item in x.get("items",[])
            if item.get("effective_status")=="stale"),
        "precedent_candidate_count":sum(
            x.get("candidate_count",0) for x in precedent_landscapes.values()),
        "argument_precedent_assessment_count":sum(
            x.get("count",0) for x in argument_precedents.values()),
        "stale_argument_precedent_count":sum(
            1 for x in argument_precedents.values() for item in x.get("items",[])
            if item.get("effective_status")=="stale"),
    })
    result["packet_type"]="integrated_case_strategy_context"
    result["notice"]=(
        result["notice"]+" این بسته، پیوندهای مواد قانونی، ارزیابی جاری آرای مرتبط، "
        "سوابق استنادی و ماتریس قیاس را نیز در بر می‌گیرد؛ هیچ‌یک به‌تنهایی نتیجه حقوقی را اثبات نمی‌کند."
    )
    return result


def build_case_strategy_packet(case_id:int)->dict:
    """One-call context packet for legal analysis, with auditable authority and precedent dependencies."""
    return build_case_analysis_context(case_id)

def create_case_analysis_report(case_id:int, report_payload:dict,
                                report_type:str="full_case_strategy", scope:str="case",
                                issue_id:int|None=None, analysis_version:str="C-5.1")->dict:
    if not isinstance(report_payload,dict):
        return {"status":"report_payload_must_be_object"}
    missing=[key for key in ANALYSIS_REPORT_SECTIONS if key not in report_payload]
    if missing:
        return {"status":"required_report_sections_missing","missing_sections":missing}
    if any(not isinstance(report_payload[key],list) for key in ANALYSIS_REPORT_SECTIONS):
        return {"status":"report_sections_must_be_arrays"}
    for section in ANALYSIS_REPORT_SECTIONS:
        for index,item in enumerate(report_payload[section]):
            if not isinstance(item,dict):
                return {"status":"report_item_must_be_object","section":section,"index":index}
            if item.get("status") not in {"supported","unverified","candidate"}:
                return {"status":"report_item_status_required","section":section,"index":index,
                        "allowed":["supported","unverified","candidate"]}
            if not isinstance(item.get("proposition"),str) or not item.get("proposition").strip():
                return {"status":"report_item_proposition_required","section":section,"index":index}
            refs=item.get("source_refs")
            if not isinstance(refs,list) or not refs or any(not isinstance(ref,str) or not ref.strip() for ref in refs):
                return {"status":"report_item_source_refs_required","section":section,"index":index}
    if not analysis_version.strip() or not report_type.strip() or not scope.strip():
        return {"status":"report_metadata_required"}
    c=connect()
    try:
        snapshot=_case_analysis_snapshot(c,case_id)
        if snapshot.get("status")!="found":
            return snapshot
        if issue_id is not None:
            issue=c.execute("SELECT id FROM case_issues WHERE id=? AND case_id=?",(issue_id,case_id)).fetchone()
            if not issue:return {"status":"issue_not_in_case"}
        cur=c.execute("""INSERT INTO case_analysis_reports
            (case_id,report_type,scope,issue_id,analysis_version,input_fingerprint,
             report_payload,source_coverage,status)
            VALUES(?,?,?,?,?,?,?,?, 'draft')""",
            (case_id,report_type.strip(),scope.strip(),issue_id,analysis_version.strip(),
             snapshot["input_fingerprint"],json.dumps(report_payload,ensure_ascii=False,sort_keys=True),
             json.dumps(snapshot["source_coverage"],ensure_ascii=False,sort_keys=True)))
        c.commit()
        return {"status":"analysis_report_created","report_id":cur.lastrowid,
                "report_status":"draft","input_fingerprint":snapshot["input_fingerprint"],
                "source_coverage":snapshot["source_coverage"],
                "notice":"گزارش صرفاً پیش‌نویس است؛ ایجاد آن به معنی صحت حقوقی، احراز منابع یا تأیید راهبرد نیست."}
    finally:
        c.close()

def get_case_analysis_report(report_id:int)->dict:
    c=connect()
    try:
        row=c.execute("SELECT * FROM case_analysis_reports WHERE id=?",(report_id,)).fetchone()
        if not row:return {"status":"analysis_report_not_found","report_id":report_id}
        current=_case_analysis_snapshot(c,row["case_id"])
        stale=current.get("status")!="found" or current["input_fingerprint"]!=row["input_fingerprint"]
        result=dict(row)
        result["report_payload"]=json.loads(result["report_payload"])
        result["source_coverage"]=json.loads(result["source_coverage"])
        result["stale"]=stale
        result["effective_status"]="stale" if stale else result["status"]
        if stale:
            result["notice"]="ورودی‌های پرونده پس از تهیه گزارش تغییر کرده‌اند؛ گزارش برای اتکای جاری معتبر نیست و باید دوباره تحلیل و بازبینی شود."
        else:
            result["notice"]="وضعیت گزارش فقط ناظر به گردش بازبینی ثبت‌شده است و صحت ماهوی مطالب یا اعتبار منابع را مستقلاً تضمین نمی‌کند."
        return {"status":"found","report":result}
    finally:
        c.close()

def review_case_analysis_report(report_id:int, status:str, review_basis:str)->dict:
    if status not in {"reviewed","final"}:
        return {"status":"invalid_report_review_status"}
    if not review_basis.strip():
        return {"status":"review_basis_required"}
    c=connect()
    try:
        row=c.execute("SELECT * FROM case_analysis_reports WHERE id=?",(report_id,)).fetchone()
        if not row:return {"status":"analysis_report_not_found","report_id":report_id}
        current=_case_analysis_snapshot(c,row["case_id"])
        if current.get("status")!="found" or current["input_fingerprint"]!=row["input_fingerprint"]:
            return {"status":"stale_report_cannot_be_reviewed","report_id":report_id,
                    "current_input_fingerprint":current.get("input_fingerprint")}
        c.execute("""UPDATE case_analysis_reports SET status=?,review_basis=?,reviewed_at=CURRENT_TIMESTAMP
                     WHERE id=?""",(status,review_basis.strip(),report_id))
        c.commit()
        return {"status":"analysis_report_reviewed","report_id":report_id,"report_status":status,
                "input_fingerprint":row["input_fingerprint"],
                "notice":"ثبت بازبینی، صرفاً ثبت مسئولیت و مبنای بازبین است؛ سامانه صحت حقوقی گزارش را تضمین نمی‌کند."}
    finally:
        c.close()


def audit_case_analysis_report(report_id:int)->dict:
    """Deterministic preflight audit; flags gaps without deciding merits or legal correctness."""
    c=connect()
    try:
        report=c.execute("SELECT * FROM case_analysis_reports WHERE id=?",(report_id,)).fetchone()
        if not report:return {"status":"analysis_report_not_found","report_id":report_id}
        snapshot=_case_analysis_snapshot(c,report["case_id"])
        if snapshot.get("status")!="found" or snapshot["input_fingerprint"]!=report["input_fingerprint"]:
            return {"status":"stale_report","report_id":report_id,
                    "notice":"ورودی پرونده تغییر کرده است؛ ابتدا گزارش را با داده‌های جاری بازتولید کنید."}
        data=snapshot["context"]
        findings=[]
        def flag(code,severity,message,reference=None):
            item={"code":code,"severity":severity,"message":message}
            if reference is not None:item["reference"]=reference
            findings.append(item)
        if not data["facts"]:
            flag("case_facts_missing","blocker","هیچ واقعه‌ای در پرونده ثبت نشده است.")
        if not data["issues"]:
            flag("legal_issues_missing","blocker","هیچ مسئله حقوقی برای تحلیل ثبت نشده است.")
        if not data["evidence"]:
            flag("case_evidence_missing","material","هیچ دلیلی در پرونده ثبت نشده است.")
        links_by_fact={x["fact_id"] for x in data["fact_evidence_links"]}
        for fact in data["facts"]:
            if fact["fact_status"] in {"alleged","inferred","disputed"} and fact["id"] not in links_by_fact:
                flag("fact_without_linked_evidence","material","واقعه ادعایی/استنباطی/مورد اختلاف فاقد دلیل پیوندخورده است.",fact["id"])
        for fact_id in {x["fact_id"] for x in data["fact_evidence_links"]}:
            linked=[x for x in data["fact_evidence_links"] if x["fact_id"]==fact_id]
            supporters={x["evidence_id"] for x in linked if x["relation"]=="supports"}
            contradictors={x["evidence_id"] for x in linked if x["relation"]=="contradicts"}
            for evidence_a in supporters:
                for evidence_b in contradictors:
                    a,b=sorted((evidence_a,evidence_b))
                    matching=[x for x in data["evidence_conflict_reviews"]
                              if x["fact_id"]==fact_id and x["evidence_a_id"]==a and x["evidence_b_id"]==b]
                    if not matching:
                        flag("evidence_conflict_not_reviewed","material","برای تعارض ثبت‌شده میان ادله، بازبینی انسانی وجود ندارد.",fact_id)
                    elif matching[-1]["outcome"] in {"apparent_conflict","inconclusive"}:
                        flag("evidence_conflict_unresolved","material","بازبینی، تعارض ادله را حل‌شده اعلام نکرده است.",fact_id)
        elements_by_issue={x["issue_id"] for x in data["issue_elements"]}
        for issue in data["issues"]:
            if issue["id"] not in elements_by_issue:
                flag("issue_elements_missing","material","برای مسئله حقوقی، ارکان یا اجزای قابل سنجش ثبت نشده است.",issue["id"])
        for issue in data["issues"]:
            if issue["governing_rule_status"]!="verified":
                severity="blocker" if issue["governing_rule_status"] in {"unresolved","conflicted"} else "material"
                flag("governing_rule_not_verified",severity,"قاعده حاکم برای این مسئله احراز نشده است.",issue["id"])
            if not issue["legal_basis"].strip():
                flag("issue_legal_basis_missing","blocker","برای مسئله حقوقی مبنای قانونی ثبت نشده است.",issue["id"])
        for item in data["evidence"]:
            if item["authenticity_status"]!="verified":
                flag("evidence_authenticity_unverified","material","اصالت یکی از ادله احراز نشده یا مورد اختلاف است.",item["id"])
            if not item["source_reference"].strip():
                flag("evidence_source_reference_missing","material","ارجاع یا مشخصات منشأ دلیل ثبت نشده است.",item["id"])
        for burden in data["burden_assessments"]:
            if burden["assessment_status"]!="reviewed":
                flag("burden_assessment_not_reviewed","material","ارزیابی بار اثبات هنوز بازبینی نشده است.",burden["id"])
            if not burden["legal_basis"].strip():
                flag("burden_legal_basis_missing","blocker","ارزیابی بار اثبات فاقد مبنای قانونی است.",burden["id"])
        issue_ids={x["id"] for x in data["issues"]}
        arguments=data["arguments"]
        reviews=data["argument_reviews"]
        for issue_id in issue_ids:
            sides={a["side"] for a in arguments if a["issue_id"]==issue_id}
            if "claimant" not in sides or "respondent" not in sides:
                flag("two_sided_argument_gap","material","برای این مسئله استدلال هر دو سوی اصلی دعوا ثبت نشده است.",issue_id)
        links_by_argument={x["argument_id"] for x in data["argument_links"]}
        reviewed_arguments={x["argument_id"] for x in reviews}
        for argument in arguments:
            if argument["id"] not in links_by_argument:
                flag("argument_without_case_link","material","استدلال به رکن، واقعه یا دلیل متصل نشده است.",argument["id"])
            if argument["id"] not in reviewed_arguments:
                flag("argument_not_reviewed","material","استدلال هنوز بازبینی حمایتی یا خصمانه نشده است.",argument["id"])
        for review in reviews:
            if review["review_type"]=="adversarial" and review["disposition"]=="unresolved":
                severity="blocker" if review["severity"]=="blocker" else "material"
                flag("unresolved_adversarial_challenge",severity,"ایراد بازبینی خصمانه هنوز تعیین تکلیف نشده است.",review["argument_id"])
        payload=json.loads(report["report_payload"])
        if not payload["strategic_options"]:
            flag("strategic_options_missing","material","هیچ گزینه راهبردی در گزارش ثبت نشده است.")
        if not payload["risks"]:
            flag("risk_analysis_missing","material","تحلیل ریسک در گزارش خالی است.")
        unverified_items=sum(1 for section in ANALYSIS_REPORT_SECTIONS for item in payload[section]
                             if item.get("status") in {"unverified","candidate"})
        if unverified_items:
            flag("report_contains_unverified_propositions","material",
                 f"{unverified_items} گزاره با وضعیت candidate یا unverified در گزارش وجود دارد.")
        blocker_count=sum(1 for x in findings if x["severity"]=="blocker")
        material_count=sum(1 for x in findings if x["severity"]=="material")
        gate="blocked" if blocker_count else ("human_review_required" if material_count else "ready_for_human_review")
        return {"status":"audit_completed","report_id":report_id,"gate":gate,
                "finding_count":len(findings),"blocker_count":blocker_count,
                "material_count":material_count,"findings":findings,
                "notice":"این کنترل کیفیت، خلأهای ساختاری و وضعیت‌های ثبت‌شده را علامت‌گذاری می‌کند؛ درباره صحت ادعا، وزن دلیل، تفسیر قانون یا نتیجه دعوا تصمیم نمی‌گیرد و جایگزین بازبینی وکیل/قاضی نیست."}
    finally:
        c.close()
