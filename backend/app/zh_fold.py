"""Traditional and Simplified Chinese compare as one (ADR 0019).

`fold` maps every character to one form (Simplified), so 「藍色頭髮」 and 「蓝色头发」 meet in the middle.
Japanese forms (髪, 黒) are deliberately left alone: Danbooru's other names hold many Japanese compounds
such as 「長髪男子」 (1boy) or 「黒髪巨乳」 (large_breasts), and folding them made 「長髮」 suggest 1boy. It is only for matching: names are always shown as stored. The
character table comes from Windows (tools/build_zh_fold.py); a character-level fold is enough for
comparison even though it would be a poor way to convert text for reading.
"""

from __future__ import annotations

from .zh_fold_table import PAIRS

# Not in Windows' table: 後, which it keeps although Simplified writes 后.
_EXTRA = "後后"


def _table() -> dict[int, str]:
    mapping = dict(zip(PAIRS[0::2] + _EXTRA[0::2], PAIRS[1::2] + _EXTRA[1::2]))
    # Follow chains (a -> b -> c) to the end so folding twice changes nothing.
    for source in mapping:
        seen = {source}
        target = mapping[source]
        while target in mapping and target not in seen:
            seen.add(target)
            target = mapping[target]
        mapping[source] = target
    return {ord(source): target for source, target in mapping.items() if source != target}


_TABLE = _table()


def fold(text: str) -> str:
    return text.translate(_TABLE)
