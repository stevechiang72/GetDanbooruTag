# Add OpenRouter as a third AI provider

The user wants a remote API that is not tied to one model vendor, so OpenRouter joins Strata and Gemini as a provider the user can select in Settings. All the rules of ADR 0001 apply unchanged: whichever provider is selected is the only one used, a failure never falls back to another provider, and logs record only the exception type name.

OpenRouter speaks the OpenAI chat-completions API, so it shares the request code with Strata (`ConfiguredAiProvider._chat_completion`), including the per-server-and-model fallback when a model rejects `response_format: json_object`. It does not get Strata's local-model options (`frequency_penalty`, `chat_template_kwargs`). The endpoint is fixed at `https://openrouter.ai/api/v1`; only the model id is a setting (`openrouter_model`, default `google/gemini-2.5-flash`). Model ids are restricted to letters, digits and `._/:-` because the connection test puts them in a URL path.

The API key is stored in Windows Credential Manager as `openrouter_api_key` (ADR 0005) and sent only in the `Authorization: Bearer` header. The frontend can only learn whether it is configured. The connection test checks the key with `GET /key`, which costs nothing, and the model id with `GET /models/{model}/endpoints`, which answers 404 for a misspelled model.

Selecting OpenRouter sends queries, scene descriptions and Tag names for translation to OpenRouter and to whichever model vendor it routes to; Settings says so. The background translation (ADR 0011) uses 25 Tags per request, as for Gemini.
