"""System health, modes, lexicon, and local model status endpoints."""

from fastapi import APIRouter, Depends

from mv_studio.api.deps import get_app_settings, get_workspace, probe_local_services
from mv_studio.config import Settings
from mv_studio.core.workspace import WorkspaceManager

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/health")
async def health(workspace: WorkspaceManager = Depends(get_workspace)) -> dict[str, str]:
    workspace.ensure_initialized()
    return {"status": "ok"}


@router.get("/modes")
async def list_modes(workspace: WorkspaceManager = Depends(get_workspace)):
    return workspace.list_modes()


@router.get("/lexicon")
async def get_lexicon(workspace: WorkspaceManager = Depends(get_workspace)):
    return workspace.get_lexicon()


@router.get("/knowledge/song-structure")
async def get_song_structure_guide(workspace: WorkspaceManager = Depends(get_workspace)):
    return workspace.get_song_structure_guide()


@router.get("/models/status")
async def models_status(settings: Settings = Depends(get_app_settings)):
    return await probe_local_services(settings)
