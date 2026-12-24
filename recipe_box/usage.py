"""Track what the app's AI requests cost against the credit the user added.

The Console balance can't be read from here, so this counts only this app's own
requests, priced from the exact token counts that come back with each answer.
"""

import logging
import sqlite3
from datetime import datetime, timezone

from flask import Blueprint, jsonify, request

from .db import get_usage_db
from .errors import Invalid
from .user import current_user_id

usage_api = Blueprint("usage", __name__)
log = logging.getLogger(__name__)

# US dollars per million tokens (input, output), checked 2026-12-23:
# https://platform.claude.com/docs/en/about-claude/pricing
PRICES = {
    "claude-sonnet-5-6": (2.00, 10.00),
    "claude-opus-5-6": (4.00, 20.00),
}
DEFAULT_CREDIT = 5.00
MAX_CREDIT = 100_000
RECENT = 10


def cost_of(model, input_tokens, output_tokens):
    input_price, output_price = PRICES[model]
    return (input_tokens * input_price + output_tokens * output_price) / 1_000_000


def record(purpose, model, tokens):
    """Save one request's cost. Never let bookkeeping lose an answer already paid for."""
    try:
        with get_usage_db() as db:
            db.execute(
                """INSERT INTO ai_requests
                   (user_id, made_at, purpose, model, input_tokens, output_tokens, cost)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    current_user_id(), datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    purpose, model, tokens.input_tokens, tokens.output_tokens,
                    cost_of(model, tokens.input_tokens, tokens.output_tokens),
                ),
            )
    except (sqlite3.Error, KeyError):
        log.exception("Couldn't record the cost of an AI request")


def summary():
    db, user = get_usage_db(), (current_user_id(),)
    settings = db.execute(
        "SELECT credit, counted_after FROM ai_credit WHERE user_id = ?", user
    ).fetchone()
    credit, counted_after = tuple(settings) if settings else (DEFAULT_CREDIT, 0)
    used = db.execute(
        "SELECT COALESCE(SUM(cost), 0) FROM ai_requests WHERE user_id = ? AND id > ?",
        (*user, counted_after),
    ).fetchone()[0]
    recent = db.execute(
        """SELECT made_at, purpose, model, cost FROM ai_requests
           WHERE user_id = ? ORDER BY id DESC LIMIT ?""",
        (*user, RECENT),
    )
    return {
        "credit": credit,
        "used": round(used, 6),
        "percent": round(used / credit * 100, 2),
        "recent": [dict(row) for row in recent],
    }


@usage_api.get("")
def get_usage():
    return jsonify(summary())


@usage_api.put("/credit")
def set_credit():
    """Set the credit amount, and optionally start counting again from zero."""
    body = request.get_json(silent=True)
    body = body if isinstance(body, dict) else {}
    try:
        if isinstance(body.get("credit"), bool):
            raise ValueError
        credit = round(float(body.get("credit")), 2)
    except (TypeError, ValueError, OverflowError):
        credit = 0
    if not 0 < credit <= MAX_CREDIT:
        raise Invalid("credit", "Enter an amount above zero.")
    with get_usage_db() as db:
        user = current_user_id()
        db.execute(
            """INSERT INTO ai_credit (user_id, credit) VALUES (?, ?)
               ON CONFLICT (user_id) DO UPDATE SET credit = excluded.credit""",
            (user, credit),
        )
        if body.get("restart") is True:
            db.execute(
                """UPDATE ai_credit SET counted_after =
                   (SELECT COALESCE(MAX(id), 0) FROM ai_requests) WHERE user_id = ?""",
                (user,),
            )
    return jsonify(summary())
