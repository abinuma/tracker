# 01 – Scope and Objectives

## Problem

Job postings are spread across many Telegram channels and groups. Reading them manually is slow, and relevant roles get buried. The channels are owned by other people, so a bot added to them is not an option.

## Objective

Automatically collect new posts from the channels and groups the user has already joined, keep only the ones matching the user's skills and preferences, and deliver them to the user in a private Telegram chat.

## Goals

1. Read messages from channels and groups the user is a member of, without needing admin rights.
2. Fetch only messages not processed before (no duplicates).
3. Match posts against configurable keywords (include and exclude lists), later with scoring.
4. Deliver matches through a personal bot with normal phone notifications.
5. Let the user trigger a check on demand with a **Check** button in the bot chat.
6. Optionally run scheduled checks at fixed times of day (for example 02:00–05:00 and 15:00–17:00).
7. Run cheaply, ideally on a free or very low-cost host.
8. Keep the code modular so new sources and smarter matching can be added later.

## Non-goals (for now)

- Not a public or multi-user service. Single user: the owner.
- No posting, joining, or messaging in the source channels. Read-only.
- No automatic job applications.
- No scraping of websites in the first version (planned later as extra sources).

## Constraints

- A bot cannot read channels it has not been added to, so reading must happen through the user's own Telegram account (user API via Telethon).
- Free hosting tiers may sleep or lose local files, so state must live outside the container (see deployment doc).
- Telegram may restrict accounts that behave like spam. The tool must stay read-only and light.

## Success criteria

- Pressing **Check** returns new matching posts within about a minute, including host wake-up time.
- No duplicate alerts across runs or restarts.
- Session credentials survive redeploys without logging in again.
- Adding a keyword or channel needs only a config change, not code edits.
