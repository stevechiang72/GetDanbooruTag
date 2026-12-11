# Example thumbnails when the pointer rests on a tag

**Words alone often do not tell what a tag looks like** (poses, framing, clothing details). In the full edition, resting the pointer on a chip (or reaching it with the keyboard) for about half a second shows up to three small thumbnails of that tag from Danbooru, in the middle column and in the tray alike.

**What is shown.** Only all-ages posts (`rating:g`), the highest-scoring first, never banned or deleted ones. Sorting a huge tag (1girl, long_hair) by score makes Danbooru give up with a 500, so the search narrows: best of all time, then best of the past week, then simply the newest. A tag Danbooru would read as an operator (leading `-` or `~`, `*`) is not searched.

**The server fetches the pictures.** `GET /api/tag-examples?tag=` answers how many there are and `GET /api/tag-examples/image?tag=&index=` serves one (the tag is a query parameter because names such as `:/` and `\m/` contain slashes), so the page never loads anything from another site. Only `https://cdn.donmai.us` thumbnails are fetched (360px, or 180px), only JPEG, PNG or WebP under 1 MB are passed on, and both the post lists and the images are kept in memory for a day (`tag_examples.TagExamples`); at most two searches run at once, one per tag; a failure is never cached and answers 502 like other Danbooru failures (ADR 0009). Nothing is written to the database.

**Not in the standalone edition**, which never goes online (ADR 0015): the routes answer 409 and the page never asks. In the full edition it can be turned off in 設定 (a browser preference, `tagExamples`, on by default), since it sends the tag names to Danbooru as the pointer moves; the delay keeps a pointer that only passes by from fetching anything.
