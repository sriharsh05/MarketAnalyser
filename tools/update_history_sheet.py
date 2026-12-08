"""Week-over-week history in a Google Sheet ("Skill Trends History"), local CSV fallback.

    python tools/update_history_sheet.py pull   # sheet -> .tmp/history/*.csv (before analysis)
    python tools/update_history_sheet.py push   # this week's analysis -> sheet + local CSVs

The sheet is found by name among files this app created (drive.file scope), so there is
no ID to store. Re-pushing the same week replaces that week's rows (idempotent).
"""
import argparse
import json

import pandas as pd

import google_auth
from common import ANALYSIS, TMP, log, run_date, week_key

L = log("history")
SHEET_NAME = "Skill Trends History"
HIST = TMP / "history"
TABS = {
    "skills": ["week", "run_date", "skill", "category", "demand", "buzz", "community",
               "composite", "mentions", "job_mentions"],
    "terms": ["week", "term", "doc_freq"],
    "sources": ["week", "source", "items"],
}


def local_path(tab):
    return HIST / f"{tab}.csv"


def load_local(tab):
    p = local_path(tab)
    return pd.read_csv(p) if p.exists() else pd.DataFrame(columns=TABS[tab])


def find_or_create_sheet():
    drive = google_auth.service("drive", "v3")
    q = (f"name = '{SHEET_NAME}' and mimeType = 'application/vnd.google-apps.spreadsheet' "
         "and trashed = false")
    files = drive.files().list(q=q, fields="files(id,name)").execute().get("files", [])
    if files:
        return files[0]["id"]
    sheets = google_auth.service("sheets", "v4")
    body = {"properties": {"title": SHEET_NAME},
            "sheets": [{"properties": {"title": t}} for t in TABS]}
    sid = sheets.spreadsheets().create(body=body, fields="spreadsheetId").execute()["spreadsheetId"]
    sheets.spreadsheets().values().batchUpdate(spreadsheetId=sid, body={
        "valueInputOption": "RAW",
        "data": [{"range": f"{t}!A1", "values": [cols]} for t, cols in TABS.items()],
    }).execute()
    L.info("created history sheet %s", sid)
    return sid


def read_sheet(sid, tab):
    sheets = google_auth.service("sheets", "v4")
    rows = sheets.spreadsheets().values().get(spreadsheetId=sid, range=tab).execute().get("values", [])
    if len(rows) <= 1:
        return pd.DataFrame(columns=TABS[tab])
    df = pd.DataFrame(rows[1:], columns=rows[0])
    for c in df.columns:
        if c not in ("week", "run_date", "skill", "category", "term", "source"):
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def write_sheet(sid, tab, df):
    sheets = google_auth.service("sheets", "v4")
    sheets.spreadsheets().values().clear(spreadsheetId=sid, range=tab).execute()
    values = [TABS[tab]] + df[TABS[tab]].astype(object).where(df[TABS[tab]].notna(), "").values.tolist()
    sheets.spreadsheets().values().update(spreadsheetId=sid, range=f"{tab}!A1",
                                          valueInputOption="RAW", body={"values": values}).execute()


def use_sheet():
    if not google_auth.TOKEN.exists():
        L.warning("no token.json; using local history only (.tmp/history)")
        return None
    try:
        return find_or_create_sheet()
    except Exception as e:
        L.warning("sheet unavailable (%s); using local history only", e)
        return None


def pull():
    HIST.mkdir(parents=True, exist_ok=True)
    sid = use_sheet()
    for tab in TABS:
        df = read_sheet(sid, tab) if sid else load_local(tab)
        df.to_csv(local_path(tab), index=False)
        L.info("%s: %d rows of history (%s)", tab, len(df), "sheet" if sid else "local")
    return sid


def this_week_frames():
    a = json.loads((ANALYSIS / f"analysis_{run_date()}.json").read_text())
    wk = week_key()
    skills = pd.DataFrame([{
        "week": wk, "run_date": run_date(), "skill": s["skill"], "category": s["category"],
        "demand": s["demand"], "buzz": s["buzz"], "community": s["community"],
        "composite": s["composite"], "mentions": s["mentions"], "job_mentions": s["job_mentions"],
    } for s in a["skills"]])
    terms = pd.DataFrame([{"week": wk, "term": t["term"], "doc_freq": t["doc_freq"]}
                          for t in a["term_counts"]])
    sources = pd.DataFrame([{"week": wk, "source": k, "items": v}
                            for k, v in a["meta"]["source_counts"].items()])
    return {"skills": skills, "terms": terms, "sources": sources}


def push():
    HIST.mkdir(parents=True, exist_ok=True)
    sid = use_sheet()
    wk = week_key()
    for tab, new in this_week_frames().items():
        old = read_sheet(sid, tab) if sid else load_local(tab)
        merged = pd.concat([old[old["week"] != wk], new], ignore_index=True)
        merged.to_csv(local_path(tab), index=False)
        if sid:
            write_sheet(sid, tab, merged)
        L.info("%s: %d rows after push", tab, len(merged))
    if sid:
        L.info("history sheet: https://docs.google.com/spreadsheets/d/%s", sid)
    return sid


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["pull", "push"])
    {"pull": pull, "push": push}[p.parse_args().action]()
