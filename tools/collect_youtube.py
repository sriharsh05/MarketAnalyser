"""YouTube: videos from the past week per query (Data API v3) + optional transcripts.

Quota: search.list = 100 units, videos.list = 1 unit per 50 ids. Daily cap 10,000 units.
Needs YOUTUBE_API_KEY.
"""
import sys
from datetime import datetime, timedelta, timezone

from common import collector_args, env, load_yaml, log, make_item, polite_sleep, save_raw, session

L = log("youtube")
API = "https://www.googleapis.com/youtube/v3"


def fetch_transcript(video_id):
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
        api = YouTubeTranscriptApi()
        fetched = api.fetch(video_id, languages=["en", "en-US", "en-GB"])
        return " ".join(snippet.text for snippet in fetched)
    except Exception as e:  # no captions, or YouTube IP-throttling (RequestBlocked/IpBlocked)
        L.debug("transcript %s: %s", video_id, type(e).__name__)
        fetch_transcript.errors[type(e).__name__] = fetch_transcript.errors.get(type(e).__name__, 0) + 1
        return ""


fetch_transcript.errors = {}


def main():
    args = collector_args(__doc__)
    key = env("YOUTUBE_API_KEY")
    if not key:
        L.error("YOUTUBE_API_KEY missing in .env; skipping")
        sys.exit(2)
    cfg = load_yaml("sources.yaml")
    ycfg = cfg["youtube"]
    after = (datetime.now(timezone.utc) - timedelta(days=cfg["lookback_days"])).strftime(
        "%Y-%m-%dT%H:%M:%SZ")
    s = session()
    hits = {}  # video_id -> query
    units = 0
    for q in ycfg["queries"][: args.limit]:
        resp = s.get(f"{API}/search", timeout=20, params={
            "key": key, "part": "snippet", "q": q, "type": "video", "order": "viewCount",
            "publishedAfter": after, "maxResults": ycfg["max_results_per_query"],
            "relevanceLanguage": "en",
        })
        units += 100
        if resp.status_code == 403:
            L.error("quota/permission error, stopping searches: %s", resp.text[:300])
            break
        if not resp.ok:
            L.warning("query %s failed: %s", q, resp.text[:200])
            continue
        for it in resp.json().get("items", []):
            hits.setdefault(it["id"]["videoId"], q)
    ids = list(hits)
    items = []
    for i in range(0, len(ids), 50):
        resp = s.get(f"{API}/videos", timeout=20, params={
            "key": key, "part": "snippet,statistics", "id": ",".join(ids[i:i + 50]),
        })
        units += 1
        resp.raise_for_status()
        for v in resp.json().get("items", []):
            sn, st = v["snippet"], v.get("statistics", {})
            items.append(make_item(
                "youtube", v["id"], f"https://www.youtube.com/watch?v={v['id']}",
                sn["title"], sn.get("description", ""), sn.get("publishedAt"),
                views=st.get("viewCount", 0), likes=st.get("likeCount", 0),
                comments=st.get("commentCount", 0), tags=sn.get("tags", []),
                query=hits[v["id"]], extra={"channel": sn.get("channelTitle", "")},
            ))
    if ycfg.get("fetch_transcripts"):
        items.sort(key=lambda x: x["engagement"]["views"], reverse=True)
        got = 0
        for it in items[: ycfg["max_transcripts"]]:
            text = fetch_transcript(it["id"].split(":", 1)[1])
            if text:
                it["text"] = (it["text"] + " " + text)[:20000]
                got += 1
            polite_sleep(0.7)
        L.info("transcripts fetched: %d/%d (failures: %s)", got, min(len(items), ycfg["max_transcripts"]),
               fetch_transcript.errors or "none")
    L.info("quota units used ~%d", units)
    save_raw("youtube", items, L)


if __name__ == "__main__":
    main()
