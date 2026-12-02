# SE Trainer

Practice tool for systems engineers at aerospace/defense companies (intern → senior).
Claude writes adaptive practice problems and grades your work with rubric feedback, using your
**Claude subscription through the Claude Code CLI — no API billing**.

## Features
- 13 subjects (requirements, V&V, ICDs, MBSE, trade studies, budgets, safety, risk, standards, CM, reviews, communication, troubleshooting)
- Role levels: Intern, SE I, SE II, Senior. Domain focus: general, commercial avionics, defense, space, mixed
- Adaptive difficulty: 8 skill ratings (0–100) update after each graded problem; new problems target your current rating and recent grader notes
- Dashboard: readiness gauge, skill growth over time, strengths/weaknesses radar
- Built-in Word-like editor (import/export .docx) and Excel-like spreadsheet with formulas (import/export .xlsx)
- Every attempt is saved; retry any problem and compare attempts
- PWA (installable on desktop and mobile), single-password login

## Setup
1. Get a subscription token on any machine with Claude Code: `claude setup-token`
   (or after first start: `docker exec -it se-trainer claude setup-token`).
2. Copy `.env.example` to `.env` (or set the variables in CasaOS):
   `APP_PASSWORD`, `SESSION_SECRET` (`openssl rand -hex 32`), `CLAUDE_CODE_OAUTH_TOKEN`.
3. Run: `docker compose up -d` → http://localhost:8085
4. In the app: Settings → **Test connection**.

The repo is private, so the GHCR image is private. Log the Docker host in once:
`echo <PAT with read:packages> | docker login ghcr.io -u daviied --password-stdin`

Put it behind your nginx reverse proxy with HTTPS (cookies become `Secure` when `X-Forwarded-Proto: https`).

## Notes
- Models: `CLAUDE_MODEL_GENERATE` (default `sonnet`), `CLAUDE_MODEL_GRADE` (default `opus`). Usage counts against your plan limits.
- `ANTHROPIC_API_KEY` is removed from the CLI environment so grading never falls back to API billing.
- Data (SQLite + Claude CLI config) lives in the `/data` volume.
- `CLAUDE_MOCK=1` returns fake problems/grades for UI testing.

## Local dev (no Docker)
```
pip install -r requirements.txt
sh scripts/fetch_vendor.sh
APP_PASSWORD=test CLAUDE_MOCK=1 python -m flask --app app.server run
```
