# Use AI for semantically similar Tags

Superseded by ADR 0013: Similar Tags are now found locally, without AI. The separation from Related Tags still holds.

Semantically similar Tags are proposed by the user-selected Gemini or Strata provider, then validated as existing, non-deprecated Danbooru Tags and visibly labeled as AI inference. Generation occurs only after the user explicitly requests it from the Similar Tags view; selecting or browsing a Tag never calls an inference provider automatically, and cached results are regenerated only on an explicit refresh. Danbooru's own "similar tags" calculation compares post-set overlap with statistical metrics such as cosine similarity, so this application classifies those results as Related Tags instead; keeping the two sources separate prevents statistical co-occurrence from being presented as semantic equivalence.
