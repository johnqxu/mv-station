"""Project-level reusable visual asset library routes."""

from __future__ import annotations

import logging
import re
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from mv_studio.api.deps import get_upscaler, get_workspace
from mv_studio.core.workspace import WorkspaceManager
from mv_studio.providers.project_assets import (
    MAX_PROJECT_ASSETS,
    attach_uploaded_project_asset,
    delete_project_asset,
    update_project_asset,
)
from mv_studio.providers.upscaler import LocalImageUpscaler

router = APIRouter(prefix="/api/projects/{slug}/assets", tags=["project-assets"])
logger = logging.getLogger(__name__)


class UpdateProjectAssetPayload(BaseModel):
    label: str | None = None
    role: str | None = None
    description: str | None = None
    aliases: list[str] | None = Field(default=None, max_length=12)
    enabled: bool | None = None
    move: Literal["up", "down"] | None = None


def _library_response(workspace: WorkspaceManager, slug: str, **extra):
    assets = workspace.load_project_assets(slug)
    return {
        "assets": assets,
        "total": len(assets),
        "enabled_count": sum(1 for item in assets if item.enabled),
        "max_assets": MAX_PROJECT_ASSETS,
        **extra,
    }


@router.get("")
async def list_project_assets(slug: str, workspace: WorkspaceManager = Depends(get_workspace)):
    try:
        workspace.get_project(slug)
        return _library_response(workspace, slug)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/upload")
async def upload_project_assets_route(
    slug: str,
    file: UploadFile | None = File(default=None),
    files: list[UploadFile] | None = File(default=None),
    auto_upscale: bool = Form(default=True),
    label: str = Form(default=""),
    role: str = Form(default="subject"),
    description: str = Form(default=""),
    aliases: str = Form(default=""),
    enabled: bool = Form(default=True),
    workspace: WorkspaceManager = Depends(get_workspace),
    upscaler: LocalImageUpscaler = Depends(get_upscaler),
):
    upload_items = list(files or [])
    if file is not None:
        upload_items.append(file)
    if not upload_items:
        raise HTTPException(status_code=400, detail="请至少选择 1 张项目参考图。")

    clean_aliases = [part.strip() for part in re.split(r"[,，\n]+", aliases) if part.strip()]
    added = []
    current_filename = ""
    try:
        workspace.get_project(slug)
        for upload_item in upload_items:
            current_filename = upload_item.filename or "asset.png"
            item, _upscale = await attach_uploaded_project_asset(
                workspace=workspace,
                upscaler=upscaler,
                slug=slug,
                raw_bytes=await upload_item.read(),
                filename=current_filename,
                auto_upscale=auto_upscale,
                label=label if len(upload_items) == 1 else "",
                role=role,
                description=description if len(upload_items) == 1 else "",
                aliases=clean_aliases if len(upload_items) == 1 else [],
                enabled=enabled,
            )
            added.append(item)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.warning(
            "upload project asset failed slug=%s file=%s err=%s: %s",
            slug,
            current_filename or "asset.png",
            type(exc).__name__,
            exc,
        )
        raise HTTPException(status_code=500, detail=f"处理项目共享参考图失败：{exc}") from exc

    return _library_response(workspace, slug, added=added, added_count=len(added))


@router.patch("/{asset_id}")
async def update_project_asset_route(
    slug: str,
    asset_id: str,
    payload: UpdateProjectAssetPayload,
    workspace: WorkspaceManager = Depends(get_workspace),
):
    try:
        item = update_project_asset(
            workspace,
            slug,
            asset_id,
            label=payload.label,
            role=payload.role,
            description=payload.description,
            aliases=payload.aliases,
            enabled=payload.enabled,
            move=payload.move,
        )
        return _library_response(workspace, slug, asset=item)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/{asset_id}")
async def delete_project_asset_route(
    slug: str,
    asset_id: str,
    workspace: WorkspaceManager = Depends(get_workspace),
):
    try:
        delete_project_asset(workspace, slug, asset_id)
        return _library_response(workspace, slug)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
