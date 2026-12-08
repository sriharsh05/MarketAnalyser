"""Build the weekly deck (.pptx, 16:9) from analysis JSON + chart PNGs.

    -> .tmp/deck/Skill_Trends_<date>.pptx
"""
import json
from datetime import date

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt

from common import ANALYSIS, CHARTS, DECK, log, report_mode, run_date

SOFT = "Business & Soft Skills"

L = log("deck")

NAVY = RGBColor(0x0D, 0x36, 0x6B)
BLUE = RGBColor(0x2A, 0x78, 0xD6)
ORANGE = RGBColor(0xEB, 0x68, 0x34)
AQUA = RGBColor(0x1B, 0xAF, 0x7A)
INK = RGBColor(0x0B, 0x0B, 0x0B)
INK_2 = RGBColor(0x52, 0x51, 0x4E)
SURFACE = RGBColor(0xFC, 0xFC, 0xFB)
CARD = RGBColor(0xF3, 0xF2, 0xEE)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
SOFT_BLUE = RGBColor(0xCD, 0xE2, 0xFB)
FONT = "Helvetica Neue"

SW, SH = Inches(13.333), Inches(7.5)
SOURCE_NAMES = {"youtube": "YouTube", "reddit": "Reddit", "hackernews": "Hacker News",
                "devto": "Dev.to", "medium": "Medium (latest)", "blogs": "Ecosystem blogs (latest)"}


class Deck:
    def __init__(self, a):
        self.a = a
        self.prs = Presentation()
        self.prs.slide_width, self.prs.slide_height = SW, SH
        self.blank = self.prs.slide_layouts[6]
        self.charts = CHARTS / run_date()
        self.n = 0

    # ---- primitives ----
    def slide(self, bg=SURFACE):
        s = self.prs.slides.add_slide(self.blank)
        s.background.fill.solid()
        s.background.fill.fore_color.rgb = bg
        self.n += 1
        return s

    def text(self, s, x, y, w, h, text, size=14, color=INK, bold=False, align=PP_ALIGN.LEFT,
             anchor=MSO_ANCHOR.TOP):
        tb = s.shapes.add_textbox(x, y, w, h)
        tf = tb.text_frame
        tf.word_wrap = True
        tf.vertical_anchor = anchor
        tf.margin_left = tf.margin_right = Inches(0.05)
        lines = text if isinstance(text, list) else [text]
        for i, line in enumerate(lines):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.alignment = align
            r = p.add_run()
            r.text = line
            r.font.size, r.font.bold, r.font.name = Pt(size), bold, FONT
            r.font.color.rgb = color
        return tb

    def bullets(self, s, x, y, w, h, items, size=14, color=INK, gap=8, marker="•"):
        tb = s.shapes.add_textbox(x, y, w, h)
        tf = tb.text_frame
        tf.word_wrap = True
        for i, it in enumerate(items):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.space_after = Pt(gap)
            m = p.add_run()
            m.text = f"{marker}  "
            m.font.size, m.font.name, m.font.color.rgb, m.font.bold = Pt(size), FONT, BLUE, True
            r = p.add_run()
            r.text = it
            r.font.size, r.font.name, r.font.color.rgb = Pt(size), FONT, color
        return tb

    def rect(self, s, x, y, w, h, fill, shape=MSO_SHAPE.RECTANGLE):
        r = s.shapes.add_shape(shape, x, y, w, h)
        r.fill.solid()
        r.fill.fore_color.rgb = fill
        r.line.fill.background()
        r.shadow.inherit = False
        if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
            r.adjustments[0] = 0.08
        return r

    def header(self, s, title, kicker=None):
        self.rect(s, 0, 0, SW, Inches(0.12), BLUE)
        if kicker:
            self.text(s, Inches(0.55), Inches(0.32), Inches(10), Inches(0.35), kicker.upper(),
                      11, BLUE, True)
        self.text(s, Inches(0.55), Inches(0.55), Inches(12.2), Inches(0.75), title, 28, INK, True)
        self.footer(s)

    def footer(self, s):
        m = self.a["meta"]
        self.text(s, Inches(0.55), Inches(7.05), Inches(8), Inches(0.3),
                  f"Tech & Salesforce Skill Trends  ·  {m['week']}  ·  {m['total_items']:,} items analyzed",
                  9, INK_2)
        self.text(s, Inches(12.0), Inches(7.05), Inches(0.8), Inches(0.3), str(self.n), 9, INK_2,
                  align=PP_ALIGN.RIGHT)

    def image(self, s, name, x, y, max_w, max_h):
        path = self.charts / f"{name}.png"
        if not path.exists():
            self.text(s, x, y, max_w, Inches(0.5), f"(chart '{name}' unavailable this run)", 12, INK_2)
            return
        with Image.open(path) as im:
            ratio = im.width / im.height
        w, h = max_w, int(max_w / ratio)
        if h > max_h:
            h, w = max_h, int(max_h * ratio)
        s.shapes.add_picture(str(path), x + (max_w - w) // 2, y, Emu(w), Emu(h))

    def insight_panel(self, s, heading, points, x=Inches(9.45), y=Inches(1.45),
                      w=Inches(3.4), h=Inches(5.35)):
        self.rect(s, x, y, w, h, CARD, MSO_SHAPE.ROUNDED_RECTANGLE)
        self.text(s, x + Inches(0.25), y + Inches(0.2), w - Inches(0.5), Inches(0.4), heading, 14, NAVY, True)
        self.bullets(s, x + Inches(0.2), y + Inches(0.7), w - Inches(0.4), h - Inches(0.9),
                     points, 12, INK, gap=10)

    def chart_slide(self, kicker, title, chart, heading, points):
        s = self.slide()
        self.header(s, title, kicker)
        self.image(s, chart, Inches(0.45), Inches(1.45), Inches(8.8), Inches(5.4))
        self.insight_panel(s, heading, [p for p in points if p][:5])
        return s

    def link_run(self, p, text, url, size=12, color=BLUE, bold=False):
        r = p.add_run()
        r.text = text
        r.font.size, r.font.name, r.font.color.rgb, r.font.bold = Pt(size), FONT, color, bold
        if url:
            r.hyperlink.address = url
        return r

    def save(self):
        DECK.mkdir(parents=True, exist_ok=True)
        path = DECK / f"Skill_Trends_{run_date()}.pptx"
        self.prs.save(path)
        return path


# ---------- helpers on analysis ----------

def skill(a, name):
    return next((s for s in a["skills"] if s["skill"] == name), None)


def tech(a):
    return [s for s in a["skills"] if s["category"] != "Business & Soft Skills" and s["mentions"]]


def fmt_k(v):
    return f"${v/1000:.0f}k" if v else "n/a"


# ---------- slides ----------

def title_slide(d):
    a, m = d.a, d.a["meta"]
    s = d.slide(NAVY)
    d.rect(s, Inches(0.7), Inches(2.25), Inches(0.12), Inches(2.1), BLUE)
    kicker = "MONTHLY DEEP DIVE" if m.get("mode") == "monthly" else "WEEKLY INTELLIGENCE BRIEF"
    d.text(s, Inches(1.05), Inches(2.1), Inches(11), Inches(0.5), kicker, 14, SOFT_BLUE, True)
    d.text(s, Inches(1.05), Inches(2.55), Inches(11.5), Inches(1.2),
           "Tech & Salesforce Skill Trends", 48, WHITE, True)
    d.text(s, Inches(1.05), Inches(3.65), Inches(11), Inches(0.6),
           "What's in demand, what's rising, and what to learn next", 22, SOFT_BLUE)
    run = date.fromisoformat(m["run_date"]).strftime("%B %d, %Y")
    d.text(s, Inches(1.05), Inches(5.6), Inches(11), Inches(0.4),
           f"{run}  ·  {m['week']}  ·  {m['total_items']:,} posts, videos, articles & job postings "
           f"from {len(m['source_counts'])} sources", 14, WHITE)
    # decorative bar motif (mini "chart" as an image element)
    for i, hgt in enumerate([0.9, 1.4, 1.1, 1.9, 1.6, 2.4]):
        d.rect(s, Inches(10.4 + i * 0.42), Inches(6.7 - hgt), Inches(0.28), Inches(hgt),
               BLUE if i < 5 else ORANGE)


def summary_slide(d):
    a = d.a
    s = d.slide()
    d.header(s, "Executive summary", "This week at a glance")
    tiles = [
        (f"{a['meta']['total_items']:,}", "items analyzed"),
        (f"{a['jobs']['total_postings']:,}", "tech job postings"),
        (str(len(a['meta']['source_counts'])), "live data sources"),
        (str(a['meta']['taxonomy_size']), "skills tracked"),
    ]
    for i, (v, lbl) in enumerate(tiles):
        x = Inches(0.55 + i * 3.1)
        d.rect(s, x, Inches(1.45), Inches(2.85), Inches(1.35), CARD, MSO_SHAPE.ROUNDED_RECTANGLE)
        d.text(s, x + Inches(0.25), Inches(1.55), Inches(2.4), Inches(0.75), v, 34, NAVY, True)
        d.text(s, x + Inches(0.25), Inches(2.3), Inches(2.4), Inches(0.4), lbl, 13, INK_2)
    d.text(s, Inches(0.55), Inches(3.1), Inches(12), Inches(0.4), "Key takeaways", 16, NAVY, True)
    d.bullets(s, Inches(0.55), Inches(3.55), Inches(12.2), Inches(3.4), a["takeaways"], 15, gap=7)


def methodology_slide(d):
    a, m = d.a, d.a["meta"]
    s = d.slide()
    d.header(s, "How this report is built", "Methodology & sources")
    d.image(s, "sources", Inches(0.45), Inches(1.45), Inches(5.6), Inches(5.4))
    pts = [
        "Collect: YouTube, Medium, Dev.to, Reddit, Hacker News, ecosystem blogs (content); "
        "Adzuna, USAJobs, Remotive, Arbeitnow, RemoteOK, HN Who's Hiring (jobs); "
        "Stack Exchange, GitHub (community); Google Trends (search interest).",
        f"Match: {m['taxonomy_size']} canonical skills with ~500 aliases, matched on word boundaries.",
        "Score (0-100): 50% job demand (share of tech postings) + 30% content buzz "
        "(engagement-weighted, averaged across sources) + 20% community activity.",
        "Momentum: week-over-week vs. the history sheet; Google Trends is the proxy until history exists.",
        "Emerging terms: product-like names not yet in the taxonomy, seen in 2+ sources.",
    ]
    if m["missing_sources"]:
        pts.append("Not available this run: " + ", ".join(m["missing_sources"]) +
                   " (missing API keys or blocked) - scores re-weight automatically.")
    d.bullets(s, Inches(6.4), Inches(1.5), Inches(6.4), Inches(5.4), pts, 13, gap=9)


def top_skills_slide(d):
    t = tech(d.a)
    ai = [x for x in t if x["category"] == "AI & ML"]
    d.chart_slide("Overall ranking", "The skills that matter most right now", "top_skills", "What stands out", [
        f"{t[0]['skill']} leads the blended ranking, appearing in {t[0]['job_mentions']} tech postings.",
        f"{sum(1 for x in t[:20] if x['category'] == 'AI & ML')} of the top 20 are AI & ML skills; "
        f"{ai[0]['skill']} is #{ai[0]['rank']} overall." if ai else None,
        rank_note(d.a),
        "Color shows category; score blends demand, buzz and community activity.",
    ])


def rank_note(a):
    ch = a.get("changes") or {}
    if ch.get("new_top20"):
        return "New in the top 20 this week: " + ", ".join(ch["new_top20"][:3]) + "."
    up = [m for m in ch.get("rank_moves", []) if m["change"] > 0][:2]
    if up:
        return "Climbing: " + ", ".join(f"{m['skill']} (#{m['prev_rank']} -> #{m['rank']})" for m in up) + "."
    return None


def movers_slide(d):
    a = d.a
    if a["meta"]["history_weeks"]:
        mv = sorted((s for s in a["skills"] if s.get("momentum") and s["category"] != SOFT),
                    key=lambda s: -s["momentum"]["wow"])
        pts = [f"Up: {', '.join(s['skill'] for s in mv[:3])}.",
               f"Down: {', '.join(s['skill'] for s in mv[-3:])}.",
               f"Based on {a['meta']['history_weeks']} prior week(s) of history."]
    else:
        gt = sorted(((k, v["change_pct"]) for k, v in a["google_trends"].items()
                     if v.get("change_pct") is not None), key=lambda kv: -kv[1])
        pts = ["First run: week-over-week momentum starts next week. Google search interest is the proxy for now."]
        if gt:
            pts += [f"Rising search interest: {', '.join(k for k, v in gt[:3] if v > 0) or 'none'}.",
                    f"Cooling: {', '.join(k for k, _ in gt[-3:])}.",
                    "Search interest is a leading indicator of learning demand, not hiring."]
    d.chart_slide("Momentum", "What's rising and what's cooling", "movers", "Reading the trend", pts)


def salesforce_slides(d):
    a = d.a
    sf = [s for s in a["skills"] if s["category"] == "Salesforce Platform" and s["mentions"]]
    if not sf:
        return
    by_buzz = sorted(sf, key=lambda s: -s["buzz"])
    by_jobs = sorted(sf, key=lambda s: -s["job_mentions"])
    d.chart_slide("Salesforce deep dive", "Salesforce ecosystem: where the energy is", "salesforce",
                  "Salesforce signals", [
                      f"Most talked about: {', '.join(s['skill'] for s in by_buzz[:3])}.",
                      f"Most requested in postings: {', '.join(s['skill'] for s in by_jobs[:3] if s['job_mentions'])}.",
                      f"{a['jobs']['salesforce_postings']} collected tech postings mention a Salesforce skill"
                      + (" - free remote boards under-index Salesforce roles; Adzuna keys add depth." if
                         a['jobs']['salesforce_postings'] < 100 else "."),
                      sf_mover(sf),
                  ])
    gt = a["google_trends"]
    sf_kw = [k for k in list(gt)[:5]]
    if sf_kw:
        pts = [f"{k}: {gt[k]['change_pct']:+.0f}% (last 6 weeks vs. the 6 before)" for k in sf_kw[:4]
               if gt[k].get("change_pct") is not None]
        peak = trend_peak(gt[sf_kw[0]]["series"])
        if peak:
            pts.append(f"Search peaked the week of {peak}; a big event spike (e.g. Dreamforce) inflates the "
                       "baseline, so a drop afterwards is a return to normal, not lost interest.")
        d.chart_slide("Salesforce deep dive", "Search interest in Salesforce products", "google_trends",
                      "Search momentum", pts[:5])


def sf_mover(sf):
    mv = sorted((s for s in sf if s.get("momentum")), key=lambda s: -s["momentum"]["wow"])
    if not mv:
        return None
    up, down = mv[0], mv[-1]
    out = []
    if up["momentum"]["wow"] > 0:
        out.append(f"{up['skill']} gained the most this week (+{up['momentum']['wow']:.1f} pts)")
    if down["momentum"]["wow"] < 0 and down is not up:
        out.append(f"{down['skill']} cooled most ({down['momentum']['wow']:.1f})")
    return ("; ".join(out) + ".") if out else None


def trend_peak(series):
    """Start date of the 7-day window with the highest mean, if it stands out (>1.5x median week)."""
    vals = [v for _, v in series]
    if len(vals) < 21:
        return None
    weeks = [(series[i][0], sum(vals[i:i + 7]) / 7) for i in range(0, len(vals) - 6, 7)]
    med = sorted(w for _, w in weeks)[len(weeks) // 2] or 1
    d0, top = max(weeks, key=lambda w: w[1])
    return date.fromisoformat(d0).strftime("%b %d") if top > 1.5 * med else None


def ai_data_cloud_slide(d):
    a = d.a
    best = {c: next((s for s in a["skills"] if s["category"] == c and s["mentions"]), None)
            for c in ("AI & ML", "Data", "Cloud & DevOps")}
    pts = [f"{c}: {s['skill']} leads (score {s['composite']:.0f})." for c, s in best.items() if s]
    mcp = skill(a, "Model Context Protocol (MCP)")
    if mcp and mcp["mentions"]:
        pts.append(f"MCP shows up in {mcp['mentions']} items - agent tooling is now a mainstream topic.")
    d.chart_slide("Adjacent areas", "AI, Data & Cloud: the adjacent skill stack", "ai_data_cloud",
                  "Highlights", pts)


def category_slide(d):
    ct = d.a["category_totals"]
    total = sum(ct.values()) or 1
    pts = [f"{c}: {v/total*100:.0f}% of total attention." for c, v in list(ct.items())[:4]]
    d.chart_slide("Category view", "Where the attention is going", "category_share", "Category share", pts)


def jobs_slides(d):
    a = d.a
    j = a.get("jobs_month") or a["jobs"]
    pooled = f" Pooled over the last {j['weeks_pooled']} weekly runs." if a.get("jobs_month") else ""
    paid = sorted(((k, v) for k, v in j["salary"].items()), key=lambda kv: -kv[1]["median"])
    pts = [f"{k}: {fmt_k(v['median'])} median (n={v['n']})" for k, v in paid[:4]]
    pts.append("US salaries only (Adzuna US, USAJobs, RemoteOK); advertised ranges, not offers." + pooled)
    d.chart_slide("Job market", "Demand vs. pay", "demand_salary", "Top-paying skills", pts)

    boards = ", ".join(f"{k} {v}" for k, v in sorted(j["postings_by_board"].items(), key=lambda kv: -kv[1]))
    pts = [f"{j['overall_remote_share']*100:.0f}% of {j['total_postings']:,} collected tech postings are remote."
           if j.get("overall_remote_share") is not None else None,
           f"Tech postings by board: {boards}.",
           "Remote-only boards (Remotive, RemoteOK) inflate remote share - compare skills, not the absolute number."]
    if j.get("top_locations"):
        pts.append("Top hubs: " + ", ".join(l for l, _ in j["top_locations"][:4]) + ".")
    d.chart_slide("Job market", "Remote work & hiring hubs", "remote_locations", "Where the jobs are", pts)

    pairs = j["cooccurrence"]["pairs"][:4]
    d.chart_slide("Job market", "Skills employers bundle together", "cooccurrence", "Winning combinations",
                  [f"{x} + {y}: {c} postings" for x, y, c in pairs] +
                  ["Learn skills in these bundles - postings rarely ask for one in isolation."])


def emerging_slide(d):
    e = d.a["emerging_terms"]
    d.chart_slide("Early signals", "Emerging terms to watch", "emerging", "Candidates", [
        "Product/tool names gaining mentions across 2+ sources that aren't yet tracked skills.",
        "Top signals: " + ", ".join(x["term"] for x in e[:6]) + "." if e else None,
        "Review monthly; promote real skills into tools/config/skills_taxonomy.yaml.",
    ])


def working_slides(d):
    a = d.a
    sent = [s for s in a["skills"] if s.get("sentiment") is not None
            and s["category"] != "Business & Soft Skills"][:14]
    if sent:
        pos = sorted(sent, key=lambda s: -s["sentiment"])
        d.chart_slide("What's working", "How practitioners feel", "sentiment", "Sentiment read", [
            f"Most positive: {', '.join(s['skill'] for s in pos[:3])}.",
            f"Most mixed: {', '.join(s['skill'] for s in pos[-2:])}.",
            "VADER sentiment over Reddit, HN, Medium, Dev.to and blog text mentioning each skill.",
        ])
    tc = a["top_content"]
    if not tc:
        return
    s = d.slide()
    d.header(s, "Top-performing content this week", "What's working")
    cols = list(tc.items())[:4]
    cw = Inches(3.0)
    for i, (src, rows) in enumerate(cols):
        x = Inches(0.55 + i * 3.1)
        d.rect(s, x, Inches(1.45), cw - Inches(0.1), Inches(5.4), CARD, MSO_SHAPE.ROUNDED_RECTANGLE)
        d.text(s, x + Inches(0.2), Inches(1.6), cw, Inches(0.4), SOURCE_NAMES.get(src, src.title()),
               15, NAVY, True)
        tb = s.shapes.add_textbox(x + Inches(0.15), Inches(2.05), cw - Inches(0.4), Inches(4.7))
        tf = tb.text_frame
        tf.word_wrap = True
        for k, r in enumerate(rows[:4]):
            p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
            p.space_after = Pt(2)
            title = r["title"] if len(r["title"]) < 80 else r["title"][:77] + "..."
            d.link_run(p, title, r["url"], 11, INK, True)
            e = r["engagement"]
            stat = (f"{e['views']:,} views" if e["views"] else
                    f"{e['likes'] + e['score']:,} reactions, {e['comments']} comments"
                    if e["likes"] + e["score"] + e["comments"] else "")
            meta = " · ".join(x for x in [stat, ", ".join(r["skills"][:2])] if x)
            p2 = tf.add_paragraph()
            p2.space_after = Pt(9)
            d.link_run(p2, meta or " ", None, 9, INK_2)


def learning_slides(d):
    a, recs = d.a, d.a["recommendations"]
    s = d.slide()
    d.header(s, "What to learn next", "Recommended learning paths")
    tiers = [("Learn now", "High demand + rising", recs["learn_now"], BLUE),
             ("Watch & experiment", "High buzz, demand still forming", recs["watch"], ORANGE),
             ("Foundational", "Steady, broad demand", recs["foundational"], AQUA)]
    for i, (name, sub, rows, color) in enumerate(tiers):
        x = Inches(0.55 + i * 4.15)
        w = Inches(3.95)
        d.rect(s, x, Inches(1.45), w, Inches(5.4), CARD, MSO_SHAPE.ROUNDED_RECTANGLE)
        d.rect(s, x, Inches(1.45), w, Inches(0.1), color)
        d.text(s, x + Inches(0.25), Inches(1.65), w, Inches(0.4), name, 18, NAVY, True)
        d.text(s, x + Inches(0.25), Inches(2.05), w, Inches(0.3), sub, 11, INK_2)
        tb = s.shapes.add_textbox(x + Inches(0.2), Inches(2.5), w - Inches(0.4), Inches(4.2))
        tf = tb.text_frame
        tf.word_wrap = True
        for k, r in enumerate(rows[:5]):
            p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
            d.link_run(p, r["skill"], r["learn"], 14, BLUE, True)
            detail = r["category"] + (f" · {r['cert']}" if r.get("cert") else "") + (
                f" · {fmt_k(r['salary_median'])}" if r.get("salary_median") else "")
            p2 = tf.add_paragraph()
            p2.space_after = Pt(8)
            d.link_run(p2, detail, None, 10, INK_2)

    sf = sorted((x for x in a["skills"] if x["category"] == "Salesforce Platform" and x["mentions"]),
                key=lambda x: -(x["buzz"] + x["demand"]))[:6]
    if not sf:
        return
    s = d.slide()
    d.header(s, "A Salesforce upskilling path", "Recommended learning paths")
    steps = [("1", "Foundation", ["Salesforce Admin", "Salesforce Flow", "SOQL / SOSL"]),
             ("2", "Build", ["Apex", "Lightning Web Components", "Salesforce Integration"]),
             ("3", "AI & Data", ["Agentforce", "Data Cloud", "Einstein / Salesforce AI"]),
             ("4", "Scale & Lead", ["MuleSoft", "Salesforce DevOps", "Salesforce Architect"])]
    for i, (num, name, names) in enumerate(steps):
        x = Inches(0.55 + i * 3.12)
        d.rect(s, x, Inches(1.55), Inches(2.92), Inches(4.3), CARD, MSO_SHAPE.ROUNDED_RECTANGLE)
        c = d.rect(s, x + Inches(0.25), Inches(1.8), Inches(0.6), Inches(0.6), NAVY, MSO_SHAPE.OVAL)
        c.text_frame.text = num
        c.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
        f = c.text_frame.paragraphs[0].runs[0].font
        f.size, f.bold, f.color.rgb, f.name = Pt(18), True, WHITE, FONT
        d.text(s, x + Inches(1.0), Inches(1.88), Inches(1.9), Inches(0.5), name, 17, NAVY, True)
        tb = s.shapes.add_textbox(x + Inches(0.2), Inches(2.65), Inches(2.55), Inches(3.1))
        tf = tb.text_frame
        tf.word_wrap = True
        for k, nm in enumerate(names):
            sk = skill(a, nm)
            p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
            d.link_run(p, nm, sk["learn"] if sk else None, 13, BLUE, True)
            p2 = tf.add_paragraph()
            p2.space_after = Pt(8)
            meta = []
            if sk and sk.get("cert"):
                meta.append(sk["cert"])
            if sk:
                meta.append(f"buzz {sk['buzz']:.0f} · {sk['job_mentions']} postings")
            d.link_run(p2, " · ".join(meta), None, 9, INK_2)
        if i < 3:
            d.rect(s, x + Inches(2.95), Inches(3.55), Inches(0.14), Inches(0.3), BLUE, MSO_SHAPE.RIGHT_ARROW)
    d.text(s, Inches(0.55), Inches(6.15), Inches(12.2), Inches(0.7),
           "This week's strongest Salesforce signals: " + ", ".join(x["skill"] for x in sf[:4]) +
           ". Skill names link to Trailhead.", 13, INK_2)


def caveats_slide(d):
    m = d.a["meta"]
    s = d.slide()
    d.header(s, "Data notes & caveats", "Appendix")
    d.bullets(s, Inches(0.55), Inches(1.5), Inches(12.2), Inches(5.3), [
        "Content sources show what creators and practitioners discuss - not what employers pay for. "
        "That's why job demand carries 50% of the score.",
        "Job boards are free tiers: remote-only boards over-represent remote roles; Arbeitnow skews to Europe. "
        "Adzuna (US/UK/India) adds salaries and broader coverage when its free key is set.",
        "Medium RSS returns only the ~10 newest posts per tag; volume grows as weekly history accumulates.",
        "Skill matching is keyword-based (no LLM). Ambiguous words are disambiguated in the taxonomy; "
        "some false positives/negatives remain.",
        "Google Trends via pytrends is unofficial and can be rate-limited; the run continues without it.",
        "Sources missing this run: " + (", ".join(m["missing_sources"]) or "none") + ".",
        f"Run date {m['run_date']} ({m['week']}); history weeks available: {m['history_weeks']}.",
    ], 14, gap=10)


def changes_slide(d):
    """Idea 1: what is different from last week (generated from history + last analysis)."""
    a = d.a
    ch = a.get("changes") or {}
    s = d.slide()
    d.header(s, "What changed this week", "Week over week")
    heads = ch.get("headlines") or ["First tracked week: changes start appearing from next week."]
    d.bullets(s, Inches(0.55), Inches(1.5), Inches(7.9), Inches(5.2), heads[:6], 16, gap=12)
    x, y, w, h = Inches(8.85), Inches(1.45), Inches(4.0), Inches(5.35)
    d.rect(s, x, y, w, h, CARD, MSO_SHAPE.ROUNDED_RECTANGLE)
    d.text(s, x + Inches(0.25), y + Inches(0.2), w, Inches(0.4), "Rank moves (top 30)", 14, NAVY, True)
    tb = s.shapes.add_textbox(x + Inches(0.2), y + Inches(0.7), w - Inches(0.4), Inches(2.6))
    tf = tb.text_frame
    tf.word_wrap = True
    moves = ch.get("rank_moves", [])[:6]
    for k, m in enumerate(moves or [{"skill": "No rank changes", "change": 0}]):
        p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
        p.space_after = Pt(4)
        if m["change"]:
            d.link_run(p, f"{m['change']:+d}  ", None, 12, AQUA if m["change"] > 0 else ORANGE, True)
            d.link_run(p, f"{m['skill']}  ", None, 12, INK, True)
            d.link_run(p, f"#{m['prev_rank']} -> #{m['rank']}", None, 11, INK_2)
        else:
            d.link_run(p, m["skill"], None, 12, INK_2)
    tiers = ch.get("tier_changes", [])
    d.text(s, x + Inches(0.25), y + Inches(3.3), w, Inches(0.4), "Learning-tier changes", 14, NAVY, True)
    d.bullets(s, x + Inches(0.2), y + Inches(3.75), w - Inches(0.4), Inches(1.5),
              [f"{t['skill']}: {t['from']} -> {t['to']}" for t in tiers[:4]] or ["None - tiers unchanged."],
              11, gap=3)
    missing = a["meta"].get("missing_sources")
    if missing:
        d.text(s, Inches(0.55), Inches(6.6), Inches(8), Inches(0.35),
               "Sources missing this run: " + ", ".join(missing) + " (scores re-weight automatically).", 10, INK_2)


def action_slide(d):
    """Idea 8: one concrete thing to do this week (+ a Salesforce one)."""
    wa = d.a.get("weekly_action") or {}
    if not wa:
        return
    s = d.slide()
    d.header(s, "Your action for this week", "One thing to do")
    cards = [("Tech skill", wa.get("general"), BLUE), ("Salesforce skill", wa.get("salesforce"), AQUA)]
    cards = [c for c in cards if c[1]]
    cw = Inches(12.2 / len(cards) - 0.15)
    for i, (label, c, color) in enumerate(cards):
        x = Inches(0.55) + i * (cw + Inches(0.3))
        y = Inches(1.45)
        d.rect(s, x, y, cw, Inches(5.35), CARD, MSO_SHAPE.ROUNDED_RECTANGLE)
        d.rect(s, x, y, cw, Inches(0.1), color)
        d.text(s, x + Inches(0.3), y + Inches(0.25), cw, Inches(0.3), label.upper(), 11, color, True)
        tb = s.shapes.add_textbox(x + Inches(0.3), y + Inches(0.55), cw - Inches(0.6), Inches(0.6))
        d.link_run(tb.text_frame.paragraphs[0], c["skill"], c["learn"], 26, NAVY, True)
        facts = [c["why"] + (f" ({c['wow']:+.1f} pts this week)." if c.get("wow") else ".")]
        if c.get("job_mentions"):
            facts.append(f"Named in {c['job_mentions']} tech postings this week"
                         + (f"; median advertised pay {fmt_k(c['salary_median'])}." if c.get("salary_median") else "."))
        if c.get("pair"):
            facts.append(f"Employers most often pair it with {c['pair']} ({c['pair_count']} postings).")
        d.bullets(s, x + Inches(0.3), y + Inches(1.35), cw - Inches(0.6), Inches(2.0), facts, 13, gap=6)
        d.text(s, x + Inches(0.3), y + Inches(3.35), cw, Inches(0.3), "Do this week", 14, NAVY, True)
        tb = s.shapes.add_textbox(x + Inches(0.3), y + Inches(3.7), cw - Inches(0.6), Inches(1.5))
        tf = tb.text_frame
        tf.word_wrap = True
        site = "Trailhead module" if "trailhead" in (c["learn"] or "") else "free course"
        steps = [(f"Start the {site} (link)", c["learn"])]
        if c.get("cert"):
            steps.append((f"Check the exam guide for {c['cert']}", None))
        if c.get("read"):
            t = c["read"]["title"]
            steps.append(("Read: " + (t if len(t) < 60 else t[:57] + "..."), c["read"]["url"]))
        for k, (txt, url) in enumerate(steps):
            p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
            p.space_after = Pt(5)
            d.link_run(p, f"{k + 1}.  ", None, 12, color, True)
            d.link_run(p, txt, url, 12, BLUE if url else INK)


def closing_slide(d):
    s = d.slide(NAVY)
    d.text(s, Inches(1.05), Inches(3.0), Inches(11), Inches(1.0), "Thank you", 44, WHITE, True)
    m = d.a["meta"]
    nxt = "Monthly deep dive (jobs, pay, learning paths) arrives with the first report of next month." \
        if m.get("mode") != "monthly" else "Weekly briefs resume next Monday."
    d.text(s, Inches(1.05), Inches(4.0), Inches(11), Inches(0.5),
           f"Tech & Salesforce Skill Trends · {m['week']} · {m['total_items']:,} items analyzed", 14, SOFT_BLUE)
    d.text(s, Inches(1.05), Inches(4.45), Inches(11), Inches(0.5), nxt, 13, SOFT_BLUE)


# Weekly: only slides whose message changes week to week. Monthly adds the slow-moving views.
WEEKLY = (title_slide, changes_slide, top_skills_slide, movers_slide, salesforce_slides,
          working_slides, action_slide, closing_slide)
MONTHLY = (title_slide, changes_slide, top_skills_slide, movers_slide, salesforce_slides,
           ai_data_cloud_slide, category_slide, jobs_slides, working_slides, learning_slides,
           action_slide, methodology_slide, caveats_slide, closing_slide)


def main():
    a = json.loads((ANALYSIS / f"analysis_{run_date()}.json").read_text())
    d = Deck(a)
    mode = a["meta"].get("mode") or report_mode()
    a["meta"]["mode"] = mode
    for fn in (MONTHLY if mode == "monthly" else WEEKLY):
        try:
            fn(d)
        except Exception as e:
            L.exception("slide %s failed: %s", fn.__name__, e)
    path = d.save()
    L.info("%s deck: %d slides -> %s", mode, d.n, path.name)
    print(path)


if __name__ == "__main__":
    main()
