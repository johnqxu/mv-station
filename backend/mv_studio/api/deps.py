"""Shared FastAPI dependencies and service probes."""

import asyncio
import shutil
from fastapi import Depends, Request
import httpx

from mv_studio.config import Settings, get_settings
from mv_studio.core.watcher import ProjectWatcherHub
from mv_studio.core.workspace import WorkspaceManager
from mv_studio.providers.autopilot import AutopilotJobManager
from mv_studio.providers.base import ImageGenProvider, LLMProvider, VideoGenProvider
from mv_studio.providers.video_exporter import ExportJobManager
from mv_studio.providers.image_h3 import H3ImageProvider
from mv_studio.providers.llm_openai import OpenAICompatibleLLMProvider
from mv_studio.providers.ref_gallery import LocalGalleryProvider
from mv_studio.providers.ref_search import WebRefSearchProvider
from mv_studio.providers.upscaler import LocalImageUpscaler
from mv_studio.providers.video_generator import VideoJobManager
from mv_studio.providers.video_h3 import H3VideoProvider
from mv_studio.schemas import ModelServiceStatus


def get_app_settings(request: Request) -> Settings:
    return getattr(request.app.state, "settings", None) or get_settings()


def get_workspace(request: Request) -> WorkspaceManager:
    ws = getattr(request.app.state, "workspace", None)
    if ws is not None:
        return ws
    return WorkspaceManager(get_app_settings(request))


def get_watcher_hub(request: Request) -> ProjectWatcherHub | None:
    return getattr(request.app.state, "watcher_hub", None)


def get_llm_provider(
    request: Request,
    settings: Settings = Depends(get_app_settings),
) -> LLMProvider:
    injected = getattr(request.app.state, "llm_provider", None)
    if injected is not None:
        return injected
    return OpenAICompatibleLLMProvider(
        base_url=settings.llm_base_url,
        default_model=settings.llm_model,
        api_key=settings.llm_api_key,
    )


def get_image_provider(
    request: Request,
    settings: Settings = Depends(get_app_settings),
) -> ImageGenProvider:
    injected = getattr(request.app.state, "image_provider", None)
    if injected is not None:
        return injected
    return H3ImageProvider(
        base_url=settings.h3_image_url,
        cli_path=settings.resolved_h3_image_cli,
    )


def get_ref_search_provider(request: Request) -> WebRefSearchProvider:
    injected = getattr(request.app.state, "ref_search_provider", None)
    if injected is not None:
        return injected
    return WebRefSearchProvider()


def get_upscaler(request: Request) -> LocalImageUpscaler:
    injected = getattr(request.app.state, "upscaler", None)
    if injected is not None:
        return injected
    return LocalImageUpscaler()


def get_gallery_provider(
    request: Request,
    settings: Settings = Depends(get_app_settings),
) -> LocalGalleryProvider:
    injected = getattr(request.app.state, "gallery_provider", None)
    if injected is not None:
        return injected
    return LocalGalleryProvider(settings.resolved_ref_gallery_dir)


def get_video_provider(
    request: Request,
    settings: Settings = Depends(get_app_settings),
) -> VideoGenProvider:
    injected = getattr(request.app.state, "video_provider", None)
    if injected is not None:
        return injected
    return H3VideoProvider(base_url=settings.h3_video_url)


def get_video_jobs(request: Request) -> VideoJobManager:
    existing = getattr(request.app.state, "video_jobs", None)
    injected_provider = getattr(request.app.state, "video_provider", None)
    if existing is not None:
        if injected_provider is not None and existing.provider is not injected_provider:
            existing.provider = injected_provider
        return existing
    provider = injected_provider or H3VideoProvider(base_url=get_app_settings(request).h3_video_url)
    mgr = VideoJobManager(get_workspace(request), provider)
    request.app.state.video_jobs = mgr
    return mgr


def get_autopilot_jobs(request: Request) -> AutopilotJobManager:
    existing = getattr(request.app.state, "autopilot_jobs", None)
    if existing is not None:
        return existing
    mgr = AutopilotJobManager(get_workspace(request))
    request.app.state.autopilot_jobs = mgr
    return mgr


def get_export_jobs(request: Request) -> ExportJobManager:
    existing = getattr(request.app.state, "export_jobs", None)
    if existing is not None:
        return existing
    mgr = ExportJobManager(get_workspace(request))
    request.app.state.export_jobs = mgr
    return mgr


async def probe_local_services(settings: Settings) -> list[ModelServiceStatus]:
    """Probe local Qwen4 (8003), H3 Image (8004), H3 Video (11234), and ffmpeg concurrently."""

    async def probe_qwen4() -> ModelServiceStatus:
        url = f"{settings.llm_base_url.rstrip('/')}/models"
        try:
            async with httpx.AsyncClient(timeout=2.0) as client:
                r = await client.get(url)
                if r.status_code == 200:
                    data = r.json().get("data", [])
                    models = [item.get("id", "") for item in data if item.get("id")]
                    return ModelServiceStatus(
                        key="qwen4",
                        name="本机 Qwen4 35B (omlx)",
                        endpoint=settings.llm_base_url,
                        online=True,
                        detail="在线",
                        models=models,
                    )
                return ModelServiceStatus(
                    key="qwen4",
                    name="本机 Qwen4 35B (omlx)",
                    endpoint=settings.llm_base_url,
                    online=False,
                    detail=f"HTTP {r.status_code}",
                )
        except Exception as exc:
            return ModelServiceStatus(
                key="qwen4",
                name="本机 Qwen4 35B (omlx)",
                endpoint=settings.llm_base_url,
                online=False,
                detail=f"不可达 ({type(exc).__name__})",
            )

    async def probe_h3_image() -> ModelServiceStatus:
        url = f"{settings.h3_image_url.rstrip('/')}/health"
        try:
            async with httpx.AsyncClient(timeout=2.0) as client:
                r = await client.get(url)
                if r.status_code == 200:
                    body = r.json()
                    model = body.get("model", "minimax-h3-image")
                    return ModelServiceStatus(
                        key="h3_image",
                        name="MiniMax H3 Image",
                        endpoint=settings.h3_image_url,
                        online=True,
                        detail="在线 (8004 文生图 / CLI 多图)",
                        models=[model],
                    )
                return ModelServiceStatus(
                    key="h3_image",
                    name="MiniMax H3 Image",
                    endpoint=settings.h3_image_url,
                    online=False,
                    detail=f"HTTP {r.status_code}",
                )
        except Exception as exc:
            return ModelServiceStatus(
                key="h3_image",
                name="MiniMax H3 Image",
                endpoint=settings.h3_image_url,
                online=False,
                detail=f"不可达 ({type(exc).__name__})",
            )

    async def probe_h3_video() -> ModelServiceStatus:
        url = f"{settings.h3_video_url.rstrip('/')}/v1/models"
        try:
            async with httpx.AsyncClient(timeout=2.0) as client:
                r = await client.get(url)
                if r.status_code == 200:
                    data = r.json().get("data", [])
                    models = [item.get("id", "") for item in data if item.get("id")]
                    state = data[0].get("state", "ready") if data else "ok"
                    return ModelServiceStatus(
                        key="h3_video",
                        name="MiniMax H3 Video (mlx-serve)",
                        endpoint=settings.h3_video_url,
                        online=True,
                        detail=f"在线 ({state})",
                        models=models,
                    )
                return ModelServiceStatus(
                    key="h3_video",
                    name="MiniMax H3 Video (mlx-serve)",
                    endpoint=settings.h3_video_url,
                    online=False,
                    detail=f"HTTP {r.status_code}",
                )
        except Exception as exc:
            return ModelServiceStatus(
                key="h3_video",
                name="MiniMax H3 Video (mlx-serve)",
                endpoint=settings.h3_video_url,
                online=False,
                detail=f"不可达 ({type(exc).__name__})",
            )

    ffmpeg_path = shutil.which("ffmpeg")
    ffmpeg_status = ModelServiceStatus(
        key="ffmpeg",
        name="FFmpeg 音视频处理",
        endpoint=ffmpeg_path or "PATH",
        online=ffmpeg_path is not None,
        detail="已就绪" if ffmpeg_path else "未检测到 ffmpeg",
    )

    qwen, img, vid = await asyncio.gather(probe_qwen4(), probe_h3_image(), probe_h3_video())
    return [qwen, img, vid, ffmpeg_status]
