"""The one place that calls the Claude API."""

import logging

import anthropic

from . import usage
from .errors import Invalid

log = logging.getLogger(__name__)


def get_client():
    return anthropic.Anthropic(timeout=180)


def ask(purpose, model, content, *, system, form, effort="medium"):
    """Have Claude fill in `form`, a pydantic model, and record what it cost."""
    try:
        response = get_client().messages.create(
            model=model,
            max_tokens=16000,
            output_config={
                "effort": effort,
                "format": {"type": "json_schema", "schema": anthropic.transform_schema(form)},
            },
            system=system,
            messages=[{"role": "user", "content": content}],
        )
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError):
        raise Invalid(None, "The AI service rejected the app's sign-in. See \"Setting up the AI\" in the README.", 503) from None
    except anthropic.RateLimitError:
        raise Invalid(None, "The AI service is busy or over its limit. Wait a minute and try again.", 503) from None
    except anthropic.APIStatusError as error:
        log.error("Claude API error %s (request %s): %s", error.status_code, error.request_id, error.message)
        if "credit balance" in str(error.message):
            raise Invalid(None, "The AI account is out of credit. Add some in the Claude Console.", 503) from None
        if error.status_code in (400, 413):
            raise Invalid(None, "The AI service couldn't read that. Try a smaller file, or paste the text.", 422) from None
        raise Invalid(None, "The AI service had a problem. Try again in a minute.", 502) from None
    except anthropic.APIConnectionError:
        raise Invalid(None, "Couldn't reach the AI service. Check your internet connection.", 502) from None
    except (TypeError, anthropic.AnthropicError) as error:
        # The SDK raises these before sending anything when it finds no credentials.
        log.error("Claude client error: %s", error)
        raise Invalid(None, "The AI isn't set up yet. See \"Setting up the AI\" in the README.", 503) from None

    usage.record(purpose, model, response.usage)  # Unusable answers are billed too.
    try:
        if response.stop_reason != "end_turn":
            raise ValueError(response.stop_reason)
        text = next((b.text for b in reversed(response.content) if b.type == "text"), "")
        return form.model_validate_json(text)
    except ValueError as error:  # Includes pydantic's ValidationError.
        log.error("Unusable answer from Claude (request %s): %s", response._request_id, error)
        raise Invalid(None, "The AI couldn't finish that. Try again.", 502) from None
