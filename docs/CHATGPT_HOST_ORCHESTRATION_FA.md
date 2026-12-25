# اتصال OAuth 2.1 هماهنگ‌کننده حقوقی به ChatGPT

## معماری احراز هویت

MCP server اکنون به‌عنوان OAuth 2.1 Resource Server پیکربندی می‌شود؛ خود این سرویس کاربر را وارد حساب نمی‌کند و access token صادر نمی‌کند. یک Authorization Server / Identity Provider مستقل باید کاربر را احراز هویت کند و access token امضاشده صادر نماید.

- Authorization Server: ورود کاربر، رضایت، صدور و تمدید token.
- MCP Resource Server: اعتبارسنجی امضای token، issuer، audience، انقضا و scope.
- ChatGPT: کشف metadata، اجرای Authorization Code + PKCE و ارسال Bearer access token.

منابع فنی:
- https://py.sdk.modelcontextprotocol.io/run/authorization/
- https://github.com/modelcontextprotocol/python-sdk/blob/v1.30.0/src/mcp/server/auth/provider.py
- https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt

## پیاده‌سازی انجام‌شده

- حذف middleware مبتنی بر کلید ثابت MCP_API_KEY از مسیر MCP HTTP.
- استفاده از TokenVerifier و AuthSettings داخلی MCP Python SDK.
- اعتبارسنجی JWT با الگوریتم محدود RS256 و کلید عمومی دریافت‌شده از JWKS.
- کنترل iss، aud، exp، kid، scopeهای الزامی و اتصال توکن به resource؛ توکن منقضی، با audience نادرست، resource نامنطبق یا scope ناکافی رد می‌شود.
- کش JWKS، timeout شبکه و عدم دنبال‌کردن redirect.
- فعال‌سازی Protected Resource Metadata در مسیر استاندارد SDK.
- حفظ transport محلی stdio بدون نیاز به OAuth.
- راه‌اندازی Streamable HTTP بدون تنظیم کامل OAuth متوقف می‌شود؛ fail-closed.

## متغیرهای محیطی لازم

این مقادیر فقط در secret/environment settings میزبان ثبت شوند و هرگز در Git یا پیام گفتگو قرار نگیرند:

| متغیر | کاربرد |
|---|---|
| MCP_OAUTH_ISSUER_URL | issuer دقیق Authorization Server؛ باید با claim iss توکن یکسان باشد |
| MCP_OAUTH_AUDIENCE | audience مورد انتظار در access token |
| MCP_OAUTH_JWKS_URL | نشانی HTTPS مجموعه کلیدهای عمومی امضای issuer |
| MCP_OAUTH_RESOURCE_URL | نشانی عمومی دقیق endpoint، مانند https://host.example/mcp |
| MCP_OAUTH_REQUIRED_SCOPES | scopeهای لازم با فاصله؛ پیش‌فرض mcp:access |

مقادیر issuer، audience و JWKS باید از مستندات رسمی همان Identity Provider اخذ شوند؛ مقدار نمونه یا حدسی را در محیط عملیاتی وارد نکنید. Audience باید دقیقاً با claim توکن صادرشده مطابقت داشته باشد. علاوه بر آن، توکن باید مقدار Resource URL را در claim مربوط به aud یا resource منعکس کند؛ در غیر این صورت رد می‌شود. این شرط برای جلوگیری از پذیرش توکنی است که برای سرویس دیگری صادر شده است. Resource URL باید همان URL عمومی باشد که ChatGPT به آن متصل می‌شود.

## شرایط انتخاب Identity Provider

برای اتصال ChatGPT، ارائه‌دهنده هویت باید دست‌کم این قابلیت‌ها را داشته باشد:

1. OAuth 2.1 Authorization Code با PKCE (S256).
2. metadata استاندارد Authorization Server و endpointهای مجاز.
3. ثبت پویا یا روش ثبت client مورد قبول ChatGPT.
4. صدور JWT access token با امضای RS256 و انتشار JWKS؛ توکن باید پارامتر resource ارسالی از ChatGPT را در aud یا resource منعکس کند.
5. امکان تعیین audience و scope اختصاصی برای این MCP.
6. پشتیبانی از issuer identification و بازگرداندن پارامتر iss در پاسخ‌های موفق و خطای authorization؛ در metadata نیز S256 باید اعلام شود.
7. صدور refresh token و پشتیبانی از offline_access برای حفظ اتصال پس از انقضای access token.

صرف پشتیبانی از ورود با Google یا صدور ID token کافی نیست؛ باید access token قابل اعتبارسنجی برای audience این resource server صادر شود. ID token را نباید به‌جای access token پذیرفت.

## اجرای محلی و عملیاتی

- اجرای stdio همچنان بدون OAuth است.
- اجرای Streamable HTTP بدون چهار متغیر اصلی OAuth عمداً با خطا متوقف می‌شود.
- endpoint باید فقط از طریق HTTPS عمومی منتشر شود.
- پیش از استفاده واقعی باید جریان ورود ChatGPT، کشف metadata، صدور token، رد token نامعتبر و دسترسی scopeها end-to-end آزمایش شود. همچنین discovery باید refresh-token/offline_access را اعلام کند؛ در غیر این صورت پس از انقضای access token ممکن است اتصال نیازمند ورود مجدد شود.
- کد حاضر Authorization Server را پیاده‌سازی نمی‌کند و به‌تنهایی صفحه ورود یا صدور token ایجاد نمی‌کند؛ انتخاب و پیکربندی IdP مرحله بعدی است.
- این پیاده‌سازی API پولی مدل زبانی لازم ندارد؛ هزینه احتمالی فقط به سرویس میزبانی یا IdP انتخابی وابسته است.

## وضعیت حساب ChatGPT

اتصال سفارشی MCP در ChatGPT تابع شرایط پلن و فضای کاری OpenAI است. طبق راهنمای رسمی، این قابلیت برای Business و Enterprise/Edu عرضه شده و از اپ موبایل پشتیبانی نمی‌شود. بنابراین پیاده‌سازی OAuth، محدودیت حساب Free یا اپ Android را برطرف نمی‌کند؛ فقط سرور را از نظر پروتکل برای اتصال مجاز آماده می‌سازد.

## گردش‌کار تحلیل دوگذر

پس از اتصال میزبان سازگار با MCP، ترتیب ابزارها همان است: شروع جلسه، تحلیل اولیه، بازبینی خصمانه در فراخوانی جداگانه، پاسخ به یافته‌ها، تکمیل و کنترل stale بودن جلسه. سرور خودش مدل زبانی را فراخوانی نمی‌کند و گزارش را بدون بازبینی انسانی final نمی‌کند.
