"""Google Trends search interest via pytrends (unofficial; often rate-limited -> optional).

Writes .tmp/raw/google_trends_<date>.json: {keyword: {"series": [[date, value], ...], "change_pct": x}}
"""
import json
import time

from common import RAW, collector_args, load_yaml, log, run_date

L = log("trends")


def main():
    collector_args(__doc__)
    cfg = load_yaml("sources.yaml")["google_trends"]
    if not cfg.get("enabled"):
        L.info("disabled in sources.yaml")
        return
    from pytrends.request import TrendReq
    # retries must stay 0: pytrends passes urllib3<2 args (method_whitelist) when retrying.
    py = TrendReq(hl="en-US", tz=0, timeout=(10, 30))
    out = {}
    for group in cfg["keyword_groups"]:
        df = None
        for attempt in range(3):
            try:
                py.build_payload(group, timeframe=cfg["timeframe"], geo=cfg["geo"])
                df = py.interest_over_time()
                break
            except Exception as e:
                L.warning("group %s attempt %d failed: %s", group[0], attempt + 1, e)
                time.sleep(20 * (attempt + 1))
        if df is None or df.empty:
            continue
        for kw in group:
            series = df[kw]
            half = len(series) // 2
            first, second = series.iloc[:half].mean(), series.iloc[half:].mean()
            out[kw] = {
                "series": [[d.strftime("%Y-%m-%d"), int(v)] for d, v in series.items()],
                "change_pct": round((second - first) / first * 100, 1) if first else None,
            }
        time.sleep(5)
    path = RAW / f"google_trends_{run_date()}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out))
    L.info("wrote %d keywords -> %s", len(out), path.name)


if __name__ == "__main__":
    main()
