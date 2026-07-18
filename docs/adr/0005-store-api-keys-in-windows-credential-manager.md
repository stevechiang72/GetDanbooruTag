# Store API keys in Windows Credential Manager

Danbooru and Gemini API keys are stored in Windows Credential Manager under the current Windows user instead of in SQLite, configuration files, or browser storage. SQLite holds only non-secret settings, and the browser frontend can see whether a key is configured and can request replacement or deletion, but it can never retrieve the stored secret; this accepts Windows platform coupling in exchange for avoiding plaintext credential storage.
