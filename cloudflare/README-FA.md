# نسخه آزمایشی Cloudflare — بانک آرای قضایی ایران

این پوشه یک استقرار جدا از نسخه Docker/SQLite اصلی است. فایل‌های اصلی مخزن تغییر نمی‌کنند.

## آنچه در این مرحله فراهم شده
- Python Worker با FastAPI و ASGI رسمی Cloudflare
- اتصال D1 از طریق binding با نام `DB`
- مسیرهای `/`, `/health`, `/stats`, `/decisions`, `/decisions/{id}`
- ورود HTML فقط از دامنه `ara.jri.ac.ir` با کلید محرمانه `INGEST_API_KEY`
- وضعیت هر رأی به‌صورت پیش‌فرض `unverified`

## محدودیت مهم
این بسته هنوز MCP endpoint و همگام‌ساز زمان‌بندی‌شده را پیاده‌سازی نکرده و پیش از انتشار عمومی باید در محیط Cloudflare آزمایش شود. جست‌وجوی فعلی با `LIKE` انجام می‌شود؛ برای بانک بزرگ باید راهکار نمایه‌سازی متن و جست‌وجوی فارسی جداگانه ارزیابی شود. این نسخه را نباید بانک کامل یا آماده استناد قضایی تلقی کرد.

## استقرار
1. در Cloudflare یک D1 database با نام `iran-judicial-decisions` بسازید.
2. مقدار `database_id` را در `wrangler.jsonc` جایگزین کنید.
3. محتوای `schema.sql` را در D1 Console اجرا کنید.
4. در پوشه `cloudflare` دستور `uv run pywrangler dev` برای آزمایش محلی و سپس `npx wrangler deploy` برای انتشار اجرا می‌شود.
5. مقدار محرمانه را با `npx wrangler secret put INGEST_API_KEY` ثبت کنید؛ کلید را در فایل یا چت قرار ندهید.

## مستندات رسمی
- https://developers.cloudflare.com/workers/languages/python/packages/fastapi/
- https://developers.cloudflare.com/d1/examples/query-d1-from-python-workers/
- https://developers.cloudflare.com/d1/worker-api/
