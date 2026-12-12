"""The local Tag Database inside the SQLite file: a snapshot of Danbooru tags, aliases and other names (ADR 0011).

SqliteStore mixes this in. Rows are written with the generation of the sync that saw them; once a sync
finishes every stage, rows from older generations are pruned, so a failed sync never loses data.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import AbstractContextManager
from typing import Any

from .tag_group_pages import parse_tag_group_page
from .zh_fold import fold
from .tag_similarity import SIMILAR_TOKEN_POOL, SimilarityEvidence, name_tokens, rank_similar

_CJK = re.compile(r"[぀-ヿ㐀-鿿豈-﫿]")
_SOURCE_NAME = "danbooru_direct"
_SOURCE_OTHER = "danbooru_other_name"


def normalize_name(text: str) -> str:
    """How queries and other names are compared: trimmed, lowercase, spaces as underscores."""
    return re.sub(r"\s+", "_", text.strip().lower())


def migrate_tag_database(connection: sqlite3.Connection) -> None:
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS tag_catalog (
            name TEXT PRIMARY KEY,
            category INTEGER NOT NULL,
            post_count INTEGER NOT NULL,
            generation INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS tag_catalog_by_count ON tag_catalog(category, post_count);
        CREATE TABLE IF NOT EXISTS tag_catalog_aliases (
            antecedent TEXT PRIMARY KEY,
            consequent TEXT NOT NULL,
            generation INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS tag_catalog_other_names (
            tag TEXT NOT NULL,
            other_name TEXT NOT NULL,
            generation INTEGER NOT NULL,
            PRIMARY KEY (tag, other_name)
        );
        CREATE INDEX IF NOT EXISTS tag_catalog_other_names_by_name ON tag_catalog_other_names(other_name);
        CREATE TABLE IF NOT EXISTS tag_catalog_state (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        -- Tags the background translation could not translate, so a resumed job does not retry them forever.
        CREATE TABLE IF NOT EXISTS tag_translation_misses (tag TEXT PRIMARY KEY, attempts INTEGER NOT NULL);
        """
    )


def migrate_tag_similarity(connection: sqlite3.Connection) -> None:
    """Tables behind local Similar Tags (ADR 0013): implications, tag group pages and name words."""
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS tag_catalog_implications (
            antecedent TEXT NOT NULL,
            consequent TEXT NOT NULL,
            generation INTEGER NOT NULL,
            PRIMARY KEY (antecedent, consequent)
        );
        CREATE INDEX IF NOT EXISTS tag_catalog_implications_by_consequent ON tag_catalog_implications(consequent);
        CREATE TABLE IF NOT EXISTS tag_catalog_group_members (
            page TEXT NOT NULL,
            section TEXT NOT NULL,
            cluster INTEGER NOT NULL,
            tag TEXT NOT NULL,
            generation INTEGER NOT NULL,
            PRIMARY KEY (page, section, cluster, tag)
        );
        CREATE INDEX IF NOT EXISTS tag_catalog_group_members_by_tag ON tag_catalog_group_members(tag);
        -- Derived from tag_catalog after every complete sync: each tag's words (long_hair -> long, hair).
        CREATE TABLE IF NOT EXISTS tag_catalog_tokens (
            token TEXT NOT NULL,
            tag TEXT NOT NULL,
            PRIMARY KEY (token, tag)
        ) WITHOUT ROWID;
        """
    )


class CatalogStoreMixin:
    """Methods SqliteStore gains for the Tag Database; needs the host's _connect()."""

    def _connect(self) -> AbstractContextManager[sqlite3.Connection]:  # provided by SqliteStore
        raise NotImplementedError

    # --- state -------------------------------------------------------------------------------

    def get_catalog_state(self) -> dict[str, str]:
        with self._connect() as connection:
            return {row["key"]: row["value"] for row in connection.execute("SELECT key, value FROM tag_catalog_state")}

    def set_catalog_state(self, values: dict[str, str | None]) -> None:
        with self._connect() as connection:
            for key, value in values.items():
                if value is None:
                    connection.execute("DELETE FROM tag_catalog_state WHERE key = ?", (key,))
                else:
                    connection.execute(
                        "INSERT INTO tag_catalog_state(key, value) VALUES (?, ?) "
                        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                        (key, value),
                    )

    # --- writing a sync ----------------------------------------------------------------------

    def save_catalog_tags(self, tags: Iterable[dict[str, Any]], generation: int) -> int:
        rows = [
            (item["name"], int(item["category"]), int(item["post_count"]), generation)
            for item in tags
            if isinstance(item.get("name"), str) and isinstance(item.get("category"), int)
            and isinstance(item.get("post_count"), int)
        ]
        with self._connect() as connection:
            connection.executemany(
                "INSERT INTO tag_catalog(name, category, post_count, generation) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(name) DO UPDATE SET category = excluded.category, post_count = excluded.post_count, "
                "generation = excluded.generation",
                rows,
            )
        return len(rows)

    def save_catalog_aliases(self, aliases: Iterable[tuple[str, str]], generation: int) -> int:
        """Keep only aliases that point at a tag in the catalog."""
        with self._connect() as connection:
            before = connection.total_changes
            connection.executemany(
                "INSERT INTO tag_catalog_aliases(antecedent, consequent, generation) "
                "SELECT ?, ?, ? WHERE EXISTS (SELECT 1 FROM tag_catalog WHERE name = ?) "
                "ON CONFLICT(antecedent) DO UPDATE SET consequent = excluded.consequent, generation = excluded.generation",
                [(antecedent, consequent, generation, consequent) for antecedent, consequent in aliases],
            )
            return connection.total_changes - before

    def save_catalog_other_names(self, names: Iterable[tuple[str, list[str]]], generation: int) -> int:
        """Other names (from Danbooru wiki pages) of tags in the catalog, stored normalized."""
        rows = [
            (tag, normalize_name(other), fold(normalize_name(other)), generation, tag)
            for tag, others in names
            for other in dict.fromkeys(others)
            if isinstance(other, str) and normalize_name(other)
        ]
        with self._connect() as connection:
            before = connection.total_changes
            connection.executemany(
                "INSERT INTO tag_catalog_other_names(tag, other_name, name_key, generation) "
                "SELECT ?, ?, ?, ? WHERE EXISTS (SELECT 1 FROM tag_catalog WHERE name = ?) "
                "ON CONFLICT(tag, other_name) DO UPDATE SET generation = excluded.generation, name_key = excluded.name_key",
                rows,
            )
            return connection.total_changes - before

    def save_catalog_implications(self, implications: Iterable[tuple[str, str]], generation: int) -> int:
        """Keep only implications between two tags in the catalog."""
        with self._connect() as connection:
            before = connection.total_changes
            connection.executemany(
                "INSERT INTO tag_catalog_implications(antecedent, consequent, generation) "
                "SELECT ?, ?, ? WHERE EXISTS (SELECT 1 FROM tag_catalog WHERE name = ?) "
                "AND EXISTS (SELECT 1 FROM tag_catalog WHERE name = ?) "
                "ON CONFLICT(antecedent, consequent) DO UPDATE SET generation = excluded.generation",
                [(antecedent, consequent, generation, antecedent, consequent) for antecedent, consequent in implications],
            )
            return connection.total_changes - before

    def save_catalog_group_pages(self, pages: Iterable[tuple[str, str]], generation: int) -> int:
        """Members of Danbooru's tag group pages; links to an alias count as its tag, unknown tags are dropped.

        Run after the aliases stage so the alias table is current.
        """
        rows = [
            (title, member.section, member.cluster, generation, member.tag, member.tag)
            for title, body in pages
            for member in parse_tag_group_page(body)
        ]
        with self._connect() as connection:
            before = connection.total_changes
            connection.executemany(
                "INSERT INTO tag_catalog_group_members(page, section, cluster, tag, generation) "
                "SELECT ?, ?, ?, c.name, ? FROM tag_catalog c "
                "WHERE c.name = COALESCE((SELECT consequent FROM tag_catalog_aliases WHERE antecedent = ?), ?) "
                "ON CONFLICT(page, section, cluster, tag) DO UPDATE SET generation = excluded.generation",
                rows,
            )
            return connection.total_changes - before

    def prune_catalog(self, generation: int) -> None:
        """Drop everything an earlier sync saw that this complete sync did not, then rebuild the name words."""
        with self._connect() as connection:
            for table in (
                "tag_catalog",
                "tag_catalog_aliases",
                "tag_catalog_other_names",
                "tag_catalog_implications",
                "tag_catalog_group_members",
            ):
                connection.execute(f"DELETE FROM {table} WHERE generation < ?", (generation,))
            connection.execute(
                "DELETE FROM tag_catalog_aliases WHERE consequent NOT IN (SELECT name FROM tag_catalog)"
            )
            connection.execute(
                "DELETE FROM tag_catalog_other_names WHERE tag NOT IN (SELECT name FROM tag_catalog)"
            )
            connection.execute(
                "DELETE FROM tag_catalog_implications WHERE antecedent NOT IN (SELECT name FROM tag_catalog) "
                "OR consequent NOT IN (SELECT name FROM tag_catalog)"
            )
            connection.execute(
                "DELETE FROM tag_catalog_group_members WHERE tag NOT IN (SELECT name FROM tag_catalog)"
            )
            connection.execute("DELETE FROM tag_catalog_tokens")
            names = [row[0] for row in connection.execute("SELECT name FROM tag_catalog")]
            connection.executemany(
                "INSERT OR IGNORE INTO tag_catalog_tokens(token, tag) VALUES (?, ?)",
                ((token, name) for name in names for token in name_tokens(name)),
            )

    # --- reading -----------------------------------------------------------------------------

    def catalog_counts(self) -> dict[str, int]:
        with self._connect() as connection:
            rows = connection.execute("SELECT category, COUNT(*) AS n FROM tag_catalog GROUP BY category").fetchall()
            aliases = connection.execute("SELECT COUNT(*) FROM tag_catalog_aliases").fetchone()[0]
            others = connection.execute("SELECT COUNT(*) FROM tag_catalog_other_names").fetchone()[0]
            implications = connection.execute("SELECT COUNT(*) FROM tag_catalog_implications").fetchone()[0]
            grouped = connection.execute("SELECT COUNT(DISTINCT tag) FROM tag_catalog_group_members").fetchone()[0]
        counts = {str(row["category"]): row["n"] for row in rows}
        return {
            "tags": sum(counts.values()),
            "aliases": aliases,
            "other_names": others,
            "implications": implications,
            "grouped_tags": grouped,
            **{f"category_{k}": v for k, v in counts.items()},
        }

    def catalog_post_count(self, tag: str) -> int | None:
        """A tag's post count in the snapshot, or None when it is not there (it picks the example search, ADR 0022)."""
        with self._connect() as connection:
            row = connection.execute("SELECT post_count FROM tag_catalog WHERE name = ?", (tag,)).fetchone()
        return int(row["post_count"]) if row else None

    def lookup_catalog(self, names: list[str]) -> list[dict[str, Any]]:
        unique = list(dict.fromkeys(name for name in names if name))
        found: dict[str, dict[str, Any]] = {}
        with self._connect() as connection:
            for start in range(0, len(unique), 500):
                chunk = unique[start : start + 500]
                placeholders = ",".join("?" for _ in chunk)
                for row in connection.execute(
                    f"SELECT name, category, post_count FROM tag_catalog WHERE name IN ({placeholders})", chunk
                ):
                    found[row["name"]] = dict(row)
        return [found[name] for name in unique if name in found]

    def resolve_catalog_terms(self, terms: list[str]) -> dict[str, str]:
        """Exact alias, other name or Chinese name -> tag (most posts first); never a partial match (ADR 0018)."""
        found: dict[str, str] = {}
        with self._connect() as connection:
            for term in dict.fromkeys(terms):
                key = normalize_name(term)
                if not key:
                    continue
                row = connection.execute(
                    "SELECT consequent AS name FROM tag_catalog_aliases WHERE antecedent = ?", (key,)
                ).fetchone()
                if row is None:
                    row = connection.execute(
                        "SELECT m.tag AS name FROM (SELECT tag FROM tag_catalog_other_names WHERE name_key = ? "
                        "UNION SELECT tag FROM tag_localizations WHERE chinese_key = ?) m "
                        "LEFT JOIN tag_catalog c ON c.name = m.tag ORDER BY COALESCE(c.post_count, 0) DESC LIMIT 1",
                        (fold(key), fold(term.strip())),
                    ).fetchone()
                if row is not None:
                    found[term] = row["name"]
        return found

    def search_catalog(self, query: str, limit: int = 20) -> list[dict[str, Any]]:
        """Local stand-in for Danbooru autocomplete, best matches first.

        Exact name, alias, exact other name or Chinese name, then partial matches ranked by post count:
        Chinese/Japanese text is matched anywhere in other names and Chinese names, Latin text by name
        prefix, word prefix and alias prefix.
        """
        key = normalize_name(query)
        raw = query.strip()
        if not key:
            return []
        results: dict[str, dict[str, Any]] = {}

        def take(rows: Iterator[sqlite3.Row] | list[sqlite3.Row], source: str) -> None:
            for row in rows:
                if len(results) >= limit:
                    return
                results.setdefault(
                    row["name"],
                    {"name": row["name"], "category": row["category"], "post_count": row["post_count"], "source": source},
                )

        select = "SELECT c.name, c.category, c.post_count FROM tag_catalog c"
        with self._connect() as connection:
            take(connection.execute(f"{select} WHERE c.name = ?", (key,)).fetchall(), _SOURCE_NAME)
            take(
                connection.execute(
                    f"{select} JOIN tag_catalog_aliases a ON a.consequent = c.name WHERE a.antecedent = ?", (key,)
                ).fetchall(),
                _SOURCE_OTHER,
            )
            take(
                connection.execute(
                    f"{select} WHERE c.name IN (SELECT tag FROM tag_catalog_other_names WHERE name_key = ? "
                    "UNION SELECT tag FROM tag_localizations WHERE chinese_key = ?) ORDER BY c.post_count DESC",
                    (fold(key), fold(raw)),
                ).fetchall(),
                _SOURCE_OTHER,
            )
            if _CJK.search(raw):
                pattern = f"%{_escape_like(fold(key))}%"
                raw_pattern = f"%{_escape_like(fold(raw))}%"
                take(
                    connection.execute(
                        f"{select} WHERE c.name IN (SELECT tag FROM tag_catalog_other_names WHERE name_key LIKE ? ESCAPE '\\' "
                        "UNION SELECT tag FROM tag_localizations WHERE chinese_key LIKE ? ESCAPE '\\') "
                        "ORDER BY c.post_count DESC LIMIT ?",
                        (pattern, raw_pattern, limit),
                    ).fetchall(),
                    _SOURCE_OTHER,
                )
            else:
                upper = key + "￿"
                take(
                    connection.execute(
                        f"{select} WHERE c.name >= ? AND c.name < ? ORDER BY c.post_count DESC LIMIT ?",
                        (key, upper, limit),
                    ).fetchall(),
                    _SOURCE_NAME,
                )
                take(
                    connection.execute(
                        f"{select} JOIN tag_catalog_aliases a ON a.consequent = c.name "
                        "WHERE a.antecedent >= ? AND a.antecedent < ? ORDER BY c.post_count DESC LIMIT ?",
                        (key, upper, limit),
                    ).fetchall(),
                    _SOURCE_OTHER,
                )
                if len(key) >= 2:
                    take(
                        connection.execute(
                            f"{select} WHERE c.name LIKE ? ESCAPE '\\' ORDER BY c.post_count DESC LIMIT ?",
                            (f"%\\_{_escape_like(key)}%", limit),
                        ).fetchall(),
                        _SOURCE_NAME,
                    )
        return list(results.values())

    # --- tag browser (ADR 0014) ------------------------------------------------------------------

    def catalog_group_page_sizes(self, categories: tuple[int, ...], min_posts: int) -> dict[str, int]:
        """Distinct browsable tags on each tag group page, keyed by stored page title."""
        placeholders = ",".join("?" for _ in categories)
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT m.page, COUNT(DISTINCT m.tag) AS size FROM tag_catalog_group_members m "
                f"JOIN tag_catalog c ON c.name = m.tag WHERE c.category IN ({placeholders}) AND c.post_count >= ? "
                "GROUP BY m.page",
                (*categories, min_posts),
            ).fetchall()
        return {row["page"]: row["size"] for row in rows}

    def catalog_group_page(self, page: str, categories: tuple[int, ...], min_posts: int) -> list[dict[str, Any]]:
        """The browsable tags of one page with their section, each once per section, most used first."""
        placeholders = ",".join("?" for _ in categories)
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT m.section, c.name, c.category, c.post_count FROM tag_catalog_group_members m "
                "JOIN tag_catalog c ON c.name = m.tag "
                f"WHERE m.page = ? AND c.category IN ({placeholders}) AND c.post_count >= ? "
                "GROUP BY m.section, c.name ORDER BY c.post_count DESC, c.name",
                (page, *categories, min_posts),
            ).fetchall()
        return [dict(row) for row in rows]

    # --- similar tags (ADR 0013) -----------------------------------------------------------------

    def similar_catalog_tags(self, tag: str, limit: int = 20) -> list[dict[str, Any]] | None:
        """Tags like this one from the snapshot alone, best first; None when the tag is not in it."""
        key = normalize_name(tag)
        with self._connect() as connection:
            alias = connection.execute(
                "SELECT consequent FROM tag_catalog_aliases WHERE antecedent = ?", (key,)
            ).fetchone()
            name = alias[0] if alias else key
            target = connection.execute(
                "SELECT name, category, post_count FROM tag_catalog WHERE name = ?", (name,)
            ).fetchone()
            if target is None:
                return None
            evidence = SimilarityEvidence(target=dict(target))
            bucket = (3, 4) if target["category"] in (3, 4) else (0, 5)

            # Tag group pages: every section the tag appears in, with the other members, the section size and,
            # for members on the same bullet as the tag, that bullet's size.
            members = connection.execute(
                "SELECT page, section, cluster, tag FROM tag_catalog_group_members "
                "WHERE (page, section) IN (SELECT page, section FROM tag_catalog_group_members WHERE tag = ?)",
                (name,),
            ).fetchall()
            section_tags: dict[tuple[str, str], set[str]] = {}
            cluster_tags: dict[tuple[str, str, int], set[str]] = {}
            for row in members:
                section_tags.setdefault((row["page"], row["section"]), set()).add(row["tag"])
                cluster_tags.setdefault((row["page"], row["section"], row["cluster"]), set()).add(row["tag"])
            own_clusters = {key for key, tags in cluster_tags.items() if name in tags}
            for row in members:
                cluster_key = (row["page"], row["section"], row["cluster"])
                evidence.add_section(
                    row["tag"],
                    row["page"],
                    row["section"],
                    len(section_tags[(row["page"], row["section"])]),
                    len(cluster_tags[cluster_key]) if cluster_key in own_clusters else 0,
                )

            # Implications: what this tag implies, what implies it, and the other tags implying the same thing.
            parents = [row[0] for row in connection.execute(
                "SELECT consequent FROM tag_catalog_implications WHERE antecedent = ?", (name,)
            )]
            children = [row[0] for row in connection.execute(
                "SELECT antecedent FROM tag_catalog_implications WHERE consequent = ?", (name,)
            )]
            for child in children:
                evidence.add_implication(child, "child", name, family_size=len(children))
            for parent in parents:
                evidence.add_implication(parent, "parent", parent)
                siblings = [row[0] for row in connection.execute(
                    "SELECT antecedent FROM tag_catalog_implications WHERE consequent = ?", (parent,)
                )]
                for sibling in siblings:
                    evidence.add_implication(sibling, "sibling", parent, family_size=len(siblings))

            # Name words: tags sharing a word, the most used first, within the same kind of tag.
            tokens = name_tokens(name)
            placeholders = ",".join("?" for _ in bucket)
            for token in tokens:
                for row in connection.execute(
                    f"SELECT t.tag FROM tag_catalog_tokens t JOIN tag_catalog c ON c.name = t.tag "
                    f"WHERE t.token = ? AND c.category IN ({placeholders}) ORDER BY c.post_count DESC LIMIT ?",
                    (token, *bucket, SIMILAR_TOKEN_POOL),
                ):
                    evidence.add_token_candidate(row[0])

            candidates = [candidate for candidate in evidence.candidates() if candidate != name]
            evidence.bucket = bucket
            infos: dict[str, dict[str, Any]] = {}
            for start in range(0, len(candidates), 500):
                chunk = candidates[start : start + 500]
                marks = ",".join("?" for _ in chunk)
                for row in connection.execute(
                    f"SELECT name, category, post_count FROM tag_catalog WHERE name IN ({marks})", chunk
                ):
                    infos[row["name"]] = dict(row)
            words = sorted({token for candidate in [name, *infos] for token in name_tokens(candidate)})
            frequencies: dict[str, int] = {}
            for start in range(0, len(words), 500):
                chunk = words[start : start + 500]
                marks = ",".join("?" for _ in chunk)
                for row in connection.execute(
                    f"SELECT token, COUNT(*) FROM tag_catalog_tokens WHERE token IN ({marks}) GROUP BY token", chunk
                ):
                    frequencies[row[0]] = row[1]
            total = connection.execute("SELECT COUNT(*) FROM tag_catalog").fetchone()[0]
        return rank_similar(evidence, infos, frequencies, total, limit=limit)

    # --- background translation ----------------------------------------------------------------

    def untranslated_tags(self, *, category: int, min_posts: int, limit: int, max_attempts: int) -> list[str]:
        """Catalog tags without any Chinese yet, most-used first; a stored Chinese name is never replaced."""
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT c.name FROM tag_catalog c "
                "LEFT JOIN tag_localizations l ON l.tag = c.name "
                "LEFT JOIN tag_translation_misses m ON m.tag = c.name "
                "WHERE c.category = ? AND c.post_count >= ? AND l.tag IS NULL AND COALESCE(m.attempts, 0) < ? "
                "ORDER BY c.post_count DESC LIMIT ?",
                (category, min_posts, max_attempts, limit),
            ).fetchall()
        return [row["name"] for row in rows]

    def translation_progress(self, *, category: int, min_posts: int, max_attempts: int) -> dict[str, int]:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT COUNT(*) AS total, COUNT(l.tag) AS done, "
                "SUM(CASE WHEN l.tag IS NULL AND COALESCE(m.attempts, 0) >= ? THEN 1 ELSE 0 END) AS failed "
                "FROM tag_catalog c LEFT JOIN tag_localizations l ON l.tag = c.name "
                "LEFT JOIN tag_translation_misses m ON m.tag = c.name "
                "WHERE c.category = ? AND c.post_count >= ?",
                (max_attempts, category, min_posts),
            ).fetchone()
        return {"total": row["total"], "done": row["done"], "failed": row["failed"] or 0}

    def record_translation_misses(self, tags: list[str]) -> None:
        with self._connect() as connection:
            connection.executemany(
                "INSERT INTO tag_translation_misses(tag, attempts) VALUES (?, 1) "
                "ON CONFLICT(tag) DO UPDATE SET attempts = attempts + 1",
                [(tag,) for tag in tags],
            )


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
