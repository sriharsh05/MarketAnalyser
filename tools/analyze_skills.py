"""Turn this week's raw items into skill scores, momentum, job insights and recommendations.

Reads  .tmp/raw/*_<date>.jsonl (+ google_trends_<date>.json) and .tmp/history/*.csv
Writes .tmp/analysis/analysis_<date>.json   (consumed by charts, deck, email, history push)

No LLM: taxonomy regex matching + engagement weighting + TF-IDF + VADER sentiment.
"""
import json
import math
import re
from collections import Counter, defaultdict
from itertools import combinations
from statistics import median
from urllib.parse import quote_plus

import pandas as pd

from common import ANALYSIS, RAW, TMP, load_yaml, log, read_jsonl, report_mode, run_date, week_key

L = log("analyze")

WEIGHTS = {"demand": 0.5, "buzz": 0.3, "community": 0.2}
CONTENT_SOURCES = ["youtube", "reddit", "hackernews", "devto", "medium", "blogs"]  # engagement-rich first
JOB_SOURCES = ["adzuna", "usajobs", "remotive", "arbeitnow", "remoteok", "hn_hiring"]
COMMUNITY_SOURCES = ["stackexchange", "github"]
EXPECTED_SOURCES = CONTENT_SOURCES + JOB_SOURCES + COMMUNITY_SOURCES
USD_SALARY_SOURCES = {"usajobs", "remoteok"}  # + adzuna where country == us


# ---------- taxonomy ----------

def load_taxonomy():
    tax = load_yaml("skills_taxonomy.yaml")
    skills = []
    for category, entries in tax.items():
        for e in entries:
            ci, cs = [], []
            for a in e["aliases"]:
                a = str(a)
                (cs if a.startswith("=") else ci).append(re.escape(a.lstrip("=")))
            parts = []
            if ci:
                parts.append(re.compile(r"(?<![A-Za-z0-9])(?:%s)(?![A-Za-z0-9])" % "|".join(ci), re.I))
            if cs:
                parts.append(re.compile(r"(?<![A-Za-z0-9])(?:%s)(?![A-Za-z0-9])" % "|".join(cs)))
            # Ambiguous aliases (e.g. "tableau" = French for painting/board) only count when
            # one of the skill's context words also appears in the same text.
            ctx = None
            if e.get("ambiguous") and e.get("context"):
                wb = r"(?<![A-Za-z0-9])(?:%s)(?![A-Za-z0-9])"
                ctx = (re.compile(wb % "|".join(re.escape(str(x)) for x in e["ambiguous"]), re.I),
                       re.compile(wb % "|".join(re.escape(str(x)) for x in e["context"]), re.I))
            skills.append({
                "skill": e["name"], "category": category, "patterns": parts, "ctx": ctx,
                "aliases": [str(a).lstrip("=").lower() for a in e["aliases"]],
                "cert": e.get("cert"), "learn": e.get("learn") or default_learn(e["name"], category),
            })
    return skills


def default_learn(name, category):
    q = quote_plus(name)
    if category == "Salesforce Platform":
        return f"https://trailhead.salesforce.com/search?keywords={q}"
    return f"https://www.coursera.org/search?query={q}"


def match_skills(text, skills):
    return {s["skill"] for s in skills if any(p.search(text) for p in s["patterns"])
            or (s["ctx"] and s["ctx"][0].search(text) and s["ctx"][1].search(text))}


# ---------- loading ----------

def load_items():
    d = run_date()
    items, counts = [], {}
    for p in sorted(RAW.glob(f"*_{d}.jsonl")):
        source = p.name[: -len(f"_{d}.jsonl")]
        rows = read_jsonl(p)
        counts[source] = len(rows)
        items.extend(rows)
    trends_path = RAW / f"google_trends_{d}.json"
    trends = json.loads(trends_path.read_text()) if trends_path.exists() else {}
    return items, counts, trends


def engagement_weight(e):
    total = e["views"] / 100 + e["likes"] + 2 * e["comments"] + e["score"]
    return 1 + math.log1p(max(total, 0))


# ---------- scoring ----------

SOFT = "Business & Soft Skills"


def tech_jobs(items):
    """Postings with >=1 technical skill; drops non-tech listings from general boards."""
    return [it for it in items if it["kind"] == "job" and it.get("_tech")]


def scale(d):
    m = max(d.values(), default=0)
    return {k: (v / m * 100 if m else 0.0) for k, v in d.items()}


def score(items, skills):
    names = [s["skill"] for s in skills]
    by_source = defaultdict(list)
    for it in items:
        by_source[it["source"]].append(it)

    # demand: share of all postings that mention the skill (pooled across boards)
    jobs = tech_jobs(items)
    job_counts = Counter(sk for it in jobs for sk in it["_skills"])
    demand = {n: job_counts[n] / len(jobs) if jobs else 0 for n in names}

    # buzz: per content source, engagement-weighted share; then mean across sources present
    buzz_parts = []
    for src in CONTENT_SOURCES:
        rows = by_source.get(src, [])
        if not rows:
            continue
        total_w = sum(engagement_weight(r["engagement"]) for r in rows)
        acc = Counter()
        for r in rows:
            w = engagement_weight(r["engagement"])
            for sk in r["_skills"]:
                acc[sk] += w
        buzz_parts.append({n: acc[n] / total_w for n in names})
    buzz = {n: sum(p[n] for p in buzz_parts) / len(buzz_parts) if buzz_parts else 0 for n in names}

    # community: Q&A share + GitHub star-weighted share
    comm_parts = []
    for src in COMMUNITY_SOURCES:
        rows = by_source.get(src, [])
        if not rows:
            continue
        total_w = sum(engagement_weight(r["engagement"]) for r in rows)
        acc = Counter()
        for r in rows:
            for sk in r["_skills"]:
                acc[sk] += engagement_weight(r["engagement"])
        comm_parts.append({n: acc[n] / total_w for n in names})
    community = {n: sum(p[n] for p in comm_parts) / len(comm_parts) if comm_parts else 0
                 for n in names}

    components = {"demand": scale(demand), "buzz": scale(buzz), "community": scale(community)}
    present = {k: w for k, w in WEIGHTS.items()
               if any(v > 0 for v in components[k].values())}
    wsum = sum(present.values()) or 1
    composite = {n: sum(components[k][n] * w for k, w in present.items()) / wsum for n in names}
    mentions = Counter(sk for it in items for sk in it["_skills"])
    return components, composite, mentions, job_counts, list(present)


def momentum(composite, history):
    """WoW delta and delta vs. trailing 4-week mean (points on the 0-100 composite)."""
    if history.empty:
        return {}, 0
    wk = week_key()
    prior = history[history["week"] != wk]
    weeks = sorted(prior["week"].unique())
    if not weeks:
        return {}, 0
    last = prior[prior["week"] == weeks[-1]].set_index("skill")["composite"]
    trail = prior[prior["week"].isin(weeks[-4:])].groupby("skill")["composite"].mean()
    out = {}
    for n, c in composite.items():
        out[n] = {"wow": round(c - last.get(n, 0.0), 2), "vs_4wk": round(c - trail.get(n, 0.0), 2)}
    return out, len(weeks)


# ---------- jobs ----------

def salary_usd(it):
    usd = it["source"] in USD_SALARY_SOURCES or (
        it["source"] == "adzuna" and it["extra"].get("country") == "us")
    lo, hi = it.get("salary_min"), it.get("salary_max")
    if not usd or not (lo or hi):
        return None
    mid = ((lo or hi) + (hi or lo)) / 2
    return mid if 20_000 <= mid <= 600_000 else None  # drop hourly/garbage values


def job_insights(items, names, soft_of):
    jobs = tech_jobs(items)
    sal, remote = defaultdict(list), defaultdict(list)
    for it in jobs:
        s = salary_usd(it)
        for sk in it["_skills"]:
            if soft_of[sk] == SOFT:
                continue
            if s:
                sal[sk].append(s)
            if it.get("remote") is not None:
                remote[sk].append(bool(it["remote"]))
    salary = {n: {"median": round(median(v)), "n": len(v)} for n, v in sal.items() if len(v) >= 3}
    remote_share = {n: round(sum(v) / len(v), 3) for n, v in remote.items() if len(v) >= 5}

    loc = Counter()
    for it in jobs:
        if it["source"] in ("adzuna", "usajobs") and it.get("location"):
            loc[it["location"].split(",")[0].strip()] += 1
    overall_remote = [bool(it["remote"]) for it in jobs if it.get("remote") is not None]

    top = [n for n, _ in Counter(sk for it in jobs for sk in it["_skills"]
                                 if soft_of[sk] != SOFT).most_common(15)]
    pairs = Counter()
    for it in jobs:
        for a, b in combinations(sorted(it["_skills"] & set(top)), 2):
            pairs[(a, b)] += 1
    return {
        "total_postings": len(jobs),
        "salesforce_postings": sum(1 for it in jobs if any(
            soft_of[sk] == "Salesforce Platform" for sk in it["_skills"])),
        "postings_by_board": dict(Counter(it["source"] for it in jobs)),
        "salary": salary,
        "remote_share": remote_share,
        "overall_remote_share": round(sum(overall_remote) / len(overall_remote), 3) if overall_remote else None,
        "top_locations": loc.most_common(10),
        "cooccurrence": {"skills": top, "pairs": [[a, b, c] for (a, b), c in pairs.most_common(60)]},
    }


# ---------- emerging terms ----------

COMMON_CAPS = {
    "the", "this", "that", "these", "how", "what", "why", "when", "where", "who", "which", "you",
    "your", "we", "our", "they", "it", "its", "my", "if", "in", "on", "for", "with", "and", "but",
    "or", "not", "no", "yes", "is", "are", "was", "be", "can", "will", "do", "does", "to", "of",
    "a", "an", "at", "by", "from", "as", "all", "new", "one", "two", "first", "here", "there",
    "january", "february", "march", "april", "may", "june", "july", "august", "september",
    "october", "november", "december", "monday", "tuesday", "wednesday", "thursday", "friday",
    "saturday", "sunday", "part", "step", "day", "week", "year", "today", "now", "just", "also",
    "ask", "show", "tell", "hn", "ai", "api", "apis", "app", "apps", "ceo", "cto", "usa", "us",
    "uk", "eu", "india", "google", "microsoft", "amazon", "apple", "meta", "salesforce", "github",
    "linkedin", "youtube", "medium", "reddit", "read", "continue", "reading", "originally",
    "published", "senior", "engineer", "developer", "remote", "full", "time", "inc", "llc",
    "however", "none", "note", "imagine", "challenge", "builder", "studio", "lightning", "cloud",
    "data", "crm", "sdk", "cpu", "gpu", "pdf", "json", "html", "http", "https", "url", "faq",
    "beta", "pro", "plus", "free", "open", "source", "agent", "agents", "model", "models",
    "ids", "pdfs", "certified", "benchmarking", "winter", "summer", "spring", "fall", "jev",
}
TOKEN_RE = re.compile(r"(?<![\w.])([A-Z][a-z0-9]*[A-Z0-9][A-Za-z0-9]*|[A-Z][a-z]{2,}(?:[-.][A-Za-z0-9]+)*)(?![\w])")
PHRASE_RE = re.compile(r"(?<![\w.])([A-Z][A-Za-z0-9]+(?:[ -][A-Z][A-Za-z0-9]+){1,2})(?![\w])")


def emerging_terms(items, skills, history_terms, top_n=20):
    """Product/tech-name-like terms (Capitalized, camelCase, multi-word Proper Names) that
    aren't in the taxonomy, appear in >=2 sources, and are mostly written capitalized
    (filters ordinary English words that merely start a sentence)."""
    docs = [(it["source"], f"{it['title']}. {it['text'][:3000]}") for it in items if it["kind"] != "job"]
    if len(docs) < 20:
        return [], []
    known = {a for s in skills for a in s["aliases"]} | {s["skill"].lower() for s in skills}
    known |= {a.split()[0] for a in list(known) if " " in a}  # "slack app" -> "slack"
    doc_freq, spread = Counter(), defaultdict(set)
    for src, text in docs:
        found = {m.strip() for m in TOKEN_RE.findall(text)} | {m.strip() for m in PHRASE_RE.findall(text)}
        for t in found:
            low = t.lower()
            words = low.replace("-", " ").split()
            if low in known or low in COMMON_CAPS or words[0] in COMMON_CAPS or words[-1] in COMMON_CAPS:
                continue
            if any(f" {k} " in f" {low} " for k in known if len(k) > 3):
                continue
            doc_freq[t] += 1
            spread[t].add(src)
    corpus = " ".join(t for _, t in docs)
    lower_counts = Counter(re.findall(r"(?<![\w.])[a-z][a-z0-9.-]+", corpus))
    # Capitalized right after a lowercase word/comma = genuinely a name, not a sentence start.
    mid_caps = Counter(re.findall(r"(?<=[a-z,] )([A-Z][A-Za-z0-9.-]+)", corpus))

    prev = {}
    if not history_terms.empty:
        prior = history_terms[history_terms["week"] != week_key()]
        if not prior.empty:
            prev = prior.groupby("term")["doc_freq"].mean().to_dict()
    rows = []
    for t, n in doc_freq.items():
        if n < 4 or len(spread[t]) < 2:
            continue
        if " " not in t:
            camel_or_digit = bool(re.search(r"[a-z][A-Z]|\d", t))
            if t.isupper() and len(t) <= 3:          # GPU, PDF, UI ... too generic
                continue
            if not camel_or_digit and (lower_counts[t.lower()] > n * 0.3 or mid_caps[t] < 3):
                continue
        growth = (n + 1) / (prev.get(t, 0) + 1) if prev else None
        rows.append({"term": t, "doc_freq": n, "sources": sorted(spread[t]),
                     "growth": round(growth, 2) if growth else None})
    # Prefer the multi-word form when a phrase and its head word both qualify.
    phrases = [r["term"] for r in rows if " " in r["term"]]
    rows = [r for r in rows if " " in r["term"] or not any(
        p.split()[0] == r["term"] and r["doc_freq"] <= dict((x["term"], x["doc_freq"]) for x in rows)[p] * 1.5
        for p in phrases)]
    counts = sorted(rows, key=lambda r: -r["doc_freq"])[:300]
    key = (lambda r: (-(r["growth"] or 0), -r["doc_freq"])) if prev else (
        lambda r: (-len(r["sources"]) * r["doc_freq"]))
    return sorted(rows, key=key)[:top_n], [{"term": r["term"], "doc_freq": r["doc_freq"]} for r in counts]


# ---------- what's working ----------

def sentiment_and_top(items, names):
    from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

    sia = SentimentIntensityAnalyzer()
    per = defaultdict(list)
    for it in items:
        if it["source"] in ("reddit", "hackernews", "medium", "devto", "blogs") and it["_skills"]:
            c = sia.polarity_scores(f"{it['title']}. {it['text'][:1500]}")["compound"]
            for sk in it["_skills"]:
                per[sk].append(c)
    sentiment = {n: {"mean": round(sum(v) / len(v), 3), "n": len(v)} for n, v in per.items() if len(v) >= 3}

    # only content tied to a technical skill: viral off-topic videos otherwise dominate by views
    content = [it for it in items if it["kind"] == "content" and it.get("_tech")]
    top_by_source = {}
    for src in CONTENT_SOURCES:
        rows = sorted((it for it in content if it["source"] == src),
                      key=lambda it: engagement_weight(it["engagement"]), reverse=True)[:5]
        if rows:
            top_by_source[src] = [{"title": r["title"], "url": r["url"],
                                   "skills": sorted(r["_skills"])[:4],
                                   "engagement": r["engagement"]} for r in rows]
    return sentiment, top_by_source


# ---------- recommendations & narrative ----------

def pct_rank(d):
    s = pd.Series(d)
    return (s.rank(pct=True) * 100).to_dict() if len(s) else {}


def recommend(skills_out, has_history):
    pool = [s for s in skills_out if s["category"] != SOFT and s["mentions"] >= 3]
    d_pct = pct_rank({s["skill"]: s["demand"] for s in pool})
    b_pct = pct_rank({s["skill"]: s["buzz"] for s in pool})

    def rising(s):
        if has_history and s.get("momentum"):
            return s["momentum"]["vs_4wk"] > 0
        return (s.get("trend_change_pct") or 0) > 0 or b_pct.get(s["skill"], 0) >= 70

    learn_now = sorted([s for s in pool if d_pct.get(s["skill"], 0) >= 60 and rising(s)],
                       key=lambda s: -s["composite"])[:6]
    taken = {s["skill"] for s in learn_now}
    watch = sorted([s for s in pool if b_pct.get(s["skill"], 0) >= 65 and d_pct.get(s["skill"], 0) < 50
                    and s["skill"] not in taken], key=lambda s: -s["buzz"])[:6]
    taken |= {s["skill"] for s in watch}
    foundational = sorted([s for s in pool if s["skill"] not in taken],
                          key=lambda s: -s["demand"])[:6]
    slim = lambda xs: [{k: s.get(k) for k in ("skill", "category", "demand", "buzz", "composite",
                                              "learn", "cert", "salary_median")} for s in xs]
    return {"learn_now": slim(learn_now), "watch": slim(watch), "foundational": slim(foundational)}


def takeaways(skills_out, jobs, recs, sf_skills, has_history, emerging):
    out = []
    top = [s for s in skills_out if s["category"] != SOFT][:3]
    out.append(f"Overall leaders this week: {', '.join(s['skill'] for s in top)} "
               "(blended job demand, content buzz and community activity).")
    if sf_skills:
        sf = sf_skills[:3]
        jm = jobs["salesforce_postings"]
        out.append(f"Salesforce ecosystem: {', '.join(s['skill'] for s in sf)} lead the conversation"
                   + (f"; Salesforce skills appear in {jm} collected job postings." if jm >= 20 else
                      " (job-board coverage of Salesforce roles is thin this run; add Adzuna keys)."))
    ai = [s for s in skills_out if s["category"] == "AI & ML"][:2]
    if ai:
        names_ = " and ".join(s["skill"] for s in ai)
        out.append(f"AI is mainstream in hiring: {names_} are the top AI skills, mentioned in "
                   f"{sum(s['job_mentions'] for s in ai)} tech postings.")
    if has_history:
        movers = sorted((s for s in skills_out if s.get("momentum")), key=lambda s: -s["momentum"]["wow"])
        if movers and movers[0]["momentum"]["wow"] > 0:
            out.append(f"Biggest riser week-over-week: {movers[0]['skill']} "
                       f"(+{movers[0]['momentum']['wow']:.1f} pts).")
    paid = sorted(((s["skill"], s["salary_median"]) for s in skills_out if s.get("salary_median")),
                  key=lambda x: -x[1])[:2]
    if paid:
        out.append("Highest median advertised pay (US, n>=3): " +
                   ", ".join(f"{k} ${v/1000:.0f}k" for k, v in paid) + ".")
    if jobs.get("overall_remote_share") is not None:
        out.append(f"{jobs['overall_remote_share']*100:.0f}% of collected postings are remote "
                   "(skewed by remote-only boards).")
    soft = [s["skill"] for s in skills_out if s["category"] == SOFT and s["job_mentions"]][:3]
    if soft:
        out.append("Most-requested non-technical skills: " + ", ".join(soft) + ".")
    if recs["learn_now"]:
        out.append("Learn now: " + ", ".join(s["skill"] for s in recs["learn_now"][:4]) + ".")
    if emerging:
        out.append("Emerging terms to watch: " + ", ".join(e["term"] for e in emerging[:4]) + ".")
    return out[:7]


# ---------- week-over-week changes & weekly action ----------

SOURCE_LABELS = {"youtube": "YouTube", "hackernews": "Hacker News", "devto": "Dev.to", "blogs": "blog",
                 "reddit": "Reddit", "medium": "Medium"}

def tech_rank(rows):
    """{skill: rank} among technical skills with >=1 mention, by composite (matches the ranking slide)."""
    t = sorted((r for r in rows if r["category"] != SOFT and r["mentions"]), key=lambda r: -r["composite"])
    return {r["skill"]: i for i, r in enumerate(t, 1)}


def previous_analysis():
    prior = sorted(p for p in ANALYSIS.glob("analysis_*.json")
                   if p.stem.split("_", 1)[1] < run_date())
    return json.loads(prior[-1].read_text()) if prior else None


def changes(skills_out, history, prev, recs, top_content):
    """Headlines on what is different from last week; everything here changes run to run."""
    out = {"headlines": [], "rank_moves": [], "new_top20": [], "left_top20": [], "tier_changes": []}
    prior = history[history["week"] != week_key()] if not history.empty else history
    if prior.empty:
        return out
    last_wk = sorted(prior["week"].unique())[-1]
    prev_rank = tech_rank(prior[prior["week"] == last_wk].to_dict("records"))
    cur_rank = tech_rank(skills_out)
    top_now = {k for k, v in cur_rank.items() if v <= 20}
    top_prev = {k for k, v in prev_rank.items() if v <= 20}
    out["new_top20"] = sorted(top_now - top_prev, key=cur_rank.get)
    out["left_top20"] = sorted(top_prev - top_now, key=prev_rank.get)
    moves = [(k, prev_rank[k] - r) for k, r in cur_rank.items() if r <= 30 and k in prev_rank]
    out["rank_moves"] = [{"skill": k, "rank": cur_rank[k], "prev_rank": prev_rank[k], "change": c}
                         for k, c in sorted(moves, key=lambda kc: -abs(kc[1])) if c][:8]
    h = out["headlines"]
    if out["new_top20"]:
        h.append("New in the top 20: " + ", ".join(f"{k} (#{cur_rank[k]})" for k in out["new_top20"][:4])
                 + (" - dropping out: " + ", ".join(out["left_top20"][:3]) if out["left_top20"] else "") + ".")
    else:
        h.append("Same top 20 as last week - the leaderboard is stable; watch the movers below it.")
    up = [m for m in out["rank_moves"] if m["change"] > 0][:3]
    down = [m for m in out["rank_moves"] if m["change"] < 0][:2]
    if up:
        h.append("Biggest climbers: " + ", ".join(
            f"{m['skill']} (#{m['prev_rank']} -> #{m['rank']})" for m in up) + ".")
    if down:
        h.append("Slipping: " + ", ".join(f"{m['skill']} (#{m['prev_rank']} -> #{m['rank']})" for m in down) + ".")
    sf = sorted((s for s in skills_out if s["category"] == "Salesforce Platform" and s.get("momentum")
                 and s["mentions"]), key=lambda s: -abs(s["momentum"]["wow"]))
    if sf and abs(sf[0]["momentum"]["wow"]) >= 0.5:
        m = sf[0]["momentum"]["wow"]
        h.append(f"Salesforce mover: {sf[0]['skill']} {'up' if m > 0 else 'down'} {abs(m):.1f} pts week over week.")
    if prev and prev.get("recommendations"):
        names = {"learn_now": "Learn now", "watch": "Watch", "foundational": "Foundational"}
        cur_t = {r["skill"]: t for t, rows in recs.items() for r in rows}
        prev_t = {r["skill"]: t for t, rows in prev["recommendations"].items() for r in rows}
        for k in cur_t:
            if prev_t.get(k) != cur_t[k]:
                out["tier_changes"].append({"skill": k, "from": names.get(prev_t.get(k), "not listed"),
                                            "to": names[cur_t[k]]})
        promoted = [c for c in out["tier_changes"] if c["to"] == "Learn now"]
        if promoted:
            h.append("Promoted to Learn now: " + ", ".join(
                f"{c['skill']} (was {c['from']})" for c in promoted[:3]) + ".")
    best = max(((src, r) for src, rows in top_content.items() for r in rows[:1] if src != "medium"),
               key=lambda sr: engagement_weight(sr[1]["engagement"]), default=None)
    if best:
        t = best[1]["title"]
        t = t if len(t) <= 70 else t[:67].rstrip() + "..."
        h.append(f"Most-engaged piece: \"{t}\" ({SOURCE_LABELS.get(best[0], best[0])}).")
    return out


def weekly_action(skills_out, recs, jobs, top_content, actions_log, taxonomy):
    """One concrete thing to do this week, plus a Salesforce-specific one.

    Rotates: skips skills picked in the last 3 runs (local .tmp/history/actions.csv).
    """
    recent = set()
    if actions_log.exists():
        rows = pd.read_csv(actions_log)
        rows = rows[rows["week"] != week_key()]
        recent = set(rows.sort_values("week").tail(6)["skill"])  # 2 picks/week x 3 weeks
    by = {s["skill"]: s for s in skills_out}

    def pick(cands):
        cands = [c for c in cands if c in by]
        return next((c for c in cands if c not in recent), cands[0] if cands else None)

    def partner(name):
        for a, b, c in jobs["cooccurrence"]["pairs"]:
            if name in (a, b):
                return (b if a == name else a), c
        return None, 0

    tax = {t["skill"]: t for t in taxonomy}

    def read(name):
        """Prefer a piece whose *title* names the skill; practitioner text sources before video."""
        order = ["blogs", "medium", "devto", "hackernews", "youtube", "reddit"]
        srcs = sorted(top_content, key=lambda x: order.index(x) if x in order else 99)
        rows = [(src, r) for src in srcs for r in top_content[src] if name in r["skills"]]
        on_topic = [sr for sr in rows if name in match_skills(sr[1]["title"], [tax[name]])]
        if on_topic:
            src, r = on_topic[0]
            return {"title": r["title"], "url": r["url"], "source": src}
        return None

    def card(name, why):
        s = by[name]
        p, pc = partner(name)
        return {"skill": name, "category": s["category"], "why": why, "learn": s["learn"],
                "cert": s["cert"], "job_mentions": s["job_mentions"], "salary_median": s["salary_median"],
                "pair": p, "pair_count": pc, "read": read(name),
                "wow": (s.get("momentum") or {}).get("wow")}

    general = [r["skill"] for r in sorted(
        recs["learn_now"], key=lambda r: -((by[r["skill"]].get("momentum") or {}).get("wow") or 0))]
    general += [r["skill"] for r in recs["foundational"]]
    g = pick(general)
    sf = [s["skill"] for s in sorted(
        (s for s in skills_out if s["category"] == "Salesforce Platform" and s["mentions"] >= 3),
        key=lambda s: -(s["buzz"] + s["demand"] + 5 * ((s.get("momentum") or {}).get("wow") or 0)))]
    f = pick(sf)
    out = {}
    if g:
        why = ("Learn-now tier: high job demand and rising" if g in {r["skill"] for r in recs["learn_now"]}
               else "Steady, broad job demand")
        out["general"] = card(g, why)
    if f:
        out["salesforce"] = card(f, "Strongest Salesforce signal you haven't been pointed to recently")
    if out:
        actions_log.parent.mkdir(parents=True, exist_ok=True)
        old = pd.read_csv(actions_log) if actions_log.exists() else pd.DataFrame(columns=["week", "skill"])
        old = old[old["week"] != week_key()]
        new = pd.DataFrame([{"week": week_key(), "skill": c["skill"]} for c in out.values()])
        pd.concat([old, new]).to_csv(actions_log, index=False)
    return out


# ---------- monthly: pool 4 weeks of postings so salary/remote/bundle samples are bigger ----------

def pooled_jobs(skills, names, soft_of, this_week_jobs):
    from datetime import date, timedelta
    start = (date.fromisoformat(run_date()) - timedelta(days=27)).isoformat()
    pool, seen, dates = [], set(), set()
    for p in sorted(RAW.glob("*.jsonl")):
        src, d = p.stem.rsplit("_", 1)
        if src not in JOB_SOURCES or not (start <= d <= run_date()):
            continue
        dates.add(d)
        for it in read_jsonl(p):
            if it["id"] in seen:
                continue
            seen.add(it["id"])
            if it["id"] in this_week_jobs:
                pool.append(this_week_jobs[it["id"]])
                continue
            it["_skills"] = match_skills(f"{it['title']} {it['text']} {' '.join(it['tags'])}", skills)
            it["_tech"] = any(soft_of[sk] != SOFT for sk in it["_skills"])
            pool.append(it)
    j = job_insights(pool, names, soft_of)
    j["weeks_pooled"] = len(dates)
    return j


def main():
    skills = load_taxonomy()
    names = [s["skill"] for s in skills]
    soft_of = {s["skill"]: s["category"] for s in skills}
    items, counts, trends = load_items()
    if not items:
        raise SystemExit(f"No raw items for {run_date()} in {RAW}")
    for it in items:
        it["_skills"] = match_skills(f"{it['title']} {it['text']} {' '.join(it['tags'])}", skills)
        it["_tech"] = any(soft_of[sk] != SOFT for sk in it["_skills"])
    L.info("loaded %d items from %d sources; %d with >=1 skill", len(items), len(counts),
           sum(1 for it in items if it["_skills"]))

    hist_dir = TMP / "history"
    history = pd.read_csv(hist_dir / "skills.csv") if (hist_dir / "skills.csv").exists() else pd.DataFrame()
    history_terms = pd.read_csv(hist_dir / "terms.csv") if (hist_dir / "terms.csv").exists() else pd.DataFrame()

    components, composite, mentions, job_counts, used = score(items, skills)
    mom, n_weeks = momentum(composite, history)
    jobs = job_insights(items, names, soft_of)
    sentiment, top_content = sentiment_and_top(items, names)
    emerging, term_counts = emerging_terms(items, skills, history_terms)

    trend_by_skill = {}
    for kw, v in trends.items():
        hits = match_skills(kw, skills)
        for h in hits:
            trend_by_skill[h] = v["change_pct"]

    meta_by_name = {s["skill"]: s for s in skills}
    skills_out = []
    for n in names:
        m = meta_by_name[n]
        skills_out.append({
            "skill": n, "category": m["category"],
            "demand": round(components["demand"][n], 2), "buzz": round(components["buzz"][n], 2),
            "community": round(components["community"][n], 2), "composite": round(composite[n], 2),
            "mentions": mentions[n], "job_mentions": job_counts[n],
            "momentum": mom.get(n), "trend_change_pct": trend_by_skill.get(n),
            "salary_median": jobs["salary"].get(n, {}).get("median"),
            "salary_n": jobs["salary"].get(n, {}).get("n"),
            "remote_share": jobs["remote_share"].get(n),
            "sentiment": sentiment.get(n, {}).get("mean"),
            "learn": m["learn"], "cert": m["cert"],
        })
    skills_out.sort(key=lambda s: -s["composite"])
    for i, s in enumerate(skills_out, 1):
        s["rank"] = i

    sf_skills = [s for s in skills_out if s["category"] == "Salesforce Platform" and s["mentions"]]
    recs = recommend(skills_out, n_weeks > 0)
    missing = [s for s in EXPECTED_SOURCES if not counts.get(s)]

    cat = defaultdict(float)
    for s in skills_out:
        cat[s["category"]] += s["composite"]

    mode = report_mode()
    if mode == "monthly":
        jobs_month = pooled_jobs(skills, names, soft_of,
                                 {it["id"]: it for it in items if it["kind"] == "job"})
        L.info("monthly: pooled %d tech postings from %d runs", jobs_month["total_postings"],
               jobs_month["weeks_pooled"])
    else:
        jobs_month = None

    analysis = {
        "meta": {
            "run_date": run_date(), "week": week_key(), "total_items": len(items), "mode": mode,
            "source_counts": counts, "missing_sources": missing, "history_weeks": n_weeks,
            "components_used": used, "weights": WEIGHTS, "taxonomy_size": len(names),
        },
        "takeaways": takeaways(skills_out, jobs, recs, sf_skills, n_weeks > 0, emerging),
        "skills": skills_out,
        "category_totals": dict(sorted(cat.items(), key=lambda kv: -kv[1])),
        "jobs": jobs,
        "emerging_terms": emerging,
        "term_counts": term_counts,
        "google_trends": trends,
        "top_content": top_content,
        "recommendations": recs,
        "changes": changes(skills_out, history, previous_analysis(), recs, top_content),
        "weekly_action": weekly_action(skills_out, recs, jobs, top_content, hist_dir / "actions.csv", skills),
        "jobs_month": jobs_month,
    }
    ANALYSIS.mkdir(parents=True, exist_ok=True)
    out = ANALYSIS / f"analysis_{run_date()}.json"
    out.write_text(json.dumps(analysis, indent=1, default=str))
    L.info("top 10: %s", [s["skill"] for s in skills_out[:10]])
    L.info("missing sources: %s", missing)
    L.info("wrote %s", out.name)


if __name__ == "__main__":
    main()
