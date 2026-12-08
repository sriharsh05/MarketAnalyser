"""GitHub: repos per topic pushed/created recently. Token optional (raises 10 -> 30 searches/min)."""
import time
from datetime import date, timedelta

from common import collector_args, env, load_yaml, log, make_item, polite_sleep, save_raw, session

L = log("github")
SEARCH = "https://api.github.com/search/repositories"


def search(s, params):
    """GitHub signals search rate limits with 403 + X-RateLimit-Reset; wait it out once."""
    for _ in range(2):
        resp = s.get(SEARCH, params=params, timeout=20)
        if resp.status_code == 403 and resp.headers.get("X-RateLimit-Remaining") == "0":
            wait = max(1, int(resp.headers.get("X-RateLimit-Reset", time.time() + 60)) - time.time())
            L.info("rate limited; sleeping %ds", min(wait, 70))
            time.sleep(min(wait, 70) + 1)
            continue
        resp.raise_for_status()
        return resp.json()
    resp.raise_for_status()


def main():
    args = collector_args(__doc__)
    cfg = load_yaml("sources.yaml")
    s = session()
    s.headers["Accept"] = "application/vnd.github+json"
    token = env("GITHUB_TOKEN")
    if token:
        s.headers["Authorization"] = f"Bearer {token}"
    pause = 2.5 if token else 7.0
    since = (date.today() - timedelta(days=cfg["lookback_days"])).isoformat()
    items = []
    for topic in cfg["github"]["topics"][: args.limit]:
        try:
            # Total count of repos created this week under the topic = growth signal.
            created = search(s, {"q": f"topic:{topic} created:>={since}", "per_page": 1}
                             ).get("total_count", 0)
            polite_sleep(pause)
            data = search(s, {"q": f"topic:{topic} pushed:>={since}", "sort": "stars",
                              "order": "desc", "per_page": 30})
        except Exception as e:
            L.warning("topic %s failed: %s", topic, e)
            continue
        for r in data.get("items", []):
            items.append(make_item(
                "github", r["id"], r["html_url"], r["full_name"],
                f"{r.get('description') or ''} {' '.join(r.get('topics', []))}",
                r.get("pushed_at"), kind="community", likes=r.get("stargazers_count", 0),
                comments=r.get("open_issues_count", 0), tags=r.get("topics", []), query=topic,
                extra={"topic_new_repos_week": created, "language": r.get("language")},
            ))
        polite_sleep(pause)
    save_raw("github", items, L)


if __name__ == "__main__":
    main()
