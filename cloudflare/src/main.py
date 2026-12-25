import hashlib, hmac, re
from datetime import datetime, timezone
from urllib.parse import urlparse
from bs4 import BeautifulSoup
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, HttpUrl
from workers import asgi

app = FastAPI(title="Iran Judicial Decisions API", version="0.1.0-cloudflare",
              description="بانک پژوهشی آرای قضایی ایران؛ داده‌ها تا زمان بازبینی مستقل تأییدنشده‌اند.")

def db_for(request: Request):
    return request.scope["env"].DB

async def rows(statement):
    result = await statement.run()
    values = getattr(result, "results", None)
    if values is None and isinstance(result, dict):
        values = result.get("results", [])
    return [dict(item) for item in (values or [])]

def clean(value):
    return re.sub(r"\s+", " ", value or "").strip()

def classify(text, authority=""):
    value = (text + " " + authority).replace("ي", "ی").replace("ك", "ک")
    if "وحدت رویه" in value and "دیوان عدالت" in value: return "unified_administrative"
    if "وحدت رویه" in value and "دیوان عالی" in value: return "unified_supreme"
    if "هیأت عمومی دیوان عدالت اداری" in value or "هیات عمومی دیوان عدالت اداری" in value: return "administrative_general"
    if "ایجاد رویه" in value: return "precedent"
    if "رأی دادگاه" in value or "رای دادگاه" in value: return "ordinary"
    return "unknown"

def parse_decision(html, url):
    soup = BeautifulSoup(html, "html.parser")
    for node in soup(["script", "style", "noscript"]): node.decompose()
    visible = clean(soup.get_text(" ", strip=True))
    main = soup.find("main") or soup.find(id=re.compile("Review|titr1", re.I)) or soup.body
    full = clean(main.get_text(" ", strip=True) if main else visible)
    def pick(pattern):
        m = re.search(pattern, visible, re.I)
        return clean(m.group(1)) if m else ""
    authority = next((x for x in [
        "هیأت عمومی وحدت رویه دیوان عالی کشور", "هیأت عمومی دیوان عدالت اداری",
        "شعبه دیوان عالی کشور", "شعبه تجدیدنظر دیوان عدالت اداری",
        "شعبه بدوی دیوان عدالت اداری", "دادگاه تجدیدنظر استان", "دادگاه بدوی"
    ] if x in visible), "")
    return {
        "source_url": url, "source_site": urlparse(url).netloc,
        "source_record_id": url.rstrip("/").split("/")[-1],
        "title": clean(soup.title.get_text()) if soup.title else "",
        "decision_number": pick(r"(?:شماره دادنامه|شماره)\s*[:：]?\s*([0-9۰-۹]{5,})"),
        "case_number": pick(r"پرونده\s*[:：]?\s*([0-9۰-۹]{5,})"),
        "decision_date": pick(r"تاریخ\s*[:：]?\s*([0-9۰-۹]{4}/[0-9۰-۹]{1,2}/[0-9۰-۹]{1,2})"),
        "authority": authority,
        "branch": pick(r"شعبه\s*[:：]?\s*([^،؛]{3,100})"),
        "judge": pick(r"قاضی\s*[:：]?\s*([^،؛]{2,80})"),
        "subject": pick(r"موضوع\s*[:：]?\s*([^،؛]{3,200})"),
        "group_name": "کیفری" if "کیفری" in visible[:2500] else ("اداری" if "اداری" in visible[:2500] else "حقوقی"),
        "decision_type": classify(visible, authority), "legal_citations": "", "keywords": "",
        "full_text": full, "content_hash": hashlib.sha256(full.encode()).hexdigest(),
        "retrieved_at": datetime.now(timezone.utc).isoformat()
    }

class HTMLIn(BaseModel):
    url: HttpUrl
    html: str

async def require_ingest_key(request: Request, x_api_key: str | None = Header(default=None)):
    expected = getattr(request.scope["env"], "INGEST_API_KEY", None)
    if not expected: raise HTTPException(503, "کلید INGEST_API_KEY در تنظیمات Worker تعریف نشده است.")
    if not x_api_key or not hmac.compare_digest(x_api_key, expected):
        raise HTTPException(401, "کلید API نامعتبر است.")

@app.get("/")
async def root():
    return {"service": "Iran Judicial Decisions API", "status": "ready", "database": "D1"}

@app.get("/health")
async def health(request: Request):
    try:
        result = await db_for(request).prepare("SELECT 1 AS ok").first()
        ok = result.get("ok") == 1 if isinstance(result, dict) else getattr(result, "ok", None) == 1
        return {"status": "ok" if ok else "error", "database": "D1"}
    except Exception as exc:
        raise HTTPException(503, "اتصال به پایگاه D1 برقرار نشد.") from exc

@app.get("/stats")
async def stats(request: Request):
    db = db_for(request)
    total = await db.prepare("SELECT COUNT(*) AS n FROM decisions").first()
    types = await rows(db.prepare("SELECT decision_type, COUNT(*) AS count FROM decisions GROUP BY decision_type ORDER BY count DESC"))
    last = await db.prepare("SELECT MAX(finished_at) AS last_successful_sync FROM sync_runs WHERE status='success'").first()
    n = total.get("n", 0) if isinstance(total, dict) else getattr(total, "n", 0)
    last_value = last.get("last_successful_sync") if isinstance(last, dict) else getattr(last, "last_successful_sync", None)
    return {"total": n, "by_type": types, "last_successful_sync": last_value}

@app.get("/decisions")
async def search_decisions(request: Request, q: str = "", decision_type: str = "",
                           authority: str = "", group_name: str = "",
                           limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0)):
    db = db_for(request)
    sql = """SELECT id,title,decision_number,decision_date,authority,branch,subject,
             decision_type,verification_status,source_url FROM decisions WHERE 1=1"""
    params = []
    if q.strip():
        for token in q.split()[:12]:
            sql += " AND (full_text LIKE ? OR title LIKE ? OR decision_number LIKE ? OR subject LIKE ?)"
            pattern = "%" + token + "%"
            params.extend([pattern] * 4)
    for col, val in (("decision_type", decision_type), ("authority", authority), ("group_name", group_name)):
        if val:
            sql += f" AND {col}=?"
            params.append(val)
    sql += " ORDER BY COALESCE(decision_date,'') DESC,id DESC LIMIT ? OFFSET ?"
    params.extend([limit, offset])
    return {"items": await rows(db.prepare(sql).bind(*params)), "limit": limit, "offset": offset}

@app.get("/decisions/{decision_id}")
async def get_decision(decision_id: int, request: Request):
    result = await db_for(request).prepare("SELECT * FROM decisions WHERE id=?").bind(decision_id).first()
    if not result: raise HTTPException(404, "رأی یافت نشد")
    return dict(result) if not isinstance(result, dict) else result

@app.post("/ingest/html")
async def ingest_html(body: HTMLIn, request: Request, _: None = Depends(require_ingest_key)):
    url = str(body.url)
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname != "ara.jri.ac.ir":
        raise HTTPException(400, "فقط نشانی HTTPS سامانه ملی آرای قضایی پذیرفته می‌شود.")
    rec = parse_decision(body.html, url)
    if len(rec["full_text"]) < 250: raise HTTPException(400, "متن استخراج‌شده کوتاه است؛ رأی ذخیره نشد.")
    db = db_for(request)
    cols = list(rec)
    sql = (f"INSERT INTO decisions ({','.join(cols)}) VALUES ({','.join('?' for _ in cols)}) "
           f"ON CONFLICT(source_url) DO UPDATE SET " +
           ",".join(f"{c}=excluded.{c}" for c in cols if c != "source_url") +
           ",updated_at=CURRENT_TIMESTAMP")
    await db.prepare(sql).bind(*[rec[c] for c in cols]).run()
    return {"saved": True, "source_url": url, "decision_type": rec["decision_type"],
            "verification_status": "unverified"}


# Stateless MCP Streamable HTTP endpoint. Each JSON-RPC request is answered
# with application/json; no session state or external MCP package is required.
MCP_PROTOCOL_VERSION = "2025-03-26"

MCP_TOOLS = [
    {
        "name": "search_decisions",
        "description": "جست‌وجوی آرای ذخیره‌شده با عبارت و فیلتر نوع رأی، مرجع و حوزه. نتایج تأییدنشده را باید پیش از استناد بررسی کرد.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "q": {"type": "string", "description": "عبارت جست‌وجو"},
                "decision_type": {"type": "string", "description": "نوع رأی"},
                "authority": {"type": "string", "description": "مرجع صادرکننده"},
                "group_name": {"type": "string", "description": "حوزه: حقوقی، کیفری یا اداری"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 100},
                "offset": {"type": "integer", "minimum": 0}
            }
        }
    },
    {
        "name": "get_decision",
        "description": "دریافت متن کامل و فراداده یک رأی با شناسه داخلی بانک.",
        "inputSchema": {
            "type": "object",
            "properties": {"decision_id": {"type": "integer"}},
            "required": ["decision_id"]
        }
    },
    {
        "name": "get_stats",
        "description": "دریافت آمار تعداد و توزیع انواع آرای ذخیره‌شده.",
        "inputSchema": {"type": "object", "properties": {}}
    }
]

@app.post("/mcp")
async def mcp_endpoint(request: Request):
    try:
        message = await request.json()
    except Exception:
        return JSONResponse(
            {"jsonrpc": "2.0", "id": None,
             "error": {"code": -32700, "message": "Parse error"}},
            status_code=400
        )

    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or "method" not in message:
        return JSONResponse(
            {"jsonrpc": "2.0", "id": message.get("id") if isinstance(message, dict) else None,
             "error": {"code": -32600, "message": "Invalid Request"}},
            status_code=400
        )

    method = message["method"]
    request_id = message.get("id")

    # JSON-RPC notifications do not receive a response body.
    if request_id is None and method.startswith("notifications/"):
        return Response(status_code=202)

    if method == "initialize":
        result = {
            "protocolVersion": MCP_PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "iran-judicial-decisions", "version": "0.1.1"}
        }
        return JSONResponse({"jsonrpc": "2.0", "id": request_id, "result": result})

    if method == "ping":
        return JSONResponse({"jsonrpc": "2.0", "id": request_id, "result": {}})

    if method == "tools/list":
        return JSONResponse({
            "jsonrpc": "2.0", "id": request_id,
            "result": {"tools": MCP_TOOLS}
        })

    if method == "tools/call":
        params = message.get("params") or {}
        name = params.get("name")
        arguments = params.get("arguments") or {}
        try:
            if name == "search_decisions":
                data = await search_decisions(
                    request,
                    q=str(arguments.get("q", "")),
                    decision_type=str(arguments.get("decision_type", "")),
                    authority=str(arguments.get("authority", "")),
                    group_name=str(arguments.get("group_name", "")),
                    limit=max(1, min(int(arguments.get("limit", 20)), 100)),
                    offset=max(0, int(arguments.get("offset", 0)))
                )
            elif name == "get_decision":
                data = await get_decision(int(arguments["decision_id"]), request)
            elif name == "get_stats":
                data = await stats(request)
            else:
                return JSONResponse({
                    "jsonrpc": "2.0", "id": request_id,
                    "error": {"code": -32602, "message": "Unknown tool"}
                })
            import json
            return JSONResponse({
                "jsonrpc": "2.0", "id": request_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False, default=str)}],
                    "isError": False
                }
            })
        except HTTPException as exc:
            detail = str(exc.detail)
            return JSONResponse({
                "jsonrpc": "2.0", "id": request_id,
                "result": {"content": [{"type": "text", "text": detail}], "isError": True}
            })
        except Exception as exc:
            return JSONResponse({
                "jsonrpc": "2.0", "id": request_id,
                "result": {
                    "content": [{"type": "text", "text": "خطا در اجرای ابزار؛ ورودی و اتصال پایگاه داده را بررسی کنید."}],
                    "isError": True
                }
            })

    return JSONResponse({
        "jsonrpc": "2.0", "id": request_id,
        "error": {"code": -32601, "message": "Method not found"}
    })

Default = asgi.entrypoint(app)
