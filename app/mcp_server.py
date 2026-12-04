import os
from mcp.server.fastmcp import FastMCP
from .db import connect

mcp = FastMCP(
    "Iran Judicial Decisions",
    instructions=(
        "پایگاه محلی آرای قضایی ایران. در استناد حقوقی، نوع رأی را تفکیک کن: رأی وحدت رویه، رأی هیأت عمومی، رأی ایجاد رویه و رأی عادی. "
        "رأی عادی الزام‌آور عام نیست. همیشه شماره، تاریخ، مرجع، متن کامل، منبع و وضعیت را بررسی کن؛ داده‌های ناقص را قطعی تلقی نکن."
    ),
    stateless_http=True,
    json_response=True,
)

@mcp.tool()
def search_decisions(query: str = "", decision_type: str = "", authority: str = "", group_name: str = "", limit: int = 10) -> dict:
    """جست‌وجوی متن و فراداده آرای ذخیره‌شده؛ نوع رأی و مرجع صدور قابل فیلتر است."""
    c = connect()
    try:
        where, args = [], []
        if query.strip():
            terms = " AND ".join('"' + x.replace('"', '') + '"' for x in query.split())
            where.append("decisions_fts MATCH ?")
            args.append(terms)
        for col, val in (("decision_type", decision_type), ("authority", authority), ("group_name", group_name)):
            if val:
                where.append(f"d.{col}=?")
                args.append(val)
        sql = "SELECT d.id,d.title,d.decision_number,d.decision_date,d.authority,d.branch,d.subject,d.decision_type,d.verification_status,d.source_url FROM decisions d"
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
def get_decision(decision_id: int) -> dict:
    """دریافت متن کامل و فراداده یک رأی ذخیره‌شده."""
    c = connect()
    try:
        row = c.execute("SELECT * FROM decisions WHERE id=?", (decision_id,)).fetchone()
        return dict(row) if row else {"error": "not found"}
    finally:
        c.close()

@mcp.tool()
def get_stats() -> dict:
    """آمار بانک، دسته‌بندی نوع رأی و آخرین زمان همگام‌سازی."""
    c = connect()
    try:
        total = c.execute("SELECT COUNT(*) FROM decisions").fetchone()[0]
        types = [dict(x) for x in c.execute("SELECT decision_type,COUNT(*) count FROM decisions GROUP BY decision_type")]
        last = c.execute("SELECT MAX(finished_at) FROM sync_runs WHERE status='success'").fetchone()[0] if c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='sync_runs'").fetchone() else None
        return {"total": total, "types": types, "last_successful_sync": last}
    finally:
        c.close()

if __name__ == "__main__":
    transport = os.getenv("MCP_TRANSPORT", "stdio")
    if transport == "streamable-http":
        mcp.run(transport="streamable-http", host=os.getenv("MCP_HOST", "0.0.0.0"), port=int(os.getenv("MCP_PORT", "3001")))
    else:
        mcp.run(transport="stdio")
