# One-time Credential Setup

Every key here is free. Put them in `.env` in the project root, and nowhere else.

## 1. Google Cloud (YouTube + Gmail + Drive + Sheets): required
1. Use a **personal Gmail account**. Corporate Workspace accounts often block custom OAuth apps.
2. At https://console.cloud.google.com, create a project (e.g., "skill-trends").
3. Under **APIs & Services → Library**, enable: **YouTube Data API v3**, **Gmail API**, **Google Drive API**, **Google Sheets API**.
4. Under **APIs & Services → Credentials → Create credentials → API key**, create a key. Optionally restrict it to the YouTube Data API. Put it in `.env` as `YOUTUBE_API_KEY=`.
5. Set up the **OAuth consent screen** (Google Auth Platform → Branding / Audience):
   - User type: External. Fill in the app name and your email.
   - Scopes: `gmail.send`, `drive.file`.
   - **Publish the app ("In production").** In *Testing* mode, refresh tokens expire after 7 days, which breaks the weekly run. An unverified app in production is fine for personal use. You'll see one "Google hasn't verified this app" warning: click Advanced → Continue.
6. Under **Credentials → Create credentials → OAuth client ID → Desktop app**, create a client. Download the JSON and save it as `credentials.json` in the project root. It is gitignored.
7. Authorize once. This opens a browser and writes `token.json`:
   ```bash
   .venv/bin/python tools/google_auth.py
   ```
8. Set `GMAIL_TO=you@gmail.com` in `.env`.

## 2. Optional keys (each adds a source or extra quota)
| Key(s) | Where | Why |
|---|---|---|
| `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`, `REDDIT_USER_AGENT` | https://www.reddit.com/prefs/apps → "create another app" → **script**. Any redirect URI works (e.g., `http://localhost:8080`). | Reddit blocks unauthenticated access (403). |
| `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` | https://developer.adzuna.com | Salaries, locations, and many more Salesforce jobs |
| `USAJOBS_API_KEY`, `USAJOBS_EMAIL` | https://developer.usajobs.gov/apirequest/ | US federal jobs with salaries |
| `STACKEXCHANGE_KEY` | https://stackapps.com/apps/oauth/register | Raises the quota from 300 to 10k requests a day |
| `GITHUB_TOKEN` | GitHub → Settings → Developer settings → Fine-grained token, no permissions needed | Search goes from 10 to 30 requests a minute |

## 3. Verify
```bash
.venv/bin/python tools/collect_youtube.py --limit 2     # expects .tmp/raw/youtube_<date>.jsonl
.venv/bin/python tools/run_weekly.py --dry-run          # full pipeline, no email
.venv/bin/python tools/run_weekly.py --skip-collect     # publishes + emails today's deck
```

## Troubleshooting
- If you see `invalid_grant` or "Token has been expired or revoked", the consent screen was probably still in Testing. Publish it, delete `token.json`, and re-run `google_auth.py`.
- A `403 accessNotConfigured` error means the API isn't enabled in the project from step 3.
- A YouTube `quotaExceeded` error means you've used the daily quota, which resets at midnight Pacific. Reduce `youtube.queries` in `sources.yaml`.
