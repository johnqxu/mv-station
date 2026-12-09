"""Storyboard CRUD, variant switching, Qwen4 generation, validation, diff, and eval logs."""

from typing import Any, Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from mv_studio.api.deps import get_llm_provider, get_workspace
from mv_studio.core.diff_engine import compare_variants, compute_variant_metrics
from mv_studio.core.validator import validate_storyboard
from mv_studio.core.workspace import WorkspaceManager, utc_now_iso
from mv_studio.providers.base import LLMProvider
from mv_studio.providers.keyframe_planner import auto_confirm_existing_keyframes
from mv_studio.providers.storyboard_generator import (
    cocreate_storyboard_regen_turn,
    generate_storyboard_with_llm,
)
from mv_studio.schemas import (
    EvalLogEntry,
    Shot,
    StoryboardCoCreateSession,
    StoryboardDocument,
    resolve_shot_media_level,
)

router = APIRouter(prefix="/api/projects/{slug}", tags=["storyboard"])


class SaveStoryboardPayload(BaseModel):
    shots: list[Shot]
    variant_id: str | None = None
    save_as_new: bool = False
    notes: str | None = None


class GenerateStoryboardPayload(BaseModel):
    variant_id: str | None = None
    model: str | None = None
    activate: bool = True
    snap_beats: bool = True
    director_feedback: str | None = None
    target_section_ids: list[str] | None = None
    reference_current_storyboard: bool = True


class StoryboardCoCreateTurnPayload(BaseModel):
    message: str
    current_director_feedback: str | None = None
    current_scope: Literal["all", "sections"] | None = None
    current_target_section_ids: list[str] | None = None
    current_pacing_note: str | None = None
    model: str | None = None


class ApproveStoryboardPayload(BaseModel):
    approved: bool = True


class CreateEvalLogPayload(BaseModel):
    variant_a: str
    variant_b: str | None = None
    critique: str
    tags: list[str] = Field(default_factory=list)


def _enrich_storyboard(workspace: WorkspaceManager, slug: str, doc: StoryboardDocument | None) -> dict[str, Any]:
    variants = workspace.list_variants(slug)
    if doc is None:
        return {
            "active_variant": None,
            "variants": variants,
            "storyboard": None,
            "resolved_shots": [],
            "validation": None,
        }

    pdir = workspace.project_dir(slug)
    music = workspace.load_music_structure(slug)
    cfg = workspace.get_project(slug)
    mode = workspace.get_mode(cfg.mode)
    lexicon = workspace.get_lexicon()
    resolved = [resolve_shot_media_level(s, pdir, slug) for s in doc.shots]
    report = validate_storyboard(doc, music=music, mode=mode, lexicon=lexicon)

    return {
        "active_variant": doc.variant_id,
        "variants": variants,
        "storyboard": doc,
        "resolved_shots": resolved,
        "validation": report,
    }


@router.get("/storyboard")
async def get_active_storyboard(slug: str, workspace: WorkspaceManager = Depends(get_workspace)):
    try:
        workspace.get_project(slug)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    doc = workspace.load_active_storyboard(slug)
    return _enrich_storyboard(workspace, slug, doc)


@router.put("/storyboard")
async def update_active_storyboard(
    slug: str,
    payload: SaveStoryboardPayload,
    workspace: WorkspaceManager = Depends(get_workspace),
):
    try:
        cfg = workspace.get_project(slug)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    current = workspace.load_active_storyboard(slug)
    if payload.save_as_new:
        base_name = payload.variant_id or (current.variant_id if current else "manual")
        if not base_name.endswith("_edited"):
            base_name = f"{base_name}_edited"
        target_id = base_name
    else:
        target_id = payload.variant_id or (current.variant_id if current else "manual_v1")

    doc = StoryboardDocument(
        variant_id=target_id,
        source_model=current.source_model if current else "manual",
        mode=cfg.mode,
        created_at=current.created_at if current else utc_now_iso(),
        notes=payload.notes if payload.notes is not None else (current.notes if current else ""),
        shots=payload.shots,
    )
    saved = workspace.save_variant(slug, doc, activate=True)
    return _enrich_storyboard(workspace, slug, saved)


@router.get("/variants")
async def list_variants(slug: str, workspace: WorkspaceManager = Depends(get_workspace)):
    try:
        workspace.get_project(slug)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return workspace.list_variants(slug)


@router.get("/variants/{variant_id}")
async def get_variant(slug: str, variant_id: str, workspace: WorkspaceManager = Depends(get_workspace)):
    try:
        doc = workspace.load_variant(slug, variant_id)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return _enrich_storyboard(workspace, slug, doc)


@router.put("/variants/{variant_id}")
async def upsert_variant(
    slug: str,
    variant_id: str,
    doc: StoryboardDocument,
    activate: bool = Query(default=False),
    workspace: WorkspaceManager = Depends(get_workspace),
):
    try:
        workspace.get_project(slug)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    doc.variant_id = variant_id
    saved = workspace.save_variant(slug, doc, activate=activate)
    return _enrich_storyboard(workspace, slug, saved)


@router.post("/variants/{variant_id}/activate")
async def activate_variant(slug: str, variant_id: str, workspace: WorkspaceManager = Depends(get_workspace)):
    try:
        doc = workspace.switch_active_variant(slug, variant_id)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return _enrich_storyboard(workspace, slug, doc)


@router.post("/storyboard/generate")
async def generate_storyboard(
    slug: str,
    payload: GenerateStoryboardPayload | None = None,
    workspace: WorkspaceManager = Depends(get_workspace),
    llm: LLMProvider = Depends(get_llm_provider),
):
    req = payload or GenerateStoryboardPayload()
    try:
        workspace.get_project(slug)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    try:
        doc = await generate_storyboard_with_llm(
            workspace=workspace,
            llm=llm,
            slug=slug,
            variant_id=req.variant_id,
            model=req.model,
            snap_beats=req.snap_beats,
            director_feedback=req.director_feedback,
            target_section_ids=req.target_section_ids,
            reference_current_storyboard=req.reference_current_storyboard,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"调用本地 LLM 生成分镜失败：{exc}") from exc

    saved = workspace.save_variant(slug, doc, activate=req.activate)
    return _enrich_storyboard(workspace, slug, saved)


@router.get("/storyboard/cocreate")
async def get_storyboard_cocreate_session(
    slug: str,
    workspace: WorkspaceManager = Depends(get_workspace),
) -> StoryboardCoCreateSession:
    try:
        workspace.get_project(slug)
        return workspace.load_storyboard_cocreate(slug)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/storyboard/cocreate")
async def post_storyboard_cocreate_turn(
    slug: str,
    payload: StoryboardCoCreateTurnPayload,
    workspace: WorkspaceManager = Depends(get_workspace),
    llm: LLMProvider = Depends(get_llm_provider),
):
    try:
        workspace.get_project(slug)
        session, reply_msg, updated_fields, used_model = await cocreate_storyboard_regen_turn(
            workspace=workspace,
            llm=llm,
            slug=slug,
            user_message=payload.message,
            current_director_feedback=payload.current_director_feedback,
            current_scope=payload.current_scope,
            current_target_section_ids=payload.current_target_section_ids,
            current_pacing_note=payload.current_pacing_note,
            model=payload.model,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"与千问共创分镜方案失败：{exc}") from exc

    return {
        "session": session,
        "reply": reply_msg,
        "updated_fields": updated_fields,
        "draft_director_feedback": session.draft_director_feedback,
        "draft_scope": session.draft_scope,
        "draft_target_section_ids": session.draft_target_section_ids,
        "draft_pacing_note": session.draft_pacing_note,
        "model": used_model,
    }


@router.delete("/storyboard/cocreate")
async def delete_storyboard_cocreate_session(
    slug: str,
    workspace: WorkspaceManager = Depends(get_workspace),
) -> StoryboardCoCreateSession:
    try:
        workspace.get_project(slug)
        return workspace.clear_storyboard_cocreate(slug)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/storyboard/validate")
async def validate_active(slug: str, workspace: WorkspaceManager = Depends(get_workspace)):
    doc = workspace.load_active_storyboard(slug)
    if doc is None:
        raise HTTPException(status_code=404, detail="当前项目尚无生效分镜脚本。")
    cfg = workspace.get_project(slug)
    music = workspace.load_music_structure(slug)
    mode = workspace.get_mode(cfg.mode)
    lexicon = workspace.get_lexicon()
    return validate_storyboard(doc, music=music, mode=mode, lexicon=lexicon)


@router.post("/storyboard/approve")
async def approve_active_storyboard(
    slug: str,
    payload: ApproveStoryboardPayload | None = None,
    workspace: WorkspaceManager = Depends(get_workspace),
):
    req = payload or ApproveStoryboardPayload()
    try:
        cfg = workspace.get_project(slug)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    doc = workspace.load_active_storyboard(slug)
    if doc is None:
        raise HTTPException(status_code=404, detail="当前项目尚无生效分镜脚本。")
    if req.approved and not doc.shots:
        raise HTTPException(status_code=400, detail="分镜脚本为空，无法确认定稿。")

    # Maintain backward compatibility while keeping stage_locks in sync.
    if req.approved and not cfg.stage_locks.step1.locked:
        if workspace.load_music_structure(slug) is not None:
            workspace.set_stage_lock(slug, 1, True, locked_by="director", unlock_downstream=False)

    updated_cfg, saved = workspace.set_stage_lock(
        slug=slug,
        step=2,
        locked=req.approved,
        locked_by="director",
        unlock_downstream=True,
    )
    return {
        **_enrich_storyboard(workspace, slug, saved),
        "project": updated_cfg,
    }


@router.post("/keyframes/confirm-all")
async def confirm_all_keyframes(
    slug: str,
    workspace: WorkspaceManager = Depends(get_workspace),
):
    try:
        workspace.get_project(slug)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    doc, confirmed_count = auto_confirm_existing_keyframes(workspace, slug)
    if doc is None:
        raise HTTPException(status_code=404, detail="当前项目尚无生效分镜脚本。")

    return {
        **_enrich_storyboard(workspace, slug, doc),
        "confirmed_count": confirmed_count,
    }


@router.get("/diff")
async def diff_variants(
    slug: str,
    a: str = Query(...),
    b: str = Query(...),
    workspace: WorkspaceManager = Depends(get_workspace),
):
    try:
        doc_a = workspace.load_variant(slug, a)
        doc_b = workspace.load_variant(slug, b)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    music = workspace.load_music_structure(slug)
    return compare_variants(doc_a, doc_b, music=music)


@router.get("/eval")
async def list_eval_logs(slug: str, workspace: WorkspaceManager = Depends(get_workspace)):
    try:
        workspace.get_project(slug)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return workspace.list_eval_logs(slug)


@router.post("/eval")
async def create_eval_log(
    slug: str,
    payload: CreateEvalLogPayload,
    workspace: WorkspaceManager = Depends(get_workspace),
):
    try:
        doc_a = workspace.load_variant(slug, payload.variant_a)
        doc_b = workspace.load_variant(slug, payload.variant_b) if payload.variant_b else None
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    music = workspace.load_music_structure(slug)
    snapshot = {
        doc_a.variant_id: compute_variant_metrics(doc_a, music=music),
    }
    if doc_b:
        snapshot[doc_b.variant_id] = compute_variant_metrics(doc_b, music=music)

    entry = EvalLogEntry(
        timestamp=utc_now_iso(),
        variant_a=payload.variant_a,
        variant_b=payload.variant_b,
        critique=payload.critique,
        tags=payload.tags,
        metrics_snapshot=snapshot,
    )
    return workspace.append_eval_log(slug, entry)
