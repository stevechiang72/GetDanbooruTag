"""Example thumbnails shown when the pointer rests on a tag (ADR 0022)."""

from __future__ import annotations

from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.concurrency import run_in_threadpool

from ..http_helpers import danbooru_required
from ..protocols import ExampleImages


def register(app: FastAPI, *, example_images: ExampleImages | None) -> None:
    def available() -> ExampleImages:
        # Not in the standalone edition, which never goes online (ADR 0015).
        if example_images is None:
            raise HTTPException(status_code=409, detail="這個版本沒有範例圖。")
        return example_images

    # The tag goes in the query string: names such as :/ or \m/ contain slashes, which a path cannot carry.
    @app.get("/api/tag-examples")
    async def count_examples(tag: str = Query(min_length=1, max_length=200)) -> dict[str, int]:
        examples = available()
        with danbooru_required():
            return {"count": await run_in_threadpool(examples.count, tag)}

    @app.get("/api/tag-examples/image")
    async def example_image(
        tag: str = Query(min_length=1, max_length=200), index: int = Query(ge=0, le=9)
    ) -> Response:
        examples = available()
        with danbooru_required():
            try:
                data, kind = await run_in_threadpool(examples.image, tag, index)
            except IndexError:
                raise HTTPException(status_code=404, detail="沒有這張範例圖。") from None
        # The browser may keep it for a day; it is the same picture for everyone.
        return Response(data, media_type=kind, headers={"Cache-Control": "private, max-age=86400"})
