"""Medium: latest posts per tag via public RSS (~10 newest per tag, no key)."""
import feedparser

from common import collector_args, load_yaml, log, make_item, polite_sleep, save_raw, session

L = log("medium")


def main():
    args = collector_args(__doc__)
    cfg = load_yaml("sources.yaml")["medium"]
    s = session()
    items = []
    for tag in cfg["tags"][: args.limit]:
        url = f"https://medium.com/feed/tag/{tag}"
        try:
            resp = s.get(url, timeout=20)
            resp.raise_for_status()
        except Exception as e:
            L.warning("tag %s failed: %s", tag, e)
            continue
        feed = feedparser.parse(resp.content)
        for e in feed.entries:
            body = e.get("content", [{}])[0].get("value", "") or e.get("summary", "")
            items.append(make_item(
                "medium", e.get("id") or e.link, e.link, e.title, body,
                e.get("published_parsed") or e.get("published"),
                tags=[t.term for t in e.get("tags", [])], query=tag,
                extra={"author": e.get("author", "")},
            ))
        polite_sleep(1.0)
    save_raw("medium", items, L)


if __name__ == "__main__":
    main()
