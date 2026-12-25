# نسخه آزمایشی Cloudflare — بانک آرای قضایی ایران

این پوشه یک استقرار جدا از نسخه Docker/SQLite اصلی است. فایل‌های اصلی مخزن تغییر نمی‌کنند.

## آنچه در این مرحله فراهم شده
- Python Worker با FastAPI و ASGI رسمی Cloudflare
- اتصال D1 از طریق binding با نام `DB`
- مسیرهای REST شامل `/`, `/health`, `/stats`, `/decisions`, `/decisions/{id}`
- endpoint اولیه MCP با روش POST در مسیر `/mcp` و سه ابزار `search_decisions`، `get_decision` و `get_stats`
- ورود HTML فقط از دامنه `ara.jri.ac.ir` با کلید محرمانه `INGEST_API_KEY`
- وضعیت هر رأی به‌صورت پیش‌فرض `unverified`

## محدودیت مهم
endpoint اولیه MCP به‌صورت stateless و با پاسخ JSON پیاده‌سازی شده است؛ هنوز در محیط Cloudflare آزمایش و با ChatGPT متصل نشده است. همگام‌ساز زمان‌بندی‌شده نیز پیاده‌سازی نشده است. جست‌وجوی فعلی با `LIKE` انجام می‌شود؛ برای بانک بزرگ باید راهکار نمایه‌سازی متن و جست‌وجوی فارسی جداگانه ارزیابی شود. این نسخه را نباید بانک کامل یا آماده استناد قضایی تلقی کرد.

## استقرار
1. در Cloudflare یک D1 database با نام `iran-judicial-decisions` بسازید.
2. مقدار `database_id` را در `wrangler.jsonc` جایگزین کنید.
3. محتوای `schema.sql` را در D1 Console اجرا کنید.
4. در پوشه `cloudflare` دستور `uv run pywrangler dev` برای آزمایش محلی و سپس `npx wrangler deploy` برای انتشار اجرا می‌شود.
5. مقدار محرمانه را با `npx wrangler secret put INGEST_API_KEY` ثبت کنید؛ کلید را در فایل یا چت قرار ندهید.
6. از پوشه `cloudflare` با `npx wrangler deploy` منتشر کنید؛ سپس `/health` و درخواست‌های MCP به `/mcp` را آزمایش کنید.

## مستندات رسمی
- https://developers.cloudflare.com/workers/languages/python/packages/fastapi/
- https://developers.cloudflare.com/d1/examples/query-d1-from-python-workers/
- https://developers.cloudflare.com/d1/worker-api/

## آزمون دستی MCP پس از استقرار

درخواست `initialize` باید نسخه پروتکل و قابلیت tools را برگرداند:

```json
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"test-client","version":"1.0"}}}
```

برای مشاهده ابزارها، درخواست `tools/list` و برای اجرا، `tools/call` با نام یکی از سه ابزار ارسال می‌شود. این endpoint هنوز آزمون یکپارچه یا تأیید سازگاری با کلاینت ChatGPT را نگذرانده است.
