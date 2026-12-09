"""Step 5 full-MV FFmpeg assembly, job status polling, file download, and history routes."""

import logging
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from mv_studio.api.deps import get_export_jobs, get_workspace
from mv_studio.core.workspace import WorkspaceManager
from mv_studio.providers.video_exporter import (
    ExportConfig,
    ExportJobManager,
    delete_export,
    list_exports,
    resolve_export_download_file,
)

router = APIRouter(prefix="/api/projects/{slug}/exports", tags=["exports"])
logger = logging.getLogger(__name__)


@router.get("")
async def list_project_exports(
    slug: str,
    workspace: WorkspaceManager = Depends(get_workspace),
    export_jobs: ExportJobManager = Depends(get_export_jobs),
):
    try:
        workspace.get_project(slug)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    job = export_jobs.get_job(slug)
    return {
        "exports": [r.model_dump() for r in list_exports(workspace, slug)],
        "job": job.model_dump() if job is not None else None,
    }


@router.post("/render")
async def render_project_export_route(
    slug: str,
    payload: ExportConfig | None = None,
    workspace: WorkspaceManager = Depends(get_workspace),
    export_jobs: ExportJobManager = Depends(get_export_jobs),
):
    try:
        workspace.get_project(slug)
        job, created = await export_jobs.start_export(slug=slug, config=payload or ExportConfig())
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Failed starting export for slug=%s", slug)
        raise HTTPException(status_code=500, detail=f"启动成片合成失败：{exc}") from exc

    return {
        "job": job.model_dump(),
        "already_running": not created,
    }


@router.get("/status")
async def get_project_export_status(
    slug: str,
    workspace: WorkspaceManager = Depends(get_workspace),
    export_jobs: ExportJobManager = Depends(get_export_jobs),
):
    try:
        workspace.get_project(slug)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    job = export_jobs.get_job(slug)
    return {
        "job": job.model_dump() if job is not None else None,
        "exports": [r.model_dump() for r in list_exports(workspace, slug)],
    }


@router.post("/cancel")
async def cancel_project_export_route(
    slug: str,
    workspace: WorkspaceManager = Depends(get_workspace),
    export_jobs: ExportJobManager = Depends(get_export_jobs),
):
    try:
        workspace.get_project(slug)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    job = await export_jobs.cancel_job(slug)
    return {"job": job.model_dump() if job is not None else None}


@router.get("/{filename}/download")
async def download_project_export(
    slug: str,
    filename: str,
    workspace: WorkspaceManager = Depends(get_workspace),
):
    try:
        workspace.get_project(slug)
        target = resolve_export_download_file(workspace, slug, filename)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    media_type = "video/mp4" if target.suffix.lower() == ".mp4" else "application/x-subrip"
    return FileResponse(target, media_type=media_type, filename=target.name)


@router.delete("/{filename}")
async def delete_project_export_route(
    slug: str,
    filename: str,
    workspace: WorkspaceManager = Depends(get_workspace),
):
    try:
        workspace.get_project(slug)
        remaining = delete_export(workspace, slug, filename)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"exports": [r.model_dump() for r in remaining]}
