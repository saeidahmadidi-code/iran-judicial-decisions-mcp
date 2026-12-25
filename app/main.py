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
