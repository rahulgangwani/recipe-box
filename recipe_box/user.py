"""Who is using the app, and what day it is for them."""

from datetime import date, timedelta

from flask import request


def current_user_id():
    """The one development user. Login will replace this."""
    return 1


def current_date():
    """The user's own date, which can differ from the server's by a day."""
    today = date.today()
    try:
        local = date.fromisoformat(request.headers.get("X-Local-Date", ""))
    except ValueError:
        return today
    return local if abs(local - today) <= timedelta(days=1) else today
