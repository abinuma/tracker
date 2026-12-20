# 03 – Project Structure

## Folder layout

```
tracker/
├── docs/                          Project documentation (this folder)
├── config/
│   ├── keywords.yaml              Include/exclude keywords, regex, preferences
│   └── channels.yaml              Channels and groups to monitor
├── src/
│   └── tracker/
│       ├── __init__.py
│       ├── main.py                FastAPI app: webhook endpoint and health check
│       ├── config.py              Loads environment variables and YAML config
│       ├── pipeline.py            Orchestrates: read -> match -> store -> notify
│       ├── bot/
│       │   ├── handlers.py        Handles updates (Check button, commands)
│       │   ├── keyboards.py       Inline keyboard definitions
│       │   └── telegram_api.py    Thin client for Bot API (sendMessage, etc.)
│       ├── sources/
│       │   ├── base.py            Source interface (for future sources)
│       │   └── telegram_reader.py Telethon reader using StringSession
│       ├── matching/
│       │   ├── keywords.py        Stage 1 keyword/regex matching
│       │   ├── parser.py          Stage 2 field extraction (later)
│       │   └── llm_scorer.py      Stage 3 LLM scoring (later, optional)
│       ├── storage/
│       │   ├── db.py              Database connection setup
│       │   ├── models.py          Tables: channel_state, jobs
│       │   └── repository.py      Read/write helpers
│       ├── notifiers/
│       │   └── telegram_bot.py    Formats and sends matches to the owner
│       └── jobs/
│           └── scheduled_check.py Entry point for cron runs
├── scripts/
│   ├── generate_session.py        One-time local login that prints the StringSession
│   └── set_webhook.py             Registers the webhook URL with Telegram
├── tests/                         Unit tests (matching first)
├── .env.example                   Template of required environment variables
├── .gitignore                     Excludes .env, *.session, caches
├── Dockerfile                     Container build
├── render.yaml                    Render service definitions (optional)
├── requirements.txt               Python dependencies
└── README.md                      Short project overview and quick start
```

## Files that must exist for a first working version

| File | Purpose |
|------|---------|
| `src/tracker/main.py` | Receives the webhook |
| `src/tracker/config.py` | Settings loader |
| `src/tracker/pipeline.py` | Core logic |
| `src/tracker/bot/handlers.py`, `keyboards.py`, `telegram_api.py` | Bot interaction |
| `src/tracker/sources/telegram_reader.py` | Reading channels |
| `src/tracker/matching/keywords.py` | Filtering |
| `src/tracker/storage/*` | State and dedupe |
| `src/tracker/notifiers/telegram_bot.py` | Sending matches |
| `scripts/generate_session.py`, `scripts/set_webhook.py` | One-time setup |
| `config/keywords.yaml`, `config/channels.yaml` | User settings |
| `.env.example`, `.gitignore`, `Dockerfile`, `requirements.txt` | Setup and build |

## Added later

`parser.py`, `llm_scorer.py`, `jobs/scheduled_check.py` (if scheduling is enabled), `render.yaml`, extra sources (RSS, career pages, email alerts), a web dashboard.

## Design rule

Each folder is replaceable. Sources only produce messages, matching only scores them, storage only persists, notifiers only send. New features should add a module, not change the others.
