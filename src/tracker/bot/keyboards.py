"""Inline keyboards used by the bot."""


def main_keyboard() -> dict[str, list[list[dict[str, str]]]]:
    """Return the main check controls."""

    return {
        "inline_keyboard": [
            [{"text": "Check now", "callback_data": "check:new"}],
            [{"text": "Last 24h", "callback_data": "check:24h"}],
        ]
    }


def job_keyboard(job_id: int) -> dict[str, list[list[dict[str, str]]]]:
    """Return status controls for one job."""

    return {
        "inline_keyboard": [
            [
                {"text": "Save", "callback_data": f"job:save:{job_id}"},
                {"text": "Applied", "callback_data": f"job:applied:{job_id}"},
                {"text": "Ignore", "callback_data": f"job:ignore:{job_id}"},
            ]
        ]
    }
