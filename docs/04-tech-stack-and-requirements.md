# 04 – Tech Stack and Requirements

## Technology

| Area | Choice | Notes |
|------|--------|-------|
| Language | Python 3.11+ | asyncio throughout |
| Reading Telegram | Telethon | User API, StringSession |
| Web framework | FastAPI + Uvicorn | Receives bot webhook |
| Bot API calls | httpx | Simple HTTPS calls; swap to aiogram if the bot grows |
| Database | PostgreSQL only | Local `tracker_dev` / `tracker_test` databases via pgAdmin; Neon in production |
| ORM / driver | SQLAlchemy async + asyncpg | The same driver everywhere |
| Config | python-dotenv, PyYAML | Secrets in env, settings in YAML |
| Packaging | Docker | Same runtime locally and in the cloud |
| Tests | pytest | Matching logic first |
| Optional | Anthropic API | Stage 3 LLM scoring |

## Accounts and credentials needed

1. **Telegram API credentials:** log in at my.telegram.org, open "API development tools", create an app, and note `api_id` and `api_hash`.
2. **Bot token:** create a bot with @BotFather (`/newbot`) and press Start in the new bot chat.
3. **Owner user ID:** the numeric Telegram ID allowed to use the bot.
4. **StringSession:** generated once on a local machine with `scripts/generate_session.py` (requires the login code sent to the Telegram app, and the two-step password if enabled).
5. **Database URL:** from the chosen database provider.
6. **Hosting account:** see the deployment doc.
7. **(Optional)** An Anthropic API key for LLM scoring.

## Environment variables

```
TG_API_ID=
TG_API_HASH=
TG_STRING_SESSION=
BOT_TOKEN=
OWNER_USER_ID=
DATABASE_URL=
TEST_DATABASE_URL=        # local test database, normally tracker_test
WEBHOOK_SECRET=            # random string Telegram echoes back to prove requests are genuine
FIRST_RUN_LOOKBACK_HOURS=24
ANTHROPIC_API_KEY=         # optional
```

## Local requirements

- Python 3.11+ and pip
- Docker (optional but recommended)
- A public HTTPS URL for webhook testing (the deployed service, or a tunnel tool)

## Database setup

1. Install and run a local PostgreSQL server, managed through pgAdmin.
2. In pgAdmin, create the `tracker_dev` database for development and the separate `tracker_test` database for tests.
3. Set `DATABASE_URL` in `.env` to the local development URL, for example `postgresql+asyncpg://postgres:PASSWORD@localhost:5432/tracker_dev`.
4. Set `TEST_DATABASE_URL` to the corresponding test URL, for example `postgresql+asyncpg://postgres:PASSWORD@localhost:5432/tracker_test`; tests clean this database between tests.
5. URL-encode special characters in PostgreSQL usernames or passwords. For example, encode `@` as `%40`, `:` as `%3A`, and `/` as `%2F` before putting credentials in the URL.
6. Production uses Neon. Never point a local `.env` at the Neon database. Neon may pause when idle, so the first query after idle can be slow.
