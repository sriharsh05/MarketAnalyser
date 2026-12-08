"""Stack Exchange: questions from the past week per tag (salesforce.SE + Stack Overflow).

Without STACKEXCHANGE_KEY the API allows 300 requests/day per IP; with a key, 10,000.
"""
import time

from common import collector_args, env, load_yaml, log, make_item, polite_sleep, save_raw, session

L = log("stackexchange")
API = "https://api.stackexchange.com/2.3"


def main():
    args = collector_args(__doc__)
    cfg = load_yaml("sources.yaml")
    scfg = cfg["stackexchange"]
    since = int(time.time()) - scfg.get("lookback_days", cfg["lookback_days"]) * 86400
    s = session()
    key = env("STACKEXCHANGE_KEY")
    items, totals = [], {}
    pairs = [(site, tag) for site, tags in scfg["sites"].items() for tag in tags][: args.limit]
    for site, tag in pairs:
        params = {"site": site, "tagged": tag, "fromdate": since, "sort": "votes",
                  "order": "desc", "pagesize": scfg["pagesize"], "filter": "total"}
        if key:
            params["key"] = key
        try:
            # 'total' filter returns only the count of questions this week for the tag.
            total = s.get(f"{API}/questions", params=params, timeout=20).json().get("total", 0)
            params["filter"] = "withbody"
            resp = s.get(f"{API}/questions", params=params, timeout=20)
            resp.raise_for_status()
            data = resp.json()
        except Exception as e:
            L.warning("%s/%s failed: %s", site, tag, e)
            continue
        totals[f"{site}:{tag}"] = total
        for q in data.get("items", []):
            items.append(make_item(
                "stackexchange", f"{site}-{q['question_id']}", q["link"], q["title"],
                q.get("body", ""), q.get("creation_date"), kind="community",
                views=q.get("view_count", 0), score=q.get("score", 0),
                comments=q.get("answer_count", 0), tags=q.get("tags", []),
                query=f"{site}:{tag}", extra={"site": site, "tag_week_total": total},
            ))
        if data.get("backoff"):
            time.sleep(data["backoff"])
        if data.get("quota_remaining", 1) < 5:
            L.warning("quota nearly exhausted; stopping early")
            break
        polite_sleep(0.5)
    L.info("weekly question totals: %s", totals)
    save_raw("stackexchange", items, L)


if __name__ == "__main__":
    main()
