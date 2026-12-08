"""Render deck charts as PNGs from the analysis JSON -> .tmp/charts/<date>/*.png

Palette/marks follow the dataviz skill's validated light-mode reference palette:
categorical slots in fixed order, one-hue sequential (blue), blue<->red diverging with a
gray midpoint, text in ink tokens (never series colors), recessive grid, no dual axes.
"""
import json
import math

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402

from common import ANALYSIS, CHARTS, TMP, log, run_date  # noqa: E402

L = log("charts")

SURFACE = "#fcfcfb"
INK = "#0b0b0b"
INK_2 = "#52514e"
GRID = "#e4e3de"
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#4a3aa7", "#e34948"]
BLUE, RED, NEUTRAL = "#2a78d6", "#e34948", "#f0efec"
SEQ = LinearSegmentedColormap.from_list("seq", ["#f4f8fd", "#cde2fb", "#86b6ef", "#3987e5",
                                                "#1c5cab", "#0d366b"])
CATEGORY_COLOR = {  # fixed entity -> slot mapping so a category keeps its color everywhere
    "Salesforce Platform": SERIES[0], "AI & ML": SERIES[1], "Data": SERIES[2],
    "Cloud & DevOps": SERIES[3], "Security": SERIES[4], "Languages & Frameworks": SERIES[5],
    "Business & Soft Skills": SERIES[6],
}
W, H = 12, 6.2

plt.rcParams.update({
    "font.family": ["Helvetica Neue", "Helvetica", "Arial", "DejaVu Sans"],
    "font.size": 12, "axes.titlesize": 15, "axes.titleweight": "bold",
    "axes.titlecolor": INK, "axes.labelcolor": INK_2, "axes.edgecolor": GRID,
    "xtick.color": INK_2, "ytick.color": INK, "axes.facecolor": SURFACE,
    "figure.facecolor": SURFACE, "savefig.facecolor": SURFACE, "axes.grid": False,
    "axes.spines.top": False, "axes.spines.right": False, "legend.frameon": False,
})


def out_dir():
    d = CHARTS / run_date()
    d.mkdir(parents=True, exist_ok=True)
    return d


def save(fig, name):
    path = out_dir() / f"{name}.png"
    fig.savefig(path, dpi=200, bbox_inches="tight", pad_inches=0.25)
    plt.close(fig)
    return path.name


def hgrid(ax, axis="x"):
    ax.grid(axis=axis, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.spines["left" if axis == "x" else "bottom"].set_visible(axis != "x")
    ax.tick_params(length=0)


def hbar(ax, labels, values, color=BLUE, fmt="{:.0f}", label_values=True, xlim=None):
    y = np.arange(len(labels))[::-1]
    ax.barh(y, values, height=0.62, color=color, edgecolor=SURFACE, linewidth=2)
    ax.set_yticks(y, labels)
    hgrid(ax, "x")
    if xlim:
        ax.set_xlim(*xlim)
    if label_values:
        vmax = max(values) if len(values) else 1
        for yi, v in zip(y, values):
            ax.text(v + vmax * 0.01, yi, fmt.format(v), va="center", ha="left", color=INK_2, fontsize=10)


def empty(name, title, msg):
    fig, ax = plt.subplots(figsize=(W, H))
    ax.axis("off")
    ax.set_title(title, loc="left")
    ax.text(0.5, 0.5, msg, ha="center", va="center", color=INK_2, fontsize=14, wrap=True,
            transform=ax.transAxes)
    return save(fig, name)


# ---------- charts ----------

def top_skills(a, n=20):
    s = [x for x in a["skills"] if x["mentions"] and x["category"] != "Business & Soft Skills"][:n]
    fig, ax = plt.subplots(figsize=(W, H + 1.2))
    y = np.arange(len(s))[::-1]
    colors = [CATEGORY_COLOR[x["category"]] for x in s]
    ax.barh(y, [x["composite"] for x in s], height=0.66, color=colors, edgecolor=SURFACE, linewidth=2)
    ax.set_yticks(y, [x["skill"] for x in s])
    for yi, x in zip(y, s):
        ax.text(x["composite"] + 0.8, yi, f"{x['composite']:.0f}", va="center", color=INK_2, fontsize=10)
    hgrid(ax)
    ax.set_xlabel("Composite score (0-100): 50% job demand, 30% content buzz, 20% community")
    ax.set_title(f"Top {len(s)} technical skills this week", loc="left")
    cats = list(dict.fromkeys(x["category"] for x in s))
    handles = [plt.Rectangle((0, 0), 1, 1, color=CATEGORY_COLOR[c]) for c in cats]
    ax.legend(handles, cats, loc="lower right", fontsize=10, labelcolor=INK_2)
    return save(fig, "top_skills")


def movers(a):
    has_hist = a["meta"]["history_weeks"] > 0
    if has_hist:
        rows = [(x["skill"], x["momentum"]["wow"]) for x in a["skills"]
                if x.get("momentum") and x["category"] != "Business & Soft Skills"]
        rows = sorted(rows, key=lambda r: r[1])
        rows = rows[:7] + rows[-8:] if len(rows) > 15 else rows
        title, xlabel, fmt = "Biggest movers week-over-week", "Change in composite score (pts)", "{:+.1f}"
    else:
        rows = sorted(((k, v["change_pct"]) for k, v in a["google_trends"].items()
                       if v.get("change_pct") is not None), key=lambda r: r[1])
        title = "Search-interest momentum (Google Trends, last 6 wks vs prior 6 wks)"
        xlabel, fmt = "Change in search interest (%)", "{:+.0f}%"
    if not rows:
        return empty("movers", "Momentum", "Baseline week: momentum appears from the second weekly run.")
    fig, ax = plt.subplots(figsize=(W, H))
    labels, vals = zip(*rows)
    y = np.arange(len(rows))
    ax.barh(y, vals, height=0.62, color=[BLUE if v >= 0 else RED for v in vals],
            edgecolor=SURFACE, linewidth=2)
    ax.axvline(0, color=INK_2, linewidth=1)
    ax.set_yticks(y, labels)
    span = max(abs(v) for v in vals) or 1
    for yi, v in zip(y, vals):
        ax.text(v + (span * 0.02 if v >= 0 else -span * 0.02), yi, fmt.format(v), va="center",
                ha="left" if v >= 0 else "right", color=INK_2, fontsize=10)
    ax.set_xlim(-span * 1.25, span * 1.25)
    hgrid(ax)
    ax.set_xlabel(xlabel)
    ax.set_title(title, loc="left")
    return save(fig, "movers")


def category_panel(a, categories, name, title, n=8):
    fig, axes = plt.subplots(1, len(categories), figsize=(W, H), sharex=False)
    axes = np.atleast_1d(axes)
    for ax, cat in zip(axes, categories):
        s = [x for x in a["skills"] if x["category"] == cat and x["mentions"]][:n]
        if not s:
            ax.axis("off")
            continue
        hbar(ax, [x["skill"] for x in s], [x["composite"] for x in s], CATEGORY_COLOR[cat])
        ax.set_title(cat, loc="left", fontsize=13)
        ax.tick_params(axis="y", labelsize=10)
    fig.suptitle(title, x=0.01, ha="left", fontsize=15, fontweight="bold", color=INK)
    fig.tight_layout()
    return save(fig, name)


def salesforce(a, n=12):
    s = [x for x in a["skills"] if x["category"] == "Salesforce Platform" and x["mentions"]][:n]
    if not s:
        return empty("salesforce", "Salesforce skills", "No Salesforce mentions found this week.")
    fig, axes = plt.subplots(1, 2, figsize=(W, H), sharey=True)
    labels = [x["skill"] for x in s]
    hbar(axes[0], labels, [x["job_mentions"] for x in s], SERIES[0])
    axes[0].set_title("Job postings mentioning skill", loc="left", fontsize=13)
    hbar(axes[1], labels, [x["buzz"] for x in s], SERIES[0])
    axes[1].set_title("Content buzz (0-100, engagement-weighted)", loc="left", fontsize=13)
    fig.suptitle("Salesforce ecosystem: demand vs. buzz", x=0.01, ha="left", fontsize=15,
                 fontweight="bold", color=INK)
    fig.tight_layout()
    return save(fig, "salesforce")


def category_share(a):
    hist_p = TMP / "history" / "skills.csv"
    hist = pd.read_csv(hist_p) if hist_p.exists() else pd.DataFrame()
    if not hist.empty and hist["week"].nunique() >= 3:
        pv = hist.groupby(["week", "category"])["composite"].sum().unstack(fill_value=0)
        pv = pv.div(pv.sum(axis=1), axis=0) * 100
        cats = [c for c in CATEGORY_COLOR if c in pv.columns]
        fig, ax = plt.subplots(figsize=(W, H))
        ax.stackplot(range(len(pv)), *[pv[c] for c in cats], labels=cats,
                     colors=[CATEGORY_COLOR[c] for c in cats], edgecolor=SURFACE, linewidth=2)
        ax.set_xticks(range(len(pv)), pv.index, rotation=0)
        ax.set_ylim(0, 100)
        ax.set_ylabel("Share of total composite score (%)")
        hgrid(ax, "y")
        ax.legend(loc="upper left", bbox_to_anchor=(1, 1), fontsize=10, labelcolor=INK_2)
        ax.set_title("Category share over time", loc="left")
        return save(fig, "category_share")
    tot = a["category_totals"]
    total = sum(tot.values()) or 1
    cats = list(tot)
    vals = [tot[c] / total * 100 for c in cats]
    fig, ax = plt.subplots(figsize=(W, H))
    y = np.arange(len(cats))[::-1]
    ax.barh(y, vals, height=0.6, color=[CATEGORY_COLOR[c] for c in cats], edgecolor=SURFACE, linewidth=2)
    ax.set_yticks(y, cats)
    for yi, v in zip(y, vals):
        ax.text(v + 0.5, yi, f"{v:.0f}%", va="center", color=INK_2, fontsize=11)
    hgrid(ax)
    ax.set_xlabel("Share of total composite score (%)")
    ax.set_title("Where the attention is: share by category (stacked trend appears after 3 weeks)",
                 loc="left")
    return save(fig, "category_share")


def demand_vs_salary(a):
    s = [x for x in a["skills"] if x.get("salary_median") and x["job_mentions"]
         and x["category"] != "Business & Soft Skills"]
    if len(s) < 5:
        return empty("demand_salary", "Job demand vs. advertised salary",
                     "Not enough salary data yet.\nAdd free Adzuna / USAJobs keys in .env to unlock this chart.")
    fig, ax = plt.subplots(figsize=(W, H))
    x = [v["job_mentions"] for v in s]
    yv = [v["salary_median"] / 1000 for v in s]
    size = [40 + 12 * math.sqrt(v["salary_n"]) * 4 for v in s]
    ax.scatter(x, yv, s=size, color=BLUE, alpha=0.75, edgecolor=SURFACE, linewidth=2)
    ax.set_xscale("log")
    top = sorted(s, key=lambda v: -(v["job_mentions"] * v["salary_median"]))[:14]
    for v in top:
        ax.annotate(v["skill"], (v["job_mentions"], v["salary_median"] / 1000), xytext=(6, 4),
                    textcoords="offset points", fontsize=10, color=INK)
    hgrid(ax, "y")
    ax.spines["left"].set_visible(True)
    ax.set_xlabel("Job postings mentioning skill (log scale)")
    ax.set_ylabel("Median advertised salary, US ($k)")
    ax.set_title("Job demand vs. advertised salary (bubble = salary sample size)", loc="left")
    return save(fig, "demand_salary")


def remote_and_locations(a):
    jobs = a["jobs"]
    rs = [(x["skill"], x["remote_share"] * 100) for x in a["skills"]
          if x.get("remote_share") is not None and x["job_mentions"] >= 5
          and x["category"] != "Business & Soft Skills"][:12]
    locs = jobs.get("top_locations") or []
    panels = 2 if locs else 1
    fig, axes = plt.subplots(1, panels, figsize=(W, H))
    axes = np.atleast_1d(axes)
    if rs:
        hbar(axes[0], [r[0] for r in rs], [r[1] for r in rs], BLUE, "{:.0f}%", xlim=(0, 110))
        axes[0].set_title("Remote share of postings, top skills", loc="left", fontsize=13)
    else:
        axes[0].axis("off")
    if locs:
        hbar(axes[1], [l[0] for l in locs], [l[1] for l in locs], SERIES[1])
        axes[1].set_title("Top posting locations (Adzuna/USAJobs)", loc="left", fontsize=13)
    fig.suptitle("Where the jobs are", x=0.01, ha="left", fontsize=15, fontweight="bold", color=INK)
    fig.tight_layout()
    return save(fig, "remote_locations")


def cooccurrence(a):
    co = a["jobs"]["cooccurrence"]
    sk = co["skills"][:12]
    if len(sk) < 4:
        return empty("cooccurrence", "Skill combinations", "Not enough job postings for co-occurrence.")
    idx = {k: i for i, k in enumerate(sk)}
    m = np.zeros((len(sk), len(sk)))
    for x, y, c in co["pairs"]:
        if x in idx and y in idx:
            m[idx[x], idx[y]] = m[idx[y], idx[x]] = c
    fig, ax = plt.subplots(figsize=(W, H + 0.8))
    mask = np.triu(np.ones_like(m, dtype=bool))
    shown = np.ma.array(m, mask=mask)
    im = ax.imshow(shown, cmap=SEQ, aspect="auto")
    ax.set_xticks(range(len(sk)), sk, rotation=40, ha="right", fontsize=10)
    ax.set_yticks(range(len(sk)), sk, fontsize=10)
    vmax = m.max() or 1
    for i in range(len(sk)):
        for j in range(i):
            if m[i, j]:
                ax.text(j, i, int(m[i, j]), ha="center", va="center", fontsize=9,
                        color="#ffffff" if m[i, j] > vmax * 0.55 else INK)
    for sp in ax.spines.values():
        sp.set_visible(False)
    ax.tick_params(length=0)
    cb = fig.colorbar(im, ax=ax, fraction=0.03, pad=0.02)
    cb.outline.set_visible(False)
    cb.set_label("Postings mentioning both", color=INK_2)
    ax.set_title("Skills employers ask for together", loc="left")
    return save(fig, "cooccurrence")


def emerging(a, n=15):
    e = a["emerging_terms"][:n]
    growth = a["meta"]["history_weeks"] > 0 and e and e[0].get("growth")
    e = sorted(e, key=lambda x: -(x["growth"] if growth else x["doc_freq"]))
    if not e:
        return empty("emerging", "Emerging terms", "Not enough content to detect emerging terms.")
    fig, ax = plt.subplots(figsize=(W, H))
    vals = [x["growth"] if growth else x["doc_freq"] for x in e]
    hbar(ax, [x["term"] for x in e], vals, SERIES[1], "{:.1f}x" if growth else "{:.0f}")
    ax.set_xlabel("Growth vs. trailing weeks" if growth else "Documents mentioning term (in >=2 sources)")
    ax.set_title("Emerging terms not yet in the skill taxonomy", loc="left")
    return save(fig, "emerging")


def google_trends(a):
    t = a["google_trends"]
    if not t:
        return empty("google_trends", "Search interest", "Google Trends unavailable this run.")
    kws = list(t)[:5]  # first keyword group = Salesforce products
    fig, ax = plt.subplots(figsize=(W, H))
    for i, kw in enumerate(kws):
        ser = t[kw]["series"]
        dates = pd.to_datetime([d for d, _ in ser])
        vals = [v for _, v in ser]
        ax.plot(dates, vals, color=SERIES[i], linewidth=2, label=kw)
    hgrid(ax, "y")
    ax.spines["left"].set_visible(False)
    ax.set_ylabel("Relative search interest (0-100)")
    ax.legend(loc="upper left", fontsize=10, labelcolor=INK_2, ncol=5)
    ax.set_title("Google search interest: Salesforce products (last 3 months)", loc="left")
    return save(fig, "google_trends")


def sources(a):
    c = sorted(a["meta"]["source_counts"].items(), key=lambda kv: -kv[1])
    fig, ax = plt.subplots(figsize=(7, 5.6))
    hbar(ax, [k for k, _ in c], [v for _, v in c], BLUE)
    ax.set_title("Items collected per source", loc="left", fontsize=13)
    return save(fig, "sources")


def sentiment(a, n=14):
    s = [x for x in a["skills"] if x.get("sentiment") is not None
         and x["category"] != "Business & Soft Skills"][:n]
    if not s:
        return empty("sentiment", "Sentiment", "Not enough community discussion for sentiment.")
    s = sorted(s, key=lambda x: x["sentiment"])
    fig, ax = plt.subplots(figsize=(W, H))
    y = np.arange(len(s))
    vals = [x["sentiment"] for x in s]
    ax.hlines(y, 0, vals, color=GRID, linewidth=2)
    ax.scatter(vals, y, s=90, color=[BLUE if v >= 0 else RED for v in vals],
               edgecolor=SURFACE, linewidth=2, zorder=3)
    ax.axvline(0, color=INK_2, linewidth=1)
    ax.set_yticks(y, [x["skill"] for x in s])
    for yi, v in zip(y, vals):
        ax.text(v + (0.03 if v >= 0 else -0.03), yi, f"{v:+.2f}", va="center",
                ha="left" if v >= 0 else "right", color=INK_2, fontsize=10)
    ax.set_xlim(-1, 1)
    hgrid(ax)
    ax.set_xlabel("Mean sentiment of community discussion (VADER, -1 to +1)")
    ax.set_title("How practitioners feel about top skills", loc="left")
    return save(fig, "sentiment")


def main():
    a = json.loads((ANALYSIS / f"analysis_{run_date()}.json").read_text())
    made = {}
    for fn in (top_skills, movers, salesforce, category_share, demand_vs_salary,
               remote_and_locations, cooccurrence, emerging, google_trends, sources, sentiment):
        try:
            made[fn.__name__] = fn(a)
        except Exception as e:
            L.exception("chart %s failed: %s", fn.__name__, e)
    made["ai_data_cloud"] = category_panel(a, ["AI & ML", "Data", "Cloud & DevOps"], "ai_data_cloud",
                                           "AI, Data & Cloud: top skills by composite score")
    (out_dir() / "manifest.json").write_text(json.dumps(made, indent=1))
    L.info("wrote %d charts -> %s", len(made), out_dir().relative_to(TMP.parent))


if __name__ == "__main__":
    main()
