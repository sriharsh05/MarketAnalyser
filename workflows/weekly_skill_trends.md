# Weekly Skill Trends Report

## Objective
Every week, collect public content and job postings about Salesforce and broader tech.
Score which skills are in demand, rising, and worth learning. Build a 16:9 deck with
charts, publish it to Google Slides, and email it, with the PDF and .pptx attached, to
`GMAIL_TO`.

## Weekly vs. monthly decks
Slides that barely move week to week are monthly only, so the weekly deck stays short and fresh.
- **Weekly** (~10 slides): title, **What changed this week**, overall ranking, momentum,
  Salesforce ecosystem + search interest, sentiment, top content, **Your action for this week**, closing.
- **Monthly** (~19 slides; first run of the month = run date day 1-7): everything above plus
  AI/Data/Cloud, category share, demand vs. pay, remote & hubs, skill bundles, learning tiers,
  Salesforce upskilling path, methodology, caveats. Job slides **pool the last 4 weekly runs**
  of postings (`jobs_month` in the analysis JSON) so salary/remote/bundle samples are bigger.
- Override with `--monthly` / `--weekly` (sets `REPORT_MODE`; `common.report_mode()` decides).
- Slide lists are `WEEKLY` / `MONTHLY` in `tools/build_deck.py`. The emerging-terms slide is
  computed but not shown; it is still used in the monthly taxonomy review.
- **What changed this week** comes from `changes` in the analysis: new/dropped top-20, rank moves
  (top 30), learning-tier changes vs. the previous analysis JSON, Salesforce mover, most-engaged piece.
  The email leads with these headlines instead of the static takeaways.
- **Your action for this week** comes from `weekly_action`: one tech and one Salesforce skill, with
  course link, cert, top paired skill, and an on-topic read. Picks rotate: skills chosen in the last
  3 runs are skipped (`.tmp/history/actions.csv`, local only; deleting it just resets rotation).

## Inputs
- `.env` keys, set up as described in `setup_credentials.md`. Only `YOUTUBE_API_KEY` and `GMAIL_TO` matter most; every other key is optional and its source is skipped if blank.
- `credentials.json` and `token.json` in the project root, for Gmail, Drive and Sheets.
- `tools/config/sources.yaml` defines the queries, tags, subreddits, job keywords and Trends groups.
- `tools/config/skills_taxonomy.yaml` lists 132 canonical skills with their aliases, categories and learning links.

## Run
```bash
.venv/bin/python tools/run_weekly.py             # full run (~10-15 min)
.venv/bin/python tools/run_weekly.py --dry-run   # no Drive upload/email; writes .tmp/deck/email_<date>.html
.venv/bin/python tools/run_weekly.py --skip-collect   # rebuild from today's raw data
.venv/bin/python tools/run_weekly.py --monthly        # force the monthly deck (or --weekly)
```
Stage order is `collect_*` → `update_history_sheet pull` → `analyze_skills` → `build_charts`
→ `build_deck` → `update_history_sheet push` → `publish_to_drive` → `send_gmail`.
Each tool also runs on its own. Collectors accept `--limit N` for quick tests.
Logs go to `.tmp/logs/run_<date>.log`.

## Outputs
- **Email** to `GMAIL_TO`: the Slides link, the takeaways and learning tiers, plus PDF and .pptx attachments.
- **Drive folder "Skill Trends"**: one Google Slides file per week.
- **Google Sheet "Skill Trends History"** with tabs skills, terms and sources, one row per skill per week. This is the source for week-over-week momentum. A local mirror is kept at `.tmp/history/*.csv`.
- `.tmp/` holds raw JSONL, the analysis JSON, chart PNGs and the deck. It is all disposable.

## How scoring works
- **Composite** = 50% demand + 30% buzz + 20% community. Each part is scaled 0-100. If a part is missing, the weights re-normalize.
  - **Demand** is a skill's share of tech job postings. Non-tech Arbeitnow jobs are filtered out.
  - **Buzz** is engagement-weighted mentions, averaged across content sources.
  - **Community** comes from Stack Exchange question volume and GitHub repo activity.
- **Momentum** is the change in composite week over week and vs. the 4-week mean. In week 1 there is no history, so Google Trends change % stands in. The category stacked-area chart appears from week 3.
- **Learning tiers** are rule-based:
  - Learn now: high demand and rising.
  - Watch: high buzz but low demand.
  - Foundational: stable high demand.

## Failure handling
- A failed collector doesn't stop the run. The methodology slide and the email list the missing sources.
- If analysis, charts or deck fails, the run stops. Read the log, fix the tool, then re-run with `--skip-collect`.
- If the Drive publish fails, the email still goes out with its attachments but no Slides link.
- If `token.json` is missing or revoked, run `.venv/bin/python tools/google_auth.py` again.

## Quotas and learned quirks
- **YouTube**: the daily quota is 10,000 units and `search.list` costs 100. Thirty queries use about 3,000 units plus small `videos.list` calls. Don't go above roughly 60 queries a day. Transcripts are capped at 60 per run and can be IP-throttled; when that happens the tool falls back to title and description. Observed 2026-10-19: after about 40 fetches, a second run the same day got `IpBlocked` on every video. The run log reports the failure types. The block is temporary, so avoid repeated same-day test runs. Videos, views and likes are still collected.
- **Reddit**: the public `.json` endpoints return 403 "Blocked", so a PRAW script app (free) is required. Without one, Reddit is reported as missing.
- **Stack Exchange**: Salesforce SE gets few new questions, so a 7-day window returned 0. It uses `lookback_days: 30` instead. The limit is 300 requests a day without a key and 10k with one.
- **GitHub**: unauthenticated search allows only 10 requests a minute. On 403 with `X-RateLimit-Remaining: 0`, the tool waits for the reset. A `GITHUB_TOKEN` (no scopes needed) makes runs faster.
- **pytrends**: don't pass `retries` or `backoff_factor`, because they break with urllib3 2 (`method_whitelist`). The tool retries 3 times by hand. The first keyword group feeds the Salesforce trend chart. Tableau sits in a separate group because its search volume flattens the other lines.
- **Medium RSS** returns only about 10 newest posts per tag and has no engagement counts. Its value builds up over weeks.
- **Arbeitnow** is mostly non-tech EU jobs. The `_tech` filter keeps only postings that mention a technical skill.
- **Salaries** come only from Adzuna and USAJobs (US, USD). Without those keys, the demand-vs-pay chart shows a placeholder.
- **HN "Who is hiring?"** is a monthly thread. The same thread is re-read all month, which is intended because it is a strong demand signal.
- **Ambiguous skill names**: "tableau" is French for painting/board, and bare-word matching let viral
  French YouTube videos top the content slide and inflate Tableau (2026-11). Taxonomy entries can now
  take `ambiguous: [word]` + `context: [words]`: the bare word only counts when a context word appears
  in the same text. The YouTube query is `tableau dashboard tutorial`. Top content also only includes
  items tied to a technical skill. Use the same pattern for any other ambiguous alias.
- **Google Trends after event spikes**: the `change_pct` compares the last half of the 3-month window
  to the first half. Dreamforce (mid-Sep) sits in the first half until it ages out, so every Salesforce
  term shows -40 to -60% for several weeks. That is a return to baseline, not lost interest. The deck now
  names the peak week whenever one week is >1.5x the median week.
- **PowerPoint AppleScript export** times out in this environment. Use the Drive PDF export instead.

## Scheduling (macOS launchd, Mondays 10:00)
```bash
cp tools/launchd/com.skilltrends.weekly.plist ~/Library/LaunchAgents/
launchctl load ~/Library/LaunchAgents/com.skilltrends.weekly.plist
launchctl start com.skilltrends.weekly     # optional: test now
```
- launchd runs only when the Mac is awake. A missed slot runs at the next wake.
- **macOS privacy:** the project is in `~/Desktop/Tools`, which is a protected folder. If `/tmp/skilltrends.err.log` shows `Operation not permitted`, either give the `.venv/bin/python` binary Full Disk Access (System Settings → Privacy & Security), or move the project outside Downloads/Documents/Desktop and update the plist paths.
- To remove it: `launchctl unload ~/Library/LaunchAgents/com.skilltrends.weekly.plist`.

## Maintenance
- **Monthly:** go through the "Emerging terms" slide and add real new skills, with aliases, to `skills_taxonomy.yaml`. Use a `=` prefix on an alias for case-sensitive matching (e.g., `=React`).
- To widen job coverage geographically, edit `jobs.adzuna.countries` in `sources.yaml`.
- To add LinkedIn later, add an Apify actor (paid) as a new `collect_linkedin.py` that writes the same `make_item` schema. Then add `linkedin` to `CONTENT_SOURCES` in `analyze_skills.py`.
