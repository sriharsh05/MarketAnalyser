"""Email the weekly deck: Slides link + executive summary in the body, .pptx/.pdf attached.

    python tools/send_gmail.py              # sends to GMAIL_TO from .env
    python tools/send_gmail.py --preview    # writes .tmp/deck/email_<date>.html, sends nothing

Reads .tmp/analysis/analysis_<date>.json and (if present) .tmp/deck/publish_<date>.json.
Attachments are skipped if they would push the message past Gmail's 25 MB limit.
"""
import argparse
import base64
import html
import json
from email.message import EmailMessage
from pathlib import Path

import google_auth
from common import ANALYSIS, DECK, env, log, run_date

L = log("gmail")
MAX_ATTACH = 18e6  # base64 inflates ~33%; keeps the encoded message under 25 MB
TIER_LABELS = {"learn_now": "Learn now", "watch": "Watch", "foundational": "Foundational"}


def build_html(a, pub):
    link = pub.get("slides_url")
    heads = (a.get("changes") or {}).get("headlines") or a["takeaways"]
    items = "".join(f"<li>{html.escape(t)}</li>" for t in heads)
    wa = a.get("weekly_action") or {}
    action = "".join(f"<p style='margin:6px 0'><b>{lbl}:</b> <a href='{html.escape(c['learn'])}'>"
                     f"{html.escape(c['skill'])}</a> - {html.escape(c['why'])}.</p>"
                     for lbl, c in (("Tech", wa.get("general")), ("Salesforce", wa.get("salesforce"))) if c)
    action = f"<h3>Your action this week</h3>{action}" if action else ""
    tiers = ""
    for key, label in TIER_LABELS.items():
        recs = a["recommendations"].get(key, [])[:5]
        if recs:
            tiers += (f"<p style='margin:10px 0 2px'><b>{label}:</b> " +
                      ", ".join(f"<a href='{html.escape(r['learn'])}'>{html.escape(r['skill'])}</a>"
                                for r in recs) + "</p>")
    m = a["meta"]
    missing = (f"<p style='color:#a33'>Sources missing this week: {', '.join(m['missing_sources'])}</p>"
               if m.get("missing_sources") else "")
    button = (f"<p><a href='{link}' style='background:#2a78d6;color:#fff;padding:10px 18px;"
              f"border-radius:6px;text-decoration:none;font-weight:bold'>Open the deck in Google Slides</a></p>"
              if link else "")
    return f"""<div style="font-family:Helvetica,Arial,sans-serif;color:#0b0b0b;max-width:640px">
<h2 style="color:#0d366b;margin-bottom:4px">Tech &amp; Salesforce Skill Trends</h2>
<div style="color:#52514e">{'Monthly deep dive' if m.get('mode') == 'monthly' else 'Weekly brief'} · Week {m['week']} · {m['total_items']:,} items from {len(m['source_counts'])} sources</div>
{button}
<h3>What changed this week</h3><ul>{items}</ul>
{action}
<h3>What to learn</h3>{tiers}
{missing}
<p style="color:#52514e;font-size:12px">Automated weekly report. The full deck is attached (.pptx and PDF).</p>
</div>"""


def build_message(to, a, pub):
    msg = EmailMessage()
    msg["To"] = to
    msg["From"] = to
    kind = "Monthly deep dive" if a["meta"].get("mode") == "monthly" else "Skill Trends"
    msg["Subject"] = f"{kind} {a['meta']['week']}: " + ", ".join(
        r["skill"] for r in a["recommendations"].get("learn_now", [])[:3])
    heads = (a.get("changes") or {}).get("headlines") or a["takeaways"]
    msg.set_content("\n".join(["Tech & Salesforce Skill Trends", pub.get("slides_url", ""), ""] +
                              [f"- {t}" for t in heads]))
    msg.add_alternative(build_html(a, pub), subtype="html")
    total = 0
    pptx = Path(pub.get("pptx") or DECK / f"Skill_Trends_{run_date()}.pptx")
    pdf = Path(pub.get("pdf") or DECK / f"Skill_Trends_{run_date()}.pdf")
    for path, maintype, subtype in [(pdf, "application", "pdf"),
                                    (pptx, "application",
                                     "vnd.openxmlformats-officedocument.presentationml.presentation")]:
        if not path.exists():
            continue
        size = path.stat().st_size
        if total + size > MAX_ATTACH:
            L.warning("skipping attachment %s (%.1f MB): size limit", path.name, size / 1e6)
            continue
        msg.add_attachment(path.read_bytes(), maintype=maintype, subtype=subtype, filename=path.name)
        total += size
    return msg


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--preview", action="store_true")
    args = p.parse_args()
    a = json.loads((ANALYSIS / f"analysis_{run_date()}.json").read_text())
    pub_p = DECK / f"publish_{run_date()}.json"
    pub = json.loads(pub_p.read_text()) if pub_p.exists() else {}
    if args.preview:
        out = DECK / f"email_{run_date()}.html"
        out.write_text(build_html(a, pub))
        L.info("preview written: %s", out)
        return
    to = env("GMAIL_TO")
    if not to:
        raise SystemExit("Set GMAIL_TO=<your address> in .env")
    msg = build_message(to, a, pub)
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    sent = google_auth.service("gmail", "v1").users().messages().send(
        userId="me", body={"raw": raw}).execute()
    L.info("sent to %s (id %s)", to, sent["id"])


if __name__ == "__main__":
    main()
