"""Shared helpers: paths, config, HTTP session, JSONL I/O, item schema, logging."""
import hashlib
import json
import logging
import os
import re
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path

import requests
import yaml
from dotenv import load_dotenv
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
CONFIG = TOOLS / "config"
TMP = ROOT / ".tmp"
RAW = TMP / "raw"
ANALYSIS = TMP / "analysis"
CHARTS = TMP / "charts"
DECK = TMP / "deck"

load_dotenv(ROOT / ".env")

USER_AGENT = "skill-trends-bot/1.0 (personal research; weekly run)"


def log(name):
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
        stream=sys.stderr,
    )
    return logging.getLogger(name)


def env(key, default=None):
    val = os.getenv(key, default)
    return val if val not in ("", None) else default


def load_yaml(name):
    with open(CONFIG / name) as f:
        return yaml.safe_load(f)


def run_date():
    """ISO date for the current run; override with RUN_DATE for backfills/tests."""
    return env("RUN_DATE") or date.today().isoformat()


def report_mode():
    """'monthly' on the first run of a month (run date is day 1-7), else 'weekly'.

    Override with REPORT_MODE=weekly|monthly (run_weekly.py --monthly / --weekly sets it).
    """
    forced = (env("REPORT_MODE") or "").lower()
    if forced in ("weekly", "monthly"):
        return forced
    return "monthly" if date.fromisoformat(run_date()).day <= 7 else "weekly"


def week_key(d=None):
    d = date.fromisoformat(d or run_date())
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def session():
    s = requests.Session()
    retry = Retry(
        total=4,
        backoff_factor=1.5,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET", "POST"),
        respect_retry_after_header=True,
    )
    s.mount("https://", HTTPAdapter(max_retries=retry))
    s.mount("http://", HTTPAdapter(max_retries=retry))
    s.headers["User-Agent"] = USER_AGENT
    return s


def polite_sleep(seconds=1.0):
    time.sleep(seconds)


_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def clean_text(text, max_len=8000):
    if not text:
        return ""
    text = _TAG_RE.sub(" ", str(text))
    text = (text.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
            .replace("&#x27;", "'").replace("&quot;", '"').replace("&#39;", "'")
            .replace("&#x2F;", "/").replace("&nbsp;", " "))
    return _WS_RE.sub(" ", text).strip()[:max_len]


def to_iso(value):
    """Accept epoch seconds, ISO strings or struct_time; return ISO-8601 UTC or ''."""
    if value in (None, ""):
        return ""
    try:
        if isinstance(value, (int, float)):
            return datetime.fromtimestamp(value, tz=timezone.utc).isoformat()
        if isinstance(value, time.struct_time):
            return datetime(*value[:6], tzinfo=timezone.utc).isoformat()
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).isoformat()
    except (ValueError, OverflowError, TypeError):
        return str(value)


def make_item(source, id, url, title, text="", published_at="", kind="content",
              views=0, likes=0, comments=0, score=0, tags=None, location="",
              remote=None, salary_min=None, salary_max=None, query="", extra=None):
    """Normalized record every collector emits.

    kind: 'content' (blogs/videos/posts), 'job' (postings), 'community' (Q&A, repos).
    """
    return {
        "source": source,
        "kind": kind,
        "id": f"{source}:{id}",
        "url": url or "",
        "title": clean_text(title, 500),
        "text": clean_text(text),
        "published_at": to_iso(published_at),
        "engagement": {
            "views": int(views or 0), "likes": int(likes or 0),
            "comments": int(comments or 0), "score": int(score or 0),
        },
        "tags": [t for t in (tags or []) if t],
        "location": location or "",
        "remote": remote,
        "salary_min": salary_min,
        "salary_max": salary_max,
        "query": query,
        "collected_at": run_date(),
        "extra": extra or {},
    }


def dedupe(items):
    seen, out = set(), []
    for it in items:
        title_hash = hashlib.md5(it["title"].lower().encode()).hexdigest()
        keys = {it["id"], it["url"] or it["id"], f"{it['source']}|{title_hash}"}
        if seen & keys:
            continue
        seen |= keys
        out.append(it)
    return out


def raw_path(source, d=None):
    return RAW / f"{source}_{d or run_date()}.jsonl"


def write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return path


def read_jsonl(path):
    with open(path) as f:
        return [json.loads(line) for line in f if line.strip()]


def save_raw(source, items, logger=None):
    items = dedupe(items)
    path = write_jsonl(raw_path(source), items)
    if logger:
        logger.info("wrote %d items -> %s", len(items), path.relative_to(ROOT))
    return path


def collector_args(description):
    import argparse
    p = argparse.ArgumentParser(description=description)
    p.add_argument("--limit", type=int, default=None,
                   help="cap queries/feeds processed (for smoke tests)")
    return p.parse_args()
