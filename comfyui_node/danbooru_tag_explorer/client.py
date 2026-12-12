"""Fetch ready-to-use prompts from a running Danbooru Tag Explorer. Standard library only."""

import json
import os
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_BASE_URL = "http://127.0.0.1:8766"
# Needed only when Tag Explorer runs on another computer (ADR 0024). It comes from the environment, not a node
# input, because a node input is saved in the workflow file, and in the PNGs ComfyUI makes.
TOKEN_ENV = "DANBOORU_TAG_EXPLORER_TOKEN"


# Longer than the app usually waits when Danbooru hangs on a grouped preset (two 12-second tries, then it stops
# asking for a minute), so the node still gets the uncategorized prompt instead of failing the run.
DEFAULT_TIMEOUT = 30


# Asked while ComfyUI builds its node menu, so a closed app must not hold it up.
CHOICES_TIMEOUT = 2


def server_url(base_url):
    base = (base_url or DEFAULT_BASE_URL).strip().rstrip("/")
    if not base.lower().startswith(("http://", "https://")):
        raise RuntimeError("Danbooru Tag Explorer 的位址必須以 http:// 或 https:// 開頭。")
    return base


def get_json(base, path, params, timeout):
    url = f"{base}{path}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    headers = {}
    token = os.environ.get(TOKEN_ENV, "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        detail = ""
        try:
            detail = json.loads(error.read().decode("utf-8")).get("detail", "")
        except (ValueError, AttributeError):
            pass
        if error.code in (401, 403) and not token:
            detail = f"{detail} 若 Tag Explorer 在另一台電腦，請設定環境變數 {TOKEN_ENV}（見節點的 README）。"
        raise RuntimeError(f"Danbooru Tag Explorer 回應錯誤（{error.code}）：{detail}") from None
    except (urllib.error.URLError, OSError, ValueError):
        raise RuntimeError(
            f"無法連線至 Danbooru Tag Explorer（{base}）。請確認已執行 start.cmd，且位址與連接埠正確。"
        ) from None


def fetch_choices(base_url, timeout=CHOICES_TIMEOUT):
    """Return (list names, preset names) as the app has them now, for the node's dropdowns."""
    base = server_url(base_url)
    lists = get_json(base, "/api/tag-lists", [], timeout).get("lists", [])
    presets = get_json(base, "/api/prompt-presets", [], timeout).get("presets", [])
    return (
        [item["name"] for item in lists if isinstance(item, dict) and isinstance(item.get("name"), str)],
        [item["name"] for item in presets if isinstance(item, dict) and isinstance(item.get("name"), str)],
    )


def fetch_prompts(base_url, preset, list_names, timeout=DEFAULT_TIMEOUT):
    """Return (positive, negative) for the active list, or for the named lists merged in order."""
    params = []
    if preset:
        params.append(("preset", preset))
    params.extend(("list", name) for name in list_names)
    data = get_json(server_url(base_url), "/api/prompts", params, timeout)
    return data.get("positive", ""), data.get("negative", "")
