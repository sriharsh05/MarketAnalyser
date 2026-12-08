"""Ecosystem blogs via RSS (Salesforce Ben, SF Developers/Admins, news, tech press)."""
import feedparser

from common import collector_args, load_yaml, log, make_item, polite_sleep, save_raw, session

L = log("blogs_rss")


def main():
    args = collector_args(__doc__)
    cfg = load_yaml("sources.yaml")["blogs_rss"]
    s = session()
    items = []
    for name, url in list(cfg["feeds"].items())[: args.limit]:
        try:
            resp = s.get(url, timeout=20)
            resp.raise_for_status()
        except Exception as e:
            L.warning("feed %s failed: %s", name, e)
            continue
        feed = feedparser.parse(resp.content)
        for e in feed.entries[: cfg["max_entries_per_feed"]]:
            body = e.get("content", [{}])[0].get("value", "") or e.get("summary", "")
            items.append(make_item(
                "blogs", e.get("id") or e.link, e.link, e.get("title", ""), body,
                e.get("published_parsed") or e.get("published"),
                tags=[t.term for t in e.get("tags", [])], query=name,
                extra={"feed": name},
            ))
        polite_sleep(0.5)
    save_raw("blogs", items, L)


if __name__ == "__main__":
    main()
