"""Project metadata, brief, mode configurations, and local model status schemas."""

from typing import Any, Literal
from pydantic import BaseModel, Field, field_validator, model_validator


_BRIEF_KEY_ALIASES: dict[str, str] = {
    "theme": "theme",
    "主题": "theme",
    "故事核心": "theme",
    "主题 / 故事核心": "theme",
    "visual_style": "visual_style",
    "视觉风格": "visual_style",
    "画面风格": "visual_style",
    "color_palette": "color_palette",
    "色板": "color_palette",
    "色板基调": "color_palette",
    "色调": "color_palette",
    "色彩基调": "color_palette",
    "protagonist": "protagonist",
    "主角": "protagonist",
    "主角外观": "protagonist",
    "主角外观设定": "protagonist",
    "视觉主体": "protagonist",
    "pacing_preference": "pacing_preference",
    "剪辑节奏": "pacing_preference",
    "剪辑节奏偏好": "pacing_preference",
    "节奏偏好": "pacing_preference",
    "aspect_ratio": "aspect_ratio",
    "画面比例": "aspect_ratio",
    "比例": "aspect_ratio",
    "custom_notes": "custom_notes",
    "补充要求": "custom_notes",
    "导演补充要求": "custom_notes",
    "备注": "custom_notes",
    "no_protagonist": "no_protagonist",
    "无主角": "no_protagonist",
    "无主角模式": "no_protagonist",
}

_PATCH_CONTAINER_KEYS = (
    "brief_patch",
    "brief",
    "draft_brief",
    "updated_brief",
    "brief_updates",
    "patch",
    "changes",
    "fields",
)


_PACING_ALIASES: dict[str, str] = {
    "narrative": "narrative",
    "叙事": "narrative",
    "舒展叙事": "narrative",
    "舒展": "narrative",
    "balanced": "balanced",
    "均衡": "balanced",
    "均衡节奏": "balanced",
    "beat_driven": "beat_driven",
    "beat": "beat_driven",
    "踩点": "beat_driven",
    "快剪": "beat_driven",
    "踩点快剪": "beat_driven",
}

_ASPECT_ALIASES: dict[str, str] = {
    "16:9": "16:9",
    "横屏": "16:9",
    "landscape": "16:9",
    "9:16": "9:16",
    "竖屏": "9:16",
    "portrait": "9:16",
}


class BriefConfig(BaseModel):
    """Director creative brief persisted as brief.yaml."""

    no_protagonist: bool = False
    theme: str = ""
    visual_style: str = ""
    color_palette: str = ""
    protagonist: str = ""
    pacing_preference: Literal["narrative", "balanced", "beat_driven"] = "balanced"
    aspect_ratio: Literal["16:9", "9:16"] = "16:9"
    custom_notes: str = ""


class BriefPatch(BaseModel):
    """Partial creative brief update proposed by Qwen4 during co-creation."""

    no_protagonist: bool | None = None
    theme: str | None = None
    visual_style: str | None = None
    color_palette: str | None = None
    protagonist: str | None = None
    pacing_preference: Literal["narrative", "balanced", "beat_driven"] | None = None
    aspect_ratio: Literal["16:9", "9:16"] | None = None
    custom_notes: str | None = None

    @field_validator("no_protagonist", mode="before")
    @classmethod
    def _normalize_no_protagonist(cls, value: Any) -> bool | None:
        if value is None:
            return None
        if isinstance(value, bool):
            return value
        key = str(value).strip().lower()
        if not key:
            return None
        if key in ("true", "1", "yes", "是", "开启", "无主角", "无主角模式"):
            return True
        if key in ("false", "0", "no", "否", "关闭", "有主角", "固定主角"):
            return False
        return None

    @model_validator(mode="before")
    @classmethod
    def _normalize_aliases_and_lists(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        out: dict[str, Any] = {}
        for raw_key, val in data.items():
            key_norm = str(raw_key).strip().lower()
            target = _BRIEF_KEY_ALIASES.get(str(raw_key).strip()) or _BRIEF_KEY_ALIASES.get(key_norm) or raw_key
            if target in ("theme", "visual_style", "color_palette", "protagonist", "custom_notes") and isinstance(val, list):
                val = "\n".join(str(x).strip() for x in val if x is not None and str(x).strip())
            if target not in out or out[target] is None:
                out[target] = val
        return out

    @field_validator("pacing_preference", mode="before")
    @classmethod
    def _normalize_pacing(cls, value: Any) -> str | None:
        if value is None:
            return None
        key = str(value).strip().lower()
        if not key:
            return None
        if key in _PACING_ALIASES:
            return _PACING_ALIASES[key]
        for alias, target in _PACING_ALIASES.items():
            if alias in key:
                return target
        return None

    @field_validator("aspect_ratio", mode="before")
    @classmethod
    def _normalize_aspect(cls, value: Any) -> str | None:
        if value is None:
            return None
        key = str(value).strip().lower()
        if not key:
            return None
        if key in _ASPECT_ALIASES:
            return _ASPECT_ALIASES[key]
        for alias, target in _ASPECT_ALIASES.items():
            if alias in key:
                return target
        return None


class BriefCoCreateLLMOutput(BaseModel):
    """Structured single-turn response returned by Qwen4 during brief co-creation."""

    reply: str
    brief_patch: BriefPatch = Field(default_factory=BriefPatch)
    quick_replies: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _rescue_patch_aliases(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        out = dict(data)
        existing_patch = out.get("brief_patch")
        has_patch_values = isinstance(existing_patch, dict) and any(
            v is not None and str(v).strip() != "" for v in existing_patch.values()
        )
        if not has_patch_values:
            for alt_key in _PATCH_CONTAINER_KEYS[1:]:
                alt_val = out.get(alt_key)
                if isinstance(alt_val, dict) and any(
                    v is not None and str(v).strip() != "" for v in alt_val.values()
                ):
                    out["brief_patch"] = alt_val
                    has_patch_values = True
                    break
        if not has_patch_values:
            top_patch: dict[str, Any] = {}
            for raw_k, raw_v in out.items():
                if raw_k in ("reply", "brief_patch", "quick_replies"):
                    continue
                target = _BRIEF_KEY_ALIASES.get(str(raw_k).strip()) or _BRIEF_KEY_ALIASES.get(str(raw_k).strip().lower())
                if target:
                    top_patch[target] = raw_v
            if top_patch:
                out["brief_patch"] = top_patch
        return out


class BriefCoCreateMessage(BaseModel):
    """Persisted single turn message inside a brief co-creation conversation."""

    role: Literal["user", "assistant"]
    content: str
    created_at: str = ""
    updated_fields: list[str] = Field(default_factory=list)
    quick_replies: list[str] = Field(default_factory=list)


class BriefCoCreateSession(BaseModel):
    """Persisted File-First brief co-creation session stored per project."""

    messages: list[BriefCoCreateMessage] = Field(default_factory=list)
    draft_brief: BriefConfig | None = None
    updated_at: str = ""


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


class StageLockInfo(BaseModel):
    """Per-stage confirmation and lock state persisted inside project.json."""

    locked: bool = False
    locked_at: str | None = None
    locked_by: Literal["director", "autopilot"] | None = None


class StageLocks(BaseModel):
    """Gate locks for pipeline steps 1..4 (Step 5 reads Step 4 lock)."""

    step1: StageLockInfo = Field(default_factory=StageLockInfo)
    step2: StageLockInfo = Field(default_factory=StageLockInfo)
    step3: StageLockInfo = Field(default_factory=StageLockInfo)
    step4: StageLockInfo = Field(default_factory=StageLockInfo)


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
    stage_locks: StageLocks = Field(default_factory=StageLocks)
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
