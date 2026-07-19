from backend.app.runtime import ConfiguredAiProvider


class OllamaSettings:
    def get(self):
        return {
            "inference_provider": "ollama",
            "ollama_model": "translategemma:4b",
            "ollama_endpoint": "http://127.0.0.1:11434",
            "gemini_model": "gemini-2.5-flash",
        }


class NoCredentials:
    def get_secret(self, name: str):
        return None


def test_localizer_restores_original_english_tags_from_numeric_indices():
    provider = ConfiguredAiProvider(OllamaSettings(), NoCredentials())
    provider._complete = lambda prompt: {  # type: ignore[method-assign]
        "translations": [
            {"index": 0, "chinese_name": "藍色瞳孔", "description": "藍色的瞳孔。"},
            {"index": 1, "chinese_name": "細縫狀瞳孔", "description": "細長形狀的瞳孔。"},
            {"index": 0, "chinese_name": "重複", "description": "不應採用。"},
            {"index": 99, "chinese_name": "越界", "description": "不應採用。"},
        ]
    }

    result = provider.localize_tags(["blue_pupils", "slit_pupils"])

    assert result == [
        {"name": "blue_pupils", "chinese_name": "藍色瞳孔", "description": "藍色的瞳孔。"},
        {"name": "slit_pupils", "chinese_name": "細縫狀瞳孔", "description": "細長形狀的瞳孔。"},
    ]
