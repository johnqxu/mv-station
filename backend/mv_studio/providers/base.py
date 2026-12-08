"""Unified Protocol contracts for pluggable LLM, image, video, ref-search, and upscale providers."""

from typing import Awaitable, Callable, Literal, Protocol
from pydantic import BaseModel


class ReferenceSlot(BaseModel):
    path: str
    role: Literal["subject", "character", "style", "scene", "composition", "first_frame", "last_frame"] = "subject"
    label: str = ""
    weight: float = 1.0


class LLMProvider(Protocol):
    async def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        schema: type[BaseModel],
        images: list[str] | None = None,
        model: str | None = None,
        history: list[dict[str, str]] | None = None,
        temperature: float | None = None,
        seed: int | None = None,
        enable_thinking: bool = False,
        reasoning_effort: str | None = None,
        max_tokens: int = 8192,
    ) -> BaseModel: ...


class ImageGenRequest(BaseModel):
    prompt: str
    width: int = 1280
    height: int = 720
    seed: int | None = None
    references: list[ReferenceSlot] = []
    output_path: str


class ImageGenProvider(Protocol):
    supports_multi_reference: bool
    max_references: int

    async def generate(self, req: ImageGenRequest) -> str: ...


VideoQualityPreset = Literal["turbo_preview", "standard", "cinema"]
VideoProgressCallback = Callable[[str, int, int], Awaitable[None] | None]


class VideoGenRequest(BaseModel):
    mode: Literal["t2v", "i2v", "fl2v"]
    prompt: str
    duration_s: float
    width: int = 1024
    height: int = 576
    first_frame_path: str | None = None
    last_frame_path: str | None = None
    references: list[ReferenceSlot] = []
    quality_preset: VideoQualityPreset = "turbo_preview"
    seed: int | None = None
    output_mp4_path: str


class VideoGenResult(BaseModel):
    mp4_path: str
    actual_duration_s: float
    fps: int
    frames: int


class VideoGenProvider(Protocol):
    supported_modes: set[str]
    fps: int

    async def generate(
        self,
        req: VideoGenRequest,
        on_progress: VideoProgressCallback | None = None,
    ) -> VideoGenResult: ...


class RefCandidate(BaseModel):
    source: str
    url_or_path: str
    thumb_url: str
    width: int
    height: int
    title: str = ""
    tags: list[str] = []


class RefSearchProvider(Protocol):
    async def search(self, query: str, limit: int = 8) -> list[RefCandidate]: ...


class UpscaleProvider(Protocol):
    async def ensure_hd(self, src_path: str, dst_path: str, min_short_edge: int = 1024) -> str: ...
