"""AI providers (Strata, Gemini, OpenRouter) and the cache around them (ADR 0001, 0006, 0009)."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any

import httpx

from .cache import TtlCache
from .constants import LOCALIZATION_BATCH_SIZE, OPENROUTER_API, TRANSLATION_BATCH_SIZES
from .credentials import WindowsCredentialStore
from .sqlite_store import SqliteStore

SCENE_TAG_LIMIT = 30
# Greedy decoding on Strata's heavily quantized model can loop on one character until its ~268-token cap cuts the
# JSON off (structured_output_failed); a mild frequency penalty breaks the loop.
STRATA_FREQUENCY_PENALTY = 0.5
JSON_OBJECT = {"type": "json_object"}
OPENROUTER_REASONING = {"effort": "low"}
# Words in a 400 answer that mean the server rejected that optional field.
OPTIONAL_FIELD_WORDS = {"response_format": ("response_format", "json_object"), "reasoning": ("reasoning",)}


def parse_json_answer(text: str) -> dict[str, Any]:
    """Parse a model's JSON answer, tolerating the Markdown code fence some models wrap around it."""
    body = text.strip()
    if body.startswith("```"):
        body = body.split("\n", 1)[1] if "\n" in body else ""
        body = body.rsplit("```", 1)[0]
    return json.loads(body)


class ConfiguredAiProvider:
    def __init__(
        self,
        settings: SqliteStore,
        credentials: WindowsCredentialStore,
        client: httpx.Client | None = None,
    ) -> None:
        self.settings = settings
        self.credentials = credentials
        self._client = client or httpx.Client(timeout=45)
        # (server and model, optional request field) pairs the server rejected; sent without them afterwards.
        self._unsupported: set[tuple[str, str]] = set()

    def infer_candidates(self, query: str) -> list[dict[str, Any]]:
        return self._request(query, "將此中文或英文概念轉成可能存在的 Danbooru 英文標籤")

    def infer_scene_tags(self, text: str) -> list[dict[str, Any]]:
        return self._request(
            text,
            "將這段場景描述拆解成多個可能存在的 Danbooru 英文標籤，涵蓋人數、角色特徵、服裝、動作、表情、背景與構圖",
            limit=SCENE_TAG_LIMIT,
            names_only=True,
        )

    def localize_tags(self, tags: list[str]) -> list[dict[str, Any]]:
        provider = self.settings.get().get("inference_provider", "strata")
        limit = TRANSLATION_BATCH_SIZES.get(provider, LOCALIZATION_BATCH_SIZE)
        clean = [tag.strip() for tag in tags if isinstance(tag, str) and tag.strip()][:limit]
        if not clean:
            return []
        indexed_tags = "\n".join(f"[{index}] {tag}" for index, tag in enumerate(clean))
        prompt = (
            f"Translate all {len(clean)} Danbooru tags below into Traditional Chinese. "
            f"Return exactly {len(clean)} objects and only this JSON shape: "
            '{"translations":[{"index":0,"chinese_name":"short Traditional Chinese name",'
            '"description":"one Traditional Chinese sentence"}]}. '
            f"Keep index as an integer from 0 through {len(clean) - 1}. "
            "Do not output or rewrite the English tag.\n"
            f"Input:\n{indexed_tags}"
        )
        data = self._complete(prompt)
        items = data.get("translations", []) if isinstance(data, dict) else []
        localized: list[dict[str, Any]] = []
        seen_indices: set[int] = set()
        for item in items if isinstance(items, list) else []:
            if not isinstance(item, dict):
                continue
            index = item.get("index")
            chinese_name = item.get("chinese_name")
            if isinstance(index, bool) or not isinstance(index, int):
                continue
            if index < 0 or index >= len(clean) or index in seen_indices:
                continue
            if not isinstance(chinese_name, str) or not chinese_name.strip():
                continue
            seen_indices.add(index)
            localized.append(
                {
                    "name": clean[index],
                    "chinese_name": chinese_name.strip(),
                    "description": item.get("description", "") if isinstance(item.get("description"), str) else "",
                }
            )
        localized.sort(key=lambda item: clean.index(item["name"]))
        return localized

    def check_connection(self) -> None:
        """Raise if the selected provider cannot be reached with the current settings."""
        settings = self.settings.get()
        if settings["inference_provider"] == "strata":
            response = self._client.get(f"{settings['strata_endpoint'].rstrip('/')}/v1/models", timeout=8)
        elif settings["inference_provider"] == "openrouter":
            # The key check is free; the model page answers 404 for a misspelled model (a :variant suffix is
            # not part of the path).
            key = self._openrouter_key()
            self._client.get(
                f"{OPENROUTER_API}/key", headers={"Authorization": f"Bearer {key}"}, timeout=8
            ).raise_for_status()
            model = settings.get("openrouter_model", "").split(":", 1)[0]
            response = self._client.get(f"{OPENROUTER_API}/models/{model}/endpoints", timeout=8)
        else:
            api_key = self.credentials.get_secret("gemini_api_key")
            if not api_key:
                raise RuntimeError("Gemini API key is not configured")
            response = self._client.get(
                f"https://generativelanguage.googleapis.com/v1beta/models/{settings['gemini_model']}",
                headers={"x-goog-api-key": api_key},
                timeout=8,
            )
        response.raise_for_status()

    def forget_localization_misses(self, tags: list[str]) -> None:
        """Nothing to forget: only the caching wrapper remembers misses."""

    def _request(self, value: str, task: str, limit: int = 10, names_only: bool = False) -> list[dict[str, Any]]:
        shape = (
            '{"tags":[{"name":"english_tag"}]}'
            if names_only
            else '{"tags":[{"name":"english_tag","chinese_name":"簡短繁體中文","description":"一句繁體中文說明"}]}'
        )
        prompt = (
            f"{task}。輸入：{value!r}。只回傳 JSON 物件，格式為 "
            f"{shape}。"
            f"最多 {limit} 筆；name 一律用底線連接的小寫英文 Danbooru 標籤；不要臆造說明以外的文字。"
        )
        data = self._complete(prompt)
        tags = data.get("tags", []) if isinstance(data, dict) else []
        return [
            {
                "name": item["name"],
                "chinese_name": item.get("chinese_name", ""),
                "description": item.get("description", ""),
                "source": "ai_inference",
            }
            for item in tags
            if isinstance(item, dict) and isinstance(item.get("name"), str)
        ]

    def _complete(self, prompt: str) -> dict[str, Any]:
        settings = self.settings.get()
        if settings["inference_provider"] == "strata":
            return self._strata(prompt, settings)
        if settings["inference_provider"] == "openrouter":
            return self._openrouter(prompt, settings)
        return self._gemini(prompt, settings)

    def _strata(self, prompt: str, settings: dict[str, str]) -> dict[str, Any]:
        endpoint = settings["strata_endpoint"].rstrip("/")
        payload: dict[str, Any] = {
            "model": settings["strata_model"],
            "frequency_penalty": STRATA_FREQUENCY_PENALTY,
            # Strata serves a reasoning model; thinking pushes a 5-tag batch past the client timeout.
            "chat_template_kwargs": {"enable_thinking": False},
        }
        return self._chat_completion(
            f"{endpoint}/v1/chat/completions", {}, payload, prompt, {"response_format": JSON_OBJECT}
        )

    def _openrouter(self, prompt: str, settings: dict[str, str]) -> dict[str, Any]:
        """OpenRouter speaks the OpenAI chat API; the key goes in the Authorization header, never the URL."""
        headers = {"Authorization": f"Bearer {self._openrouter_key()}"}
        payload = {"model": settings["openrouter_model"]}
        # Low reasoning effort: some routed models otherwise think for thousands of tokens on a 25-tag
        # translation (measured 13-26 s instead of 3-5 s). Some reasoning models refuse to disable it entirely.
        optional = {"response_format": JSON_OBJECT, "reasoning": OPENROUTER_REASONING}
        return self._chat_completion(f"{OPENROUTER_API}/chat/completions", headers, payload, prompt, optional)

    def _openrouter_key(self) -> str:
        api_key = self.credentials.get_secret("openrouter_api_key")
        if not api_key:
            raise RuntimeError("OpenRouter API key is not configured")
        return api_key

    def _chat_completion(
        self,
        url: str,
        headers: dict[str, str],
        extra: dict[str, Any],
        prompt: str,
        optional: dict[str, Any],
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            **extra,
            "stream": False,
            "temperature": 0,
            "messages": [{"role": "user", "content": prompt}],
        }
        # Optional fields some servers or models reject (LM Studio: json_object; some OpenRouter models:
        # reasoning). A rejection is remembered per server and model and the request is sent without the field.
        model_key = f"{url} {payload['model']}"
        for name, value in optional.items():
            if (model_key, name) not in self._unsupported:
                payload[name] = value
        response = self._client.post(url, headers=headers, json=payload)
        while response.status_code == 400:
            # Only a rejection that names the field means that; a bad model name or an oversized prompt is
            # also a 400 and must not cost this server the field until the next restart.
            text = response.text.lower()
            rejected = next(
                (name for name in optional if name in payload and any(word in text for word in OPTIONAL_FIELD_WORDS[name])),
                None,
            )
            if rejected is None:
                break
            self._unsupported.add((model_key, rejected))
            del payload[rejected]
            response = self._client.post(url, headers=headers, json=payload)
        response.raise_for_status()
        return parse_json_answer(response.json()["choices"][0]["message"]["content"])

    def _gemini(self, prompt: str, settings: dict[str, str]) -> dict[str, Any]:
        api_key = self.credentials.get_secret("gemini_api_key")
        if not api_key:
            raise RuntimeError("Gemini API key is not configured")
        response = self._client.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{settings['gemini_model']}:generateContent",
            headers={"x-goog-api-key": api_key},
            json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"responseMimeType": "application/json"}},
        )
        response.raise_for_status()
        text = response.json()["candidates"][0]["content"]["parts"][0]["text"]
        return parse_json_answer(text)


class CachingAiProvider:
    """Remember AI answers so repeating a query costs no inference, and stop re-asking about tags it cannot translate.

    The key includes the selected provider and model, so switching either never serves the other's answer.
    Only non-empty answers are kept, and errors are never cached or counted against a tag.
    """

    def __init__(
        self,
        inner: Any,
        settings: Any,
        *,
        ttl: float = 3600,
        miss_cooldown: float = 600,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._inner = inner
        self._settings = settings
        self._miss_cooldown = miss_cooldown
        self._answers = TtlCache(ttl, max_entries=512, clock=clock)
        self._misses = TtlCache(miss_cooldown, max_entries=4096, clock=clock)

    def _provider_key(self) -> tuple[str, str]:
        settings = self._settings.get()
        provider = settings.get("inference_provider", "strata")
        return provider, settings.get(f"{provider}_model", "")

    def _cached(self, method: str, value: str) -> list[dict[str, Any]]:
        key = (*self._provider_key(), method, value)
        hit, answer = self._answers.get(key)
        if not hit:
            answer = getattr(self._inner, method)(value)
            if answer:
                self._answers.set(key, answer)
        return [dict(item) for item in answer]

    def infer_candidates(self, query: str) -> list[dict[str, Any]]:
        return self._cached("infer_candidates", query)

    def infer_scene_tags(self, text: str) -> list[dict[str, Any]]:
        return self._cached("infer_scene_tags", text)

    def check_connection(self) -> None:
        self._inner.check_connection()

    def forget_localization_misses(self, tags: list[str]) -> None:
        """Let an explicit refresh ask the provider again even for tags that recently failed."""
        provider_key = self._provider_key()
        for tag in tags:
            self._misses.delete((*provider_key, tag))
        self._inner.forget_localization_misses(tags)

    def localize_tags(self, tags: list[str]) -> list[dict[str, Any]]:
        provider_key = self._provider_key()
        asked = [tag for tag in tags if not self._misses.get((*provider_key, tag))[0]]
        if not asked:
            return []
        localized = self._inner.localize_tags(asked)
        # The route retries a tag on its own after a batch dropped it, so only a miss on a single-tag
        # request means the provider really cannot translate it.
        if len(asked) == 1:
            answered = {item.get("name") for item in localized if isinstance(item, dict)}
            if asked[0] not in answered:
                self._misses.set((*provider_key, asked[0]), True)
        return localized
