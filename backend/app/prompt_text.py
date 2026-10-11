"""Pure helpers that turn Tag list entries into Prompt Strings for ComfyUI / A1111 style tools."""

from __future__ import annotations

WEIGHT_MIN = 0.1
WEIGHT_MAX = 2.0


def format_weight(weight: float) -> str:
    """1.2000000000000002 -> '1.2', 2.0 -> '2'."""
    return f"{round(weight, 2):g}"


def render_tag(tag: str, weight: float | None, *, escape_parentheses: bool, spaces: bool) -> str:
    text = tag.replace("_", " ") if spaces else tag
    if escape_parentheses:
        text = text.replace("(", r"\(").replace(")", r"\)")
    if weight is not None and round(weight, 2) != 1.0:
        return f"({text}:{format_weight(weight)})"
    return text


def render_prompt(
    tags: list[str],
    weights: dict[str, float],
    *,
    escape_parentheses: bool,
    spaces: bool,
    group_weight: float | None,
    prefix: str,
    suffix: str,
) -> str:
    """Comma-join prefix, tags and suffix; prefix and suffix are user text and are kept verbatim."""
    rendered = ", ".join(
        render_tag(tag, weights.get(tag), escape_parentheses=escape_parentheses, spaces=spaces) for tag in tags
    )
    if rendered and group_weight is not None and round(group_weight, 2) != 1.0:
        rendered = f"({rendered}:{format_weight(group_weight)})"
    parts = [prefix.strip(), rendered, suffix.strip()]
    return ", ".join(part for part in parts if part)
