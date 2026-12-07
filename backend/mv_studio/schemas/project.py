"""Project metadata, brief, mode configurations, and local model status schemas."""

from typing import Literal
from pydantic import BaseModel, Field


class BriefConfig(BaseModel):
    """Director creative brief persisted as brief.yaml."""

    theme: str = ""
    visual_style: str = ""
    color_palette: str = ""
    protagonist: str = ""
    pacing_preference: Literal["narrative", "balanced", "beat_driven"] = "balanced"
    aspect_ratio: Literal["16:9", "9:16"] = "16:9"
    custom_notes: str = ""


class ModeConfig(BaseModel):
    """Declarative MV creative mode loaded from library/modes/*.yaml."""

    id: str
    name: str
    description: str
    require_character_anchor: bool = False
    pacing_bias: Literal["narrative", "balanced", "beat_driven"] = "balanced"
    section_duration_ranges: dict[str, tuple[float, float]] = Field(default_factory=dict)
    default_video_mode_bias: dict[str, str] = Field(default_factory=dict)
    preferred_transitions: list[str] = Field(default_factory=list)
    prompt_guidance: str = ""


class ProjectConfig(BaseModel):
    """Project manifest persisted as project.json."""

    schema_version: str = "1.0"
    slug: str
    title: str
    mode: str = "story_character"
    created_at: str
    updated_at: str
    audio_file: str | None = None
    lyrics_file: str | None = None
    active_variant: str | None = None
    aspect_ratio: Literal["16:9", "9:16"] = "16:9"
    archived: bool = False
    providers: dict[str, str] = Field(
        default_factory=lambda: {
            "llm": "qwen4_omlx",
            "image": "minimax_h3_image",
            "video": "minimax_h3_video",
        }
    )


class ProjectSummary(BaseModel):
    """Lightweight project listing card."""

    slug: str
    title: str
    mode: str
    created_at: str
    updated_at: str
    has_analysis: bool = False
    active_variant: str | None = None
    shot_count: int = 0
    duration_s: float = 0.0
    bpm: float | None = None
    archived: bool = False


class ModelServiceStatus(BaseModel):
    """Live availability probe result for a local model or media tool."""

    key: str
    name: str
    endpoint: str
    online: bool
    detail: str = ""
    models: list[str] = Field(default_factory=list)
