"""Reddit: top posts of the past week per subreddit.

Uses the official API via PRAW when REDDIT_CLIENT_ID/SECRET are set (recommended);
otherwise falls back to the public .json endpoints, which Reddit often throttles/blocks.
"""
from common import collector_args, env, load_yaml, log, make_item, polite_sleep, save_raw, session

L = log("reddit")


def via_praw(subs, limit):
    import praw
    r = praw.Reddit(client_id=env("REDDIT_CLIENT_ID"), client_secret=env("REDDIT_CLIENT_SECRET"),
                    user_agent=env("REDDIT_USER_AGENT", "skill-trends-bot/1.0"))
    out = []
    for sub in subs:
        try:
            for p in r.subreddit(sub).top(time_filter="week", limit=limit):
                out.append(make_item(
                    "reddit", p.id, f"https://www.reddit.com{p.permalink}", p.title, p.selftext,
                    p.created_utc, score=p.score, comments=p.num_comments,
                    tags=[p.link_flair_text] if p.link_flair_text else [], query=sub,
                ))
        except Exception as e:
            L.warning("r/%s failed: %s", sub, e)
    return out


def via_json(subs, limit):
    s = session()
    out = []
    for sub in subs:
        try:
            resp = s.get(f"https://www.reddit.com/r/{sub}/top.json", timeout=20,
                         params={"t": "week", "limit": min(limit, 100)})
            resp.raise_for_status()
        except Exception as e:
            L.warning("r/%s failed (public endpoint): %s", sub, e)
            continue
        for c in resp.json()["data"]["children"]:
            p = c["data"]
            out.append(make_item(
                "reddit", p["id"], f"https://www.reddit.com{p['permalink']}", p["title"],
                p.get("selftext", ""), p.get("created_utc"), score=p.get("score", 0),
                comments=p.get("num_comments", 0),
                tags=[p["link_flair_text"]] if p.get("link_flair_text") else [], query=sub,
            ))
        polite_sleep(2.0)
    return out


def main():
    args = collector_args(__doc__)
    cfg = load_yaml("sources.yaml")["reddit"]
    subs = cfg["subreddits"][: args.limit]
    if env("REDDIT_CLIENT_ID") and env("REDDIT_CLIENT_SECRET"):
        items = via_praw(subs, cfg["limit_per_sub"])
    else:
        L.warning("REDDIT_CLIENT_ID/SECRET not set; trying public JSON endpoints")
        items = via_json(subs, cfg["limit_per_sub"])
    save_raw("reddit", items, L)


if __name__ == "__main__":
    main()
