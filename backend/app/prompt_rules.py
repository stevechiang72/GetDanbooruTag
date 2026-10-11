"""Conservative, table-driven hints for tags that usually contradict each other in one prompt.

These only warn; nothing here blocks or removes a tag. Hair and eye colors are deliberately not
checked because multicolored characters are common.
"""

from __future__ import annotations

import re
from typing import Any

COUNT_TAG = re.compile(r"^(\d+)\+?(girl|boy|other)s?$")
MULTIPLE_TAG = re.compile(r"^multiple_(girl|boy|other)s$")
KIND_LABEL = {"girl": "女性", "boy": "男性", "other": "其他"}

# (label, tags that normally exclude each other), checked in this order.
EXCLUSIVE_GROUPS: list[tuple[str, tuple[str, ...]]] = [
    ("髮長", ("very_short_hair", "short_hair", "medium_hair", "long_hair", "very_long_hair", "absurdly_long_hair")),
    ("胸部大小", ("flat_chest", "small_breasts", "medium_breasts", "large_breasts", "huge_breasts", "gigantic_breasts")),
    ("嘴巴", ("open_mouth", "closed_mouth")),
    ("眼睛", ("closed_eyes", "open_eyes")),
    ("時間", ("day", "night")),
    ("場所", ("indoors", "outdoors")),
    ("視角", ("from_above", "from_below")),
    ("姿勢", ("standing", "sitting", "kneeling", "lying")),
]


def _subjects(tags: list[str]) -> list[tuple[str, str, int]]:
    """(tag, kind, number of characters it implies) for every subject-count tag."""
    found: list[tuple[str, str, int]] = []
    for tag in tags:
        counted = COUNT_TAG.match(tag)
        if counted:
            found.append((tag, counted.group(2), int(counted.group(1))))
            continue
        multiple = MULTIPLE_TAG.match(tag)
        if multiple:
            found.append((tag, multiple.group(1), 2))
    return found


def find_conflicts(tags: list[str]) -> list[dict[str, Any]]:
    conflicts: list[dict[str, Any]] = []
    present = set(tags)
    subjects = _subjects(tags)

    for kind, label in KIND_LABEL.items():
        same_kind = [tag for tag, subject_kind, _ in subjects if subject_kind == kind]
        if len(same_kind) > 1:
            conflicts.append({"tags": same_kind, "reason": f"{label}人數標籤互相矛盾，同時指定了不同的人數。"})

    if "solo" in present and sum(count for _, _, count in subjects) >= 2:
        conflicts.append(
            {"tags": ["solo", *(tag for tag, _, _ in subjects)], "reason": "solo 代表只有一個角色，與指定兩人以上的人數標籤矛盾。"}
        )

    people = [tag for tag, kind, _ in subjects if kind in ("girl", "boy")]
    if "no_humans" in present and people:
        conflicts.append({"tags": ["no_humans", *people], "reason": "no_humans 代表畫面沒有人，與人數標籤矛盾。"})

    for label, group in EXCLUSIVE_GROUPS:
        involved = [tag for tag in tags if tag in group]
        if len(involved) > 1:
            conflicts.append({"tags": involved, "reason": f"{label}標籤通常只會擇一，同時出現可能互相抵消。"})
    return conflicts
