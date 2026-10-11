# Scene descriptions use AI as a separate entry point

Users can type a whole sentence ("a smiling blue-haired student in a classroom") and ask the selected AI provider to break it into several Danbooru tags. This is a new endpoint (`POST /api/describe`) and a new input in the UI; `POST /api/search` and the Chinese Query rules in `CONTEXT.md` are unchanged, so a search is still one concept and never silently becomes a sentence.

Scene descriptions follow ADR 0001 and ADR 0004: only the provider the user selected is called, there is no fallback to the other provider, failures log only the exception type name, and every returned name goes through `verify_inferred` so only existing, non-deprecated Danbooru tags with posts reach the user. Results are labelled AI Inference, are never added to the Tag list automatically, and use the same lazy Chinese localization as other candidates. The model may return up to 30 tags (search and similar-tags ask for 10) because a sentence covers several concepts; the input is limited to 500 characters.

This was previously excluded on purpose (a sentence is not a query). It is added because the Danbooru-style prompts people paste into ComfyUI are made of many tags, and writing each one as a separate search was the main friction. `AiProvider` gains `infer_scene_tags`, so every fake provider in `tests/` must implement it.
