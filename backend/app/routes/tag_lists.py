"""Managing several named Tag lists and exporting a merge of them."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query

from ..errors import DuplicateListName
from ..exporter import ListExporter
from ..models import ExportParams, ExportResponse, TagListNameRequest, TagListsResponse
from ..protocols import TagListStore


def register(app: FastAPI, *, tag_list_store: TagListStore, exporter: ListExporter) -> None:
    def tag_lists_response() -> TagListsResponse:
        return TagListsResponse(lists=tag_list_store.list_lists(), active_id=tag_list_store.get_active_id())

    def require_list(list_id: int) -> None:
        if not any(item["id"] == list_id for item in tag_list_store.list_lists()):
            raise HTTPException(status_code=404, detail="找不到這組 Tag 清單。")

    def require_free_name(name: str, *, except_id: int | None = None) -> None:
        if any(item["name"] == name and item["id"] != except_id for item in tag_list_store.list_lists()):
            raise HTTPException(status_code=409, detail="已經有同名的 Tag 清單。")

    @app.get("/api/tag-lists", response_model=TagListsResponse)
    def get_tag_lists() -> TagListsResponse:
        return tag_lists_response()

    @app.post("/api/tag-lists", response_model=TagListsResponse)
    def create_tag_list(request: TagListNameRequest) -> TagListsResponse:
        require_free_name(request.name)
        try:
            tag_list_store.create_list(request.name)
        except DuplicateListName:
            raise HTTPException(status_code=409, detail="已經有同名的 Tag 清單。") from None
        return tag_lists_response()

    @app.get("/api/tag-lists/export", response_model=ExportResponse, response_model_exclude_none=True)
    def export_merged_tag_lists(
        params: Annotated[ExportParams, Depends()], include: str = Query(min_length=1)
    ) -> ExportResponse:
        try:
            list_ids = list(dict.fromkeys(int(part) for part in include.split(",")))
        except ValueError:
            raise HTTPException(status_code=422, detail="include 必須是以逗號分隔的清單編號。") from None
        for list_id in list_ids:
            require_list(list_id)
        return exporter.export_lists(list_ids, params)

    @app.put("/api/tag-lists/{list_id}", response_model=TagListsResponse)
    def rename_tag_list(list_id: int, request: TagListNameRequest) -> TagListsResponse:
        require_list(list_id)
        require_free_name(request.name, except_id=list_id)
        try:
            tag_list_store.rename_list(list_id, request.name)
        except DuplicateListName:
            raise HTTPException(status_code=409, detail="已經有同名的 Tag 清單。") from None
        return tag_lists_response()

    @app.post("/api/tag-lists/{list_id}/duplicate", response_model=TagListsResponse)
    def duplicate_tag_list(list_id: int, request: TagListNameRequest) -> TagListsResponse:
        """A copy of the list under a new name, which becomes the active list."""
        require_list(list_id)
        require_free_name(request.name)
        try:
            tag_list_store.duplicate_list(list_id, request.name)
        except DuplicateListName:
            raise HTTPException(status_code=409, detail="已經有同名的 Tag 清單。") from None
        return tag_lists_response()

    @app.delete("/api/tag-lists/{list_id}", response_model=TagListsResponse)
    def delete_tag_list(list_id: int) -> TagListsResponse:
        require_list(list_id)
        if len(tag_list_store.list_lists()) == 1:
            raise HTTPException(status_code=400, detail="至少要保留一組 Tag 清單。")
        tag_list_store.delete_list(list_id)
        return tag_lists_response()

    @app.post("/api/tag-lists/{list_id}/activate", response_model=TagListsResponse)
    def activate_tag_list(list_id: int) -> TagListsResponse:
        require_list(list_id)
        tag_list_store.set_active(list_id)
        return tag_lists_response()
