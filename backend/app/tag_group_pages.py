"""Read Danbooru's hand-made tag group wiki pages (tag_group:hair_styles, ...) into similarity clusters (ADR 0013).

A page is split into sections by its DText headings (``h4#long. Long hair``). Every top-level bullet
(``* ...``) starts a cluster and its ``**`` sub-bullets join it, so ``* [[angry]]`` with ``** [[glaring]]`` and a
line such as ``* [[inverted bob]] ([[bob cut]])`` each end up together. Only links on bullet lines count, so the
page's prose and table of contents are ignored, and sections that only point elsewhere ("Related tag groups",
"See also") are skipped. Standard library only.
"""

from __future__ import annotations

import re
from typing import NamedTuple

_HEADING = re.compile(r"^h[1-6](?:#[\w-]+)?\.\s*(.+?)\s*$", re.IGNORECASE)
_BULLET = re.compile(r"^(\*+)\s")
_LINK = re.compile(r"\[\[([^\]|]+)(?:\|[^\]]*)?\]\]")
_LINK_TEXT = re.compile(r"\[\[([^\]|]+)(?:\|([^\]]*))?\]\]")
_SKIPPED_SECTIONS = ("related", "see also")


class GroupMember(NamedTuple):
    section: str  # "<index>:<heading>", unique within the page
    cluster: int  # top-level bullet number within the page
    tag: str


def link_to_tag(link: str) -> str | None:
    """A wiki link as a tag name, or None for links to other wiki pages (tag_group:, howto:, ...)."""
    name = re.sub(r"\s+", "_", link.strip().lower())
    if not name or ":" in name or name.startswith("#"):
        return None
    return name


def parse_tag_group_page(body: str) -> list[GroupMember]:
    members: list[GroupMember] = []
    section = "0:"
    section_index = 0
    skipping = False
    cluster = 0
    in_cluster = False
    for raw_line in body.splitlines():
        line = raw_line.strip()
        heading = _HEADING.match(line)
        if heading:
            section_index += 1
            title = _LINK_TEXT.sub(lambda match: match.group(2) or match.group(1), heading.group(1)).strip()
            section = f"{section_index}:{title}"
            skipping = any(word in title.lower() for word in _SKIPPED_SECTIONS)
            in_cluster = False
            continue
        bullet = _BULLET.match(line)
        if not bullet:
            if line:
                in_cluster = False
            continue
        if skipping:
            continue
        if len(bullet.group(1)) == 1 or not in_cluster:
            cluster += 1
            in_cluster = True
        for link in _LINK.findall(line):
            tag = link_to_tag(link)
            if tag:
                members.append(GroupMember(section, cluster, tag))
    return members


def section_heading(section: str) -> str:
    """The heading part of a stored section key, without wiki link markup (older snapshots kept it)."""
    heading = section.split(":", 1)[1] if ":" in section else section
    return _LINK_TEXT.sub(lambda match: match.group(2) or match.group(1), heading).strip()
