"""Conservative public-page synchronizer for ara.jri.ac.ir.
Only follows public Judge/Text/<numeric-id> links found on the site's public index.
It does not bypass login, CAPTCHA, access controls, or hidden endpoints.
"""
import argparse
import re
import time
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse
import requests
from bs4 import BeautifulSoup
from .config import USER_AGENT, REQUEST_TIMEOUT
from .db import connect
from .ingest import ingest_url

BASE = "https://ara.jri.ac.ir"
INDEX = BASE + "/Judge/Index"


def record_run(status, discovered=0, ingested=0, errors=0, note=""):
    c = connect()
    c.execute("""CREATE TABLE IF NOT EXISTS sync_runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT, started_at TEXT NOT NULL, finished_at TEXT NOT NULL,
        status TEXT NOT NULL, discovered INTEGER NOT NULL, ingested INTEGER NOT NULL,
        errors INTEGER NOT NULL, note TEXT)""")
    now = datetime.now(timezone.utc).isoformat()
    c.execute("INSERT INTO sync_runs(started_at,finished_at,status,discovered,ingested,errors,note) VALUES(?,?,?,?,?,?,?)",
              (now, now, status, discovered, ingested, errors, note[:1000]))
    c.commit(); c.close()


def public_decision_links(html, current_url):
    soup = BeautifulSoup(html, "html.parser")
    found = set()
    for a in soup.select("a[href]"):
        href = urljoin(current_url, a.get("href", ""))
        p = urlparse(href)
        if p.netloc == "ara.jri.ac.ir" and re.fullmatch(r"/Judge/(?:Text|PrintText)/\d+", p.path):
            found.add(href.split("#", 1)[0])
    return found


def collect_index(session, max_pages=3, query=""):
    queue = [INDEX]
    seen_pages, decisions = set(), set()
    while queue and len(seen_pages) < max_pages:
        url = queue.pop(0)
        if url in seen_pages:
            continue
        seen_pages.add(url)
        r = session.get(url, timeout=REQUEST_TIMEOUT)
        r.raise_for_status()
        r.encoding = r.apparent_encoding or r.encoding
        decisions.update(public_decision_links(r.text, url))
        soup = BeautifulSoup(r.text, "html.parser")
        # The site currently exposes a POST search form. Submit only the ordinary
        # public search form; do not guess undocumented API endpoints.
        if query and url == INDEX:
            form = soup.find("form", id="frmSearch")
            if form:
                data = {}
                for el in form.select("input[name], select[name]"):
                    name = el.get("name")
                    if not name:
                        continue
                    if el.name == "input":
                        typ = (el.get("type") or "text").lower()
                        if typ in ("checkbox", "radio"):
                            if el.has_attr("checked"):
                                data[name] = el.get("value", "on")
                            continue
                        value = el.get("value", "")
                        # ASP.NET-style checkbox helpers often append a hidden
                        # false value after the checked box; do not overwrite true.
                        if typ == "hidden" and name in data:
                            continue
                        data[name] = value
                    elif el.name == "select" and el.has_attr("multiple"):
                        continue
                    else:
                        opt = el.find("option", selected=True) or el.find("option")
                        data[name] = opt.get("value", "") if opt else ""
                data["Title"] = query
                data["IsTitleSearch"] = "true"
                action = urljoin(url, form.get("action") or url)
                pr = session.post(action, data=data, timeout=REQUEST_TIMEOUT)
                pr.raise_for_status()
                pr.encoding = pr.apparent_encoding or pr.encoding
                decisions.update(public_decision_links(pr.text, action))
                # Follow only explicit numeric page links, if present in returned HTML.
                for a in BeautifulSoup(pr.text, "html.parser").select("a[href]"):
                    href = urljoin(action, a.get("href", ""))
                    if urlparse(href).netloc == "ara.jri.ac.ir" and "/Judge/Index" in urlparse(href).path and ("page=" in href.lower() or "pageindex=" in href.lower()):
                        if href not in seen_pages:
                            queue.append(href)
        # Explicit page links from an index response only; no guessed pagination.
        for a in soup.select("a[href]"):
            href = urljoin(url, a.get("href", ""))
            if urlparse(href).netloc == "ara.jri.ac.ir" and "/Judge/Index" in urlparse(href).path and ("page=" in href.lower() or "pageindex=" in href.lower()):
                if href not in seen_pages:
                    queue.append(href)
    return sorted(decisions)


def sync(max_items=30, delay=1.5, query="", max_pages=3):
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "fa,en;q=0.8"})
    try:
        links = collect_index(session, max_pages=max_pages, query=query)
    except Exception as exc:
        record_run("failed", 0, 0, 1, f"index retrieval failed: {type(exc).__name__}: {exc}")
        raise
    c = connect()
    known = {x[0] for x in c.execute("SELECT source_url FROM decisions")}
    c.close()
    todo = [u for u in links if u not in known][:max_items]
    ingested = errors = 0
    for url in todo:
        try:
            ingest_url(url)
            ingested += 1
        except Exception as exc:
            errors += 1
            print(f"ERROR {url}: {exc}")
        time.sleep(max(0.5, delay))
    status = "success" if errors == 0 else ("partial" if ingested else "failed")
    record_run(status, len(links), ingested, errors, f"query={query!r}; max_pages={max_pages}; only public index links")
    return {"discovered": len(links), "new_candidates": len(todo), "ingested": ingested, "errors": errors, "status": status}

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--max-items", type=int, default=30)
    p.add_argument("--max-pages", type=int, default=3)
    p.add_argument("--delay", type=float, default=1.5)
    p.add_argument("--query", default="")
    a = p.parse_args()
    print(sync(a.max_items, a.delay, a.query, a.max_pages))
