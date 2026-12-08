"""Hacker News via Algolia: recent stories per query + latest 'Who is hiring?' job comments."""
import time

from common import collector_args, load_yaml, log, make_item, polite_sleep, save_raw, session

L = log("hackernews")
API = "https://hn.algolia.com/api/v1"


def stories(s, cfg, lookback_days, limit):
    since = int(time.time()) - lookback_days * 86400
    out = []
    for q in cfg["queries"][:limit]:
        try:
            resp = s.get(f"{API}/search", timeout=20, params={
                "query": q, "tags": "story", "hitsPerPage": cfg["hits_per_query"],
                "numericFilters": f"created_at_i>{since}",
            })
            resp.raise_for_status()
        except Exception as e:
            L.warning("query %s failed: %s", q, e)
            continue
        for h in resp.json()["hits"]:
            out.append(make_item(
                "hackernews", h["objectID"],
                h.get("url") or f"https://news.ycombinator.com/item?id={h['objectID']}",
                h.get("title", ""), h.get("story_text", ""), h.get("created_at_i"),
                score=h.get("points", 0), comments=h.get("num_comments", 0), query=q,
            ))
        polite_sleep(0.3)
    return out


def whos_hiring(s, limit):
    """Top-level comments of the newest monthly thread are individual job posts."""
    resp = s.get(f"{API}/search_by_date", timeout=20, params={
        "query": "Ask HN: Who is hiring?", "tags": "story,author_whoishiring", "hitsPerPage": 5,
    })
    resp.raise_for_status()
    threads = [h for h in resp.json()["hits"] if "who is hiring" in h["title"].lower()]
    if not threads:
        return []
    thread = threads[0]
    L.info("who's hiring thread: %s", thread["title"])
    resp = s.get(f"{API}/items/{thread['objectID']}", timeout=60)
    resp.raise_for_status()
    out = []
    for c in resp.json().get("children", [])[: (limit * 50 if limit else None)]:
        text = c.get("text") or ""
        if not text:
            continue
        first_line = text.split("<p>")[0]
        out.append(make_item(
            "hn_hiring", c["id"], f"https://news.ycombinator.com/item?id={c['id']}",
            first_line[:200], text, c.get("created_at_i"), kind="job",
            remote="remote" in first_line.lower(), location=first_line[:200],
            extra={"thread": thread["title"]},
        ))
    return out


def main():
    args = collector_args(__doc__)
    cfg = load_yaml("sources.yaml")
    hcfg = cfg["hackernews"]
    s = session()
    save_raw("hackernews", stories(s, hcfg, cfg["lookback_days"], args.limit), L)
    if hcfg.get("whos_hiring"):
        try:
            save_raw("hn_hiring", whos_hiring(s, args.limit), L)
        except Exception as e:
            L.warning("who's hiring failed: %s", e)


if __name__ == "__main__":
    main()
