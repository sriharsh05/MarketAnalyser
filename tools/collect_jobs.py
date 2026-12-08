"""Job postings from free boards: Adzuna (salaries), USAJobs, Remotive, Arbeitnow, RemoteOK.

Adzuna needs ADZUNA_APP_ID/ADZUNA_APP_KEY; USAJobs needs USAJOBS_API_KEY/USAJOBS_EMAIL.
Remotive, Arbeitnow and RemoteOK are keyless. Each board is optional and fails independently.
"""
from common import collector_args, env, load_yaml, log, make_item, polite_sleep, save_raw, session

L = log("jobs")


def adzuna(s, cfg, queries):
    app_id, app_key = env("ADZUNA_APP_ID"), env("ADZUNA_APP_KEY")
    if not (app_id and app_key):
        L.info("adzuna: no keys, skipping")
        return []
    out = []
    for country in cfg["countries"]:
        for q in queries:
            for page in range(1, cfg["pages_per_query"] + 1):
                try:
                    resp = s.get(f"https://api.adzuna.com/v1/api/jobs/{country}/search/{page}",
                                 timeout=20, params={
                                     "app_id": app_id, "app_key": app_key, "what": q,
                                     "results_per_page": cfg["results_per_page"], "max_days_old": 7,
                                     "content-type": "application/json"})
                    resp.raise_for_status()
                except Exception as e:
                    L.warning("adzuna %s/%s failed: %s", country, q, e)
                    break
                for j in resp.json().get("results", []):
                    loc = j.get("location", {}).get("display_name", "")
                    out.append(make_item(
                        "adzuna", j["id"], j.get("redirect_url"), j.get("title", ""),
                        j.get("description", ""), j.get("created"), kind="job", location=loc,
                        remote="remote" in (j.get("title", "") + loc).lower(),
                        salary_min=j.get("salary_min"), salary_max=j.get("salary_max"), query=q,
                        extra={"country": country, "company": j.get("company", {}).get("display_name"),
                               "salary_is_predicted": j.get("salary_is_predicted"),
                               "category": j.get("category", {}).get("label")},
                    ))
                polite_sleep(1.2)
    return out


def usajobs(s, queries):
    key, email = env("USAJOBS_API_KEY"), env("USAJOBS_EMAIL")
    if not (key and email):
        L.info("usajobs: no keys, skipping")
        return []
    headers = {"Authorization-Key": key, "User-Agent": email, "Host": "data.usajobs.gov"}
    out = []
    for q in queries:
        try:
            resp = s.get("https://data.usajobs.gov/api/search", headers=headers, timeout=20,
                         params={"Keyword": q, "DatePosted": 7, "ResultsPerPage": 100})
            resp.raise_for_status()
        except Exception as e:
            L.warning("usajobs %s failed: %s", q, e)
            continue
        for r in resp.json().get("SearchResult", {}).get("SearchResultItems", []):
            d = r["MatchedObjectDescriptor"]
            pay = (d.get("PositionRemuneration") or [{}])[0]
            details = d.get("UserArea", {}).get("Details", {})
            out.append(make_item(
                "usajobs", d["PositionID"], d.get("PositionURI"), d.get("PositionTitle", ""),
                f"{d.get('QualificationSummary', '')} {details.get('JobSummary', '')}",
                d.get("PublicationStartDate"), kind="job",
                location=d.get("PositionLocationDisplay", ""),
                remote=bool(details.get("RemoteIndicator")),
                salary_min=float(pay.get("MinimumRange") or 0) or None,
                salary_max=float(pay.get("MaximumRange") or 0) or None, query=q,
                extra={"country": "us"},
            ))
        polite_sleep(0.5)
    return out


def remotive(s, queries):
    out = []
    for q in queries:
        try:
            resp = s.get("https://remotive.com/api/remote-jobs", params={"search": q}, timeout=30)
            resp.raise_for_status()
        except Exception as e:
            L.warning("remotive %s failed: %s", q, e)
            continue
        for j in resp.json().get("jobs", []):
            out.append(make_item(
                "remotive", j["id"], j.get("url"), j.get("title", ""), j.get("description", ""),
                j.get("publication_date"), kind="job", tags=j.get("tags", []),
                location=j.get("candidate_required_location", ""), remote=True, query=q,
                extra={"company": j.get("company_name"), "salary_text": j.get("salary")},
            ))
        polite_sleep(1.0)
    return out


def arbeitnow(s, pages=3):
    out = []
    for page in range(1, pages + 1):
        try:
            resp = s.get("https://www.arbeitnow.com/api/job-board-api", params={"page": page}, timeout=30)
            resp.raise_for_status()
        except Exception as e:
            L.warning("arbeitnow page %d failed: %s", page, e)
            break
        for j in resp.json().get("data", []):
            out.append(make_item(
                "arbeitnow", j["slug"], j.get("url"), j.get("title", ""), j.get("description", ""),
                j.get("created_at"), kind="job", tags=j.get("tags", []) + j.get("job_types", []),
                location=j.get("location", ""), remote=j.get("remote"),
                extra={"company": j.get("company_name")},
            ))
        polite_sleep(1.0)
    return out


def remoteok(s):
    try:
        resp = s.get("https://remoteok.com/api", timeout=30)
        resp.raise_for_status()
    except Exception as e:
        L.warning("remoteok failed: %s", e)
        return []
    out = []
    for j in resp.json()[1:]:  # first element is a legal notice
        out.append(make_item(
            "remoteok", j.get("id"), j.get("url"), j.get("position", ""), j.get("description", ""),
            j.get("epoch"), kind="job", tags=j.get("tags", []), location=j.get("location", ""),
            remote=True, salary_min=j.get("salary_min") or None, salary_max=j.get("salary_max") or None,
            extra={"company": j.get("company")},
        ))
    return out


def main():
    args = collector_args(__doc__)
    cfg = load_yaml("sources.yaml")["jobs"]
    queries = cfg["queries"][: args.limit]
    s = session()
    boards = {
        "adzuna": lambda: adzuna(s, cfg["adzuna"], queries),
        "usajobs": lambda: usajobs(s, queries) if cfg["usajobs"]["enabled"] else [],
        "remotive": lambda: remotive(s, queries) if cfg["remotive"] else [],
        "arbeitnow": lambda: arbeitnow(s, 1 if args.limit else 3) if cfg["arbeitnow"] else [],
        "remoteok": lambda: remoteok(s) if cfg["remoteok"] else [],
    }
    for name, fn in boards.items():
        try:
            items = fn()
        except Exception as e:
            L.warning("%s crashed: %s", name, e)
            items = []
        if items:
            save_raw(name, items, L)
        else:
            L.info("%s: no items", name)


if __name__ == "__main__":
    main()
