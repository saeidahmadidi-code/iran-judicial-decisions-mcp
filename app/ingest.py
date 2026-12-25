import hashlib,re,json
from datetime import datetime,timezone
from urllib.parse import urlparse
import requests
from bs4 import BeautifulSoup
from .config import USER_AGENT,REQUEST_TIMEOUT,ALLOWED_SOURCE_HOSTS
from .db import connect
from .legal_text import extract_legal_references
from .legal_catalog import resolve_law_title

def clean(s): return re.sub(r"\s+"," ",s or "").strip()

def classify(text,authority=""):
 t=(text+" "+authority).replace("ي","ی").replace("ك","ک")
 if "وحدت رویه" in t and "دیوان عدالت" in t: return "unified_administrative"
 if "وحدت رویه" in t and "دیوان عالی" in t: return "unified_supreme"
 if "هیأت عمومی دیوان عدالت اداری" in t or "هیات عمومی دیوان عدالت اداری" in t: return "administrative_general"
 if "ایجاد رویه" in t: return "precedent"
 if "رأی دادگاه" in t or "رای دادگاه" in t: return "ordinary"
 return "unknown"

def parse_decision(html,url):
 parsed=urlparse(url)
 if (parsed.scheme != "https" or parsed.hostname not in ALLOWED_SOURCE_HOSTS
     or parsed.port not in (None, 443) or parsed.username or parsed.password
     or not re.fullmatch(r"/Judge/(?:Text|PrintText)/\d+", parsed.path)):
  raise ValueError("فقط نشانی HTTPS رأی با شناسه عددی در مسیر عمومی سامانه ara.jri.ac.ir مجاز است.")
 soup=BeautifulSoup(html,"html.parser")
 for x in soup(["script","style","noscript"]): x.decompose()
 visible=clean(soup.get_text(" ",strip=True))
 title=clean(soup.title.get_text()) if soup.title else ""
 main=soup.find("main") or soup.find(id=re.compile("Review|titr1",re.I)) or soup.body
 full=clean(main.get_text(" ",strip=True) if main else visible)
 def pick(pattern):
  m=re.search(pattern,visible,re.I); return clean(m.group(1)) if m else ""
 number=pick(r"(?:شماره دادنامه|شماره)\s*[:：]?\s*([0-9۰-۹]{10,})")
 case=pick(r"پرونده\s*[:：]?\s*([0-9۰-۹]{10,})")
 date=pick(r"تاریخ\s*[:：]?\s*([0-9۰-۹]{4}/[0-9۰-۹]{1,2}/[0-9۰-۹]{1,2})")
 branch=pick(r"شعبه\s*[:：]?\s*([^،؛]{3,100})")
 judge=pick(r"قاضی\s*[:：]?\s*([^،؛]{2,80})")
 authority=next((x for x in ["هیأت عمومی وحدت رویه دیوان عالی کشور","هیأت عمومی دیوان عدالت اداری","شعبه دیوان عالی کشور","شعبه تجدیدنظر دیوان عدالت اداری","شعبه بدوی دیوان عدالت اداری","دادگاه تجدیدنظر استان","دادگاه بدوی"] if x in visible),"")
 subject=pick(r"موضوع\s*[:：]?\s*([^،؛]{3,200})")
 group="کیفری" if "کیفری" in visible[:2500] else ("اداری" if "اداری" in visible[:2500] else "حقوقی")
 rec=dict(source_url=url,source_site=parsed.netloc,source_record_id=url.rstrip("/").split("/")[-1],
 title=title,decision_number=number,case_number=case,decision_date=date,authority=authority,branch=branch,
 judge=judge,subject=subject,group_name=group,decision_type=classify(visible,authority),
 legal_citations="",keywords="",full_text=full,content_hash=hashlib.sha256(full.encode()).hexdigest(),
 retrieved_at=datetime.now(timezone.utc).isoformat())
 refs=extract_legal_references(full)
 for ref in refs:
  ref.update(resolve_law_title(ref.get("law_name", "")))
 rec["legal_citations"]="؛ ".join(x["citation_text"] for x in refs)
 rec["legal_references"]=refs
 fingerprint_fields={k:rec.get(k,"") for k in ("title","decision_number","case_number","decision_date","authority","branch","subject","group_name","decision_type","content_hash")}
 rec["source_fingerprint"]=hashlib.sha256(json.dumps(fingerprint_fields,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
 return rec

def save(rec):
 c=connect(); keys=[k for k in rec if k != 'legal_references']
 protected={"source_url","verification_status","authenticity_status","legal_status","binding_effect","legal_basis","verified_at","reviewed_fingerprint"}
 assignments=[f"{k}=excluded.{k}" for k in keys if k not in protected and k!="source_fingerprint"]
 assignments.append("verification_status=CASE WHEN decisions.reviewed_fingerprint=excluded.source_fingerprint THEN decisions.verification_status ELSE 'unverified' END")
 for col,default in (("authenticity_status","unverified"),("legal_status","unknown"),("binding_effect","unknown"),("legal_basis",""),("verified_at","NULL")):
  assignments.append(f"{col}=CASE WHEN decisions.reviewed_fingerprint=excluded.source_fingerprint THEN decisions.{col} ELSE '{default}' END" if default!="NULL" else f"{col}=CASE WHEN decisions.reviewed_fingerprint=excluded.source_fingerprint THEN decisions.{col} ELSE NULL END")
 assignments.append("reviewed_fingerprint=CASE WHEN decisions.reviewed_fingerprint=excluded.source_fingerprint THEN decisions.reviewed_fingerprint ELSE NULL END")
 assignments.append("source_fingerprint=excluded.source_fingerprint")
 assignments.append("updated_at=CURRENT_TIMESTAMP")
 sql=f"INSERT INTO decisions ({','.join(keys)}) VALUES ({','.join('?' for _ in keys)}) ON CONFLICT(source_url) DO UPDATE SET "+",".join(assignments)
 c.execute(sql,[rec[k] for k in keys])
 c.commit()
 row=c.execute("SELECT id FROM decisions WHERE source_url=?",(rec["source_url"],)).fetchone()
 decision_id=row["id"]
 c.execute("DELETE FROM decision_references WHERE decision_id=?",(decision_id,))
 for ref in rec.get("legal_references",[]):
  c.execute("INSERT OR IGNORE INTO decision_references (decision_id,reference_type,reference_number,reference_suffix,law_name,canonical_law_title,law_match_status,law_match_method,law_source_status,law_catalog_version,citation_text,context) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
   (decision_id,ref["reference_type"],ref["reference_number"],ref["reference_suffix"],ref["law_name"],ref["canonical_law_title"],ref["law_match_status"],ref["law_match_method"],ref["law_source_status"],ref["law_catalog_version"],ref["citation_text"],ref["context"]))
 c.commit()
 c.close(); return decision_id

def ingest_url(url):
 parsed=urlparse(url)
 if (parsed.scheme != "https" or parsed.hostname not in ALLOWED_SOURCE_HOSTS
     or parsed.port not in (None, 443) or parsed.username or parsed.password
     or not re.fullmatch(r"/Judge/(?:Text|PrintText)/\d+", parsed.path)):
  raise ValueError("فقط نشانی HTTPS رأی با شناسه عددی در مسیر عمومی سامانه ara.jri.ac.ir مجاز است.")
 r=requests.get(url,headers={"User-Agent":USER_AGENT},timeout=REQUEST_TIMEOUT,allow_redirects=False)
 if 300 <= r.status_code < 400:
  raise ValueError("تغییرمسیر صفحه دنبال نشد؛ نشانی نهایی باید جداگانه از نظر دامنه مجاز بررسی شود.")
 r.raise_for_status()
 r.encoding=r.apparent_encoding or r.encoding
 rec=parse_decision(r.text,url)
 if len(rec["full_text"])<250: raise ValueError("متن استخراج‌شده کوتاه است؛ صفحه کامل دریافت نشده یا دسترسی محدود است.")
 return save(rec),rec

def ingest_html(html,url):
 rec=parse_decision(html,url)
 if len(rec["full_text"])<1:
  raise ValueError("متن استخراج‌شده خالی است.")
 return save(rec)
