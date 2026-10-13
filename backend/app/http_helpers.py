"""Small helpers every route module shares."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any, Literal

from fastapi import HTTPException

from .constants import AI_UNAVAILABLE_DETAIL, DANBOORU_UNAVAILABLE_DETAIL
from .errors import DanbooruUnavailable
from .protocols import SettingsStore

logger = logging.getLogger(__name__)


@contextmanager
def danbooru_required() -> Iterator[None]:
    """Turn a Danbooru outage into a 502 instead of letting it look like an empty answer."""
    try:
        yield
    except DanbooruUnavailable as error:
        logger.error("Danbooru request failed: %s", error)
        raise HTTPException(status_code=502, detail=DANBOORU_UNAVAILABLE_DETAIL) from error


def ask_ai(call: Callable[[], list[dict[str, Any]]], purpose: str) -> list[dict[str, Any]]:
    """Run an AI call; any failure becomes a 502 and only the exception type is logged."""
    try:
        return call()
    except Exception as error:
        logger.error("Selected AI provider failed for %s: %s", purpose, type(error).__name__)
        raise HTTPException(status_code=502, detail=AI_UNAVAILABLE_DETAIL) from error


def selected_provider(settings_store: SettingsStore) -> tuple[Literal["strata", "gemini"], str]:
    settings = settings_store.get()
    provider: Literal["strata", "gemini"] = "gemini" if settings.get("inference_provider") == "gemini" else "strata"
    model = settings.get("gemini_model", "") if provider == "gemini" else settings.get("strata_model", "")
    return provider, model
