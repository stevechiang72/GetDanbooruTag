"""Checking AI translations before they are stored: shared by the localization route and the background job."""

from __future__ import annotations

import re
from typing import Any


def accepted_localizations(
    requested_tags: list[str],
    localized: list[dict[str, Any]],
) -> dict[str, dict[str, str]]:
    """Keep only translations that exactly match a requested tag once."""
    allowed = set(requested_tags)
    accepted: dict[str, dict[str, str]] = {}
    for item in localized:
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        chinese_name = item.get("chinese_name")
        if not isinstance(name, str) or name not in allowed:
            continue
        if name in accepted:
            continue
        if not isinstance(chinese_name, str) or not chinese_name.strip():
            continue
        description = item.get("description")
        clean_description = description.strip() if isinstance(description, str) else ""
        clean_description = re.sub(r"^(?:描述|說明)\s*[:：]\s*", "", clean_description)
        accepted[name] = {
            "name": name,
            "chinese_name": chinese_name.strip(),
            "description": clean_description,
        }
    return accepted
