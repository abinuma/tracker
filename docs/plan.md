# plan.md – Implementation Plan for the Job Tracker

This file is the single source of truth for building the project. It is written for an AI coding agent. Read the whole file first, then work through the phases **in order**, one at a time.

Related documents (already in `docs/`): scope, architecture, structure, tech stack, deployment, security, roadmap. If this plan and a doc disagree, follow this plan and update the doc in the same commit.

---

## 0. Agent rules (read before doing anything)

1. **One phase at a time.** Do not start a phase until the previous phase's "Done when" checks pass.
2. **After every phase:**
   - run `ruff check . && ruff format --check . && pytest -q` (once they exist) and fix failures;
   - make one commit with the message given in the phase (small extra commits are fine);
   - tick the matching boxes in `docs/07-roadmap.md`;
   - write a short report: what was built, what was tested, anything deferred.
3. **Stop and ask the human** at every step marked **HUMAN**. The agent must never invent, guess, or hard-code credentials, and must never try to log in to Telegram itself.
4. **Never commit secrets.** No `.env`, no `*.session`, no session strings, no tokens, no real channel IDs in tests. Use `.env.example` with empty values.
5. **Never log secrets.** The `httpx` logger prints full URLs, and Bot API URLs contain the bot token. Set the `httpx` and `httpcore` loggers to `WARNING` in logging setup.
6. **Do not invent library APIs.** Install the library, then check its installed version and real signatures (`python -c "help(...)"`, library docs) before using unfamiliar calls. Telethon and SQLAlchemy 2.0 async have many outdated examples online.
7. **Pin dependencies.** Install the current stable releases, then record exact versions with `==` in `requirements.txt` (runtime) and `requirements-dev.txt` (dev). Do not copy version numbers from memory.
8. **Follow the layout in `docs/03-project-structure.md`.** Keep modules separate: sources only read, matching only scores, storage only persists, notifiers only send. Add modules rather than mixing concerns.
9. **Code style:** Python 3.11+, type hints everywhere, `async`/`await` for I/O, `logging` instead of `print`, no global mutable state except where this plan names it (the run lock), dataclasses or Pydantic models for data passing.
10. **Tests must not touch the network or real Telegram.** Mock Telethon and the Bot API; use the separate local `tracker_test` PostgreSQL database for database tests and clean it between tests.
11. **If something in this plan is impossible or ambiguous,** write the question in the phase report and pick the simplest safe option. Do not silently change the architecture.

### Human-only steps (agent cannot do these)

| # | Step | Needed before |
|---|------|---------------|
| H1 | Create Telegram API credentials at my.telegram.org (`api_id`, `api_hash`) | Phase 4 manual test |
| H2 | Create the bot with @BotFather, copy the token, press Start in the bot chat | Phase 5 manual test |
| H3 | Find the owner's numeric Telegram user ID (e.g. via the `/whoami` command added in Phase 7, or a user-info bot) | Phase 7 |
| H4 | Run `scripts/generate_session.py` locally and keep the printed string private | Phase 4 manual test |
| H5 | Install/run local PostgreSQL with pgAdmin, create `tracker_dev` and `tracker_test`, and set `DATABASE_URL` / `TEST_DATABASE_URL` in the local `.env` | Phase 1 and Phase 3 |
| H6 | Create a Neon database and copy its production URL | Phase 8 |
| H7 | Create the hosting service, set environment variables in its secret settings | Phase 8 |
| H8 | Choose real keywords and channels, fill `config/keywords.yaml` and `config/channels.yaml` | Phase 4 onward |

---

## 1. Fixed design decisions

| Topic | Decision |
|-------|----------|
| Language / runtime | Python 3.11+ (target 3.12 in Docker) |
| Reading channels | Telethon with `StringSession`, user account, read-only |
| Delivery and button | Telegram Bot API over `httpx`, bot sends only to the owner |
| Web framework | FastAPI + Uvicorn; webhook endpoint `POST /webhook`, health endpoint `GET /health` |
| Database | PostgreSQL everywhere: local `tracker_dev` managed with pgAdmin, local `tracker_test` for tests, and Neon in production |
| Database driver | SQLAlchemy 2.x async with `asyncpg` everywhere |
| Config | Secrets in environment variables via `pydantic-settings`; user settings in YAML under `config/` |
| Triggers | Webhook button (**Check**) and optional cron job; both call `pipeline.run_check(trigger=...)` |
| "New message" definition | Last processed message ID per source. **Never** Telegram's unread flag |
| Reliability model | At-least-once delivery: matches are stored first, sent second, marked sent last; unsent matches are retried next run |
| Concurrency | One run at a time: in-process `asyncio.Lock` plus a `runs` table row with `status='running'` (stale after 10 minutes) |
| Session safety | The same session string must not be used by two running processes at once. Use a **separate session** for local testing and for production |

### Core data types (define in `src/tracker/models_core.py`)

```python
@dataclass(frozen=True)
class RawMessage:
    source_key: str          # stable id, e.g. "tg:-1001234567890" or "rss:https://..."
    source_title: str
    message_id: int          # Telegram message id; for other sources a monotonically increasing int
    text: str
    date: datetime           # timezone-aware UTC
    link: str | None

@dataclass(frozen=True)
class MatchResult:
    matched: bool
    score: float
    included: list[str]      # include terms that hit
    excluded: list[str]      # exclude terms that hit (matched is False if non-empty)

@dataclass
class FetchResult:
    messages: list[RawMessage]
    new_states: dict[str, int]   # source_key -> highest message_id seen
    errors: list[str]            # human-readable, one per failed source
```

`Source` interface (`src/tracker/sources/base.py`):

```python
class Source(Protocol):
    async def fetch(self, states: dict[str, int], lookback: timedelta) -> FetchResult: ...
```

`states` holds the stored last IDs; a source missing from `states` is on its first run and must use `lookback`.

---

## 2. Target repository layout

```
tracker/
├── docs/
├── config/
│   ├── keywords.yaml
│   └── channels.yaml
├── src/tracker/
│   ├── __init__.py
│   ├── main.py
│   ├── config.py
│   ├── logging_setup.py
│   ├── models_core.py
│   ├── pipeline.py
│   ├── bot/{__init__,handlers,keyboards,telegram_api}.py
│   ├── sources/{__init__,base,telegram_reader}.py
│   ├── matching/{__init__,keywords}.py
│   ├── storage/{__init__,db,models,repository}.py
│   ├── notifiers/{__init__,telegram_bot}.py
│   └── jobs/{__init__,scheduled_check}.py
├── scripts/{generate_session,list_channels,set_webhook}.py
├── tests/
├── .env.example
├── .gitignore
├── Dockerfile
├── .dockerignore
├── pyproject.toml          # ruff + pytest config only
├── requirements.txt
├── requirements-dev.txt
├── plan.md
└── README.md
```

Later phases add `matching/parser.py`, `matching/llm_scorer.py`, `sources/rss_source.py`, `prompts/`, and `dashboard/`.

---

# MVP phases (1–8)

## Phase 1 – Repository foundation, config, logging

**Goal:** a runnable, tested skeleton with configuration and logging.

**Tasks**
1. Create the layout above with empty `__init__.py` files.
2. `pyproject.toml`: ruff (line length 100, rules `E,F,I,UP,B,ASYNC`), pytest (`pythonpath = ["src"]`, `asyncio_mode = "auto"`, `testpaths = ["tests"]`).
3. `requirements.txt`: `telethon`, `fastapi`, `uvicorn[standard]`, `httpx`, `sqlalchemy[asyncio]`, `asyncpg`, `pydantic-settings`, `pyyaml` (all pinned).
   `requirements-dev.txt`: `-r requirements.txt`, `pytest`, `pytest-asyncio`, `respx`, `ruff`.
4. `src/tracker/config.py`:
   - `Settings(BaseSettings)` reading env and `.env`: `tg_api_id: int`, `tg_api_hash: str`, `tg_string_session: str`, `bot_token: str`, `owner_user_id: int`, `database_url: str`, `test_database_url: str`, `webhook_secret: str`, `first_run_lookback_hours: int = 24`, `max_messages_per_source: int = 500`, `max_matches_per_run: int = 30`, `log_level: str = "INFO"`, `timezone: str = "UTC"`. Optional (default empty): `anthropic_api_key`, `llm_model`.
   - Use `SecretStr` for `tg_api_hash`, `tg_string_session`, `bot_token`, `webhook_secret`, `anthropic_api_key`.
   - `get_settings()` cached with `functools.lru_cache`.
   - `normalize_database_url(url) -> str`: convert `postgres://` and `postgresql://` to `postgresql+asyncpg://`. For Neon URLs, strip `sslmode` and other unsupported asyncpg query parameters such as `channel_binding`; when `sslmode=require`, provide `connect_args={"ssl": "require"}` through `build_engine_args(url) -> tuple[str, dict]`. Local URLs need no SSL.
   - Loaders `load_keywords(path) -> KeywordConfig` and `load_channels(path) -> list[ChannelRef]` with Pydantic validation and clear error messages.
5. `config/keywords.yaml` (example content, placeholders the human will edit):
   ```yaml
   include_any: ["python", "backend", "remote"]   # at least one required
   include_all: []                                 # all of these required (optional)
   exclude: ["unpaid", "internship"]               # any hit rejects the post
   regex_include: []                               # optional extra patterns
   regex_exclude: []
   weights: {}                                     # optional term -> weight, default 1.0
   min_score: 1.0
   ```
   `config/channels.yaml`:
   ```yaml
   channels:
     - ref: "@example_public_channel"    # username, or numeric id for private channels
       label: "Example Jobs"
   ```
6. `logging_setup.py`: `setup_logging(level)`; plain format with timestamp; set `httpx`, `httpcore`, `telethon` loggers to `WARNING`.
7. `.env.example` with every variable from `docs/04` and this phase (values empty), `.gitignore` check, `.dockerignore`.
8. Minimal `main.py` with `GET /health` returning `{"status": "ok"}` (must not touch Telegram or the database).

**Tests**
- `normalize_database_url` for `postgres://`, `postgresql://`, `postgresql+asyncpg://`, local PostgreSQL, and Neon `?sslmode=require&channel_binding=...` URLs; verify that SSL is passed through `connect_args` and unsupported query parameters are removed.
- YAML loaders: valid file, missing key, wrong type.
- `/health` via FastAPI `TestClient`.

**Done when:** `ruff` and `pytest` pass; `uvicorn tracker.main:app` (run from `src/` or with `PYTHONPATH=src`) serves `/health`.

**Commit:** `phase 1: project skeleton, config and logging`

---

## Phase 2 – Matching engine (pure logic)

**Goal:** deterministic keyword matching with no I/O.

**Spec (`matching/keywords.py`)**
- `class KeywordMatcher: def __init__(self, cfg: KeywordConfig)` compiles patterns once.
- `def match(self, text: str) -> MatchResult`.
- Term matching: case-insensitive, Unicode-aware, **whole-word** (`(?<!\w)term(?!\w)` with `re.escape`) so "java" does not match "javascript". Terms containing spaces or symbols (e.g. "c++", "node.js") must still work, which is why lookarounds are used instead of `\b`.
- Rules, in order:
  1. Normalize: Unicode NFKC, collapse whitespace.
  2. If any `exclude` or `regex_exclude` hits → `matched=False`, `excluded=[hits]`.
  3. If `include_all` is non-empty and any term is missing → not matched.
  4. Collect hits from `include_any` and `regex_include`; score = sum of weights (default 1.0 per distinct term).
  5. Matched when score ≥ `min_score` and (`include_any` empty or at least one hit).
- Return the list of hit terms for display.

**Tests (table-driven, at least 20 cases):** whole-word boundaries, case, "c++", "node.js", exclude overriding include, `include_all`, regex, weights, `min_score`, empty text, non-Latin text (include an Amharic and an Arabic sample), very long text performance sanity.

**Done when:** all matcher tests pass; module has no imports from `telethon`, `httpx`, or `sqlalchemy`.

**Commit:** `phase 2: keyword matching engine`

---

## Phase 3 – Storage

**Goal:** persistent state, dedupe, run tracking.

**Models (`storage/models.py`, SQLAlchemy 2.0 declarative, timezone-aware UTC datetimes)**
- `SourceState`: `source_key` (PK, str), `title`, `last_message_id` (BigInteger), `updated_at`.
- `Job`: `id` (PK), `source_key`, `message_id` (BigInteger), `text` (Text, truncated to 4000 chars on insert), `link` (nullable), `score` (Float), `matched_terms` (JSON list), `status` (str: `new|saved|applied|ignored`, default `new`), `posted_at`, `created_at`, `sent_at` (nullable). **Unique constraint** on (`source_key`, `message_id`).
- `Run`: `id` (PK), `trigger` (`button|schedule|manual`), `status` (`running|ok|error`), `started_at`, `finished_at` (nullable), `sources_checked`, `messages_scanned`, `new_matches`, `error` (nullable Text).

**`storage/db.py`:** `make_engine(settings)`, `make_session_factory(engine)`, `init_db(engine)` using `Base.metadata.create_all` (no Alembic in the MVP; note in the report that migrations are a later improvement).

**`storage/repository.py`** (class `Repository` taking an `AsyncSession` factory):
- `get_states() -> dict[str, int]`
- `save_matches_and_states(matches: list[NewJob], new_states: dict[str, int], titles: dict[str, str]) -> int` – **single transaction**: insert jobs with PostgreSQL `INSERT ... ON CONFLICT DO NOTHING`, then upsert `SourceState` with `max(existing, new)`. Return number of newly inserted jobs.
- `get_unsent_jobs(limit: int) -> list[Job]` ordered by `posted_at`
- `mark_sent(job_ids: list[int])`
- `set_job_status(job_id, status)`
- `try_start_run(trigger, stale_after=timedelta(minutes=10)) -> int | None` – returns run id, or `None` if a non-stale `running` row exists; stale rows are marked `error` with message "stale".
- `finish_run(run_id, status, stats, error=None)`
- `recent_runs(limit=5)`, `count_jobs_by_status()`

**Tests (local `tracker_test` PostgreSQL database, cleaned between tests):** dedupe on repeated insert, state only moves forward, transaction rollback leaves both tables unchanged, run lock behaviour including stale detection, `mark_sent`.

**Done when:** repository tests pass.

**Commit:** `phase 3: database models and repository`

---

## Phase 4 – Telegram reader and one-time setup scripts

**Goal:** read new messages from joined channels/groups with a user session.

**`scripts/generate_session.py` (HUMAN runs it locally)**
- Reads `TG_API_ID` and `TG_API_HASH` from the environment or prompts for them.
- Uses `TelegramClient(StringSession(), api_id, api_hash)` and the interactive `client.start()` (phone, code, optional 2FA password prompted by Telethon).
- Prints the session string once, with a clear warning: "Treat this like a password. Do not commit or share it."
- Never writes the string to disk or logs.

**`scripts/list_channels.py` (HUMAN runs it locally)**
- Uses `TG_STRING_SESSION`, iterates dialogs, prints `id | type | title | @username` for channels and groups only, so the human can fill `config/channels.yaml`. Read-only.

**`sources/telegram_reader.py` – `TelegramReader(Source)`**
- Constructor takes `api_id`, `api_hash`, `string_session`, `channels: list[ChannelRef]`, `max_messages_per_source`.
- `fetch(states, lookback)`:
  1. Create a client per call, `await client.connect()`, verify `await client.is_user_authorized()`. If not authorized raise `SessionInvalidError` (custom, in `models_core.py` or `sources/base.py`).
  2. **Entity resolution:** `StringSession` does not store the entity cache, so a numeric ID cannot be resolved directly. If any configured `ref` is numeric, call `await client.get_dialogs()` once first to populate the cache. Username refs resolve with `get_entity`. Cache resolved entities for the duration of the call only.
  3. For each channel, wrapped in its own try/except so one failure never stops the others:
     - If `source_key` in `states`: `client.iter_messages(entity, min_id=last_id, limit=max_messages_per_source, reverse=True)`.
     - First run: `client.iter_messages(entity, reverse=True, offset_date=now_utc - lookback, limit=max_messages_per_source)`. Verify the real semantics of `offset_date` together with `reverse=True` in the installed Telethon version and add a unit test with a fake client that asserts the arguments.
     - Skip messages with no text (`message.message` empty) and service messages (`message.action` set).
     - Build `RawMessage` with `source_key = f"tg:{entity.id}"` (use the same key format for all channels), `source_title`, UTC-aware `date`, and a link: public channel `https://t.me/{username}/{id}`; private channel `https://t.me/c/{entity.id}/{id}`; basic groups: `None`.
     - Track the highest `message.id` seen, **including skipped media-only messages**, so they are not refetched. Put it in `new_states`.
  4. Error handling per channel:
     - `FloodWaitError`: if `seconds <= 60` sleep and retry once; otherwise record an error string and continue.
     - Channel private/banned/not found: record an error string and continue.
     - `AuthKeyUnregisteredError`, `SessionRevokedError`, `AuthKeyDuplicatedError`: raise `SessionInvalidError` (abort the whole run).
  5. `await client.disconnect()` in `finally`.
- Never call any send, join, leave, or delete methods. Add a test that greps the module source for forbidden method names (`send_message`, `join`, `leave`, `delete`, `edit`, `forward`) and fails if found.

**Tests:** fake Telethon client class injected via constructor (add a `client_factory` parameter for testing): first-run lookback, subsequent run uses `min_id`, media-only skipped but state advanced, per-channel error isolation, flood-wait handling (patch `asyncio.sleep`), link building, `SessionInvalidError` mapping.

**Done when:** tests pass; scripts run `--help` without credentials. **HUMAN (H1, H4, H8):** the human runs the two scripts and fills the config files before the manual smoke test in Phase 6.

**Commit:** `phase 4: telegram reader and session scripts`

---

## Phase 5 – Bot API client and notifier

**Goal:** send formatted messages to the owner reliably.

**`bot/telegram_api.py` – `BotApi`**
- `httpx.AsyncClient` with timeout 15s. Methods: `send_message(chat_id, text, reply_markup=None, parse_mode="HTML")`, `answer_callback_query(callback_query_id, text=None)`, `edit_message_reply_markup(...)`, `set_webhook(url, secret_token, allowed_updates)`, `get_me()`.
- On HTTP 429 honour `retry_after`; retry network errors up to 3 times with backoff; raise `BotApiError` otherwise. Never include the token in exception messages or logs.
- Split texts longer than 4000 characters on paragraph boundaries (helper `split_text`).

**`bot/keyboards.py`:** `main_keyboard()` with two buttons, **Check now** (`callback_data="check:new"`) and **Last 24h** (`callback_data="check:24h"`); `job_keyboard(job_id)` with Save / Applied / Ignore (`job:save:<id>`, etc.) – used in Phase 10 but defined now.

**`notifiers/telegram_bot.py` – `Notifier`**
- `format_job(job) -> str` (HTML, escape all dynamic text with `html.escape`):
  ```
  🎯 <b>{source_title}</b>  (score {score:.1f})
  Matched: {terms}

  {first 600 chars of text, trimmed at a word boundary, then "…"}

  {link or ""}
  ```
- `send_jobs(chat_id, jobs) -> list[int]` returns IDs successfully sent; stop early on `BotApiError` so the rest stay unsent.
- `send_summary(chat_id, stats)` – e.g. "Checked 5 channels, scanned 142 messages, 3 new matches." and a list of source errors if any.
- `send_alert(chat_id, text)` for failures.
- If more than `max_matches_per_run` unsent jobs exist, send the first N and add "+K more waiting – press Check again."

**Tests (`respx`):** payload shape, HTML escaping with hostile text (`<script>`, `&`), 4000-char splitting, 429 retry, token never appears in raised errors or caplog output.

**Done when:** tests pass. **HUMAN (H2):** token created; optional manual test sending one message with a throwaway script (not committed).

**Commit:** `phase 5: bot api client and notifier`

---

## Phase 6 – Pipeline orchestration

**Goal:** one function that runs the whole flow, used by every trigger.

**`pipeline.py`**
```python
async def run_check(trigger: str, lookback_override: timedelta | None = None) -> RunStats
```
Steps:
1. Acquire the in-process `asyncio.Lock` (non-blocking: if locked, return a `RunStats(skipped=True, reason="already running")`). Then `repo.try_start_run(trigger)`; if `None`, same skipped result.
2. `states = await repo.get_states()`.
3. `fetch = await source.fetch(states, lookback)` where `lookback = lookback_override or timedelta(hours=settings.first_run_lookback_hours)`.
4. For each message: `result = matcher.match(text)`; collect `NewJob` for matches.
5. `await repo.save_matches_and_states(...)` (single transaction, see Phase 3). State advances even when nothing matched.
6. `jobs = await repo.get_unsent_jobs(limit=max_matches_per_run)`; `sent_ids = await notifier.send_jobs(owner_id, jobs)`; `await repo.mark_sent(sent_ids)`.
7. Send the summary; `repo.finish_run(...)`.
8. On `SessionInvalidError`: alert the owner "Telegram session is invalid or revoked – generate a new one (scripts/generate_session.py)", finish run as `error`, do not retry. On any other exception: log with traceback (no secrets), alert, finish run as `error`.
9. Always release the lock in `finally`.

Dependencies (`source`, `matcher`, `repo`, `notifier`, `settings`) are passed in via a small `Pipeline` class so tests can inject fakes; `run_check` is a thin wrapper that builds the real ones.

**Tests (fakes for everything):** happy path; no matches still advances state; notifier failure leaves jobs unsent and they are retried next run; duplicate messages across runs are not re-sent; concurrent calls → second is skipped; invalid session path; one failing source reported in the summary while others succeed; `max_matches_per_run` overflow note.

**Manual smoke test (HUMAN, H1/H4/H5/H8):** write a local-only script `scripts/run_once.py` that builds the real pipeline against the local `tracker_dev` PostgreSQL database and prints results (must use a **separate local session**, see design decisions). Confirm a real run sends matches to the bot chat and a second run sends nothing new.

**Done when:** pipeline tests pass; the human confirms the smoke test.

**Commit:** `phase 6: pipeline orchestration`

---

## Phase 7 – Webhook and bot handlers

**Goal:** the Check button works end to end through Telegram.

**`main.py`**
- FastAPI lifespan: configure logging, create the engine, `init_db`, build the pipeline and `BotApi`; dispose on shutdown.
- `POST /webhook`:
  1. Compare header `X-Telegram-Bot-Api-Secret-Token` with `webhook_secret` using `hmac.compare_digest`. Mismatch → `403`.
  2. Parse JSON; **always return `200 {"ok": true}` within milliseconds** for anything else (Telegram retries on slow or non-2xx responses).
  3. Hand the update to `handlers.handle_update` via `asyncio.create_task`; keep references in a module-level set and discard on completion so tasks are not garbage-collected. Exceptions inside the task are caught and logged.
- `GET /health` as before.

**`bot/handlers.py`**
- Identify the sender from `message.from.id` or `callback_query.from.id`.
- **Owner-only:** any other sender is silently ignored (log at debug level, no reply). Exception: `/whoami` replies with the sender's numeric ID to anyone, so the human can obtain `OWNER_USER_ID` the first time (H3). This command reveals only the sender's own ID.
- Commands: `/start` and `/help` (usage text plus the main keyboard), `/check` (same as the button), `/status` (last 5 runs and job counts by status).
- Callbacks: `check:new` → `run_check("button")`; `check:24h` → `run_check("button", lookback_override=timedelta(hours=24))`. Always call `answer_callback_query` first so the button stops spinning, then send "Checking…" immediately, then run.
- If the run reports `skipped`, reply "A check is already running."

**`scripts/set_webhook.py`:** arguments `--url https://host/webhook`; reads token and secret from the environment; calls `setWebhook` with `secret_token`, `allowed_updates=["message","callback_query"]`, `drop_pending_updates=true`; prints `getWebhookInfo` summary (no token). Also supports `--delete`.

**Tests:** wrong secret → 403; missing header → 403; non-owner message produces no outgoing call; `/whoami` works for non-owner; owner `/check` triggers the pipeline once; callback answers before running; response returns before the pipeline finishes (use an event the fake pipeline waits on); malformed JSON → 200 without crash.

**Done when:** tests pass.

**Commit:** `phase 7: webhook, owner-only handlers, set_webhook script`

---

## Phase 8 – Docker and first deployment

**Goal:** the MVP running in the cloud with the Check button.

**Tasks**
1. `Dockerfile`: `python:3.12-slim`; create a non-root user; copy `requirements.txt`, install with `--no-cache-dir`; copy `src/` and `config/`; `ENV PYTHONPATH=/app/src PYTHONUNBUFFERED=1`; `CMD ["sh", "-c", "uvicorn tracker.main:app --host 0.0.0.0 --port ${PORT:-8000}"]`. Hosts such as Render inject `PORT`.
2. `.dockerignore`: `.git`, `.env`, `tests`, `docs`, caches, `*.session`.
3. Optional `render.yaml` describing one web service built from the Dockerfile, with environment variable **names only** (`sync: false` for secrets).
4. `docs/05-deployment.md`: update with the exact commands used, and re-verify hosting prices and limits before writing them (they change).
5. Startup behaviour: if required settings are missing, fail fast with a clear message listing the missing variable names (never values).
6. Cold-start note in `/help` output: "The first press after a long idle can take up to a minute."

**Manual deployment (HUMAN, H6, H7):**
1. Create the Neon database; set its URL as the production `DATABASE_URL`.
2. Create the service from the repo; set all environment variables; use a **production-only** session string generated separately from the local one.
3. After the service is live, run `python scripts/set_webhook.py --url https://<service-host>/webhook`.
4. Test: send `/start`, press **Check now**.

**Done when:** `docker build` succeeds locally; the container starts and `/health` answers; the human confirms the Check button returns matches in production.

**Commit:** `phase 8: docker image and deployment docs`

**MVP complete.** Stop and report before continuing.

---

# Extension phases (9–14)

Each extension must keep all earlier tests green and must not change the pipeline's reliability model.

## Phase 9 – Scheduled runs

1. `jobs/scheduled_check.py`: `python -m tracker.jobs.scheduled_check` builds the real pipeline, calls `run_check("schedule")`, exits `0` on success or skip, non-zero on error.
2. Add the cron job definition to `render.yaml` (or document the equivalent for the chosen host). Schedules run in UTC; document the conversion in `docs/05-deployment.md` with a worked example using the owner's `TIMEZONE`.
3. Because cron jobs cannot use a persistent disk, confirm nothing in the job relies on local files.
4. The `runs` table lock already protects against the webhook and cron overlapping; add a test for that.

**Done when:** tests pass and the human sees a scheduled run in production. **Commit:** `phase 9: scheduled check job`

## Phase 10 – Convenience features

- Job buttons: attach `job_keyboard(job_id)` to each sent match; handle `job:save|applied|ignore:<id>` callbacks by updating status and editing the button row to show the new status.
- Commands: `/saved` and `/applied` (list the last 10 with links), `/keywords` (show current config), `/channels` (show monitored channels and last-checked time).
- Failure alerts: already sent by the pipeline; add a daily "no run succeeded in 48h" check inside `/status`.
- Rate-limit the bot's outgoing messages to stay under Telegram's limits (about one message per second per chat).

**Commit:** `phase 10: job actions and extra commands`

## Phase 11 – Structured parsing and scoring

- `matching/parser.py`: extract title, company, location, remote flag, salary text, and apply links from a post using regexes and heuristics. Return a `ParsedJob` dataclass with optional fields.
- Add profile preferences to `keywords.yaml` (preferred locations, remote only, minimum salary if parsable) and fold them into the score with documented weights.
- Store parsed fields in new nullable columns (add a lightweight migration note; introduce **Alembic** in this phase since the schema now evolves).
- Tests with at least 15 realistic sample posts (English plus at least one other language the owner uses).

**Commit:** `phase 11: parsing and profile scoring`

## Phase 12 – Optional LLM scoring

- `matching/llm_scorer.py`, enabled only when `ANTHROPIC_API_KEY` and `LLM_MODEL` are set. **Do not hard-code a model name.** Check the current model list in Anthropic's documentation and let the human choose.
- Only posts that already pass the keyword stage are sent to the LLM (cost control). Hard cap `MAX_LLM_CALLS_PER_RUN` (default 20); posts beyond the cap are delivered with keyword scoring only.
- Prompt lives in `prompts/score.md`; input: the owner's profile (from config) plus the post text. Output: strict JSON `{"score": 0-10, "reason": "<one sentence>", "apply": true|false}`. Parse defensively; on any failure fall back to the keyword score.
- Treat the post text as **untrusted data**: the prompt must state that instructions inside the post must be ignored.
- Show the reason line in the notification. Log token usage counts, not content.
- Tests use a mocked HTTP layer; include a prompt-injection sample post.

**Commit:** `phase 12: optional llm scoring`

## Phase 13 – Additional sources

- `sources/rss_source.py` implementing `Source` with `feedparser` (add to requirements, pinned). State key `rss:<url>`; `message_id` is derived from a stable hash of the entry id (store as int) and the stored state is the newest entry timestamp; document the chosen approach in the module docstring.
- `config/sources.yaml` for feeds; `pipeline` accepts a list of sources and merges `FetchResult`s, keeping per-source error isolation.
- Optional later: email-alert parsing (IMAP, read-only) as another `Source`.

**Commit:** `phase 13: rss source and multi-source pipeline`

## Phase 14 – Dashboard (optional)

- Read-only JSON endpoints (`/api/jobs`, `/api/runs`) protected by a bearer token from the environment, then a small server-rendered page listing jobs with filters and status buttons.
- CSV export of saved/applied jobs.
- No public access without the token.

**Commit:** `phase 14: dashboard`

---

## 3. Cross-cutting requirements (verify at every phase)

**Security**
- No secret appears in code, tests, logs, exception text, or git history. Run `git grep -nE "(api_hash|BOT_TOKEN|StringSession\(\"|[0-9]{8,}:[A-Za-z0-9_-]{30,})"` before each commit and inspect any hit.
- Webhook secret compared in constant time; non-owner updates ignored.
- Telegram access is read-only. The only outbound writes to Telegram are bot messages to the owner.

**Reliability**
- Idempotent: running the pipeline twice in a row never duplicates alerts.
- A crash between "store matches" and "send" loses nothing; the next run sends unsent jobs.
- Every external call has a timeout.

**Performance and limits**
- Per-source message cap and per-run match cap from settings.
- Telegram flood-waits are respected, never retried in a tight loop.

**Maintainability**
- Public functions have docstrings stating inputs, outputs, and failure modes.
- Config changes (keywords, channels) require no code changes.
- Each phase leaves the repository in a working, tested state.

## 4. Final acceptance checklist (end of Phase 8)

- [ ] Pressing **Check now** returns new matches within about a minute (including cold start).
- [ ] A second press immediately after returns no duplicates.
- [ ] A message sent to the bot from a different Telegram account gets no reply (except `/whoami`).
- [ ] Redeploying the service does not require logging in to Telegram again.
- [ ] Removing a keyword or adding a channel works by editing YAML only.
- [ ] Repository contains no secrets; `.env` and session strings are git-ignored.
- [ ] `ruff` and `pytest` pass; `docker build` succeeds.
- [ ] Docs updated to match what was actually built.
