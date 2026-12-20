# 04 – Tech Stack and Requirements

## Technology

| Area | Choice | Notes |
|------|--------|-------|
| Language | Python 3.11+ | asyncio throughout |
| Reading Telegram | Telethon | User API, StringSession |
| Web framework | FastAPI + Uvicorn | Receives bot webhook |
| Bot API calls | httpx | Simple HTTPS calls; swap to aiogram if the bot grows |
| Database | PostgreSQL (external) | SQLite is fine for local development |
| ORM / driver | SQLAlchemy + asyncpg | Or plain SQL if preferred |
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
WEBHOOK_SECRET=            # random string Telegram echoes back to prove requests are genuine
FIRST_RUN_LOOKBACK_HOURS=24
ANTHROPIC_API_KEY=         # optional
```

## Local requirements

- Python 3.11+ and pip
- Docker (optional but recommended)
- A public HTTPS URL for webhook testing (the deployed service, or a tunnel tool)
