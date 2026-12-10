# Find Similar Tags locally, without AI

Supersedes ADR 0004. The user wants Similar Tags to stop depending on an AI provider. Similar Tags are now ranked from data downloaded with the local Tag Database (ADR 0011), so they work offline, cost nothing and give the same answer every time. Related Tags (Danbooru's co-occurrence statistics) stay a separate idea, as ADR 0004 decided.

**Evidence, all from Danbooru's own data:**

- **Tag group pages.** Danbooru keeps about 90 hand-made `tag_group:` wiki pages (hair styles, face tags, attire, ...) that list tags of one kind under headings. `tag_group_pages.py` splits each page into sections by its DText headings and into clusters by bullets: a top-level `*` bullet and its `**` sub-bullets form one cluster, and every link on one bullet line belongs to it. Only links on bullet lines count, links to other wiki pages (anything with `:`) are dropped, and "Related tag groups" / "See also" sections are skipped. Links to an alias count as its tag, which is why this stage runs after the aliases stage.
- **Implications.** Active implications between catalog tags: a tag's parents (cat_ears implies animal_ears), children and siblings (fox_ears also implies animal_ears).
- **Name words.** Danbooru names are compositional (`low_twintails`, `evil_smile`). Each tag's words are stored in `tag_catalog_tokens` after every complete sync, and two names are compared by weighted Jaccard overlap where rare words weigh more, so `twintails` matters and `hair` hardly does. Word matches stay within the same kind of tag (general/meta or character/copyright).

**Scoring** (`tag_similarity.py`, pure). A shared section is worth more the smaller it is (a 10-tag section beats the 200-tag colour list), with a bonus for the same bullet. A parent or child scores high; siblings score less when the parent has many children. Word overlap adds up to 4 points. A candidate needs at least one point of real evidence. The same Tag Group (ADR 0010) and post count only break ties. Up to 20 results are returned, each with the reason that contributed most, shown on the card. The input is resolved through aliases; a tag outside the snapshot, or one with no evidence, has no Similar Tags instead of filler.

**Availability.** Similar Tags need a snapshot that includes these tables. `tag_catalog_state.format` records what a complete sync stored; a snapshot written by an older version is updated on the next start, and until a complete sync with the current format finishes the route answers 409. There is no AI fallback. `AiProvider.infer_similar_tags` was removed.

**What we give up.** Synonyms that share no word, no implication and no group page section (for example two unrelated words for the same mood) are not found; AI was better at those. The lazy Chinese localization of the result cards still uses the selected AI for tags without a stored Chinese name, as for every other list.
