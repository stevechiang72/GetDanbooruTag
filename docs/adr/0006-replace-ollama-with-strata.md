# Replace Ollama with Strata

The local inference provider is now Strata, a service on the same machine that exposes an OpenAI-compatible `/v1/chat/completions` endpoint (default `http://127.0.0.1:8080`), instead of Ollama. Provider choices are `strata` and `gemini`; the settings are `strata_endpoint` and `strata_model`. All rules from ADR 0001 still apply: no silent provider switching, no cross-provider fallback, and every inferred candidate is validated against Danbooru.

Requests ask for `response_format: json_object` and disable the model's thinking mode (`chat_template_kwargs.enable_thinking = false`). Strata serves a reasoning model, and with thinking enabled a five-tag localization batch exceeded the 45-second client timeout.

On startup, `SqliteStore` rewrites a saved `inference_provider` of `ollama` to `strata` and drops the saved `ollama_model` and `ollama_endpoint`, since Ollama's port and model names do not apply to Strata. Cached localizations keep their original `provider` and `model` values as provenance.
