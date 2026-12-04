import os, time, traceback
from .sync import sync

interval = max(6, int(os.getenv("SYNC_INTERVAL_HOURS", "24"))) * 3600
while True:
    try:
        print("scheduled sync:", sync(
            max_items=int(os.getenv("SYNC_MAX_ITEMS", "30")),
            max_pages=int(os.getenv("SYNC_MAX_PAGES", "3")),
            delay=float(os.getenv("SYNC_DELAY_SECONDS", "1.5")),
            query=os.getenv("SYNC_QUERY", ""),
        ), flush=True)
    except Exception:
        traceback.print_exc()
    time.sleep(interval)
