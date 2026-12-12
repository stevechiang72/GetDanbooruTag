"""ComfyUI custom nodes: pull Tag lists from Danbooru Tag Explorer as positive/negative prompts."""

import os

from .client import DEFAULT_BASE_URL, fetch_choices, fetch_prompts

# Where the dropdowns read the app's lists and presets from: ComfyUI asks for a node's choices before
# any input has a value, so the base_url input cannot be used for them.
CHOICES_URL = os.environ.get("DANBOORU_TAG_EXPLORER_URL", DEFAULT_BASE_URL)
ACTIVE_LIST = "（作用中清單）"
NO_PRESET = "（預設選項）"
NO_LIST = "（不使用）"
# Two more lists can be merged after the first; VALIDATE_INPUTS names each of them.
EXTRA_LISTS = 2


class DanbooruTagListPrompt:
    """Names typed by hand; kept so workflows saved before the dropdowns still load."""

    CATEGORY = "Danbooru Tag Explorer"
    FUNCTION = "fetch"
    RETURN_TYPES = ("STRING", "STRING")
    RETURN_NAMES = ("positive", "negative")

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "base_url": ("STRING", {"default": DEFAULT_BASE_URL}),
                "preset": ("STRING", {"default": "", "tooltip": "Prompt 預設名稱；留空使用預設選項。"}),
                "tag_lists": (
                    "STRING",
                    {"default": "", "multiline": True, "tooltip": "每行一個 Tag 清單名稱，多行會合併；留空使用作用中清單。"},
                ),
            }
        }

    @classmethod
    def IS_CHANGED(cls, **kwargs):
        # The list is edited outside ComfyUI, so the inputs never reveal a change. NaN != NaN forces a re-run.
        return float("NaN")

    def fetch(self, base_url, preset, tag_lists):
        names = [line.strip() for line in tag_lists.splitlines() if line.strip()]
        return fetch_prompts(base_url, preset.strip(), names)


def current_choices():
    """The app's list and preset names, or none when it is not running (the menu must still load)."""
    try:
        return fetch_choices(CHOICES_URL)
    except RuntimeError:
        return [], []


class DanbooruTagListPicker:
    """Lists and preset picked from dropdowns filled with what the app has; refresh ComfyUI (R) after renaming."""

    CATEGORY = "Danbooru Tag Explorer"
    FUNCTION = "fetch"
    RETURN_TYPES = ("STRING", "STRING")
    RETURN_NAMES = ("positive", "negative")

    @classmethod
    def INPUT_TYPES(cls):
        lists, presets = current_choices()
        extra = {
            f"tag_list_{number}": ([NO_LIST, *lists], {"default": NO_LIST, "tooltip": "再合併一份清單（依序接在後面）。"})
            for number in range(2, EXTRA_LISTS + 2)
        }
        return {
            "required": {
                "tag_list": (
                    [ACTIVE_LIST, *lists],
                    {"default": ACTIVE_LIST, "tooltip": "要用的 Tag 清單；改了名稱或新增清單後，在 ComfyUI 按 R 重新整理。"},
                ),
                **extra,
                "preset": ([NO_PRESET, *presets], {"default": NO_PRESET, "tooltip": "Prompt 預設（在 Tag Explorer 裡另存的輸出選項）。"}),
                "base_url": ("STRING", {"default": CHOICES_URL}),
            }
        }

    @classmethod
    def VALIDATE_INPUTS(cls, tag_list, tag_list_2, tag_list_3, preset):
        # Naming every dropdown here skips ComfyUI's "value not in list" check for it (ComfyUI reads the
        # argument names): when the app is closed or a list was renamed, the run then fails with the app's
        # own message, which says what to fix.
        return True

    @classmethod
    def IS_CHANGED(cls, **kwargs):
        return float("NaN")

    def fetch(self, tag_list, preset, base_url, **extra):
        chosen = [tag_list] + [extra[f"tag_list_{number}"] for number in range(2, EXTRA_LISTS + 2) if f"tag_list_{number}" in extra]
        names = [name for name in chosen if name not in (ACTIVE_LIST, NO_LIST)]
        if tag_list == ACTIVE_LIST and names:
            raise RuntimeError("要合併多份清單時，第一份請選一個清單名稱，不要選「作用中清單」。")
        return fetch_prompts(base_url, "" if preset == NO_PRESET else preset, names)


NODE_CLASS_MAPPINGS = {
    "DanbooruTagListPrompt": DanbooruTagListPrompt,
    "DanbooruTagListPicker": DanbooruTagListPicker,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    "DanbooruTagListPrompt": "Danbooru Tag List（手動輸入名稱）",
    "DanbooruTagListPicker": "Danbooru Tag List",
}
