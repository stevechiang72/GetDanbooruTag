"""Fetch ready-to-use prompts from a running Danbooru Tag Explorer. Standard library only."""

import json
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_BASE_URL = "http://127.0.0.1:8766"


# Longer than the app usually waits when Danbooru hangs on a grouped preset (two 12-second tries, then it stops
# asking for a minute), so the node still gets the uncategorized prompt instead of failing the run.
DEFAULT_TIMEOUT = 30


def fetch_prompts(base_url, preset, list_names, timeout=DEFAULT_TIMEOUT):
    """Return (positive, negative) for the active list, or for the named lists merged in order."""
    base = (base_url or DEFAULT_BASE_URL).strip().rstrip("/")
    if not base.lower().startswith(("http://", "https://")):
        raise RuntimeError("Danbooru Tag Explorer 的位址必須以 http:// 或 https:// 開頭。")
    params = []
    if preset:
        params.append(("preset", preset))
    params.extend(("list", name) for name in list_names)
    url = f"{base}/api/prompts"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        detail = ""
        try:
            detail = json.loads(error.read().decode("utf-8")).get("detail", "")
        except (ValueError, AttributeError):
            pass
        raise RuntimeError(f"Danbooru Tag Explorer 回應錯誤（{error.code}）：{detail}") from None
    except (urllib.error.URLError, OSError):
        raise RuntimeError(
            f"無法連線至 Danbooru Tag Explorer（{base}）。請確認已執行 start.cmd，且位址與連接埠正確。"
        ) from None
    return data.get("positive", ""), data.get("negative", "")
