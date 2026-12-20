# 05 – Deployment

> Hosting plans and prices change. Verify current terms on the provider's pricing page before committing.

## Key hosting facts (Render, as researched Dec 2026)

- Free web services spin down after 15 minutes of inactivity and wake on the next request (cold start of roughly 30–60 seconds).
- Background workers and cron jobs have no free tier; small paid instances start at about $7/month.
- The filesystem is ephemeral by default. Persistent disks require a paid service and cannot be attached to cron jobs.
- Free Render Postgres databases expire after about 30 days and have no backups.

## Recommended setup

| Mode | Service type | State storage |
|------|--------------|---------------|
| On-demand Check button | Web service (free tier can work) | StringSession in env var; last_message_id in an external database |
| Scheduled runs | Cron job (paid) | Same as above |

Because the container can lose local files, nothing important is stored on disk.

## Setup steps

1. **Create the bot** with @BotFather and copy the token.
2. **Get API credentials** at my.telegram.org.
3. **Generate the session locally:** run `python scripts/generate_session.py`, enter the phone number, login code, and password if asked. Copy the printed string.
4. **Create a Neon PostgreSQL database** and copy its connection URL.
5. **Create the hosting service** from this repository (Dockerfile build).
6. **Set environment variables** (see doc 04) in the host's secret settings, never in the repository.
7. **Register the webhook:** run `python scripts/set_webhook.py` with the service URL and `WEBHOOK_SECRET`.
8. **Test:** open the bot, press **Check**, and wait up to a minute on the first press after idle.

## Scheduling (optional)

- Create a cron job that runs `python -m tracker.jobs.scheduled_check`.
- Schedules run in UTC. Example: for UTC+3, 02:00 local is 23:00 UTC the previous day.
- One run per window is enough; the job fetches everything since the previous run.

## Alternatives to Render

A small VPS with Docker gives an always-on process and a normal disk for a few dollars a month, at the cost of managing the server yourself. Running locally on your own computer is also possible if you only need checks while it is on.

## Running locally

1. Copy `.env.example` to `.env` and fill in values.
2. `pip install -r requirements.txt`
3. `uvicorn tracker.main:app --reload` (from `src/`) and expose it over HTTPS for the webhook, or run the pipeline directly for testing.

## Database setup

1. Install and run a local PostgreSQL server, managed through pgAdmin.
2. In pgAdmin, create the `tracker_dev` database for development and the separate `tracker_test` database for tests.
3. Set `DATABASE_URL` in the local `.env` to `postgresql+asyncpg://postgres:PASSWORD@localhost:5432/tracker_dev` and set `TEST_DATABASE_URL` to the equivalent URL for `tracker_test`.
4. URL-encode special characters in PostgreSQL usernames or passwords before placing them in either URL. For example, encode `@` as `%40`, `:` as `%3A`, and `/` as `%2F`.
5. Never point a local `.env` at the Neon database. Neon may pause when idle, so the first query after idle can be slow.
