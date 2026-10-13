"""Read the prompt that ComfyUI or AUTOMATIC1111 embedded in a PNG and split it into Danbooru-style tags.

Only PNG is supported: both tools store the prompt in PNG text chunks, which this module parses with
the standard library alone.
"""

from __future__ import annotations

import json
import re
import struct
import zlib
from dataclasses import dataclass
from typing import Any, Literal

from .prompt_text import WEIGHT_MAX, WEIGHT_MIN

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
MAX_LINK_DEPTH = 12
PAREN_WEIGHT = 1.1
BRACKET_WEIGHT = 0.9


@dataclass
class ExtractedPrompt:
    source: Literal["comfyui", "a1111"]
    positive: str
    negative: str


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def read_png_text_chunks(data: bytes) -> dict[str, str]:
    """Return every tEXt / zTXt / iTXt entry of a PNG as {keyword: text}; raises ValueError if it is not a PNG."""
    if not data.startswith(PNG_SIGNATURE):
        raise ValueError("not a PNG file")
    texts: dict[str, str] = {}
    position = len(PNG_SIGNATURE)
    while position + 8 <= len(data):
        length, kind = struct.unpack(">I4s", data[position : position + 8])
        body = data[position + 8 : position + 8 + length]
        position += 12 + length  # length + type + data + crc
        if len(body) < length:
            break
        try:
            if kind == b"tEXt":
                keyword, _, text = body.partition(b"\x00")
                texts[_decode(keyword)] = _decode(text)
            elif kind == b"zTXt":
                keyword, _, rest = body.partition(b"\x00")
                texts[_decode(keyword)] = _decode(zlib.decompress(rest[1:]))
            elif kind == b"iTXt":
                keyword, _, rest = body.partition(b"\x00")
                compressed = rest[0] == 1
                rest = rest[2:]  # compression flag + method
                _, _, rest = rest.partition(b"\x00")  # language tag
                _, _, text = rest.partition(b"\x00")  # translated keyword
                texts[_decode(keyword)] = _decode(zlib.decompress(text) if compressed else text)
        except (zlib.error, IndexError):
            continue
        if kind == b"IEND":
            break
    return texts


def _resolve_text(nodes: dict[str, Any], link: Any, depth: int = 0) -> list[str]:
    """Texts reachable from a conditioning link, following combine/set-area style nodes."""
    if depth > MAX_LINK_DEPTH or not isinstance(link, list) or not link:
        return []
    node = nodes.get(str(link[0]))
    inputs = node.get("inputs") if isinstance(node, dict) else None
    if not isinstance(inputs, dict):
        return []
    text = inputs.get("text")
    if isinstance(text, str):
        return [text]
    found: list[str] = []
    for key, value in inputs.items():
        if key.startswith("conditioning") and isinstance(value, list):
            found.extend(_resolve_text(nodes, value, depth + 1))
    return found


def _extract_comfyui(raw: str) -> ExtractedPrompt | None:
    try:
        nodes = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(nodes, dict):
        return None
    positive: list[str] = []
    negative: list[str] = []
    for node in nodes.values():
        inputs = node.get("inputs") if isinstance(node, dict) else None
        if isinstance(inputs, dict) and "positive" in inputs and "negative" in inputs:
            positive.extend(_resolve_text(nodes, inputs["positive"]))
            negative.extend(_resolve_text(nodes, inputs["negative"]))
    if not positive and not negative:
        return None
    return ExtractedPrompt("comfyui", ", ".join(positive), ", ".join(negative))


def _extract_a1111(raw: str) -> ExtractedPrompt:
    steps = re.search(r"\nSteps: ", raw)
    body = raw[: steps.start()] if steps else raw
    negative_marker = re.search(r"(?:^|\n)Negative prompt: ", body)
    if negative_marker:
        return ExtractedPrompt("a1111", body[: negative_marker.start()].strip(), body[negative_marker.end() :].strip())
    return ExtractedPrompt("a1111", body.strip(), "")


def extract_prompts(chunks: dict[str, str]) -> ExtractedPrompt | None:
    if "prompt" in chunks:
        found = _extract_comfyui(chunks["prompt"])
        if found:
            return found
    if "parameters" in chunks:
        return _extract_a1111(chunks["parameters"])
    return None


_WEIGHT_SUFFIX = re.compile(r"^(.*):\s*(-?\d+(?:\.\d+)?)\s*$", re.DOTALL)
_CLOSERS = {"(": ")", "[": "]"}


def _find_closer(text: str, start: int) -> int:
    """Index of the bracket that closes the one at text[start], or -1; escaped characters are skipped."""
    opener, closer = text[start], _CLOSERS[text[start]]
    depth = 0
    index = start
    while index < len(text):
        char = text[index]
        if char == "\\":
            index += 2
            continue
        if char == opener:
            depth += 1
        elif char == closer:
            depth -= 1
            if depth == 0:
                return index
        index += 1
    return -1


def _normalize(fragment: str) -> str:
    fragment = fragment.replace("\\(", "(").replace("\\)", ")").replace("\\[", "[").replace("\\]", "]")
    return re.sub(r"\s+", "_", fragment.strip().lower())


def _walk(text: str, weight: float, out: list[tuple[str, float]]) -> None:
    buffer: list[str] = []

    def flush() -> None:
        tag = _normalize("".join(buffer))
        buffer.clear()
        if tag:
            out.append((tag, weight))

    index = 0
    while index < len(text):
        char = text[index]
        if char == "\\" and index + 1 < len(text):
            buffer.append(text[index : index + 2])
            index += 2
        elif char in ",\n":
            flush()
            index += 1
        elif char in _CLOSERS and (end := _find_closer(text, index)) != -1:
            flush()
            inner = text[index + 1 : end]
            factor = PAREN_WEIGHT if char == "(" else BRACKET_WEIGHT
            explicit = _WEIGHT_SUFFIX.match(inner)
            if explicit:
                inner, factor = explicit.group(1), float(explicit.group(2))
            _walk(inner, weight * factor, out)
            index = end + 1
        else:
            buffer.append(char)
            index += 1
    flush()


def parse_prompt_tags(text: str) -> list[tuple[str, float | None]]:
    """Split a prompt into (tag, weight) pairs; weight is None for 1.0. The first occurrence of a tag wins."""
    text = re.sub(r"<[^<>]*>", " ", text)  # <lora:...> and similar extra-network syntax
    text = re.sub(r"\bBREAK\b", ",", text)
    walked: list[tuple[str, float]] = []
    _walk(text, 1.0, walked)
    seen: dict[str, float | None] = {}
    for tag, weight in walked:
        if tag in seen:
            continue
        clamped = round(min(max(weight, WEIGHT_MIN), WEIGHT_MAX), 2)
        seen[tag] = None if clamped == 1.0 else clamped
    return list(seen.items())
