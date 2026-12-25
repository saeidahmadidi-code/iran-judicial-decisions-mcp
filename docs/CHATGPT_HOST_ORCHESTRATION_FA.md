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
- برای سازگاری با Auth0 RBAC، مجوزها از claim استاندارد scope/scp و نیز آرایه permissions خوانده می‌شوند.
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


## پیکربندی مشخص Auth0 (مسیر پیشنهادی)

بررسی مستندات رسمی Auth0 و OpenAI نشان می‌دهد Auth0 اکنون از Resource Parameter Compatibility Profile پشتیبانی می‌کند و قابلیت CIMD با ثبت پویا را در وضعیت Early Access عرضه کرده است. بنابراین مسیر فنی قابل استفاده است، اما فعال‌سازی CIMD پویا ممکن است به دسترسی Early Access در tenant نیاز داشته باشد. <https://auth0.com/changelog?version=v202447>

### ۱. ایجاد Tenant و آماده‌سازی اتصال

- یک tenant در Auth0 ایجاد کنید و دامنه دقیق tenant را نگه دارید؛ برای نمونه فقط شکل دامنه است و نباید عیناً استفاده شود: `your-tenant.region.auth0.com`.
- در Dashboard به Settings → Advanced بروید.
- گزینه **Resource Parameter Compatibility Profile** را روی **Compatibility** قرار دهید.
- گزینه **Include Issuer in Authorization Responses** را فعال کنید.
- برای CIMD، گزینه **Client ID Metadata Document Registration** و سپس **Dynamic CIMD Registration** را فعال کنید؛ گزینه دوم به اول وابسته است و طبق مستند Auth0 در حال حاضر Early Access است.
- اگر tenant دارای Rules قدیمی است، پیش از استفاده از CIMD باید آن‌ها به Actions منتقل شوند؛ Auth0 اعلام کرده CIMD با Rules فعال سازگار نیست.
- اتصال ورود مورد استفاده باید برای third-party applications در سطح domain فعال باشد.

منابع: https://auth0.com/docs/quickstart/mcp/mcp-sdk-python و https://auth0.com/blog/registering-mcp-clients-with-cimd-in-auth0/

### ۲. ساخت API مخصوص این MCP

در Auth0 یک API اختصاصی بسازید و Identifier آن را دقیقاً برابر URL عمومی MCP قرار دهید؛ نمونه نهایی پس از استقرار به شکل `https://<public-host>/mcp` خواهد بود. این مقدار باید با `MCP_OAUTH_RESOURCE_URL` یکسان باشد و به‌عنوان `MCP_OAUTH_AUDIENCE` نیز تنظیم شود.

در Permissions یک مجوز با نام `mcp:access` تعریف کنید. در صورت فعال بودن RBAC، مجوز را از طریق Role/Permission به کاربر آزمایشی بدهید. کد این پروژه علاوه بر `scope`، آرایه `permissions` را نیز برای سازگاری با access tokenهای Auth0 بررسی می‌کند.

### ۳. مقادیر محیط اجرا

پس از ساخت API، مقدارهای زیر را از tenant واقعی دریافت کنید؛ هیچ مقدار فرضی را در محیط عملیاتی وارد نکنید:

| متغیر | مقدار مورد انتظار |
|---|---|
| `MCP_OAUTH_ISSUER_URL` | issuer دقیق از OpenID Discovery؛ معمولاً دامنه tenant با slash پایانی |
| `MCP_OAUTH_AUDIENCE` | API Identifier اختصاصی که در Auth0 ساخته‌اید |
| `MCP_OAUTH_JWKS_URL` | مقدار `jwks_uri` در سند `/.well-known/openid-configuration` |
| `MCP_OAUTH_RESOURCE_URL` | URL عمومی دقیق MCP؛ باید با API Identifier برابر باشد |
| `MCP_OAUTH_REQUIRED_SCOPES` | `mcp:access` |

سند Discovery را در این مسیر بررسی کنید: `https://<tenant-domain>/.well-known/openid-configuration`. مقدار `issuer` و `jwks_uri` را عیناً بردارید. پیش از اتصال باید در metadata این موارد نیز قابل احراز باشند: `code_challenge_methods_supported` شامل `S256`، پشتیبانی از روش کلاینت `none` برای public client، و `authorization_response_iss_parameter_supported: true`.

### ۴. ثبت کلاینت ChatGPT در Auth0

روش ترجیحی، CIMD است. ChatGPT در فرایند ساخت اتصال، سند Client ID Metadata خودش را ارائه می‌کند؛ نشانی دقیق آن را از مستندات/صفحه مدیریت اتصال همان سرور بردارید و URL را حدس نزنید. اگر ثبت پویای CIMD در tenant فعال و در دسترس نبود، از مسیر دستی Auth0 برای Import from URL استفاده کنید و همان URL رسمی ارائه‌شده توسط ChatGPT را وارد کنید. در هیچ‌یک از این مراحل client secret مشترک را داخل سند CIMD قرار ندهید.

در Auth0 برای اتصال third-party، API grant و اتصال login در سطح domain باید درست تنظیم شده باشند. صرف ایجاد tenant یا API، مجوز ورود به کاربران را به‌طور خودکار نمی‌دهد.

### ۵. محدودیت‌های عملیاتی این پروژه

- Auth0 tenant و MCP server دو سرویس جدا هستند؛ دامنه tenant جایگزین HTTPS عمومی برای سرور MCP نیست.
- برای سرور، یک endpoint عمومی HTTPS لازم است. دامنه پیش‌فرض `workers.dev` در صورت استقرار موفق Cloudflare می‌تواند نامزد باشد؛ تا زمان استقرار و آزمون، URL واقعی نداریم.
- حساب ChatGPT Free فعلی شما همچنان امکان افزودن custom MCP connector را ندارد؛ OAuth این محدودیت پلن را تغییر نمی‌دهد.
- این مسیر به API پولی مدل زبانی نیاز ندارد. قابلیت‌های پایه Auth0 را می‌توان در tenant رایگان ارزیابی کرد؛ اما دسترسی CIMD dynamic در Early Access است و شرایط/دسترسی tenant باید بررسی شود.
- هیچ tenant، کلید، دامنه یا مجوزی به نمایندگی از کاربر ساخته نشده است؛ برای آن ورود به حساب Auth0 و تأیید مالک حساب لازم است.

## گردش‌کار تحلیل دوگذر

پس از اتصال میزبان سازگار با MCP، ترتیب ابزارها همان است: شروع جلسه، تحلیل اولیه، بازبینی خصمانه در فراخوانی جداگانه، پاسخ به یافته‌ها، تکمیل و کنترل stale بودن جلسه. سرور خودش مدل زبانی را فراخوانی نمی‌کند و گزارش را بدون بازبینی انسانی final نمی‌کند.
