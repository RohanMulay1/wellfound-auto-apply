# Wellfound Auto Apply

An autonomous agent that applies to jobs on [Wellfound](https://wellfound.com) (formerly AngelList Talent) on your behalf — personalized to you, running from your own machine.

- **Session hijacking, not credential automation.** You log into Wellfound once, manually, in a real browser. The agent reuses that saved session — it never touches your password and won't trip bot-login detection.
- **LLM-screened matches.** Every job is scored against your profile before applying — no spray-and-pray.
- **Personalized cover letters.** A short, specific application note is generated per job from your resume and the job description.
- **Runs locally.** Your resume, profile, and browser session stay on your machine. Nothing is uploaded anywhere except API calls to Groq/OpenAI (for screening) and Wellfound (to apply).

## Quick start

```bash
git clone https://github.com/RohanMulay1/wellfound-auto-apply.git
cd wellfound-auto-apply
pip install -r requirements.txt
playwright install chromium   # skip if you already have Google Chrome installed

python setup_wizard.py   # one-time: your info, resume, skills, search preferences
python login.py          # one-time: log into Wellfound in the browser that opens
python run.py            # start applying
```

That's it — `setup_wizard.py` interviews you in the terminal and builds your own `.env` and `data/profile.json`. Both are gitignored; your details never get committed.

## Requirements

- Python 3.11+
- Google Chrome installed (the agent prefers your real Chrome for a more human fingerprint; falls back to Playwright's bundled Chromium if not found)
- A free [Groq API key](https://console.groq.com/keys) — used for job-fit screening and cover letter generation

## How it works

1. **`setup_wizard.py`** — an interactive terminal wizard collects your personal info, resume, work history, skills, and search preferences (job titles, locations, max applications per run), then writes `.env` and `data/profile.json`.
2. **`login.py`** — opens a real Chrome window on `wellfound.com/login`. You log in manually (password, SSO, CAPTCHA — whatever Wellfound asks for). Once you close the window, your session is saved to `browser_profile/` and reused on every future run.
3. **`run.py`** — loads your saved session, opens your Wellfound jobs feed (filtered to your target locations), and for each new listing:
   - Skips it if the title doesn't match what you're looking for
   - Skips it if it only offers "Apply on company site" (external ATS)
   - Skips it if it's outside your target locations
   - Screens it against your profile with an LLM (Groq) — skips low-fit roles
   - Generates a short, specific cover letter and submits the application
   - Records the result in a local SQLite DB (`data/jobs.db`) so it's never applied to twice

## Configuration

Everything is set by the wizard, but you can hand-edit `.env` afterward:

| Variable | Purpose |
|---|---|
| `GROQ_API_KEY` | Required — free tier at console.groq.com |
| `OPENAI_API_KEY` | Optional fallback if Groq rate-limits |
| `TARGET_TITLES` | JSON list of job titles you're looking for |
| `TARGET_LOCATIONS` | JSON list, in Wellfound's `"City, Country"` format |
| `MAX_APPLICATIONS_PER_RUN` | Safety cap per run |
| `HEADLESS` | Run without a visible browser window (only safe after your session is saved and stable) |
| `FIT_THRESHOLD` | Minimum LLM match score (0–1) required to apply |

Re-run `python setup_wizard.py` any time to update your profile — it overwrites `.env` and `data/profile.json`.

## Notes & etiquette

- Wellfound enforces a cap on active/pending applications — if you hit it, wait for some to be reviewed or withdraw old ones.
- Occasional CAPTCHAs are normal; when one appears, the agent pauses and prints a countdown so you can solve it in the browser window.
- This is a personal automation tool. Use it on your own account, respect Wellfound's terms of service, and don't run it against other platforms without checking their ToS first.

## License

MIT — see [LICENSE](LICENSE).
