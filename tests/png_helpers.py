"""Build tiny PNG files with text chunks using only the standard library."""

import json
import struct
import zlib

SIGNATURE = b"\x89PNG\r\n\x1a\n"


def chunk(kind: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(kind + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)


def text_chunk(keyword: str, text: str, kind: str = "tEXt") -> bytes:
    key = keyword.encode("latin-1")
    if kind == "tEXt":
        return chunk(b"tEXt", key + b"\x00" + text.encode("utf-8"))
    if kind == "zTXt":
        return chunk(b"zTXt", key + b"\x00\x00" + zlib.compress(text.encode("utf-8")))
    if kind == "iTXt":
        return chunk(b"iTXt", key + b"\x00\x00\x00\x00\x00" + text.encode("utf-8"))
    raise ValueError(kind)


def make_png(texts: dict[str, str] | None = None, kind: str = "tEXt") -> bytes:
    header = chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0))
    body = b"".join(text_chunk(key, value, kind) for key, value in (texts or {}).items())
    pixels = chunk(b"IDAT", zlib.compress(b"\x00\x00"))
    return SIGNATURE + header + body + pixels + chunk(b"IEND", b"")


def comfy_prompt(positive: str, negative: str, *, negative_first: bool = False) -> str:
    """A minimal ComfyUI API-format prompt: two CLIPTextEncode nodes feeding one KSampler."""
    positive_id, negative_id = ("7", "3") if negative_first else ("3", "7")
    nodes = {
        positive_id: {"class_type": "CLIPTextEncode", "inputs": {"text": positive, "clip": ["4", 1]}},
        negative_id: {"class_type": "CLIPTextEncode", "inputs": {"text": negative, "clip": ["4", 1]}},
        "5": {
            "class_type": "KSampler",
            "inputs": {"positive": [positive_id, 0], "negative": [negative_id, 0], "seed": 1, "steps": 20},
        },
    }
    return json.dumps(nodes)
