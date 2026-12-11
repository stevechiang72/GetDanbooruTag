"""Show Chinese names in Traditional Chinese (ADR 0023).

AI translations sometimes come back in Simplified Chinese. They are converted with OpenCC's s2tw
(characters and Taiwan forms, phrase-aware: 头发 becomes 頭髮, 皇后 stays). Only text that holds a
character which exists solely in Simplified is converted: running s2tw over text that is already
Traditional damages it (液面 would become 液麵, 這傢伙 這傢夥). Text with kana or Hangul is left
alone, since Japanese and Korean names share characters with Simplified Chinese.

This is for display; matching folds both scripts anyway (zh_fold, ADR 0019).
"""

from __future__ import annotations

import re
import threading
from functools import lru_cache

import opencc

_JAPANESE_OR_KOREAN = re.compile(r"[぀-ヿㇰ-ㇿᄀ-ᇿ㄰-㆏가-힯]")

# Characters that OpenCC would convert but that are also ordinary Traditional characters
# (台詞, 公里, 皇后, 干涉, 准許, 茶几...). Their presence alone says nothing about the script.
_ALSO_TRADITIONAL = set(
    "台斗里游岩占污丑后征干划郁泄厘采雇准几伙咸杠洒辟复余谷范松卷系制面只了云表板回向合吊布才"
    "仆朴舍沈出价夸冲志并凶姜胡蒙秋千致症克尸筑御欲借托党背吃历曲折适困团朱注周"
)

_lock = threading.Lock()
_s2tw = opencc.OpenCC("s2tw")
_t2s = opencc.OpenCC("t2s")


def _convert(converter: opencc.OpenCC, text: str) -> str:
    # The C converter is not documented as thread-safe; routes run in a thread pool.
    with _lock:
        return str(converter.convert(text))


@lru_cache(maxsize=8192)
def simplified_only(character: str) -> bool:
    """Whether a character is written only in Simplified Chinese (发, 头, 装), not 台 or 面."""
    if not "㐀" <= character <= "鿿" or character in _ALSO_TRADITIONAL:
        return False
    return _convert(_t2s, character) == character and _convert(_s2tw, character) != character


def to_traditional(text: str) -> str:
    """text in Traditional Chinese (Taiwan forms) when it is Simplified; otherwise unchanged."""
    if not text or _JAPANESE_OR_KOREAN.search(text) or not any(simplified_only(ch) for ch in text):
        return text
    return _convert(_s2tw, text)
