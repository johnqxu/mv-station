"""Shared FastAPI dependencies and service probes."""

import asyncio
import shutil
from fastapi import Depends, Request
import httpx

from mv_studio.config import Settings, get_settings
from mv_studio.core.watcher import ProjectWatcherHub
from mv_studio.core.workspace import WorkspaceManager
from mv_studio.providers.base import LLMProvider
from mv_studio.providers.llm_openai import OpenAICompatibleLLMProvider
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
