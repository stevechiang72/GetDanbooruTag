"""LoRA Trigger Words of a Tag list (ADR 0018): pure helpers, no database or network.

The trigger text is user text that goes, verbatim, in front of the positive Prompt String. Terms in it
that are Danbooru tags are linked: picked into the list when they appear, and taken out again when they
disappear, but only if the link is what put them there.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable

# `(term:1.2)`: the weight is the user's; the tag inside is what gets matched.
_WEIGHTED = re.compile(r"^\((.+):\s*-?[0-9]*\.?[0-9]+\)$", re.DOTALL)
_PAIRS = ("()", "[]", "{}")
# More terms than any trigger text needs; keeps one save from becoming a huge lookup.
TERM_LIMIT = 60


def split_terms(text: str) -> list[str]:
    """The comma- or line-separated terms, trimmed, in order, empty ones dropped."""
    return [term.strip() for term in re.split(r"[,\n，、]", text) if term.strip()]


def term_key(term: str) -> str | None:
    """The text to match against tags, or None for LoRA syntax such as `<lora:name:0.8>`."""
    text = term.strip()
    if not text or "<" in text or ">" in text:
        return None
    weighted = _WEIGHTED.match(text)
    if weighted:
        text = weighted.group(1).strip()
    while len(text) >= 2 and text[0] + text[-1] in _PAIRS:
        text = text[1:-1].strip()
    text = text.replace(r"\(", "(").replace(r"\)", ")").strip()
    return text or None


def tag_name(text: str) -> str:
    """How Danbooru spells a tag typed by hand: lowercase, spaces as underscores."""
    return re.sub(r"\s+", "_", text.strip().lower())


def render_triggers(texts: Iterable[str]) -> str:
    """The trigger texts of one or more lists as one prompt part, each term once, in order."""
    terms = list(dict.fromkeys(term for text in texts for term in split_terms(text)))
    return ", ".join(terms)


def resolve(
    text: str,
    *,
    verify: Callable[[list[str]], list[dict]],
    mapping: Callable[[str], str | None],
    catalog: Callable[[list[str]], dict[str, str]] | None,
) -> tuple[list[str], list[str]]:
    """Exact matches only: (linked tags in order, terms that matched no tag).

    A term is tried as the user's own mapping, then as a tag name, then as an alias, other name or
    Chinese name in the local Tag Database. Every candidate must pass `verify`, so only existing,
    non-deprecated tags with posts are linked. Prefix and partial matches never count: a made-up
    trigger word must not pick some popular tag that happens to start the same way.
    """
    keys = [key for key in (term_key(term) for term in split_terms(text)) if key][:TERM_LIMIT]
    keys = list(dict.fromkeys(keys))
    found = catalog(keys) if catalog and keys else {}
    candidates = {key: [name for name in (mapping(key), tag_name(key), found.get(key)) if name] for key in keys}
    names = list(dict.fromkeys(name for options in candidates.values() for name in options))
    existing = {item["name"] for item in verify(names)} if names else set()
    linked: list[str] = []
    unmatched: list[str] = []
    for key in keys:
        match = next((name for name in candidates[key] if name in existing), None)
        if match is None:
            unmatched.append(key)
        elif match not in linked:
            linked.append(match)
    return linked, unmatched


def without_tag(text: str, tag: str, tags_of: Callable[[str], list[str]]) -> str:
    """The trigger text with every term that links to `tag` taken out; unchanged when none does.

    `tags_of` gives the tags one term links to (as `resolve` would). The remaining terms keep their
    order and are joined the way they are exported, with `, `.
    """
    terms = split_terms(text)
    kept = [term for term in terms if tag not in tags_of(term)]
    return text if len(kept) == len(terms) else ", ".join(kept)


def plan_links(
    links: dict[str, bool], positive: list[str], negative: list[str], tags: list[str]
) -> tuple[dict[str, bool], list[str], list[str]]:
    """What a new set of linked tags does to a list: (new links, tags to add, tags to remove).

    It compares with the previous links, never with the list itself, so a tag the user took out by
    hand stays out while its term stays in the text. A link remembers whether it added the tag
    (True) or found it already picked (False); only the first kind is removed with its term. A tag
    in the negative section is left there and not linked.
    """
    new_links: dict[str, bool] = {}
    add: list[str] = []
    for tag in tags:
        if tag in links:
            new_links[tag] = links[tag]
        elif tag in negative:
            continue
        elif tag in positive:
            new_links[tag] = False
        else:
            new_links[tag] = True
            add.append(tag)
    remove = [tag for tag, added in links.items() if added and tag not in new_links and tag in positive]
    return new_links, add, remove
