"""Two-pass legal analysis workflow.

The host LLM performs the analyst and adversarial-review passes through separate
MCP calls. This module stores the hand-off state and enforces source traceability;
it does not call an external model or claim independent model execution.
"""
import json
import re
from .db import connect
from .case_dossier import build_case_strategy_packet, create_case_analysis_report, ANALYSIS_REPORT_SECTIONS

def _ensure(c):
    c.execute("""CREATE TABLE IF NOT EXISTS case_analysis_sessions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        case_id INTEGER NOT NULL REFERENCES case_records(id) ON DELETE CASCADE,
        issue_id INTEGER REFERENCES case_issues(id) ON DELETE SET NULL,
        input_fingerprint TEXT NOT NULL,
        packet_json TEXT NOT NULL,
        primary_analysis_json TEXT NOT NULL DEFAULT '',
        adversarial_review_json TEXT NOT NULL DEFAULT '',
        report_id INTEGER REFERENCES case_analysis_reports(id) ON DELETE SET NULL,
        status TEXT NOT NULL DEFAULT 'awaiting_primary',
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        CHECK(status IN ('awaiting_primary','awaiting_review','awaiting_revision','report_created','stale','blocked'))
    )""")
    c.commit()

def _source_refs(packet):
    context=packet.get("context",{})
    refs=set()
    mapping={
        "facts":"fact", "evidence":"evidence", "issues":"issue",
        "burden_assessments":"burden", "issue_elements":"element",
        "arguments":"argument", "linked_decisions":"decision",
        "related_decisions":"decision", "linked_provisions":"provision",
        "issue_authorities":"authority_link", "decision_authority_reviews":"authority_review",
        "decision_relationships":"decision_relationship",
        "argument_precedent_assessments":"argument_precedent",
        "argument_links":"argument_link", "argument_reviews":"argument_review",
        "fact_evidence_links":"fact_evidence_link", "fact_element_links":"fact_element_link",
        "evidence_conflict_reviews":"evidence_conflict_review"
    }
    for key,prefix in mapping.items():
        value=context.get(key,[])
        if isinstance(value,list):
            for item in value:
                if isinstance(item,dict) and item.get("id") is not None:
                    refs.add(f"{prefix}:{item['id']}")
                elif isinstance(item,dict) and item.get("provision_id") is not None and prefix=="provision":
                    refs.add(f"{prefix}:{item['provision_id']}")
                elif isinstance(item,dict) and item.get("decision_id") is not None and prefix=="authority_link":
                    refs.add(f"{prefix}:{item['decision_id']}")
    for key,collection in (("authorities_by_issue","items"),("precedent_comparisons_by_argument","items")):
        for group in context.get(key,{}).values():
            for item in group.get(collection,[]) if isinstance(group,dict) else []:
                if item.get("id") is not None:
                    refs.add(f"authority_item:{item['id']}")
    for group in context.get("precedent_landscape_by_issue",{}).values():
        for item in group.get("candidates",[]) if isinstance(group,dict) else []:
            if item.get("decision_id") is not None:
                refs.add(f"decision:{item['decision_id']}")
    return refs

def _validate_report_payload(payload, valid_refs):
    if not isinstance(payload,dict):
        return {"status":"report_payload_must_be_object"}
    missing=[key for key in ANALYSIS_REPORT_SECTIONS if key not in payload]
    if missing:
        return {"status":"required_report_sections_missing","missing_sections":missing}
    for section in ANALYSIS_REPORT_SECTIONS:
        if not isinstance(payload[section],list):
            return {"status":"report_sections_must_be_arrays","section":section}
        for index,item in enumerate(payload[section]):
            if not isinstance(item,dict):
                return {"status":"report_item_must_be_object","section":section,"index":index}
            if item.get("status") not in {"supported","unverified","candidate"}:
                return {"status":"report_item_status_required","section":section,"index":index}
            proposition=item.get("proposition")
            refs=item.get("source_refs")
            if not isinstance(proposition,str) or not proposition.strip():
                return {"status":"report_item_proposition_required","section":section,"index":index}
            if not isinstance(refs,list) or not refs:
                return {"status":"report_item_source_refs_required","section":section,"index":index}
            unknown=[ref for ref in refs if not isinstance(ref,str) or ref not in valid_refs]
            if unknown:
                return {"status":"unknown_source_reference","section":section,"index":index,
                        "unknown_source_refs":unknown}
    return None

def start_two_pass_analysis(case_id:int, issue_id:int|None=None, instructions:str="")->dict:
    packet=build_case_strategy_packet(case_id)
    if packet.get("status")!="found":
        return packet
    context=packet.get("context",{})
    if issue_id is not None and not any(x.get("id")==issue_id for x in context.get("issues",[])):
        return {"status":"issue_not_in_case"}
    c=connect()
    try:
        _ensure(c)
        cur=c.execute("""INSERT INTO case_analysis_sessions
            (case_id,issue_id,input_fingerprint,packet_json,status)
            VALUES(?,?,?,?, 'awaiting_primary')""",
            (case_id,issue_id,packet["input_fingerprint"],
             json.dumps(packet,ensure_ascii=False,sort_keys=True)))
        c.commit()
        session_id=cur.lastrowid
    finally:
        c.close()
    refs=sorted(_source_refs(packet))
    return {
        "status":"two_pass_session_started","session_id":session_id,
        "workflow":"analyst_then_adversarial_reviewer",
        "phase":"primary_analysis",
        "input_fingerprint":packet["input_fingerprint"],
        "source_reference_manifest":refs,
        "analysis_packet":packet,
        "analyst_instructions":(
            "تحلیل را فقط بر پایه بسته پرونده انجام بده. هر گزاره باید source_refs از manifest داشته باشد. "
            "وضعیت supported فقط برای گزاره‌ای مجاز است که منبع آن در همین بسته احراز و از حیث زمانی/حقوقی جاری باشد؛ "
            "در غیر این صورت candidate یا unverified ثبت کن. ادعا را به واقعه ثابت تبدیل نکن. "
            "قواعد لازم‌الاجرا، اثر الزام‌آوری رأی، بار اثبات، ارکان خواسته/دفاع، ادله معارض، دفاع‌های محتمل، "
            "راهکار اصلی و جایگزین، ریسک‌ها و خلأهای اثباتی را جداگانه تحلیل کن. "
            "در همه یازده بخش قالب گزارش، آرایه بده و برای هر مورد proposition، status و source_refs درج کن."
        ),
        "additional_instructions":instructions
    }

def submit_primary_analysis(session_id:int, analysis_payload:dict)->dict:
    c=connect()
    try:
        _ensure(c)
        row=c.execute("SELECT * FROM case_analysis_sessions WHERE id=?",(session_id,)).fetchone()
        if not row:return {"status":"analysis_session_not_found"}
        packet=json.loads(row["packet_json"])
        current=build_case_strategy_packet(row["case_id"])
        if current.get("status")!="found" or current.get("input_fingerprint")!=row["input_fingerprint"]:
            c.execute("UPDATE case_analysis_sessions SET status='stale',updated_at=CURRENT_TIMESTAMP WHERE id=?",(session_id,))
            c.commit()
            return {"status":"stale_session_restart_required"}
        if row["status"]!="awaiting_primary":
            return {"status":"invalid_session_phase","phase":row["status"]}
        error=_validate_report_payload(analysis_payload,_source_refs(packet))
        if error:return error
        c.execute("""UPDATE case_analysis_sessions SET primary_analysis_json=?,status='awaiting_review',
            updated_at=CURRENT_TIMESTAMP WHERE id=?""",
            (json.dumps(analysis_payload,ensure_ascii=False,sort_keys=True),session_id))
        c.commit()
        return {
            "status":"primary_analysis_saved","session_id":session_id,
            "phase":"adversarial_review",
            "primary_analysis":analysis_payload,
            "reviewer_instructions":(
                "اکنون نقش بازبین مستقل و بدبین را ایفا کن؛ از تحلیلگر اول دفاع نکن. "
                "تمام بسته منبع و تحلیل اولیه را دوباره بررسی کن. به‌طور خاص: مواد و نسخه زمانی قانون، "
                "صلاحیت مرجع واضع، اثر الزام‌آوری و قلمرو رأی، وحدت/افتراق موضوع و سبب و مبنا، "
                "بار اثبات، اصالت و تعارض ادله، ارکان خواسته، ایرادات شکلی و مواعد، دفاع‌های طرف مقابل، "
                "تناقض درونی، استنتاج فاقد منبع و راه‌حل جایگزین را بررسی کن. "
                "هر یافته باید severity از blocker/material/supplemental، challenge، source_refs معتبر، "
                "primary_item_ref (مانند facts:0 یا risks:1 در صورت ارتباط)، و required_action داشته باشد. "
                "یافته بدون مستند را به‌عنوان ایراد مستند قطعی معرفی نکن؛ آن را به‌عنوان پرسش یا خلأ بررسی ثبت کن. "
                "خروجی JSON با کلیدهای summary و findings ارائه کن."
            ),
            "source_reference_manifest":sorted(_source_refs(packet))
        }
    finally:
        c.close()

def submit_adversarial_review(session_id:int, review_payload:dict)->dict:
    if not isinstance(review_payload,dict) or not isinstance(review_payload.get("findings"),list):
        return {"status":"review_findings_array_required"}
    c=connect()
    try:
        _ensure(c)
        row=c.execute("SELECT * FROM case_analysis_sessions WHERE id=?",(session_id,)).fetchone()
        if not row:return {"status":"analysis_session_not_found"}
        if row["status"]!="awaiting_review":
            return {"status":"invalid_session_phase","phase":row["status"]}
        current=build_case_strategy_packet(row["case_id"])
        if current.get("status")!="found" or current.get("input_fingerprint")!=row["input_fingerprint"]:
            c.execute("UPDATE case_analysis_sessions SET status='stale',updated_at=CURRENT_TIMESTAMP WHERE id=?",(session_id,))
            c.commit()
            return {"status":"stale_session_restart_required"}
        packet=json.loads(row["packet_json"])
        valid_refs=_source_refs(packet)
        findings=[]
        for index,item in enumerate(review_payload["findings"]):
            if not isinstance(item,dict):
                return {"status":"review_finding_must_be_object","index":index}
            if item.get("severity") not in {"blocker","material","supplemental"}:
                return {"status":"invalid_review_severity","index":index}
            if not isinstance(item.get("challenge"),str) or not item["challenge"].strip():
                return {"status":"review_challenge_required","index":index}
            refs=item.get("source_refs",[])
            if not isinstance(refs,list) or any(not isinstance(ref,str) or ref not in valid_refs for ref in refs):
                return {"status":"unknown_review_source_reference","index":index}
            primary_ref=item.get("primary_item_ref","")
            if primary_ref:
                match=re.fullmatch(r"([a-z_]+):(\d+)",primary_ref)
                if not match or match.group(1) not in ANALYSIS_REPORT_SECTIONS:
                    return {"status":"invalid_primary_item_reference","index":index}
                primary_payload=json.loads(row["primary_analysis_json"])
                if int(match.group(2))>=len(primary_payload.get(match.group(1),[])):
                    return {"status":"primary_item_reference_not_found","index":index}
            findings.append({**item,"finding_id":f"F{index+1}"})
        stored={"summary":str(review_payload.get("summary","")),"findings":findings}
        c.execute("""UPDATE case_analysis_sessions SET adversarial_review_json=?,status='awaiting_revision',
            updated_at=CURRENT_TIMESTAMP WHERE id=?""",
            (json.dumps(stored,ensure_ascii=False,sort_keys=True),session_id))
        c.commit()
        blockers=sum(1 for x in findings if x["severity"]=="blocker")
        return {"status":"adversarial_review_saved","session_id":session_id,
                "phase":"revision","finding_count":len(findings),"blocker_count":blockers,
                "review":stored,
                "revision_instructions":(
                    "تحلیل اولیه را با لحاظ همه یافته‌های بازبین بازنویسی کن. هیچ ایراد را بی‌توضیح حذف نکن. "
                    "برای هر finding_id در review_responses یکی از disposition های addressed, rejected_with_reason, "
                    "partially_addressed یا unresolved را با reasoning ثبت کن. "
                    "خروجی نهایی باید همان یازده بخش گزارش ساختاریافته را داشته باشد؛ تمام گزاره‌ها باید به "
                    "source_refs معتبر از manifest متصل باشند. موارد حل‌نشده را در unresolved_issues و risks منعکس کن."
                ),
                "source_reference_manifest":sorted(valid_refs)}
    finally:
        c.close()

def complete_two_pass_analysis(session_id:int, revised_payload:dict, review_responses:list)->dict:
    c=connect()
    try:
        _ensure(c)
        row=c.execute("SELECT * FROM case_analysis_sessions WHERE id=?",(session_id,)).fetchone()
        if not row:return {"status":"analysis_session_not_found"}
        if row["status"]!="awaiting_revision":
            return {"status":"invalid_session_phase","phase":row["status"]}
        current=build_case_strategy_packet(row["case_id"])
        if current.get("status")!="found" or current.get("input_fingerprint")!=row["input_fingerprint"]:
            c.execute("UPDATE case_analysis_sessions SET status='stale',updated_at=CURRENT_TIMESTAMP WHERE id=?",(session_id,))
            c.commit()
            return {"status":"stale_session_restart_required"}
        packet=json.loads(row["packet_json"])
        review=json.loads(row["adversarial_review_json"])
        if not isinstance(review_responses,list):
            return {"status":"review_responses_array_required"}
        by_id={x.get("finding_id"):x for x in review_responses if isinstance(x,dict)}
        if set(by_id)!={x["finding_id"] for x in review["findings"]}:
            return {"status":"every_review_finding_requires_a_response"}
        for finding in review["findings"]:
            response=by_id[finding["finding_id"]]
            if response.get("disposition") not in {"addressed","rejected_with_reason","partially_addressed","unresolved"}:
                return {"status":"invalid_review_response_disposition","finding_id":finding["finding_id"]}
            if not isinstance(response.get("reasoning"),str) or not response["reasoning"].strip():
                return {"status":"review_response_reasoning_required","finding_id":finding["finding_id"]}
            if finding["severity"]=="blocker" and response["disposition"]=="unresolved":
                c.execute("UPDATE case_analysis_sessions SET status='blocked',updated_at=CURRENT_TIMESTAMP WHERE id=?",(session_id,))
                c.commit()
                return {"status":"unresolved_blocker_prevents_report_creation","finding_id":finding["finding_id"]}
        error=_validate_report_payload(revised_payload,_source_refs(packet))
        if error:return error
        c.commit()
    finally:
        c.close()
    report=create_case_analysis_report(row["case_id"],revised_payload,
        report_type="two_pass_legal_strategy",issue_id=row["issue_id"],
        analysis_version="C-10.1-two-pass")
    if report.get("status")!="analysis_report_created":
        return {"status":"report_creation_failed","detail":report}
    if report.get("input_fingerprint")!=row["input_fingerprint"]:
        c=connect()
        try:
            _ensure(c)
            c.execute("DELETE FROM case_analysis_reports WHERE id=?",(report["report_id"],))
            c.execute("UPDATE case_analysis_sessions SET status='stale',updated_at=CURRENT_TIMESTAMP WHERE id=?",(session_id,))
            c.commit()
        finally:
            c.close()
        return {"status":"stale_session_restart_required"}
    c=connect()
    try:
        _ensure(c)
        c.execute("""UPDATE case_analysis_sessions SET report_id=?,status='report_created',
            updated_at=CURRENT_TIMESTAMP WHERE id=?""",(report["report_id"],session_id))
        c.commit()
    finally:
        c.close()
    return {"status":"two_pass_analysis_completed","session_id":session_id,
            "report_id":report["report_id"],"report_status":"draft",
            "review_findings":review["findings"],"review_responses":review_responses,
            "notice":"گزارش نهایی این گردش‌کار همچنان draft است؛ نهایی‌سازی نیازمند بازبینی انسانی و کنترل کیفیت مستقل است."}

def get_two_pass_session(session_id:int)->dict:
    c=connect()
    try:
        _ensure(c)
        row=c.execute("SELECT * FROM case_analysis_sessions WHERE id=?",(session_id,)).fetchone()
        if not row:return {"status":"analysis_session_not_found"}
        result=dict(row)
        for key in ("packet_json","primary_analysis_json","adversarial_review_json"):
            raw=result.pop(key)
            result[key.removesuffix("_json")]=json.loads(raw) if raw else None
        current=build_case_strategy_packet(row["case_id"])
        stale=current.get("status")!="found" or current.get("input_fingerprint")!=row["input_fingerprint"]
        result["stale"]=stale
        result["effective_status"]="stale" if stale else result["status"]
        return {"status":"found","session":result}
    finally:
        c.close()
