"""ComfyUI custom node: pull the current Tag list from Danbooru Tag Explorer as positive/negative prompts."""

from .client import DEFAULT_BASE_URL, fetch_prompts


class DanbooruTagListPrompt:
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


NODE_CLASS_MAPPINGS = {"DanbooruTagListPrompt": DanbooruTagListPrompt}
NODE_DISPLAY_NAME_MAPPINGS = {"DanbooruTagListPrompt": "Danbooru Tag List"}
