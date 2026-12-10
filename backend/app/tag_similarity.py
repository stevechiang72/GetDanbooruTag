"""Similar Tags without AI (ADR 0013): score candidates from the local Tag Database's evidence.

Three kinds of evidence, all from Danbooru's own data:

- Tag group pages: tags listed in the same section of a hand-made ``tag_group:`` wiki page. A small section
  is strong evidence, a huge one (every colour) weak, and two tags on the same bullet even stronger.
- Implications: what the tag implies (cat_ears -> animal_ears), what implies it, and its siblings (other
  tags implying the same parent: fox_ears, rabbit_ears). Siblings of a parent with hundreds of children count less.
- Name words: Danbooru names are compositional, so shared words are evidence, weighted by how rare each word
  is (``twintails`` says much more than ``hair``) as a weighted Jaccard overlap.

A candidate needs real evidence to be shown; popularity and the same Tag Group only break ties.
Pure functions, no I/O.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from .tag_group_pages import section_heading
from .tag_groups import classify

SIMILAR_TOKEN_POOL = 300  # most-used tags per shared word that are considered
MIN_EVIDENCE = 1.0
# What a tag implies is the general idea it belongs to (cat_ears -> animal_ears, holding_umbrella -> umbrella).
PARENT_WEIGHT = 4.0
SOURCE = "local_similar"


def name_tokens(name: str) -> list[str]:
    """The words of a tag name: long_hair -> [long, hair]."""
    return [token for token in dict.fromkeys(name.lower().split("_")) if token and any(c.isalnum() for c in token)]


@dataclass
class SimilarityEvidence:
    target: dict[str, Any]
    # Only tags of the same kind are offered: general/meta (0, 5) or character/copyright (3, 4).
    bucket: tuple[int, ...] = (0, 5)
    sections: dict[str, list[tuple[str, str, int, int]]] = field(default_factory=dict)
    implications: dict[str, list[tuple[str, str, int]]] = field(default_factory=dict)
    token_candidates: set[str] = field(default_factory=set)

    def add_section(self, tag: str, page: str, section: str, size: int, cluster_size: int) -> None:
        """cluster_size is the size of the bullet shared with the target tag, 0 when it is a different bullet."""
        self.sections.setdefault(tag, []).append((page, section, size, cluster_size))

    def add_implication(self, tag: str, kind: str, via: str, family_size: int = 1) -> None:
        self.implications.setdefault(tag, []).append((kind, via, family_size))

    def add_token_candidate(self, tag: str) -> None:
        self.token_candidates.add(tag)

    def candidates(self) -> list[str]:
        return list(dict.fromkeys([*self.sections, *self.implications, *sorted(self.token_candidates)]))


def section_weight(size: int, cluster_size: int) -> float:
    """A small section is strong evidence; sharing a small bullet even more (a bullet of 60 hardly counts)."""
    bullet = 2.0 * min(1.0, 4 / cluster_size) if cluster_size else 0.0
    return min(4.0, 12 / math.log2(size + 2)) + bullet


def family_weight(family_size: int, cap: float) -> float:
    """Siblings, or children, of a tag with hundreds of them say less about each one."""
    return min(cap, 10 / math.log2(family_size + 2))


def word_overlap(a: str, b: str, frequencies: dict[str, int], total: int) -> float:
    """Weighted Jaccard overlap of two names' words; rare words weigh more."""
    words_a, words_b = set(name_tokens(a)), set(name_tokens(b))
    if not words_a or not words_b:
        return 0.0

    def weight(word: str) -> float:
        return math.log((total + 1) / (frequencies.get(word, 0) + 1)) + 0.1

    shared = sum(weight(word) for word in words_a & words_b)
    union = sum(weight(word) for word in words_a | words_b)
    return shared / union if union else 0.0


def _page_label(page: str) -> str:
    return page.split(":", 1)[-1].replace("_", " ")


def rank_similar(
    evidence: SimilarityEvidence,
    infos: dict[str, dict[str, Any]],
    frequencies: dict[str, int],
    total: int,
    *,
    limit: int = 20,
) -> list[dict[str, Any]]:
    target = evidence.target
    target_name = target["name"]
    target_group = classify(target_name, target.get("category"))
    scored: list[tuple[float, int, dict[str, Any]]] = []
    for name, info in infos.items():
        if name == target_name or info.get("category") not in evidence.bucket:
            continue
        parts: list[tuple[float, str]] = []

        sections = evidence.sections.get(name, [])
        if sections:
            best = max(sections, key=lambda entry: section_weight(entry[2], entry[3]))
            distinct = {(page, section) for page, section, _, _ in sections}
            score = section_weight(best[2], best[3]) + min(1.0, 0.5 * (len(distinct) - 1))
            parts.append((score, f"Danbooru Tag 群組「{_page_label(best[0])} › {section_heading(best[1])}」"))

        implications = evidence.implications.get(name, [])
        if implications:
            def implication_score(entry: tuple[str, str, int]) -> float:
                kind, _, family = entry
                if kind == "parent":
                    return PARENT_WEIGHT
                return family_weight(family, 3.0 if kind == "child" else 3.5)

            kind, via, _ = max(implications, key=implication_score)
            reason = {"parent": f"{target_name} 的上層 Tag", "child": f"{target_name} 的下層 Tag"}.get(kind, f"同屬 {via}")
            parts.append((max(implication_score(entry) for entry in implications), reason))

        overlap = word_overlap(target_name, name, frequencies, total)
        if overlap > 0:
            parts.append((4.0 * overlap, "名稱相近"))

        evidence_score = sum(score for score, _ in parts)
        if evidence_score < MIN_EVIDENCE:
            continue
        post_count = int(info.get("post_count") or 0)
        bonus = 0.12 * math.log10(post_count + 1)
        if classify(name, info.get("category")) == target_group:
            bonus += 0.5
        reason = max(parts)[1]
        scored.append(
            (
                evidence_score + bonus,
                post_count,
                {
                    "name": name,
                    "category": info.get("category"),
                    "post_count": post_count,
                    "source": SOURCE,
                    "similarity_reason": reason,
                },
            )
        )
    scored.sort(key=lambda item: (-item[0], -item[1], item[2]["name"]))
    return [item for _, _, item in scored[:limit]]
