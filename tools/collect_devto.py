"""Dev.to: top articles per tag from the past week (public API, no key)."""
from common import collector_args, load_yaml, log, make_item, polite_sleep, save_raw, session

L = log("devto")


def main():
    args = collector_args(__doc__)
    cfg = load_yaml("sources.yaml")
    dcfg = cfg["devto"]
    s = session()
    items = []
    for tag in dcfg["tags"][: args.limit]:
        try:
            resp = s.get("https://dev.to/api/articles", timeout=20, params={
                "tag": tag, "top": cfg["lookback_days"], "per_page": dcfg["per_page"],
            })
            resp.raise_for_status()
        except Exception as e:
            L.warning("tag %s failed: %s", tag, e)
            continue
        for a in resp.json():
            items.append(make_item(
                "devto", a["id"], a["url"], a["title"], a.get("description", ""),
                a.get("published_at"), likes=a.get("public_reactions_count", 0),
                comments=a.get("comments_count", 0), tags=a.get("tag_list", []), query=tag,
            ))
        polite_sleep(0.5)
    save_raw("devto", items, L)


if __name__ == "__main__":
    main()
