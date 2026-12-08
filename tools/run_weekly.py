"""Weekly orchestrator: collect -> history pull -> analyze -> history push -> charts -> deck
-> publish to Drive -> email.

    python tools/run_weekly.py                 # full run
    python tools/run_weekly.py --dry-run       # everything except Drive upload and email
    python tools/run_weekly.py --skip-collect  # reuse today's .tmp/raw (e.g. after a deck fix)
    python tools/run_weekly.py --monthly       # force the monthly deep-dive deck (or --weekly)

The first run of each month (run date day 1-7) builds the monthly deck automatically.

Collector failures are logged and skipped (the deck flags missing sources). Failures in
analysis/charts/deck stop the run. Publish failure still emails the attachments.
Each run logs to .tmp/logs/run_<date>.log.
"""
import argparse
import os
import subprocess
import sys
import time

import google_auth
from common import TMP, TOOLS, log, report_mode, run_date

L = log("run_weekly")
PY = sys.executable
COLLECTORS = ["collect_hackernews", "collect_devto", "collect_medium", "collect_blogs_rss",
              "collect_reddit", "collect_stackexchange", "collect_github", "collect_youtube",
              "collect_jobs", "collect_trends"]
TIMEOUT = 900  # per collector, seconds


def run(script, *args, timeout=TIMEOUT, logf=None):
    t = time.time()
    try:
        r = subprocess.run([PY, str(TOOLS / f"{script}.py"), *args], cwd=TOOLS, timeout=timeout,
                           stdout=logf, stderr=subprocess.STDOUT)
        ok = r.returncode == 0
    except subprocess.TimeoutExpired:
        ok = False
        L.warning("%s timed out after %ds", script, timeout)
    L.info("%-24s %s (%.0fs)", script, "ok" if ok else "FAILED", time.time() - t)
    return ok


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dry-run", action="store_true", help="skip Drive upload and email")
    p.add_argument("--skip-collect", action="store_true")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--monthly", action="store_true",
                      help="force the monthly deep-dive deck (default: first run of the month)")
    mode.add_argument("--weekly", action="store_true", help="force the short weekly deck")
    args = p.parse_args()
    if args.monthly or args.weekly:
        os.environ["REPORT_MODE"] = "monthly" if args.monthly else "weekly"  # inherited by stages
    (TMP / "logs").mkdir(parents=True, exist_ok=True)
    logp = TMP / "logs" / f"run_{run_date()}.log"
    L.info("run %s (%s report), tool output -> %s", run_date(), report_mode(), logp)
    with open(logp, "a") as logf:
        failed = []
        if not args.skip_collect:
            failed = [c for c in COLLECTORS if not run(c, logf=logf)]
        run("update_history_sheet", "pull", logf=logf)  # falls back to local CSVs on its own
        for stage in ("analyze_skills", "build_charts", "build_deck"):
            if not run(stage, logf=logf):
                raise SystemExit(f"{stage} failed; see {logp}")
        run("update_history_sheet", "push", logf=logf)
        if args.dry_run:
            run("send_gmail", "--preview", logf=logf)
            L.info("dry run: deck at .tmp/deck/Skill_Trends_%s.pptx, no upload/email", run_date())
        else:
            if not google_auth.TOKEN.exists():
                raise SystemExit("token.json missing: run .venv/bin/python tools/google_auth.py")
            if not run("publish_to_drive", logf=logf):
                L.warning("publish failed; emailing attachments without a Slides link")
            if not run("send_gmail", logf=logf):
                raise SystemExit(f"email failed; see {logp}")
    if failed:
        L.warning("collectors that failed this run: %s", ", ".join(failed))
    L.info("done")


if __name__ == "__main__":
    main()
