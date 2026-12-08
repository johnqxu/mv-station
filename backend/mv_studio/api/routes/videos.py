"""Step 4 per-shot & batch H3 Video generation, job polling, take switching, and cancellation routes."""

import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from mv_studio.api.deps import get_llm_provider, get_video_jobs, get_workspace
from mv_studio.api.routes.storyboard import _enrich_storyboard
from mv_studio.core.workspace import WorkspaceManager
from mv_studio.providers.base import LLMProvider, VideoQualityPreset
from mv_studio.providers.keyframe_planner import _find_shot_with_neighbors, _section_map
from mv_studio.providers.video_generator import (
    VideoJobManager,
    build_default_video_prompt,
    clear_shot_video,
    cocreate_video_prompt_turn,
    update_shot_video_settings,
)
from mv_studio.schemas import VideoPromptCoCreateSession
from mv_studio.schemas.storyboard import TransitionType

router = APIRouter(prefix="/api/projects/{slug}", tags=["videos"])
logger = logging.getLogger(__name__)


class GenerateShotVideoPayload(BaseModel):
    prompt: str | None = None
    quality_preset: VideoQualityPreset = "turbo_preview"
    seed: int | None = None
    require_confirmed_keyframes: bool = False


class BatchGenerateVideosPayload(BaseModel):
    shot_ids: list[str] | None = None
    quality_preset: VideoQualityPreset = "turbo_preview"
    overwrite: bool = False
    only_ready_keyframes: bool = True
    require_confirmed_keyframes: bool = False


class UpdateShotVideoPayload(BaseModel):
    prompt: str | None = None
    quality_preset: VideoQualityPreset | None = None
    selected_aligned_mp4: str | None = None
    transition_in: TransitionType | None = None
    transition_out: TransitionType | None = None
    transition_duration_s: float | None = None


class VideoPromptCoCreateTurnPayload(BaseModel):
    message: str
    current_video_prompt: str | None = None
    current_motion_notes: str | None = None
    model: str | None = None


@router.get("/video-jobs")
async def list_project_video_jobs(
    slug: str,
    workspace: WorkspaceManager = Depends(get_workspace),
    jobs: VideoJobManager = Depends(get_video_jobs),
):
    try:
        workspace.get_project(slug)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"jobs": [j.model_dump() for j in jobs.list_jobs(slug)]}


@router.post("/shots/{shot_id}/video/generate")
async def generate_shot_video_route(
    slug: str,
    shot_id: str,
    payload: GenerateShotVideoPayload | None = None,
    workspace: WorkspaceManager = Depends(get_workspace),
    jobs: VideoJobManager = Depends(get_video_jobs),
):
    req = payload or GenerateShotVideoPayload()
    try:
        workspace.get_project(slug)
        job, created = await jobs.submit_shot_job(
            slug=slug,
            shot_id=shot_id,
            prompt=req.prompt,
            quality_preset=req.quality_preset,
            seed=req.seed,
            require_confirmed_keyframes=req.require_confirmed_keyframes,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("enqueue shot video failed slug=%s shot=%s", slug, shot_id)
        raise HTTPException(status_code=500, detail=f"创建视频生成任务失败：{exc}") from exc

    return {
        "job": job.model_dump(),
        "already_active": not created,
    }


@router.post("/videos/generate-batch")
async def batch_generate_videos_route(
    slug: str,
    payload: BatchGenerateVideosPayload | None = None,
    workspace: WorkspaceManager = Depends(get_workspace),
    jobs: VideoJobManager = Depends(get_video_jobs),
):
    req = payload or BatchGenerateVideosPayload()
    try:
        workspace.get_project(slug)
        queued, skipped = await jobs.submit_batch_jobs(
            slug=slug,
            shot_ids=req.shot_ids,
            quality_preset=req.quality_preset,
            overwrite=req.overwrite,
            only_ready_keyframes=req.only_ready_keyframes,
            require_confirmed_keyframes=req.require_confirmed_keyframes,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("enqueue batch video failed slug=%s", slug)
        raise HTTPException(status_code=500, detail=f"批量创建视频生成任务失败：{exc}") from exc

    return {
        "jobs": [j.model_dump() for j in queued],
        "queued_count": len(queued),
        "skipped": skipped,
    }


@router.post("/video-jobs/{job_id}/cancel")
async def cancel_video_job_route(
    slug: str,
    job_id: str,
    workspace: WorkspaceManager = Depends(get_workspace),
    jobs: VideoJobManager = Depends(get_video_jobs),
):
    try:
        workspace.get_project(slug)
        job = await jobs.cancel_job(slug, job_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"job": job.model_dump()}


@router.put("/shots/{shot_id}/video")
async def update_shot_video_route(
    slug: str,
    shot_id: str,
    payload: UpdateShotVideoPayload,
    workspace: WorkspaceManager = Depends(get_workspace),
):
    try:
        workspace.get_project(slug)
        saved, shot = update_shot_video_settings(
            workspace=workspace,
            slug=slug,
            shot_id=shot_id,
            prompt=payload.prompt,
            quality_preset=payload.quality_preset,
            selected_aligned_mp4=payload.selected_aligned_mp4,
            transition_in=payload.transition_in,
            transition_out=payload.transition_out,
            transition_duration_s=payload.transition_duration_s,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        **_enrich_storyboard(workspace, slug, saved),
        "shot": shot,
    }


@router.get("/shots/{shot_id}/video/prompt-cocreate")
async def get_video_prompt_cocreate_session(
    slug: str,
    shot_id: str,
    workspace: WorkspaceManager = Depends(get_workspace),
):
    try:
        workspace.get_project(slug)
        doc = workspace.load_active_storyboard(slug)
        if doc is None:
            raise ValueError("当前项目尚无生效分镜脚本。")
        _idx, shot, prev_shot, next_shot = _find_shot_with_neighbors(doc, shot_id)
        session = workspace.load_video_prompt_chat(slug, shot_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if not session.shot_id:
        session.shot_id = shot.id
    if not session.draft_video_prompt:
        if (shot.video.prompt or "").strip():
            session.draft_video_prompt = shot.video.prompt.strip()
        else:
            music = workspace.load_music_structure(slug)
            sec = _section_map(music).get(shot.section_id)
            session.draft_video_prompt = build_default_video_prompt(
                shot=shot,
                section_mood=sec.mood if sec else "",
                prev_shot=prev_shot,
                next_shot=next_shot,
            )
    return session


@router.post("/shots/{shot_id}/video/prompt-cocreate")
async def post_video_prompt_cocreate_turn(
    slug: str,
    shot_id: str,
    payload: VideoPromptCoCreateTurnPayload,
    workspace: WorkspaceManager = Depends(get_workspace),
    llm: LLMProvider = Depends(get_llm_provider),
):
    try:
        workspace.get_project(slug)
        session, reply_msg, updated_fields, used_model = await cocreate_video_prompt_turn(
            workspace=workspace,
            llm=llm,
            slug=slug,
            shot_id=shot_id,
            user_message=payload.message,
            current_video_prompt=payload.current_video_prompt,
            current_motion_notes=payload.current_motion_notes,
            model=payload.model,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.warning("video prompt cocreate failed slug=%s shot=%s err=%s", slug, shot_id, exc)
        raise HTTPException(status_code=502, detail=f"与千问共创运镜提示词失败：{exc}") from exc

    return {
        "session": session,
        "reply": reply_msg,
        "updated_fields": updated_fields,
        "draft_video_prompt": session.draft_video_prompt,
        "draft_motion_notes": session.draft_motion_notes,
        "model": used_model,
    }


@router.delete("/shots/{shot_id}/video/prompt-cocreate")
async def delete_video_prompt_cocreate_session(
    slug: str,
    shot_id: str,
    workspace: WorkspaceManager = Depends(get_workspace),
) -> VideoPromptCoCreateSession:
    try:
        workspace.get_project(slug)
        return workspace.clear_video_prompt_chat(slug, shot_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/shots/{shot_id}/video")
async def delete_shot_video_route(
    slug: str,
    shot_id: str,
    purge_candidates: bool = False,
    workspace: WorkspaceManager = Depends(get_workspace),
):
    try:
        workspace.get_project(slug)
        saved, shot = clear_shot_video(
            workspace=workspace,
            slug=slug,
            shot_id=shot_id,
            purge_candidates=purge_candidates,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        **_enrich_storyboard(workspace, slug, saved),
        "shot": shot,
    }


@router.get("/shots/{shot_id}/video/prompt-cocreate")
async def get_video_prompt_cocreate_session(
    slug: str,
    shot_id: str,
    workspace: WorkspaceManager = Depends(get_workspace),
):
    try:
        workspace.get_project(slug)
        doc = workspace.load_active_storyboard(slug)
        if doc is None:
            raise ValueError("当前项目尚无生效分镜脚本。")
        _idx, shot, prev_shot, next_shot = _find_shot_with_neighbors(doc, shot_id)
        session = workspace.load_video_prompt_chat(slug, shot_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if not session.shot_id:
        session.shot_id = shot.id
    if not session.draft_video_prompt:
        if (shot.video.prompt or "").strip():
            session.draft_video_prompt = shot.video.prompt.strip()
        else:
            music = workspace.load_music_structure(slug)
            sec = _section_map(music).get(shot.section_id)
            session.draft_video_prompt = build_default_video_prompt(
                shot=shot,
                section_mood=sec.mood if sec else "",
                prev_shot=prev_shot,
                next_shot=next_shot,
            )
    return session


@router.post("/shots/{shot_id}/video/prompt-cocreate")
async def post_video_prompt_cocreate_turn(
    slug: str,
    shot_id: str,
    payload: VideoPromptCoCreateTurnPayload,
    workspace: WorkspaceManager = Depends(get_workspace),
    llm: LLMProvider = Depends(get_llm_provider),
):
    try:
        workspace.get_project(slug)
        session, reply_msg, updated_fields, used_model = await cocreate_video_prompt_turn(
            workspace=workspace,
            llm=llm,
            slug=slug,
            shot_id=shot_id,
            user_message=payload.message,
            current_video_prompt=payload.current_video_prompt,
            current_motion_notes=payload.current_motion_notes,
            model=payload.model,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.warning("video prompt cocreate failed slug=%s shot=%s err=%s", slug, shot_id, exc)
        raise HTTPException(status_code=502, detail=f"与千问共创运镜提示词失败：{exc}") from exc

    return {
        "session": session,
        "reply": reply_msg,
        "updated_fields": updated_fields,
        "draft_video_prompt": session.draft_video_prompt,
        "draft_motion_notes": session.draft_motion_notes,
        "model": used_model,
    }


@router.delete("/shots/{shot_id}/video/prompt-cocreate")
async def delete_video_prompt_cocreate_session(
    slug: str,
    shot_id: str,
    workspace: WorkspaceManager = Depends(get_workspace),
) -> VideoPromptCoCreateSession:
    try:
        workspace.get_project(slug)
        return workspace.clear_video_prompt_chat(slug, shot_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
