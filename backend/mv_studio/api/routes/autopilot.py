"""Routes for one-click supervised AI Autopilot orchestration."""

import logging
from fastapi import APIRouter, Depends, HTTPException

from mv_studio.api.deps import (
    get_autopilot_jobs,
    get_gallery_provider,
    get_image_provider,
    get_llm_provider,
    get_upscaler,
    get_video_jobs,
    get_workspace,
)
from mv_studio.core.workspace import WorkspaceManager
from mv_studio.providers.autopilot import AutopilotConfig, AutopilotJobManager
from mv_studio.providers.base import ImageGenProvider, LLMProvider
from mv_studio.providers.ref_gallery import LocalGalleryProvider
from mv_studio.providers.upscaler import LocalImageUpscaler
from mv_studio.providers.video_generator import VideoJobManager

router = APIRouter(prefix="/api/projects/{slug}/autopilot", tags=["autopilot"])
logger = logging.getLogger(__name__)


@router.post("/start")
async def start_project_autopilot(
    slug: str,
    payload: AutopilotConfig | None = None,
    workspace: WorkspaceManager = Depends(get_workspace),
    autopilot: AutopilotJobManager = Depends(get_autopilot_jobs),
    llm: LLMProvider = Depends(get_llm_provider),
    image: ImageGenProvider = Depends(get_image_provider),
    gallery: LocalGalleryProvider = Depends(get_gallery_provider),
    upscaler: LocalImageUpscaler = Depends(get_upscaler),
    video_jobs: VideoJobManager = Depends(get_video_jobs),
):
    try:
        job, created = await autopilot.start_job(
            slug=slug,
            config=payload or AutopilotConfig(),
            llm=llm,
            image=image,
            gallery=gallery,
            upscaler=upscaler,
            video_jobs=video_jobs,
        )
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Failed to start autopilot slug=%s", slug)
        raise HTTPException(status_code=500, detail=f"启动 AI 全自动委托失败：{exc}") from exc

    return {
        "job": job.model_dump(),
        "already_running": not created,
    }


@router.get("/status")
async def get_project_autopilot_status(
    slug: str,
    workspace: WorkspaceManager = Depends(get_workspace),
    autopilot: AutopilotJobManager = Depends(get_autopilot_jobs),
):
    try:
        workspace.get_project(slug)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    job = autopilot.get_job(slug)
    return {"job": job.model_dump() if job is not None else None}


@router.post("/cancel")
async def cancel_project_autopilot(
    slug: str,
    workspace: WorkspaceManager = Depends(get_workspace),
    autopilot: AutopilotJobManager = Depends(get_autopilot_jobs),
    video_jobs: VideoJobManager = Depends(get_video_jobs),
):
    try:
        workspace.get_project(slug)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    job = await autopilot.cancel_job(slug, video_jobs=video_jobs)
    return {"job": job.model_dump() if job is not None else None}
