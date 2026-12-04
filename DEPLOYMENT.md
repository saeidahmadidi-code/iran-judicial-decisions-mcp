# راهنمای استقرار نسخه ۰.۲

## پیش‌نیازها
- Docker Engine و Docker Compose
- یک دامنه یا زیردامنه
- HTTPS از طریق reverse proxy (مانند Caddy یا Nginx)
- دیسک پایدار برای volume بانک

## اجرای سرویس‌ها

```bash
cp .env.example .env
docker compose up -d --build
docker compose ps
docker compose logs -f api mcp sync
```

API روی 8000 و MCP روی 3001 در شبکه میزبان publish می‌شوند. در استقرار عمومی، این پورت‌ها را مستقیماً بدون TLS منتشر نکنید؛ reverse proxy باید HTTPS را terminate کند.

## نمونه Caddyfile

```caddy
api.example.com {
    reverse_proxy 127.0.0.1:8000
}

mcp.example.com {
    reverse_proxy 127.0.0.1:3001
}
```

سپس نشانی MCP برابر `https://mcp.example.com/mcp` خواهد بود. دامنه نمونه است و باید با دامنه واقعی جایگزین شود.

## پایش
- `GET https://api.example.com/health`
- `GET https://api.example.com/stats`
- `docker compose logs -f sync`
- نسخه پشتیبان روزانه از volume `decision_data` تهیه کنید.

## سیاست همگام‌سازی
مقادیر پیش‌فرض عمداً محافظه‌کارانه‌اند: روزانه، حداکثر ۳۰ رأی، حداکثر ۳ صفحه فهرست، با فاصله ۱.۵ ثانیه. فقط پس از بررسی شرایط استفاده و مشاهده پاسخ پایدار سامانه، سقف را افزایش دهید. اگر سامانه خطای 403/429 یا CAPTCHA برگرداند، همگام‌سازی را متوقف کنید و از تلاش برای دور زدن محدودیت خودداری کنید.

## اتصال ChatGPT
پس از استقرار HTTPS، آدرس `https://mcp.example.com/mcp` را در بخش اتصال MCP سفارشیِ محیطی که این قابلیت را پشتیبانی می‌کند ثبت کنید. دسترسی مستقیم از حساب Free تضمین‌شده نیست. برای حسابی که امکان اتصال MCP سفارشی ندارد، API همچنان مستقل و قابل استفاده از ابزارهای دیگر باقی می‌ماند.

## پشتیبان‌گیری و بازیابی

```bash
docker compose stop api mcp sync
docker run --rm -v iran_judicial_decisions_mcp_decision_data:/data -v "$PWD":/backup alpine tar czf /backup/decisions-backup.tgz -C /data .
docker compose start api mcp sync
```

نام volume ممکن است با نام پروژه Docker Compose prefix بگیرد؛ آن را با `docker volume ls` بررسی کنید.
