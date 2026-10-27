# Replace Ollama with Strata

The local inference provider is now Strata, a service on the same machine that exposes an OpenAI-compatible `/v1/chat/completions` endpoint (default `http://127.0.0.1:8080`), instead of Ollama. Provider choices are `strata` and `gemini`; the settings are `strata_endpoint` and `strata_model`. All rules from ADR 0001 still apply: no silent provider switching, no cross-provider fallback, and every inferred candidate is validated against Danbooru.

Requests ask for `response_format: json_object` and disable the model's thinking mode (`chat_template_kwargs.enable_thinking = false`). Strata serves a reasoning model, and with thinking enabled a five-tag localization batch exceeded the 45-second client timeout. They also send a mild `frequency_penalty`, because greedy decoding on Strata's heavily quantized model can repeat one character until the token cap cuts the JSON off.

The Strata setting also works with other OpenAI-compatible servers, such as LM Studio. Some of them reject `json_object`. When a request comes back `400` and the error mentions `response_format` or `json_object`, the provider sends it again without that field and does not use `json_object` for that endpoint again until the app restarts. Any other `400`, such as an unknown model name, is an ordinary failure and leaves the setting alone. Answers from the AI can be wrapped in a Markdown code fence (some models do this without `json_object`); the provider removes the fence before parsing.

On startup, `SqliteStore` rewrites a saved `inference_provider` of `ollama` to `strata` and drops the saved `ollama_model` and `ollama_endpoint`, since Ollama's port and model names do not apply to Strata. Cached localizations keep their original `provider` and `model` values as provenance.
