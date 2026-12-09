"""Routes for local vector reference gallery search, Qwen4 ref planning, adoption, and wishlist export."""

import json
from typing import Any, Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel, Field

from mv_studio.api.deps import (
    get_gallery_provider,
    get_llm_provider,
    get_upscaler,
    get_workspace,
)
from mv_studio.api.routes.storyboard import _enrich_storyboard
from mv_studio.core.workspace import WorkspaceManager
from mv_studio.providers.base import LLMProvider
from mv_studio.providers.ref_gallery import LocalGalleryProvider
from mv_studio.providers.ref_recommender import (
    DEFAULT_MATCH_THRESHOLD,
    add_manual_reference_plan_item,
    adopt_gallery_reference,
    attach_gallery_reference_to_keyframe,
    build_missing_reference_wishlist,
    delete_reference_plan_item,
    enrich_reference_plan,
    gallery_preview_url,
    recommend_project_references,
    rematch_reference_plan,
    render_wishlist_markdown,
    update_reference_plan_item,
)
from mv_studio.providers.upscaler import LocalImageUpscaler
from mv_studio.schemas import ReferencePlanStatus, RefRole

router = APIRouter(tags=["gallery"])


class GallerySearchPayload(BaseModel):
    query: str
    branch: str | None = None
    topic: str | None = None
    limit: int = 12
    no_noise: bool = True


class RecommendRefsPayload(BaseModel):
    shot_ids: list[str] | None = None
    match_threshold: float = DEFAULT_MATCH_THRESHOLD
    overwrite: bool = False
    model: str | None = None


class RematchRefsPayload(BaseModel):
    item_id: str | None = None
    query_zh: str | None = None
    branch: str | None = None
    match_threshold: float | None = None
    only_unresolved: bool = True


class AdoptGalleryRefPayload(BaseModel):
    gallery_path: str
    keyframe_id: str | None = None
    auto_upscale: bool = True
    apply_to_same_label: bool = False


class UpdatePlanItemPayload(BaseModel):
    status: ReferencePlanStatus | None = None
    reject_note: str | None = None
    label: str | None = None
    query_zh: str | None = None
    search_keywords: list[str] | None = None
    keep_keywords: list[str] | None = None
    suggested_branch: str | None = None
    suggested_out_dir: str | None = None
    unadopt: bool = False


class CreateManualPlanItemPayload(BaseModel):
    shot_id: str
    label: str
    role: RefRole = "subject"
    query_zh: str = ""
    search_keywords: list[str] = Field(default_factory=list)
    keep_keywords: list[str] = Field(default_factory=list)
    suggested_branch: str = ""
    suggested_out_dir: str = ""
    reason: str = ""


class ExportWishlistPayload(BaseModel):
    dedupe: bool = True
    include_pending: bool = False
    filename_stem: str | None = None


class AttachGalleryRefPayload(BaseModel):
    gallery_path: str
    label: str = ""
    role: RefRole = "subject"
    auto_upscale: bool = True
    replace: bool = False


@router.get("/api/gallery/status")
async def get_gallery_status(
    gallery: LocalGalleryProvider = Depends(get_gallery_provider),
):
    if not gallery.is_available():
        return {
            "available": False,
            "gallery_dir": str(gallery.gallery_dir or ""),
            "total_images": 0,
            "branches": [],
            "topics": [],
        }
    try:
        info = await gallery.info()
    except Exception as exc:
        return {
            "available": False,
            "gallery_dir": str(gallery.gallery_dir or ""),
            "total_images": 0,
            "branches": [],
            "topics": [],
            "error": str(exc),
        }
    return {
        "available": True,
        "gallery_dir": str(gallery.gallery_dir or ""),
        "total_images": int(info.get("count") or 0),
        "branches": info.get("branches") or [],
        "topics": info.get("topics") or [],
    }


@router.get("/api/gallery/media/{rel_path:path}")
async def serve_gallery_media(
    rel_path: str,
    gallery: LocalGalleryProvider = Depends(get_gallery_provider),
):
    try:
        target = gallery.resolve_image_path(rel_path)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(target)


@router.post("/api/gallery/search")
async def search_gallery(
    payload: GallerySearchPayload,
    gallery: LocalGalleryProvider = Depends(get_gallery_provider),
):
    if not gallery.is_available():
        raise HTTPException(status_code=503, detail="本地向量参考图库不可用。")
    cleaned = payload.query.strip()
    if not cleaned:
        raise HTTPException(status_code=400, detail="检索关键词不能为空。")
    try:
        hits = await gallery.search(
            cleaned,
            branch=payload.branch,
            topic=payload.topic,
            limit=max(1, min(30, payload.limit)),
            no_noise=payload.no_noise,
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"检索本地向量图库失败：{exc}") from exc

    enriched = []
    for hit in hits:
        item = dict(hit)
        item["preview_url"] = gallery_preview_url(str(item.get("path") or ""))
        enriched.append(item)
    return {"query": cleaned, "results": enriched}


@router.get("/api/projects/{slug}/references/plan")
async def get_reference_plan(
    slug: str,
    workspace: WorkspaceManager = Depends(get_workspace),
):
    try:
        workspace.get_project(slug)
        plan = workspace.load_reference_plan(slug)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return enrich_reference_plan(plan)


@router.post("/api/projects/{slug}/references/recommend")
async def recommend_references(
    slug: str,
    payload: RecommendRefsPayload | None = None,
    workspace: WorkspaceManager = Depends(get_workspace),
    llm: LLMProvider = Depends(get_llm_provider),
    gallery: LocalGalleryProvider = Depends(get_gallery_provider),
):
    req = payload or RecommendRefsPayload()
    try:
        workspace.get_project(slug)
        plan = await recommend_project_references(
            workspace=workspace,
            llm=llm,
            gallery=gallery,
            slug=slug,
            shot_ids=req.shot_ids,
            match_threshold=req.match_threshold,
            overwrite=req.overwrite,
            model=req.model,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"千问推荐参考图失败：{exc}") from exc
    return enrich_reference_plan(plan)


@router.post("/api/projects/{slug}/references/rematch")
async def rematch_references(
    slug: str,
    payload: RematchRefsPayload | None = None,
    workspace: WorkspaceManager = Depends(get_workspace),
    gallery: LocalGalleryProvider = Depends(get_gallery_provider),
):
    req = payload or RematchRefsPayload()
    try:
        workspace.get_project(slug)
        plan = await rematch_reference_plan(
            workspace=workspace,
            gallery=gallery,
            slug=slug,
            item_id=req.item_id,
            query_zh=req.query_zh,
            branch=req.branch,
            match_threshold=req.match_threshold,
            only_unresolved=req.only_unresolved,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"重新检索图库失败：{exc}") from exc
    return enrich_reference_plan(plan)


@router.post("/api/projects/{slug}/references/items")
async def create_manual_plan_item(
    slug: str,
    payload: CreateManualPlanItemPayload,
    workspace: WorkspaceManager = Depends(get_workspace),
    gallery: LocalGalleryProvider = Depends(get_gallery_provider),
):
    try:
        workspace.get_project(slug)
        plan = await add_manual_reference_plan_item(
            workspace=workspace,
            gallery=gallery,
            slug=slug,
            shot_id=payload.shot_id,
            label=payload.label,
            role=payload.role,
            query_zh=payload.query_zh,
            search_keywords=payload.search_keywords,
            keep_keywords=payload.keep_keywords,
            suggested_branch=payload.suggested_branch,
            suggested_out_dir=payload.suggested_out_dir,
            reason=payload.reason,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return enrich_reference_plan(plan)


@router.post("/api/projects/{slug}/references/items/{item_id}/adopt")
async def adopt_reference_plan_item(
    slug: str,
    item_id: str,
    payload: AdoptGalleryRefPayload,
    workspace: WorkspaceManager = Depends(get_workspace),
    gallery: LocalGalleryProvider = Depends(get_gallery_provider),
    upscaler: LocalImageUpscaler = Depends(get_upscaler),
):
    try:
        workspace.get_project(slug)
        plan, doc = await adopt_gallery_reference(
            workspace=workspace,
            gallery=gallery,
            upscaler=upscaler,
            slug=slug,
            item_id=item_id,
            gallery_path=payload.gallery_path,
            keyframe_id=payload.keyframe_id,
            auto_upscale=payload.auto_upscale,
            apply_to_same_label=payload.apply_to_same_label,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"采纳参考图失败：{exc}") from exc

    return {
        **enrich_reference_plan(plan),
        "storyboard": _enrich_storyboard(workspace, slug, doc),
    }


@router.patch("/api/projects/{slug}/references/items/{item_id}")
async def patch_reference_plan_item(
    slug: str,
    item_id: str,
    payload: UpdatePlanItemPayload,
    workspace: WorkspaceManager = Depends(get_workspace),
):
    try:
        workspace.get_project(slug)
        plan, doc = update_reference_plan_item(
            workspace=workspace,
            slug=slug,
            item_id=item_id,
            status=payload.status,
            reject_note=payload.reject_note,
            label=payload.label,
            query_zh=payload.query_zh,
            search_keywords=payload.search_keywords,
            keep_keywords=payload.keep_keywords,
            suggested_branch=payload.suggested_branch,
            suggested_out_dir=payload.suggested_out_dir,
            unadopt=payload.unadopt,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    res: dict[str, Any] = enrich_reference_plan(plan)
    if doc is not None:
        res["storyboard"] = _enrich_storyboard(workspace, slug, doc)
    return res


@router.delete("/api/projects/{slug}/references/items/{item_id}")
async def delete_reference_plan_item_route(
    slug: str,
    item_id: str,
    workspace: WorkspaceManager = Depends(get_workspace),
):
    try:
        workspace.get_project(slug)
        plan = delete_reference_plan_item(workspace, slug, item_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return enrich_reference_plan(plan)


@router.get("/api/projects/{slug}/references/wishlist")
async def get_missing_wishlist(
    slug: str,
    format: Literal["json", "markdown"] = Query(default="json"),
    dedupe: bool = Query(default=True),
    include_pending: bool = Query(default=False),
    workspace: WorkspaceManager = Depends(get_workspace),
):
    try:
        workspace.get_project(slug)
        wishlist = build_missing_reference_wishlist(
            workspace,
            slug,
            dedupe=dedupe,
            include_pending=include_pending,
        )
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    if format == "markdown":
        return PlainTextResponse(render_wishlist_markdown(wishlist), media_type="text/markdown; charset=utf-8")
    return wishlist


@router.post("/api/projects/{slug}/references/wishlist/export-to-gallery")
async def export_wishlist_to_gallery(
    slug: str,
    payload: ExportWishlistPayload | None = None,
    workspace: WorkspaceManager = Depends(get_workspace),
    gallery: LocalGalleryProvider = Depends(get_gallery_provider),
):
    req = payload or ExportWishlistPayload()
    try:
        workspace.get_project(slug)
        wishlist = build_missing_reference_wishlist(
            workspace,
            slug,
            dedupe=req.dedupe,
            include_pending=req.include_pending,
        )
        stem = (req.filename_stem or f"{slug}_ref_wishlist").strip()
        json_text = json.dumps(wishlist, ensure_ascii=False, indent=2) + "\n"
        md_text = render_wishlist_markdown(wishlist)
        saved_paths = gallery.save_wishlist_files(stem, json_text, md_text)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"导出清单至图库目录失败：{exc}") from exc

    return {
        "wishlist": wishlist,
        **saved_paths,
    }


@router.post("/api/projects/{slug}/shots/{shot_id}/keyframes/{kf_id}/reference/gallery")
async def attach_gallery_reference_route(
    slug: str,
    shot_id: str,
    kf_id: str,
    payload: AttachGalleryRefPayload,
    workspace: WorkspaceManager = Depends(get_workspace),
    gallery: LocalGalleryProvider = Depends(get_gallery_provider),
    upscaler: LocalImageUpscaler = Depends(get_upscaler),
):
    try:
        workspace.get_project(slug)
        saved_doc, kf, ref_item = await attach_gallery_reference_to_keyframe(
            workspace=workspace,
            gallery=gallery,
            upscaler=upscaler,
            slug=slug,
            shot_id=shot_id,
            kf_id=kf_id,
            gallery_path=payload.gallery_path,
            label=payload.label,
            role=payload.role,
            auto_upscale=payload.auto_upscale,
            replace=payload.replace,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"挂载本地图库参考图失败：{exc}") from exc

    return {
        **_enrich_storyboard(workspace, slug, saved_doc),
        "keyframe": kf,
        "added_reference": ref_item,
    }
