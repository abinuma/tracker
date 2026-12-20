"""FastAPI application entry point."""

from fastapi import FastAPI

app = FastAPI()


@app.get("/health")
async def health() -> dict[str, str]:
    """Return service health without touching Telegram or the database."""

    return {"status": "ok"}
