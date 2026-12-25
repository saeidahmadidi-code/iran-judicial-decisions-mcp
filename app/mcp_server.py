import os
import json
from mcp.server.fastmcp import FastMCP
from .db import connect
from .legal_dates import normalize_legal_date
from .legal_amendments import (record_amendment_event, review_amendment_event,
                                list_amendment_events, compare_legal_provisions)
from .legal_conflicts import (assess_conflict_candidates, record_conflict_review, get_conflict_review)
from .decision_authority import record_decision_authority_review, get_decision_authority_assessment
from .decision_relationships import record_decision_relationship, list_decision_relationships
from .case_authorities import link_issue_authority, list_issue_authorities
from .precedent_landscape import assess_issue_precedent_landscape
from .argument_precedents import assess_argument_precedent, list_argument_precedents
from .case_dossier import (create_case,add_case_fact,add_case_evidence,link_fact_evidence,
    add_case_issue,record_burden_assessment,get_case_dossier,
    add_issue_element,link_fact_to_element,assess_issue_elements,
    assess_case_evidence_conflicts,review_case_evidence_conflict,
    add_case_argument,link_case_argument,review_case_argument,get_case_argument_map,
    build_case_analysis_context,build_case_strategy_packet,create_case_analysis_report,get_case_analysis_report,review_case_analysis_report,audit_case_analysis_report)
from .legal_instruments import (search_legal_instruments, get_legal_instrument,
                                get_legal_provision, resolve_applicable_law)
from .two_pass_analysis import (start_two_pass_analysis,submit_primary_analysis,
    submit_adversarial_review,complete_two_pass_analysis,get_two_pass_session)

mcp = FastMCP(
    "Iran Judicial Decisions",
    instructions=(
        "پایگاه پژوهشی آرای قضایی ایران. سه مفهوم را مستقل نگه دار: اصالت متن رأی (authenticity_status)، "
        "اعتبار زمانی/حقوقی رأی (legal_status) و اثر الزام‌آوری (binding_effect). "
        "وضعیت unknown یا unverified به معنی احرازنشده است، نه معتبر. "
        "رأی عادی را هم‌وزن رأی وحدت رویه یا رأی هیأت عمومی معرفی نکن. "
        "برای استناد، شماره، تاریخ، مرجع، متن کامل، منبع اولیه و مبنای اثر حقوقی را بررسی کن. "
        "decision_type حاصل از استخراج ماشینی صرفاً سرنخ اولیه است و طبقه‌بندی قطعی مرجع یا اثر الزام‌آور نیست. "
        "اثر الزام‌آور فقط با ارزیابی مستند و متصل به اثرانگشت فعلی رأی قابل گزارش. "
        "برای تحلیل یک پرونده، گردش‌کار دوگذر را الزامی اجرا کن: ابتدا start_two_pass_legal_analysis_tool؛ "
        "سپس بسته و manifest منابع را بخوان و تحلیل اولیه را مستقل تولید کن؛ بعد submit_primary_legal_analysis_tool؛ "
        "خروجی آن ابزار دستور بازبین و manifest را دارد. در گذر دوم، تحلیل اولیه را از نو و بدبینانه بررسی کن "
        "و submit_adversarial_legal_review_tool را فراخوانی کن؛ سپس همه یافته‌ها را با استدلال پاسخ بده، "
        "گزارش اصلاح‌شده را بساز و complete_two_pass_legal_analysis_tool را اجرا کن. "
        "از complete پیش از بازبینی خصمانه استفاده نکن. هیچ شناسه منبع خارج از manifest نساز. "
        "اگر جلسه stale یا blocker حل‌نشده شد، آن را پنهان نکن و گزارش نهایی نساز. "
        "گزارش این گردش‌کار draft است و نباید reviewed یا final معرفی شود مگر بازبینی انسانی ثبت شده باشد. "
        "بازبین را صرفاً تکرارکننده تحلیل اول قرار نده؛ وظیفه او کشف خطا و دفاع مغفول است. "
        "این سرور مدل زبانی را فراخوانی نمی‌کند؛ دو گذر باید توسط میزبان در دو نوبت مستقل مدل انجام شود."
    ),
    stateless_http=True,
    json_response=True,
)

@mcp.tool()
def search_decisions(query: str = "", decision_type: str = "", authority: str = "",
                     group_name: str = "", authenticity_status: str = "",
                     legal_status: str = "", binding_effect: str = "",
                     limit: int = 10) -> dict:
    """جست‌وجوی آرای ذخیره‌شده با فیلتر مستقل اصالت متن، اعتبار حقوقی و اثر الزام‌آوری."""
    c = connect()
    try:
        where, args = [], []
        if query.strip():
            terms = " AND ".join('"'+x.replace('"', '')+'"' for x in query.split())
            where.append("decisions_fts MATCH ?")
            args.append(terms)
        for col, val in (
            ("decision_type", decision_type), ("authority", authority), ("group_name", group_name),
            ("authenticity_status", authenticity_status), ("legal_status", legal_status),
            ("binding_effect", binding_effect)
        ):
            if val:
                where.append(f"d.{col}=?")
                args.append(val)
        sql = ("SELECT d.id,d.title,d.decision_number,d.decision_date,d.authority,d.branch,d.subject,"
               "d.decision_type,d.verification_status,d.authenticity_status,d.legal_status,"
               "d.binding_effect,d.legal_basis,d.verified_at,d.source_url FROM decisions d")
        if query.strip():
            sql += " JOIN decisions_fts ON decisions_fts.rowid=d.id"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY COALESCE(d.decision_date,'') DESC,d.id DESC LIMIT ?"
        args.append(max(1, min(int(limit), 50)))
        return {"results": [dict(x) for x in c.execute(sql, args).fetchall()]}
    finally:
        c.close()


@mcp.tool()
def find_decisions_by_reference(reference_number: str, reference_type: str = "ماده",
                                law_title: str = "", limit: int = 20) -> dict:
    """یافتن آرایی که ارجاع ساختاریافته به شماره ماده، تبصره، بند یا اصل موردنظر دارند؛ استخراج ارجاع به معنی تأیید صحت آن نیست."""
    from .legal_text import normalize_persian
    from .legal_catalog import resolve_law_title
    number = normalize_persian(reference_number).replace(" ", "")
    allowed = {"ماده", "مواد", "تبصره", "بند", "جزء", "اصل", "اصول"}
    kind = normalize_persian(reference_type)
    if not number.isdigit() or kind not in allowed:
        return {"error": "شماره باید عددی و نوع ارجاع باید یکی از ماده، مواد، تبصره، بند، جزء یا اصل باشد."}
    law_filter = ""
    if law_title.strip():
        resolved = resolve_law_title(law_title)
        if resolved["law_match_status"] != "matched_catalog":
            return {"error": "عنوان قانون در فهرست محدود عناوین شناخته‌شده تطبیق قطعی نشد.",
                    "law_resolution": resolved}
        law_filter = resolved["canonical_law_title"]
    c = connect()
    try:
        equivalent_kind = "مواد" if kind == "ماده" else ("ماده" if kind == "مواد" else kind)
        sql = """SELECT d.id,d.title,d.decision_number,d.decision_date,d.authority,
                      d.decision_type,d.authenticity_status,d.legal_status,d.binding_effect,
                      r.reference_type,r.reference_number,r.law_name,r.canonical_law_title,
                      r.law_match_status,r.law_match_method,r.law_source_status,
                      r.citation_text,r.context,d.source_url
               FROM decision_references r JOIN decisions d ON d.id=r.decision_id
               WHERE r.reference_number=? AND r.reference_type IN (?,?)"""
        args = [number, kind, equivalent_kind]
        if law_filter:
            sql += " AND r.canonical_law_title=? AND r.law_match_status='matched_catalog'"
            args.append(law_filter)
        sql += " ORDER BY COALESCE(d.decision_date,'') DESC,d.id DESC LIMIT ?"
        args.append(max(1,min(int(limit),50)))
        rows = c.execute(sql, args).fetchall()
        return {"reference_number": number, "reference_type": kind,
                "law_title_filter": law_filter,
                "results": [dict(row) for row in rows],
                "notice": "ارجاعات استخراج ماشینی‌اند؛ تطبیق عنوان فقط با نام‌نگاشت محدود است و متن/اعتبار قانون احراز نشده است."}
    finally:
        c.close()

@mcp.tool()
def search_legal_instruments_tool(query: str = "", limit: int = 20) -> dict:
    """جست‌وجوی قوانین ثبت‌شده؛ وجود رکورد به معنی احراز منبع یا اعتبار نیست."""
    return search_legal_instruments(query, limit)


@mcp.tool()
def get_legal_instrument_tool(instrument_id: int) -> dict:
    """دریافت مشخصات قانون و تاریخچه نسخه‌های ثبت‌شده آن."""
    return get_legal_instrument(instrument_id)


@mcp.tool()
def get_legal_provision_tool(instrument_id: int, provision_number: str,
                             provision_type: str = "ماده", as_of: str = "") -> dict:
    """دریافت متن ماده ثبت‌شده و فراداده نسخه."""
    return get_legal_provision(instrument_id, provision_number, provision_type, as_of)


@mcp.tool()
def resolve_applicable_law_tool(instrument_id: int, as_of: str, calendar: str = "jalali") -> dict:
    """Resolve applicable law using an explicit calendar; defaults to Jalali."""
    try:
        normalized = normalize_legal_date(as_of, calendar)
    except (ValueError, RuntimeError) as exc:
        return {"status": "invalid_as_of_date", "detail": str(exc),
                "source_date_original": as_of, "source_calendar": calendar}
    result = resolve_applicable_law(instrument_id, normalized["normalized_gregorian"])
    result["date_normalization"] = normalized
    return result

@mcp.tool()
def record_legal_amendment_event_tool(instrument_id: int, event_kind: str, change_kind: str,
                                      source_url: str, source_authority: str,
                                      effective_date: str = "", calendar: str = "jalali",
                                      prior_provision_id: int = 0, resulting_provision_id: int = 0,
                                      description: str = "", source_document_id: str = "") -> dict:
    """ثبت رویداد اصلاح، نسخ، تصحیح یا تعلیق قانون با حفظ منشأ؛ ثبت به معنی تأیید نیست."""
    return record_amendment_event(instrument_id,event_kind,change_kind,source_url,source_authority,
        effective_date,calendar,prior_provision_id or None,resulting_provision_id or None,
        description,source_document_id)

@mcp.tool()
def review_legal_amendment_event_tool(event_id: int, authenticity_status: str,
                                      temporal_evidence_status: str, review_basis: str) -> dict:
    """ثبت نتیجه بازبینی مستند اصالت و تاریخ اثرگذاری یک رویداد تقنینی."""
    return review_amendment_event(event_id,authenticity_status,temporal_evidence_status,review_basis)

@mcp.tool()
def list_legal_amendment_events_tool(instrument_id: int, include_unverified: bool = True) -> dict:
    """نمایش تاریخچه اصلاحات و رویدادهای تقنینی، با تفکیک موارد احرازنشده."""
    return list_amendment_events(instrument_id,include_unverified)

@mcp.tool()
def compare_legal_provisions_tool(prior_provision_id: int, resulting_provision_id: int) -> dict:
    """مقایسه لفظی دو نسخه از یک ماده و ارائه اختلاف متن؛ نه استنباط خودکار اثر حقوقی."""
    return compare_legal_provisions(prior_provision_id,resulting_provision_id)

@mcp.tool()
def assess_legal_conflict_tool(version_a_id: int, version_b_id: int) -> dict:
    """غربالگری تعارض دو نسخه قانونی؛ اصول تقدم را خودکار اعمال یا قانون حاکم را تعیین نمی‌کند."""
    return assess_conflict_candidates(version_a_id,version_b_id)

@mcp.tool()
def record_legal_conflict_review_tool(version_a_id: int, version_b_id: int,
                                      outcome: str, legal_basis: str, reasoning: str) -> dict:
    """ثبت نتیجه تحلیل حقوقی انسانی با الزام ذکر مبنا و استدلال."""
    return record_conflict_review(version_a_id,version_b_id,outcome,legal_basis,reasoning)

@mcp.tool()
def get_legal_conflict_review_tool(assessment_id: int) -> dict:
    """بازیابی سابقه بازبینی تعارض قوانین."""
    return get_conflict_review(assessment_id)

@mcp.tool()
def review_decision_authority_tool(decision_id: int, authority_class: str,
                                   legal_effect: str, binding_scope: str,
                                   legal_basis: str, review_basis: str,
                                   assessment_status: str = "provisional",
                                   official_effect_source: str = "",
                                   effective_from: str = "", effective_to: str = "") -> dict:
    """ثبت ارزیابی مستند درباره نوع مرجع، اثر حقوقی و قلمرو الزام‌آوری رأی؛ طبقه‌بندی ماشینی قطعی نیست."""
    return record_decision_authority_review(
        decision_id,authority_class,legal_effect,binding_scope,legal_basis,review_basis,
        assessment_status,official_effect_source,effective_from,effective_to)

@mcp.tool()
def record_decision_relationship_tool(citing_decision_id: int, cited_decision_id: int,
                                      relationship_type: str, source_excerpt: str,
                                      legal_basis: str, review_basis: str,
                                      assessment_status: str = "provisional",
                                      official_source_url: str = "") -> dict:
    """ثبت رابطه مستند رأی لاحق با رأی مورد استناد؛ نوع رابطه از متن و بازبینی احراز می‌شود، نه حدس ماشینی."""
    return record_decision_relationship(
        citing_decision_id,cited_decision_id,relationship_type,source_excerpt,
        legal_basis,review_basis,assessment_status,official_source_url)

@mcp.tool()
def list_decision_relationships_tool(decision_id: int, direction: str = "both") -> dict:
    """نمایش آرای مورد استناد یا آرای استنادکننده و وضعیت جاری رابطه."""
    return list_decision_relationships(decision_id,direction)

@mcp.tool()
def get_decision_authority_assessment_tool(decision_id: int) -> dict:
    """دریافت آخرین ارزیابی جاری و تاریخچه ممیزی اثر الزام‌آور رأی."""
    return get_decision_authority_assessment(decision_id)

@mcp.tool()
def add_issue_element_tool(issue_id: int, element_text: str, element_kind: str = "constituent",
                           legal_basis: str = "", assessment_status: str = "unassessed",
                           review_basis: str = "") -> dict:
    """ثبت رکن یا جزء خواسته/دفاع؛ ارزیابی تحقق فقط با مبنای حقوقی و بازبینی مستند."""
    return add_issue_element(issue_id,element_text,element_kind,legal_basis,assessment_status,review_basis)

@mcp.tool()
def link_fact_to_issue_element_tool(element_id: int, fact_id: int, relation: str,
                                    explanation: str = "") -> dict:
    """اتصال واقعه به رکن خواسته یا دفاع با رابطه مؤید، معارض، زمینه‌ای یا خنثی."""
    return link_fact_to_element(element_id,fact_id,relation,explanation)

@mcp.tool()
def assess_issue_elements_tool(issue_id: int) -> dict:
    """نمایش نقشه ارکان حقوقی در برابر وقایع و ادله ثبت‌شده؛ بدون اعلام خودکار تحقق قانونی."""
    return assess_issue_elements(issue_id)


@mcp.tool()
def assess_case_evidence_conflicts_tool(case_id: int) -> dict:
    """شناسایی جفت ادله‌ای که درباره یک واقعه روابط مؤید و معارض برای آن ثبت شده؛ بدون داوری خودکار درباره صدق یا اعتبار."""
    return assess_case_evidence_conflicts(case_id)

@mcp.tool()
def review_case_evidence_conflict_tool(case_id: int, fact_id: int, evidence_a_id: int,
                                       evidence_b_id: int, outcome: str, reasoning: str,
                                       review_basis: str, legal_or_evidentiary_basis: str = "") -> dict:
    """ثبت نتیجه بازبینی انسانی تعارض ادله با الزام استدلال و مبنای بازبینی."""
    return review_case_evidence_conflict(case_id,fact_id,evidence_a_id,evidence_b_id,
        outcome,reasoning,review_basis,legal_or_evidentiary_basis)


@mcp.tool()
def add_case_argument_tool(issue_id:int,side:str,argument_kind:str,proposition:str,
                           reasoning:str="",legal_basis:str="",status:str="candidate")->dict:
    """ثبت استدلال یکی از طرفین یا نظر دادگاه ذیل یک مسئله حقوقی."""
    return add_case_argument(issue_id,side,argument_kind,proposition,reasoning,legal_basis,status)

@mcp.tool()
def link_case_argument_tool(argument_id:int,relation:str,element_id:int=0,fact_id:int=0,
                            evidence_id:int=0,explanation:str="")->dict:
    """اتصال استدلال به دقیقاً یک رکن، واقعه یا دلیل."""
    return link_case_argument(argument_id,relation,element_id or None,fact_id or None,
                              evidence_id or None,explanation)

@mcp.tool()
def review_case_argument_tool(argument_id:int,review_type:str,severity:str,challenge:str,
                              disposition:str,review_basis:str,response:str="")->dict:
    """ثبت بازبینی حمایتی یا خصمانه مستقل، شدت ایراد، پاسخ و نتیجه بازبینی."""
    return review_case_argument(argument_id,review_type,severity,challenge,disposition,review_basis,response)

@mcp.tool()
def get_case_argument_map_tool(issue_id:int)->dict:
    """نمایش استدلال‌های دو طرف، پیوند آن‌ها با وقایع/ارکان/ادله و ایرادهای بازبین."""
    return get_case_argument_map(issue_id)

@mcp.tool()
def create_case_tool(title: str, jurisdiction: str = "", procedural_stage: str = "unknown",
                     objective: str = "", confidentiality_note: str = "") -> dict:
    """ایجاد پرونده تحلیلی؛ اطلاعات هویتی غیرضروری وارد نکنید."""
    return create_case(title,jurisdiction,procedural_stage,objective,confidentiality_note)

@mcp.tool()
def add_case_fact_tool(case_id: int, statement: str, fact_status: str = "alleged",
                       source_type: str = "party_assertion", event_date: str = "",
                       calendar: str = "jalali") -> dict:
    """ثبت واقعه با تفکیک ادعا، اقرار، اختلاف، استنباط و امر احراز‌شده."""
    return add_case_fact(case_id,statement,fact_status,source_type,event_date,calendar)

@mcp.tool()
def add_case_evidence_tool(case_id: int, evidence_type: str, description: str,
                           source_reference: str = "", authenticity_status: str = "unverified",
                           evidentiary_note: str = "") -> dict:
    """ثبت دلیل و منشأ آن؛ اصالت دلیل از دلالت آن بر واقعه مستقل است."""
    return add_case_evidence(case_id,evidence_type,description,source_reference,
                             authenticity_status,evidentiary_note)

@mcp.tool()
def link_fact_evidence_tool(fact_id: int, evidence_id: int, relation: str,
                            explanation: str = "") -> dict:
    """اتصال دلیل به واقعه با تعیین دلالت موافق، مخالف یا زمینه‌ای."""
    return link_fact_evidence(fact_id,evidence_id,relation,explanation)

@mcp.tool()
def add_case_issue_tool(case_id: int, issue: str, legal_question: str,
                        governing_rule_status: str = "unresolved",
                        legal_basis: str = "", unresolved_points: str = "") -> dict:
    """ثبت مسئله حقوقی و وضعیت احراز قاعده حاکم."""
    return add_case_issue(case_id,issue,legal_question,governing_rule_status,legal_basis,unresolved_points)

@mcp.tool()
def record_case_burden_assessment_tool(case_id: int, responsible_party: str,
                                       burden_description: str, legal_basis: str,
                                       issue_id: int = 0, evidentiary_gap: str = "",
                                       assessment_status: str = "provisional",
                                       review_basis: str = "") -> dict:
    """ثبت تحلیل بار اثبات و خلأ ادله؛ مبنای قانونی و در بازبینی نهایی مبنای بررسی الزامی است."""
    return record_burden_assessment(case_id,responsible_party,burden_description,legal_basis,
        issue_id or None,evidentiary_gap,assessment_status,review_basis)

@mcp.tool()
def get_case_dossier_tool(case_id: int) -> dict:
    """بازیابی پرونده همراه وقایع، ادله مرتبط، مسائل و ارزیابی‌های بار اثبات."""
    return get_case_dossier(case_id)

@mcp.tool()
def get_decision(decision_id: int) -> dict:
    """دریافت متن کامل، منبع، اصالت، اعتبار زمانی و اثر حقوقی یک رأی."""
    c = connect()
    try:
        row = c.execute("SELECT * FROM decisions WHERE id=?", (decision_id,)).fetchone()
        return dict(row) if row else {"error": "not found"}
    finally:
        c.close()

@mcp.tool()
def get_stats() -> dict:
    """آمار بانک به تفکیک نوع رأی، اصالت متن، اعتبار حقوقی و اثر الزام‌آوری."""
    c = connect()
    try:
        total = c.execute("SELECT COUNT(*) FROM decisions").fetchone()[0]
        types = [dict(x) for x in c.execute("SELECT decision_type,COUNT(*) count FROM decisions GROUP BY decision_type")]
        authenticity = [dict(x) for x in c.execute("SELECT authenticity_status,COUNT(*) count FROM decisions GROUP BY authenticity_status")]
        legal = [dict(x) for x in c.execute("SELECT legal_status,COUNT(*) count FROM decisions GROUP BY legal_status")]
        binding = [dict(x) for x in c.execute("SELECT binding_effect,COUNT(*) count FROM decisions GROUP BY binding_effect")]
        has_sync = c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='sync_runs'").fetchone()
        last = c.execute("SELECT MAX(finished_at) FROM sync_runs WHERE status='success'").fetchone()[0] if has_sync else None
        return {"total": total, "types": types, "authenticity": authenticity,
                "legal_status": legal, "binding_effect": binding, "last_successful_sync": last}
    finally:
        c.close()

@mcp.tool()
def build_case_analysis_context_tool(case_id:int)->dict:
    """ساخت زمینه ساختاریافته پرونده بدون استنتاج خودکار حکم یا نتیجه دعوا."""
    return build_case_analysis_context(case_id)

@mcp.tool()
def build_case_strategy_packet_tool(case_id:int)->dict:
    """بسته یکپارچه استراتژی پرونده: وقایع، ادله، قواعد، آرای مرتبط، سوابق قضایی و قیاس‌ها با کنترل تغییر منبع."""
    return build_case_strategy_packet(case_id)

@mcp.tool()
def create_case_analysis_report_tool(case_id:int, report_payload_json:str,
                                     report_type:str="full_case_strategy",scope:str="case",
                                     issue_id:int=0,analysis_version:str="C-5.1")->dict:
    """ثبت پیش‌نویس گزارش تحلیل ساختاریافته؛ payload باید JSON object و شامل همه بخش‌های الزامی باشد."""
    try:
        payload=json.loads(report_payload_json)
    except (TypeError,ValueError):
        return {"status":"invalid_report_json"}
    return create_case_analysis_report(case_id,payload,report_type,scope,issue_id or None,analysis_version)

@mcp.tool()
def get_case_analysis_report_tool(report_id:int)->dict:
    """بازیابی گزارش و تشخیص stale شدن آن بر اساس fingerprint ورودی‌های پرونده."""
    return get_case_analysis_report(report_id)

@mcp.tool()
def review_case_analysis_report_tool(report_id:int,status:str,review_basis:str)->dict:
    """ثبت بازبینی انسانی گزارش به وضعیت reviewed یا final؛ گزارش stale قابل نهایی‌سازی نیست."""
    return review_case_analysis_report(report_id,status,review_basis)


@mcp.tool()
def audit_case_analysis_report_tool(report_id:int)->dict:
    """کنترل کیفیت پیش از اتکا: خلأهای اثباتی، قواعد احرازنشده و ایرادهای باز را علامت‌گذاری می‌کند."""
    return audit_case_analysis_report(report_id)


@mcp.tool()
def start_two_pass_legal_analysis_tool(case_id:int,issue_id:int=0,instructions:str="")->dict:
    """شروع تحلیل دوگذر؛ بسته مستند پرونده و دستور تحلیلگر اول را برمی‌گرداند."""
    return start_two_pass_analysis(case_id,issue_id or None,instructions)

@mcp.tool()
def submit_primary_legal_analysis_tool(session_id:int,analysis_payload_json:str)->dict:
    """ثبت تحلیل اولیه ساختاریافته؛ ارجاعات منبع باید از manifest همان جلسه باشند."""
    try:
        payload=json.loads(analysis_payload_json)
    except Exception:
        return {"status":"invalid_analysis_json"}
    return submit_primary_analysis(session_id,payload)

@mcp.tool()
def submit_adversarial_legal_review_tool(session_id:int,review_payload_json:str)->dict:
    """ثبت بازبینی مستقل و خصمانه تحلیل اولیه؛ یافته‌ها باید مستند و شدت‌بندی شوند."""
    try:
        payload=json.loads(review_payload_json)
    except Exception:
        return {"status":"invalid_review_json"}
    return submit_adversarial_review(session_id,payload)

@mcp.tool()
def complete_two_pass_legal_analysis_tool(session_id:int,revised_payload_json:str,
                                          review_responses_json:str)->dict:
    """ثبت تحلیل اصلاح‌شده پس از پاسخ مستدل به تک‌تک یافته‌های بازبین؛ گزارش نهایی همچنان draft می‌ماند."""
    try:
        revised=json.loads(revised_payload_json)
        responses=json.loads(review_responses_json)
    except Exception:
        return {"status":"invalid_completion_json"}
    return complete_two_pass_analysis(session_id,revised,responses)

@mcp.tool()
def get_two_pass_legal_analysis_session_tool(session_id:int)->dict:
    """بازیابی وضعیت، تحلیل اولیه، بازبینی و گزارش جلسه تحلیل دوگذر."""
    return get_two_pass_session(session_id)




@mcp.tool()
def link_case_issue_authority_tool(issue_id:int,authority_kind:str,relation:str,
                                   relevance_basis:str,legal_basis:str,
                                   assessment_status:str="candidate",provision_id:int=0,
                                   decision_id:int=0,as_of:str="",review_basis:str="")->dict:
    """اتصال مسئله پرونده به ماده قانونی نسخه‌دار یا رأی قضایی؛ بدون استنتاج خودکار قانون حاکم یا اثر الزام‌آور."""
    return link_issue_authority(issue_id,authority_kind,relation,relevance_basis,legal_basis,
        assessment_status,provision_id or None,decision_id or None,as_of,review_basis)

@mcp.tool()
def list_case_issue_authorities_tool(issue_id:int)->dict:
    """نمایش مواد و آرای پیوندخورده با مسئله و تشخیص stale بودن منبع یا بازبینی."""
    return list_issue_authorities(issue_id)


@mcp.tool()
def assess_case_issue_precedent_landscape_tool(issue_id:int)->dict:
    """نمایش آرای مرتبط و سوابق اعمال، تبعیت، تمایز، عدول یا نقض؛ بدون نتیجه‌گیری خودکار درباره اعتبار یا الزام‌آوری."""
    return assess_issue_precedent_landscape(issue_id)


@mcp.tool()
def assess_argument_precedent_tool(argument_id:int,decision_id:int,relation:str,
    subject_comparison:str="",cause_comparison:str="",legal_issue_comparison:str="",
    rule_comparison:str="",issuing_body_comparison:str="",temporal_comparison:str="",
    material_distinctions:str="",holding_summary:str="",application_analysis:str="",
    assessment_status:str="candidate",review_basis:str="")->dict:
    """ثبت ماتریس قیاس استدلال با رأی؛ reviewed نیازمند احراز اصالت و ارزیابی جاری مرجع است."""
    return assess_argument_precedent(argument_id,decision_id,relation,subject_comparison,
        cause_comparison,legal_issue_comparison,rule_comparison,issuing_body_comparison,
        temporal_comparison,material_distinctions,holding_summary,application_analysis,
        assessment_status,review_basis)

@mcp.tool()
def list_argument_precedents_tool(argument_id:int)->dict:
    """نمایش ماتریس‌های قیاس رأی برای یک استدلال و تشخیص stale یا نیازمند بازبینی."""
    return list_argument_precedents(argument_id)


if __name__ == "__main__":
    transport = os.getenv("MCP_TRANSPORT", "stdio")
    if transport == "streamable-http":
        from .mcp_auth import MCPBearerAuthMiddleware
        import uvicorn

        token = os.getenv("MCP_API_KEY", "").strip()
        if len(token) < 32:
            raise SystemExit(
                "MCP_API_KEY is required for Streamable HTTP and must contain at least 32 characters."
            )
        protected_app = MCPBearerAuthMiddleware(mcp.streamable_http_app(), token)
        uvicorn.run(
            protected_app,
            host=os.getenv("MCP_HOST", "0.0.0.0"),
            port=int(os.getenv("MCP_PORT", "3001")),
        )
    else:
        mcp.run(transport="stdio")
