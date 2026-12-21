# 07 – Roadmap

## Phase 1 – Core (MVP)

- [x] Repository skeleton, `.gitignore`, `.env.example`
- [x] `generate_session.py` for the one-time login
- [x] Telethon reader with per-channel last_message_id
- [x] Keyword include/exclude matching from `config/keywords.yaml`
- [x] PostgreSQL database for state and dedupe
- [x] Bot with a **Check** button via webhook, owner-only
- [ ] Dockerfile and first deployment

## Phase 2 – Convenience

- [ ] Scheduled runs (cron) at configured times
- [ ] "Last 24h" button and simple commands (`/keywords`, `/channels`, `/status`)
- [ ] Alerts to the owner when a run fails
- [ ] Buttons on each match: Save, Applied, Ignore

## Phase 3 – Smarter matching

- [ ] Parse posts into structured fields (title, company, location, remote, salary, link)
- [ ] Scoring against a profile
- [ ] Optional LLM scoring with a short reason, keyword pre-filter to limit cost
- [ ] Multi-language support

## Phase 4 – More sources

- [ ] RSS feeds from job boards
- [ ] Email alert parsing
- [ ] Company career pages
- [ ] Each source as a module implementing `sources/base.py`

## Phase 5 – Dashboard

- [ ] FastAPI endpoints and a simple web UI to browse, search, and track applications
- [ ] Export to CSV

## Open decisions

- Neon for production; local PostgreSQL databases managed with pgAdmin
- Webhook-only, or webhook plus scheduled cron
- Whether to adopt the LLM scoring stage and which model
