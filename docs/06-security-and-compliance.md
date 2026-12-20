# 06 – Security and Compliance

## Secrets

- The **StringSession** and `api_hash` give full access to the owner's Telegram account. Treat them like a password.
- Store secrets only in the host's environment or secret settings and in a local, git-ignored `.env`.
- Never commit `.env`, `*.session`, or the session string. `.gitignore` must exclude them.
- If a secret leaks: terminate the session in Telegram (Settings > Devices), revoke the bot token with @BotFather, and generate new values.
- Do not paste login codes, tokens, or session strings into chats or issue trackers.

## Access control

- The bot answers only the configured `OWNER_USER_ID`; all other senders are ignored.
- The webhook verifies Telegram's secret token header (`WEBHOOK_SECRET`) and rejects requests without it.
- Keep the repository private if configuration contains personal preferences.

## Telegram account safety

- Read-only: the user session never joins, posts, or sends messages.
- Keep request volume low and respect flood-wait errors.
- Only monitor channels the owner has legitimately joined.
- Automating a personal account may be restricted by Telegram's terms; keep usage light and personal.

## Data handling

- Store only what is needed: message IDs, job text snippets and links, sent status.
- Posts belong to their authors; the tool is for the owner's private reading, not republishing.
- Avoid logging full message text or secrets.

## Dependencies

- Pin dependency versions and update them periodically.
- Review new packages before adding them.
