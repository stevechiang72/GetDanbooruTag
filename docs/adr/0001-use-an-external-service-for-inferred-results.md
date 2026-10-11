# Use an external service for inferred results

The first version will use an optional external translation or language-model service only when Danbooru multilingual data and the local dictionary cannot resolve a Chinese query. This keeps the local installation lightweight while providing broader inferred results; only the query text may be sent to the external service, Danbooru credentials must never be sent, and every resulting candidate must be validated as an existing Danbooru Tag and labeled as inferred. Users supply their own external-service API key, which is stored only by the local backend and is never bundled with the application or exposed to the browser frontend.

Local Strata (an OpenAI-compatible service on the same machine) is also supported as an optional inferred-result provider for users who prefer local processing. Its endpoint and model are configurable, and its output is subject to the same Danbooru Tag validation and inferred-result labeling as external providers.

The selected provider must never change silently. If Strata fails, the application records a redacted local error report and does not offer a cross-provider retry or send the failed query to Gemini. Using Gemini requires changing the provider in Settings and submitting a new search.

Submitting a Chinese search is an explicit request to use the currently selected provider when local mappings and Danbooru multilingual data do not produce a reliable direct match. When Gemini is selected, the search interface must visibly disclose that the query may be sent externally before submission.

During an explicit search, the selected provider may also fill missing Chinese Names and Chinese Descriptions for returned Tags in one batched request. Generated content retains its AI source label and is cached; existing Chinese content is reused instead of triggering another provider call.
