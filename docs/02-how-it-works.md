# 02 – How It Works

## Two Telegram identities

| Identity | Used for | Library |
|----------|----------|---------|
| **User account** (the owner) | Reading channels and groups already joined | Telethon (user API) |
| **Bot** (created with @BotFather) | Receiving the Check button press and sending results | Telegram Bot API over HTTPS |

The bot cannot read third-party channels. The user session does the reading; the bot only talks to the owner.

## Data flow

```
 Trigger (button press or schedule)
            |
            v
   Telethon session (user account)
   reads channels newer than last_message_id
            |
            v
   Matching pipeline (keywords -> scoring)
            |
            v
   Storage: save new last_message_id, record sent jobs
            |
            v
   Bot sends matches to the owner's private chat
```

## Trigger modes

### 1. On demand (webhook)

1. The owner presses **Check** in the bot chat.
2. Telegram sends the update to the service's webhook URL, which wakes the host if it was sleeping.
3. The service replies immediately ("Checking...") to satisfy Telegram's timeout, then does the work in the background.
4. Results are sent to the chat.

Only messages from the owner's Telegram user ID are accepted; all others are ignored.

### 2. Scheduled (cron)

A scheduled job starts the same pipeline at fixed times. It fetches everything posted since the last run, sends matches, and exits. One run at the start of each window is enough because history is kept on Telegram's servers. Hosts usually schedule in UTC, so local times must be converted.

Both modes call the same function, so behaviour is identical.

## "Unread" is not used

Telegram's read flag changes whenever the owner opens a channel in the app. Instead the tool stores the **last processed message ID per channel** and fetches only newer messages. On the first run, it looks back a limited period (default 24 hours) to avoid flooding.

## Matching stages

1. **Stage 1 – Keywords:** include list, exclude list, optional regex. Case-insensitive.
2. **Stage 2 – Parsing and scoring:** extract title, company, location, remote flag, link, salary; score against the profile.
3. **Stage 3 – LLM scoring (optional):** send plausible posts (after keyword pre-filter) to an LLM with the user's profile and get a score and a one-line reason.

## State that must persist

| Data | Why | Where |
|------|-----|-------|
| Telegram session (StringSession) | Stay logged in | Secret environment variable |
| last_message_id per channel | Avoid duplicates | External database |
| Sent job records | Dedupe, later "saved/applied" tracking | External database |
| Keywords, channel list | Configuration | Files in `config/` |

## Error handling

- Telegram flood-wait errors: wait the requested time, then continue.
- One failing channel must not stop the others.
- Failures are logged and a short alert is sent to the bot chat.
