import hmac
from datetime import datetime,timezone
from typing import Literal
from fastapi import FastAPI,HTTPException,Query,Header,Depends
from pydantic import BaseModel,HttpUrl
from .db import connect
from .ingest import ingest_url,ingest_html
from .config import API_KEY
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
    build_case_analysis_context,create_case_analysis_report,get_case_analysis_report,review_case_analysis_report,audit_case_analysis_report)
from .two_pass_analysis import (start_two_pass_analysis,submit_primary_analysis,
    submit_adversarial_review,complete_two_pass_analysis,get_two_pass_session)

app=FastAPI(title="Iran Judicial Decisions API",version="0.3.0",description="بانک پژوهشی آرای قضایی ایران؛ اصالت، اعتبار و اثر حقوقی هر رأی مستقل از یکدیگر ثبت می‌شوند.")

class URLIn(BaseModel):
 url:HttpUrl

class HTMLIn(BaseModel):
 url:HttpUrl
 html:str

class ReviewIn(BaseModel):
 authenticity_status:Literal["unverified","verified","rejected"]="unverified"
 legal_status:Literal["unknown","valid","amended","overruled","expired","repealed"]="unknown"
 binding_effect:Literal["unknown","generally_binding","persuasive","case_specific","non_binding"]="unknown"
 legal_basis:str=""

class AuthorityReviewIn(BaseModel):
 authority_class:Literal["supreme_unity","administrative_general_unity","administrative_norm_annulment","administrative_general_other","ordinary_branch","other_or_unknown"]
 legal_effect:Literal["generally_binding","binding_on_authorities","case_specific","persuasive","non_binding","unknown"]="unknown"
 binding_scope:Literal["general","administrative_authorities","case_parties","persuasive_only","none","unknown"]="unknown"
 legal_basis:str
 review_basis:str
 assessment_status:Literal["provisional","verified","rejected"]="provisional"
 official_effect_source:str=""
 effective_from:str=""
 effective_to:str=""

class DecisionRelationshipIn(BaseModel):
 citing_decision_id:int
 cited_decision_id:int
 relationship_type:Literal["applied","followed","distinguished","departed_from","overruled","cited_only","unknown"]
 source_excerpt:str
 legal_basis:str
 review_basis:str
 assessment_status:Literal["provisional","verified","rejected"]="provisional"
 official_source_url:str=""

class CaseIssueAuthorityIn(BaseModel):
 authority_kind:Literal["provision","decision"]
 relation:Literal["direct","analogous","distinguishing","contrary"]
 relevance_basis:str
 legal_basis:str
 review_basis:str=""
 assessment_status:Literal["candidate","reviewed","rejected"]="candidate"
 provision_id:int|None=None
 decision_id:int|None=None
 as_of:str=""


class ArgumentPrecedentIn(BaseModel):
 decision_id:int
 relation:Literal["supports","contradicts","distinguishes","overruled","cited_only","unknown"]
 subject_comparison:str=""
 cause_comparison:str=""
 legal_issue_comparison:str=""
 rule_comparison:str=""
 issuing_body_comparison:str=""
 temporal_comparison:str=""
 material_distinctions:str=""
 holding_summary:str=""
 application_analysis:str=""
 assessment_status:Literal["candidate","reviewed","rejected"]="candidate"
 review_basis:str=""

class CaseCreateIn(BaseModel):
 title:str
 jurisdiction:str=""
 procedural_stage:str="unknown"
 objective:str=""
 confidentiality_note:str=""

class CaseFactIn(BaseModel):
 statement:str
 fact_status:Literal["established","admitted","disputed","alleged","inferred","unknown"]="alleged"
 source_type:Literal["party_assertion","admission","document","testimony","expert_opinion","official_record","court_finding","other"]="party_assertion"
 event_date:str=""
 calendar:Literal["jalali","gregorian"]="jalali"

class CaseEvidenceIn(BaseModel):
 evidence_type:str="other"
 description:str
 source_reference:str=""
 authenticity_status:Literal["verified","unverified","disputed","rejected"]="unverified"
 evidentiary_note:str=""

class FactEvidenceLinkIn(BaseModel):
 fact_id:int
 evidence_id:int
 relation:Literal["supports","contradicts","contextual","neutral"]
 explanation:str=""

class CaseIssueIn(BaseModel):
 issue:str
 legal_question:str
 governing_rule_status:Literal["verified","candidate","conflicted","unresolved"]="unresolved"
 legal_basis:str=""
 unresolved_points:str=""

class CaseBurdenIn(BaseModel):
 responsible_party:str
 burden_description:str
 legal_basis:str
 issue_id:int|None=None
 evidentiary_gap:str=""
 assessment_status:Literal["provisional","reviewed","unresolved"]="provisional"
 review_basis:str=""


class CaseElementIn(BaseModel):
 element_text:str
 element_kind:Literal["constituent","procedural","defense","exception","remedy","other"]="constituent"
 legal_basis:str=""
 assessment_status:Literal["unassessed","provisionally_met","provisionally_unmet","disputed","reviewed_met","reviewed_unmet","unresolved"]="unassessed"
 review_basis:str=""

class FactElementLinkIn(BaseModel):
 fact_id:int
 relation:Literal["supports","contradicts","contextual","neutral"]
 explanation:str=""


class EvidenceConflictReviewIn(BaseModel):
 fact_id:int
 evidence_a_id:int
 evidence_b_id:int
 outcome:Literal["apparent_conflict","reconciled","corroborating","inconclusive","irrelevant"]
 reasoning:str
 review_basis:str
 legal_or_evidentiary_basis:str=""


class CaseArgumentIn(BaseModel):
 side:Literal["claimant","respondent","third_party","court","other"]
 argument_kind:Literal["legal","factual","procedural","evidentiary","remedial","other"]
 proposition:str
 reasoning:str=""
 legal_basis:str=""
 status:Literal["candidate","supported","contested","unresolved","withdrawn"]="candidate"

class CaseArgumentLinkIn(BaseModel):
 relation:Literal["supports","undermines","contextual","neutral"]
 element_id:int|None=None
 fact_id:int|None=None
 evidence_id:int|None=None
 explanation:str=""

class CaseArgumentReviewIn(BaseModel):
 review_type:Literal["adversarial","supportive"]
 severity:Literal["blocker","material","supplemental"]
 challenge:str
 disposition:Literal["upheld","revised","withdrawn","unresolved"]
 review_basis:str
 response:str=""


class CaseAnalysisReportIn(BaseModel):
 report_payload:dict
 report_type:str="full_case_strategy"
 scope:str="case"
 issue_id:int|None=None
 analysis_version:str="C-5.1"

class CaseAnalysisReportReviewIn(BaseModel):
 status:Literal["reviewed","final"]
 review_basis:str

class CaseAnalysisSessionStartIn(BaseModel):
 issue_id:int|None=None
 instructions:str=""

class CasePrimaryAnalysisIn(BaseModel):
 analysis_payload:dict

class CaseAdversarialReviewIn(BaseModel):
 review_payload:dict

class CaseAnalysisCompletionIn(BaseModel):
 revised_payload:dict
 review_responses:list

def require_ingest_key(x_api_key:str|None=Header(default=None)):
 if not API_KEY:
  raise HTTPException(503,"برای فعال‌سازی عملیات ورود و بازبینی داده، API_KEY را در محیط سرور تنظیم کنید.")
 if not x_api_key or not hmac.compare_digest(x_api_key,API_KEY):
  raise HTTPException(401,"کلید API نامعتبر است.")

@app.get("/health")
def health():
 c=connect()
 try:
  return {"status":"ok","database":"ok" if c.execute("SELECT 1").fetchone()[0]==1 else "error"}
 finally:
  c.close()

@app.post("/ingest/url")
def ingest_url_api(body:URLIn,_=Depends(require_ingest_key)):
 try:
  i,r=ingest_url(str(body.url))
  return {"id":i,"title":r["title"],"number":r["decision_number"],"type":r["decision_type"],"authenticity_status":"unverified","legal_status":"unknown","binding_effect":"unknown"}
 except Exception as e:
  raise HTTPException(400,str(e))

@app.post("/ingest/html")
def ingest_html_api(body:HTMLIn,_=Depends(require_ingest_key)):
 try:
  i=ingest_html(body.html,str(body.url))
  return {"id":i,"authenticity_status":"unverified","legal_status":"unknown","binding_effect":"unknown"}
 except Exception as e:
  raise HTTPException(400,str(e))

@app.put("/decisions/{decision_id}/review")
def review_decision(decision_id:int,body:ReviewIn,_=Depends(require_ingest_key)):
 if (body.legal_status!="unknown" or body.binding_effect!="unknown") and not body.legal_basis.strip():
  raise HTTPException(422,"برای تعیین اعتبار حقوقی یا اثر الزام‌آوری، درج مبنای قانونی/استنادی الزامی است.")
 c=connect()
 try:
  row=c.execute("SELECT source_fingerprint FROM decisions WHERE id=?",(decision_id,)).fetchone()
  if not row:
   raise HTTPException(404,"رأی یافت نشد")
  legacy_status={"verified":"verified","rejected":"rejected","unverified":"unverified"}[body.authenticity_status]
  verified_at=datetime.now(timezone.utc).isoformat()
  c.execute("""UPDATE decisions SET authenticity_status=?,legal_status=?,binding_effect=?,
               legal_basis=?,verified_at=?,reviewed_fingerprint=source_fingerprint,
               verification_status=?,updated_at=CURRENT_TIMESTAMP WHERE id=?""",
            (body.authenticity_status,body.legal_status,body.binding_effect,body.legal_basis.strip(),
             verified_at,legacy_status,decision_id))
  c.commit()
  return {"id":decision_id,"authenticity_status":body.authenticity_status,
          "legal_status":body.legal_status,"binding_effect":body.binding_effect,
          "legal_basis":body.legal_basis.strip(),"verified_at":verified_at,
          "reviewed_fingerprint":row["source_fingerprint"]}
 finally:
  c.close()

@app.get("/decisions")
def search(q:str="",decision_type:str="",authority:str="",group_name:str="",
           authenticity_status:str="",legal_status:str="",binding_effect:str="",
           limit:int=Query(20,ge=1,le=100),offset:int=Query(0,ge=0)):
 c=connect()
 try:
  if q.strip():
   terms=" AND ".join('"'+x.replace('"',"")+'"' for x in q.split())
   sql="SELECT d.id,d.title,d.decision_number,d.decision_date,d.authority,d.branch,d.subject,d.decision_type,d.verification_status,d.authenticity_status,d.legal_status,d.binding_effect,d.source_url FROM decisions_fts JOIN decisions d ON d.id=decisions_fts.rowid WHERE decisions_fts MATCH ?"
   args=[terms]
  else:
   sql="SELECT id,title,decision_number,decision_date,authority,branch,subject,decision_type,verification_status,authenticity_status,legal_status,binding_effect,source_url FROM decisions WHERE 1=1"
   args=[]
  for col,val in [("decision_type",decision_type),("authority",authority),("group_name",group_name),
                  ("authenticity_status",authenticity_status),("legal_status",legal_status),("binding_effect",binding_effect)]:
   if val:
    sql+=(" AND d." if q.strip() else " AND ")+col+"=?"
    args.append(val)
  sql+=" ORDER BY COALESCE(decision_date,'') DESC,id DESC LIMIT ? OFFSET ?"
  args += [limit,offset]
  return {"items":[dict(x) for x in c.execute(sql,args).fetchall()],"limit":limit,"offset":offset}
 except Exception as e:
  raise HTTPException(400,str(e))
 finally:
  c.close()

@app.post("/decisions/{decision_id}/authority-review")
def review_decision_authority(decision_id:int,body:AuthorityReviewIn,_=Depends(require_ingest_key)):
 result=record_decision_authority_review(
  decision_id,body.authority_class,body.legal_effect,body.binding_scope,
  body.legal_basis,body.review_basis,body.assessment_status,
  body.official_effect_source,body.effective_from,body.effective_to)
 if result.get("status")=="decision_not_found":
  raise HTTPException(404,"رأی یافت نشد")
 if result.get("status") not in {"review_recorded"}:
  raise HTTPException(422,result)
 return result

@app.get("/decisions/{decision_id}/authority-review")
def get_decision_authority_review(decision_id:int):
 result=get_decision_authority_assessment(decision_id)
 if result.get("status")=="decision_not_found":
  raise HTTPException(404,"رأی یافت نشد")
 return result

@app.post("/decision-relationships")
def create_decision_relationship(body:DecisionRelationshipIn,_=Depends(require_ingest_key)):
 result=record_decision_relationship(
  body.citing_decision_id,body.cited_decision_id,body.relationship_type,
  body.source_excerpt,body.legal_basis,body.review_basis,
  body.assessment_status,body.official_source_url)
 if result.get("status")=="decision_not_found":
  raise HTTPException(404,"یکی از آرای موردنظر یافت نشد")
 if result.get("status") not in {"relationship_recorded"}:
  raise HTTPException(422,result)
 return result

@app.get("/decisions/{decision_id}/relationships")
def get_decision_relationships(decision_id:int,direction:Literal["both","citing","cited"]="both"):
 result=list_decision_relationships(decision_id,direction)
 if result.get("status")=="decision_not_found":
  raise HTTPException(404,"رأی یافت نشد")
 return result

@app.post("/cases")
def create_case_api(body:CaseCreateIn,_=Depends(require_ingest_key)):
 return create_case(body.title,body.jurisdiction,body.procedural_stage,body.objective,body.confidentiality_note)

@app.post("/cases/{case_id}/facts")
def add_case_fact_api(case_id:int,body:CaseFactIn,_=Depends(require_ingest_key)):
 result=add_case_fact(case_id,body.statement,body.fact_status,body.source_type,body.event_date,body.calendar)
 if result.get("status")=="case_not_found": raise HTTPException(404,"پرونده یافت نشد")
 if result.get("status") not in {"fact_recorded"}: raise HTTPException(422,result)
 return result

@app.post("/cases/{case_id}/evidence")
def add_case_evidence_api(case_id:int,body:CaseEvidenceIn,_=Depends(require_ingest_key)):
 result=add_case_evidence(case_id,body.evidence_type,body.description,body.source_reference,
                          body.authenticity_status,body.evidentiary_note)
 if result.get("status")=="case_not_found": raise HTTPException(404,"پرونده یافت نشد")
 if result.get("status") not in {"evidence_recorded"}: raise HTTPException(422,result)
 return result

@app.post("/cases/{case_id}/fact-evidence-links")
def link_fact_evidence_api(case_id:int,body:FactEvidenceLinkIn,_=Depends(require_ingest_key)):
 dossier=get_case_dossier(case_id)
 if dossier.get("status")!="found": raise HTTPException(404,"پرونده یافت نشد")
 fact_ids={x["id"] for x in dossier["facts"]}
 evidence_ids={x["id"] for x in dossier["evidence"]}
 if body.fact_id not in fact_ids or body.evidence_id not in evidence_ids:
  raise HTTPException(422,"واقعه و دلیل باید متعلق به همین پرونده باشند.")
 result=link_fact_evidence(body.fact_id,body.evidence_id,body.relation,body.explanation)
 if result.get("status")!="link_recorded": raise HTTPException(422,result)
 return result

@app.post("/cases/{case_id}/issues")
def add_case_issue_api(case_id:int,body:CaseIssueIn,_=Depends(require_ingest_key)):
 result=add_case_issue(case_id,body.issue,body.legal_question,body.governing_rule_status,
                       body.legal_basis,body.unresolved_points)
 if result.get("status")=="case_not_found": raise HTTPException(404,"پرونده یافت نشد")
 if result.get("status") not in {"issue_recorded"}: raise HTTPException(422,result)
 return result

@app.post("/cases/{case_id}/burden-assessments")
def record_case_burden_api(case_id:int,body:CaseBurdenIn,_=Depends(require_ingest_key)):
 result=record_burden_assessment(case_id,body.responsible_party,body.burden_description,
      body.legal_basis,body.issue_id,body.evidentiary_gap,body.assessment_status,body.review_basis)
 if result.get("status")=="case_not_found": raise HTTPException(404,"پرونده یافت نشد")
 if result.get("status") not in {"burden_assessment_recorded"}: raise HTTPException(422,result)
 return result


@app.post("/cases/issues/{issue_id}/elements")
def add_case_issue_element_api(issue_id:int,body:CaseElementIn,_=Depends(require_ingest_key)):
 result=add_issue_element(issue_id,body.element_text,body.element_kind,body.legal_basis,
                          body.assessment_status,body.review_basis)
 if result.get("status")=="issue_not_found": raise HTTPException(404,"مسئله حقوقی یافت نشد")
 if result.get("status")!="element_recorded": raise HTTPException(422,result)
 return result

@app.post("/cases/elements/{element_id}/fact-links")
def link_case_fact_element_api(element_id:int,body:FactElementLinkIn,_=Depends(require_ingest_key)):
 result=link_fact_to_element(element_id,body.fact_id,body.relation,body.explanation)
 if result.get("status") in {"element_or_fact_not_found"}: raise HTTPException(404,"رکن یا واقعه یافت نشد")
 if result.get("status")!="element_fact_link_recorded": raise HTTPException(422,result)
 return result

@app.get("/cases/issues/{issue_id}/element-assessment")
def assess_case_issue_elements_api(issue_id:int,_=Depends(require_ingest_key)):
 result=assess_issue_elements(issue_id)
 if result.get("status")=="issue_not_found": raise HTTPException(404,"مسئله حقوقی یافت نشد")
 return result


@app.get("/cases/{case_id}/evidence-conflicts")
def assess_case_evidence_conflicts_api(case_id:int,_=Depends(require_ingest_key)):
 result=assess_case_evidence_conflicts(case_id)
 if result.get("status")=="case_not_found": raise HTTPException(404,"پرونده یافت نشد")
 return result

@app.post("/cases/{case_id}/evidence-conflict-reviews")
def review_case_evidence_conflict_api(case_id:int,body:EvidenceConflictReviewIn,_=Depends(require_ingest_key)):
 result=review_case_evidence_conflict(case_id,body.fact_id,body.evidence_a_id,body.evidence_b_id,
      body.outcome,body.reasoning,body.review_basis,body.legal_or_evidentiary_basis)
 if result.get("status") in {"fact_or_evidence_not_found"}: raise HTTPException(404,"واقعه یا دلیل یافت نشد")
 if result.get("status")!="conflict_review_recorded": raise HTTPException(422,result)
 return result


@app.post("/cases/issues/{issue_id}/arguments")
def add_case_argument_api(issue_id:int,body:CaseArgumentIn,_=Depends(require_ingest_key)):
 result=add_case_argument(issue_id,body.side,body.argument_kind,body.proposition,
                          body.reasoning,body.legal_basis,body.status)
 if result.get("status")=="issue_not_found": raise HTTPException(404,"مسئله حقوقی یافت نشد")
 if result.get("status")!="argument_recorded": raise HTTPException(422,result)
 return result

@app.post("/cases/arguments/{argument_id}/links")
def link_case_argument_api(argument_id:int,body:CaseArgumentLinkIn,_=Depends(require_ingest_key)):
 result=link_case_argument(argument_id,body.relation,body.element_id,body.fact_id,body.evidence_id,body.explanation)
 if result.get("status") in {"argument_not_found","argument_link_target_not_found"}: raise HTTPException(404,result)
 if result.get("status")!="argument_link_recorded": raise HTTPException(422,result)
 return result

@app.post("/cases/arguments/{argument_id}/reviews")
def review_case_argument_api(argument_id:int,body:CaseArgumentReviewIn,_=Depends(require_ingest_key)):
 result=review_case_argument(argument_id,body.review_type,body.severity,body.challenge,
                             body.disposition,body.review_basis,body.response)
 if result.get("status")=="argument_not_found": raise HTTPException(404,"استدلال یافت نشد")
 if result.get("status")!="argument_review_recorded": raise HTTPException(422,result)
 return result

@app.get("/cases/issues/{issue_id}/argument-map")
def get_case_argument_map_api(issue_id:int,_=Depends(require_ingest_key)):
 result=get_case_argument_map(issue_id)
 if result.get("status")=="issue_not_found": raise HTTPException(404,"مسئله حقوقی یافت نشد")
 return result


@app.get("/cases/{case_id}/analysis-context")
def get_case_analysis_context_api(case_id:int,_=Depends(require_ingest_key)):
 result=build_case_analysis_context(case_id)
 if result.get("status")=="case_not_found": raise HTTPException(404,"پرونده یافت نشد")
 return result

@app.get("/cases/{case_id}/strategy-packet")
def get_case_strategy_packet_api(case_id:int,_=Depends(require_ingest_key)):
 result=build_case_analysis_context(case_id)
 if result.get("status")=="case_not_found": raise HTTPException(404,"پرونده یافت نشد")
 return result

@app.post("/cases/{case_id}/analysis-sessions")
def start_two_pass_analysis_api(case_id:int,body:CaseAnalysisSessionStartIn,_=Depends(require_ingest_key)):
 result=start_two_pass_analysis(case_id,body.issue_id,body.instructions)
 if result.get("status")=="case_not_found": raise HTTPException(404,"پرونده یافت نشد")
 if result.get("status")!="two_pass_session_started": raise HTTPException(422,result)
 return result

@app.post("/cases/analysis-sessions/{session_id}/primary")
def submit_primary_analysis_api(session_id:int,body:CasePrimaryAnalysisIn,_=Depends(require_ingest_key)):
 result=submit_primary_analysis(session_id,body.analysis_payload)
 if result.get("status")=="analysis_session_not_found": raise HTTPException(404,"جلسه تحلیل یافت نشد")
 if result.get("status")!="primary_analysis_saved": raise HTTPException(422,result)
 return result

@app.post("/cases/analysis-sessions/{session_id}/adversarial-review")
def submit_adversarial_review_api(session_id:int,body:CaseAdversarialReviewIn,_=Depends(require_ingest_key)):
 result=submit_adversarial_review(session_id,body.review_payload)
 if result.get("status")=="analysis_session_not_found": raise HTTPException(404,"جلسه تحلیل یافت نشد")
 if result.get("status")!="adversarial_review_saved": raise HTTPException(422,result)
 return result

@app.post("/cases/analysis-sessions/{session_id}/complete")
def complete_two_pass_analysis_api(session_id:int,body:CaseAnalysisCompletionIn,_=Depends(require_ingest_key)):
 result=complete_two_pass_analysis(session_id,body.revised_payload,body.review_responses)
 if result.get("status")=="analysis_session_not_found": raise HTTPException(404,"جلسه تحلیل یافت نشد")
 if result.get("status")!="two_pass_analysis_completed": raise HTTPException(422,result)
 return result

@app.get("/cases/analysis-sessions/{session_id}")
def get_two_pass_session_api(session_id:int,_=Depends(require_ingest_key)):
 result=get_two_pass_session(session_id)
 if result.get("status")=="analysis_session_not_found": raise HTTPException(404,"جلسه تحلیل یافت نشد")
 return result

@app.post("/cases/{case_id}/analysis-reports")
def create_case_analysis_report_api(case_id:int,body:CaseAnalysisReportIn,_=Depends(require_ingest_key)):
 result=create_case_analysis_report(case_id,body.report_payload,body.report_type,
                                    body.scope,body.issue_id,body.analysis_version)
 if result.get("status")=="case_not_found": raise HTTPException(404,"پرونده یافت نشد")
 if result.get("status")=="issue_not_in_case": raise HTTPException(422,result)
 if result.get("status")!="analysis_report_created": raise HTTPException(422,result)
 return result

@app.get("/cases/analysis-reports/{report_id}")
def get_case_analysis_report_api(report_id:int,_=Depends(require_ingest_key)):
 result=get_case_analysis_report(report_id)
 if result.get("status")=="analysis_report_not_found": raise HTTPException(404,"گزارش یافت نشد")
 return result


@app.get("/cases/analysis-reports/{report_id}/quality-audit")
def audit_case_analysis_report_api(report_id:int,_=Depends(require_ingest_key)):
 result=audit_case_analysis_report(report_id)
 if result.get("status")=="analysis_report_not_found": raise HTTPException(404,"گزارش یافت نشد")
 if result.get("status")=="stale_report": raise HTTPException(409,result)
 return result

@app.post("/cases/analysis-reports/{report_id}/review")
def review_case_analysis_report_api(report_id:int,body:CaseAnalysisReportReviewIn,_=Depends(require_ingest_key)):
 result=review_case_analysis_report(report_id,body.status,body.review_basis)
 if result.get("status")=="analysis_report_not_found": raise HTTPException(404,"گزارش یافت نشد")
 if result.get("status")!="analysis_report_reviewed": raise HTTPException(422,result)
 return result

@app.get("/cases/{case_id}")
def get_case_dossier_api(case_id:int,_=Depends(require_ingest_key)):
 result=get_case_dossier(case_id)
 if result.get("status")=="case_not_found": raise HTTPException(404,"پرونده یافت نشد")
 return result

@app.get("/decisions/{decision_id}")
def get_decision(decision_id:int):
 c=connect()
 try:
  row=c.execute("SELECT * FROM decisions WHERE id=?",(decision_id,)).fetchone()
  if not row:
   raise HTTPException(404,"رأی یافت نشد")
  return dict(row)
 finally:
  c.close()

@app.get("/stats")
def stats():
 c=connect()
 try:
  total=c.execute("SELECT COUNT(*) n FROM decisions").fetchone()["n"]
  types=[dict(x) for x in c.execute("SELECT decision_type,COUNT(*) count FROM decisions GROUP BY decision_type")]
  authenticity=[dict(x) for x in c.execute("SELECT authenticity_status,COUNT(*) count FROM decisions GROUP BY authenticity_status")]
  legal_status=[dict(x) for x in c.execute("SELECT legal_status,COUNT(*) count FROM decisions GROUP BY legal_status")]
  binding=[dict(x) for x in c.execute("SELECT binding_effect,COUNT(*) count FROM decisions GROUP BY binding_effect")]
  exists=c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sync_runs'").fetchone()
  last=c.execute("SELECT MAX(finished_at) FROM sync_runs WHERE status='success'").fetchone()[0] if exists else None
  return {"total":total,"by_type":types,"by_authenticity":authenticity,"by_legal_status":legal_status,"by_binding_effect":binding,"last_successful_sync":last}
 finally:
  c.close()


@app.post("/cases/issues/{issue_id}/authorities")
def link_case_issue_authority_api(issue_id:int,body:CaseIssueAuthorityIn,_=Depends(require_ingest_key)):
 result=link_issue_authority(issue_id,body.authority_kind,body.relation,body.relevance_basis,
     body.legal_basis,body.assessment_status,body.provision_id,body.decision_id,body.as_of,body.review_basis)
 if result.get("status")=="issue_not_found": raise HTTPException(404,"مسئله حقوقی یافت نشد")
 if result.get("status") in {"provision_not_found","decision_not_found"}: raise HTTPException(404,result)
 if result.get("status")!="issue_authority_linked": raise HTTPException(422,result)
 return result

@app.get("/cases/issues/{issue_id}/authorities")
def get_case_issue_authorities_api(issue_id:int,_=Depends(require_ingest_key)):
 result=list_issue_authorities(issue_id)
 if result.get("status")=="issue_not_found": raise HTTPException(404,"مسئله حقوقی یافت نشد")
 return result


@app.get("/cases/issues/{issue_id}/precedent-landscape")
def get_case_issue_precedent_landscape_api(issue_id:int,_=Depends(require_ingest_key)):
 result=assess_issue_precedent_landscape(issue_id)
 if result.get("status")=="issue_not_found": raise HTTPException(404,"مسئله حقوقی یافت نشد")
 return result


@app.post("/cases/arguments/{argument_id}/precedents")
def assess_argument_precedent_api(argument_id:int,body:ArgumentPrecedentIn,_=Depends(require_ingest_key)):
 result=assess_argument_precedent(argument_id,body.decision_id,body.relation,
     body.subject_comparison,body.cause_comparison,body.legal_issue_comparison,
     body.rule_comparison,body.issuing_body_comparison,body.temporal_comparison,
     body.material_distinctions,body.holding_summary,body.application_analysis,
     body.assessment_status,body.review_basis)
 if result.get("status") in {"argument_not_found","decision_not_found"}: raise HTTPException(404,result)
 if result.get("status")!="argument_precedent_assessed": raise HTTPException(422,result)
 return result

@app.get("/cases/arguments/{argument_id}/precedents")
def list_argument_precedents_api(argument_id:int,_=Depends(require_ingest_key)):
 result=list_argument_precedents(argument_id)
 if result.get("status")=="argument_not_found": raise HTTPException(404,result)
 return result
