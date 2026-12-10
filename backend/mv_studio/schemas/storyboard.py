"""Storyboard, shot, keyframe, transition, and L0-L3 progressive resolution schemas."""

import re
from pathlib import Path
from typing import Any, Literal
from pydantic import BaseModel, Field, field_validator, model_validator

TransitionType = Literal["cut", "crossfade", "fade_black", "flash_white", "whip_blur"]

_TRANSITION_ALIASES: dict[str, TransitionType] = {
    "cut": "cut",
    "hard_cut": "cut",
    "jump_cut": "cut",
    "smash_cut": "cut",
    "match_cut": "cut",
    "none": "cut",
    "crossfade": "crossfade",
    "cross_fade": "crossfade",
    "dissolve": "crossfade",
    "fade": "crossfade",
    "blend": "crossfade",
    "fade_black": "fade_black",
    "fade_in": "fade_black",
    "fade_out": "fade_black",
    "fade_to_black": "fade_black",
    "flash_white": "flash_white",
    "flash": "flash_white",
    "white_flash": "flash_white",
    "fade_white": "flash_white",
    "whip_blur": "whip_blur",
    "whip": "whip_blur",
    "whip_pan": "whip_blur",
    "motion_blur": "whip_blur",
    "zoom_blur": "whip_blur",
    "blur": "whip_blur",
}

_KEYFRAME_ROLE_ALIASES: dict[str, Literal["first_frame", "last_frame", "mid_frame"]] = {
    "first_frame": "first_frame",
    "start": "first_frame",
    "start_frame": "first_frame",
    "first": "first_frame",
    "opening": "first_frame",
    "首帧": "first_frame",
    "开头": "first_frame",
    "开头首帧": "first_frame",
    "last_frame": "last_frame",
    "end": "last_frame",
    "end_frame": "last_frame",
    "last": "last_frame",
    "closing": "last_frame",
    "尾帧": "last_frame",
    "结尾": "last_frame",
    "结尾尾帧": "last_frame",
    "mid_frame": "mid_frame",
    "mid": "mid_frame",
    "middle": "mid_frame",
    "keyframe": "mid_frame",
    "中间帧": "mid_frame",
    "过渡帧": "mid_frame",
    "中间过渡帧": "mid_frame",
}

RefRole = Literal["subject", "scene", "style", "composition", "character"]

_REF_ROLE_ALIASES: dict[str, RefRole] = {
    "subject": "subject",
    "object": "subject",
    "entity": "subject",
    "主体": "subject",
    "物体": "subject",
    "主体物体": "subject",
    "主体/物体": "subject",
    "scene": "scene",
    "background": "scene",
    "environment": "scene",
    "场景": "scene",
    "环境": "scene",
    "背景": "scene",
    "场景/环境": "scene",
    "style": "style",
    "mood": "style",
    "palette": "style",
    "风格": "style",
    "色调": "style",
    "色调/风格": "style",
    "composition": "composition",
    "framing": "composition",
    "layout": "composition",
    "构图": "composition",
    "视角": "composition",
    "构图/机位": "composition",
    "character": "character",
    "person": "character",
    "role": "character",
    "人物": "character",
    "角色": "character",
    "人物/角色": "character",
}

_VIDEO_MODE_ALIASES: dict[str, Literal["t2v", "i2v", "fl2v"]] = {
    "t2v": "t2v",
    "t2va": "t2v",
    "i2v": "i2v",
    "i2va": "i2v",
    "single": "i2v",
    "1f": "i2v",
    "fl2v": "fl2v",
    "fl2va": "fl2v",
    "dual": "fl2v",
    "2f": "fl2v",
}
ShotSize = Literal[
    "extreme_wide",
    "wide",
    "medium_wide",
    "medium",
    "medium_close",
    "close_up",
    "extreme_close",
]
CameraMove = Literal[
    "static",
    "slow_push_in",
    "fast_push_in",
    "pull_out",
    "pan_left",
    "pan_right",
    "tilt_up",
    "tilt_down",
    "tracking_follow",
    "orbit_around",
    "handheld_shake",
]
MediaLevel = Literal["L0", "L1", "L2", "L3"]


class TransitionSpec(BaseModel):
    """Entry or exit transition configuration for a shot."""

    type: TransitionType = "cut"
    duration_s: float = 0.0
    beat_locked: bool = True

    @model_validator(mode="before")
    @classmethod
    def _coerce_string_or_none(cls, data: Any) -> Any:
        if data is None:
            return {}
        if isinstance(data, str):
            return {"type": data}
        if isinstance(data, dict) and data.get("duration_s") is None:
            out = dict(data)
            out["duration_s"] = 0.0
            return out
        return data

    @field_validator("type", mode="before")
    @classmethod
    def _normalize_type(cls, value: Any) -> TransitionType:
        key = re.sub(r"[\s-]+", "_", str(value or "").strip().lower())
        if not key:
            return "cut"
        return _TRANSITION_ALIASES.get(key, "cut")


class KeyframeReferenceItem(BaseModel):
    """Single ordered reference image attached to a keyframe (maps to <Picture N> in H3)."""

    id: str = ""
    path: str = ""
    label: str = ""
    role: RefRole = "subject"
    source: str = "upload"
    description: str = ""
    aliases: list[str] = Field(default_factory=list)
    orig_width: int = 0
    orig_height: int = 0
    width: int = 0
    height: int = 0
    upscaled: bool = False
    upscale_method: str = ""

    @field_validator("id", "path", "label", "source", "description", "upscale_method", mode="before")
    @classmethod
    def _coerce_str(cls, value: Any) -> str:
        return "" if value is None else str(value)

    @field_validator("aliases", mode="before")
    @classmethod
    def _coerce_aliases(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            value = re.split(r"[,，\n]+", value)
        if not isinstance(value, list):
            return []
        return list(dict.fromkeys(str(item).strip() for item in value if str(item).strip()))[:12]

    @field_validator("role", mode="before")
    @classmethod
    def _normalize_role(cls, value: Any) -> RefRole:
        raw = str(value or "").strip().lower()
        key = re.sub(r"[\s-]+", "_", raw)
        return _REF_ROLE_ALIASES.get(raw) or _REF_ROLE_ALIASES.get(key, "subject")


class ProjectAssetItem(KeyframeReferenceItem):
    """Reusable project-level visual asset shared by storyboard AI and image generation."""

    enabled: bool = True
    created_at: str = ""
    updated_at: str = ""


class ProjectAssetDocument(BaseModel):
    """Project asset library persisted as assets/project_assets.json."""

    schema_version: str = "1.0"
    assets: list[ProjectAssetItem] = Field(default_factory=list)


class KeyframeItem(BaseModel):
    """Single keyframe plan and associated visual assets."""

    id: str = ""
    role: Literal["first_frame", "last_frame", "mid_frame"] = "first_frame"
    desc: str = ""
    search_queries: list[str] = Field(default_factory=list)
    ref_candidates: list[dict[str, Any]] = Field(default_factory=list)
    reference_images: list[KeyframeReferenceItem] = Field(default_factory=list)
    selected_ref_hd: str | None = None
    use_character_anchor: bool = False
    generated_candidates: list[str] = Field(default_factory=list)
    selected_keyframe: str | None = None
    status: str = "planned"
    image_prompt: str = ""
    negative_prompt: str = ""
    prompt_notes: str = ""
    desc_confirmed: bool = False
    prompt_confirmed: bool = False
    image_confirmed: bool = False
    ref_source: str = ""
    ref_orig_width: int = 0
    ref_orig_height: int = 0
    ref_width: int = 0
    ref_height: int = 0
    ref_upscaled: bool = False
    ref_upscale_method: str = ""

    @field_validator(
        "id",
        "desc",
        "image_prompt",
        "negative_prompt",
        "prompt_notes",
        "ref_source",
        "ref_upscale_method",
        mode="before",
    )
    @classmethod
    def _coerce_str(cls, value: Any) -> str:
        return "" if value is None else str(value)

    @field_validator("role", mode="before")
    @classmethod
    def _normalize_role(cls, value: Any) -> Literal["first_frame", "last_frame", "mid_frame"]:
        key = re.sub(r"[\s-]+", "_", str(value or "").strip().lower())
        return _KEYFRAME_ROLE_ALIASES.get(key, "first_frame")

    @field_validator("search_queries", mode="before")
    @classmethod
    def _coerce_queries(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            s = value.strip()
            return [s] if s else []
        if isinstance(value, list):
            return [str(x).strip() for x in value if x is not None and str(x).strip()]
        return []

    @model_validator(mode="after")
    def _sync_reference_images(self) -> "KeyframeItem":
        cleaned_refs: list[KeyframeReferenceItem] = []
        for idx, item in enumerate(self.reference_images):
            if not item.path.strip():
                continue
            if not item.id.strip():
                item.id = f"ref_{idx + 1}"
            cleaned_refs.append(item)

        if not cleaned_refs and self.selected_ref_hd and self.selected_ref_hd.strip():
            cleaned_refs.append(
                KeyframeReferenceItem(
                    id="ref_1",
                    path=self.selected_ref_hd.strip(),
                    label="",
                    role="subject",
                    source=self.ref_source or "upload",
                    orig_width=self.ref_orig_width,
                    orig_height=self.ref_orig_height,
                    width=self.ref_width,
                    height=self.ref_height,
                    upscaled=self.ref_upscaled,
                    upscale_method=self.ref_upscale_method,
                )
            )

        self.reference_images = cleaned_refs
        if cleaned_refs:
            first = cleaned_refs[0]
            self.selected_ref_hd = first.path
            self.ref_source = first.source
            self.ref_orig_width = first.orig_width
            self.ref_orig_height = first.orig_height
            self.ref_width = first.width
            self.ref_height = first.height
            self.ref_upscaled = first.upscaled
            self.ref_upscale_method = first.upscale_method
        else:
            self.selected_ref_hd = None
            self.ref_source = ""
            self.ref_orig_width = 0
            self.ref_orig_height = 0
            self.ref_width = 0
            self.ref_height = 0
            self.ref_upscaled = False
            self.ref_upscale_method = ""
        return self


class KeyframeStrategy(BaseModel):
    """LLM-planned keyframe strategy adapted to shot dynamics and video model."""

    count: int = Field(default=1, ge=1, le=4)
    video_mode: Literal["t2v", "i2v", "fl2v"] = "i2v"
    rationale: str = ""

    @field_validator("count", mode="before")
    @classmethod
    def _clamp_count(cls, value: Any) -> int:
        try:
            num = int(value)
        except (TypeError, ValueError):
            num = 1
        return max(1, min(4, num))

    @field_validator("video_mode", mode="before")
    @classmethod
    def _normalize_video_mode(cls, value: Any) -> Literal["t2v", "i2v", "fl2v"]:
        key = re.sub(r"[\s-]+", "_", str(value or "").strip().lower())
        return _VIDEO_MODE_ALIASES.get(key, "i2v")

    @field_validator("rationale", mode="before")
    @classmethod
    def _coerce_rationale(cls, value: Any) -> str:
        return "" if value is None else str(value)


class VideoSpec(BaseModel):
    """Generated video clip tracking for a shot."""

    provider: str = "minimax_h3_video"
    mode: str | None = None
    quality_preset: str = "turbo_preview"
    prompt: str = ""
    status: str = "pending"
    raw_mp4: str | None = None
    aligned_mp4: str | None = None
    generated_candidates: list[str] = Field(default_factory=list)
    duration_s: float = 0.0
    width: int = 0
    height: int = 0
    fps: int = 24
    frames: int = 0
    speed_factor: float = 1.0
    seed: int | None = None
    error: str | None = None

    @field_validator("prompt", "provider", "status", "quality_preset", mode="before")
    @classmethod
    def _coerce_video_str(cls, v: Any) -> str:
        return "" if v is None else str(v)


class Shot(BaseModel):
    """Single storyboard shot aligned to musical time."""

    id: str = ""
    index: int = 0
    section_id: str = ""
    start_s: float
    end_s: float
    lyric: str = ""
    visual_desc: str = ""
    shot_size: str = "medium"
    camera_move: str = "static"
    energy: float = 0.5
    transition_in: TransitionSpec = Field(default_factory=TransitionSpec)
    transition_out: TransitionSpec = Field(default_factory=TransitionSpec)
    keyframe_strategy: KeyframeStrategy = Field(default_factory=KeyframeStrategy)
    keyframes: list[KeyframeItem] = Field(default_factory=list)
    video: VideoSpec = Field(default_factory=VideoSpec)

    @model_validator(mode="before")
    @classmethod
    def _normalize_shot_fields(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        out = dict(data)
        if not out.get("visual_desc"):
            out["visual_desc"] = out.get("description") or out.get("desc") or ""
        for text_k in ("id", "section_id", "lyric", "visual_desc"):
            if out.get(text_k) is None:
                out[text_k] = ""
        if out.get("index") is None:
            out["index"] = 0
        try:
            e = float(out.get("energy", 0.5))
        except (TypeError, ValueError):
            e = 0.5
        out["energy"] = max(0.0, min(1.0, e))
        return out


class StoryboardChunkOutput(BaseModel):
    """Section-windowed chunk output produced by Qwen4 before timeline stitching."""

    notes: str = ""
    shots: list[Shot] = Field(default_factory=list)


class StoryboardDocument(BaseModel):
    """Full storyboard document persisted in script/variants/*.json and script/active.json."""

    schema_version: str = "1.0"
    variant_id: str = ""
    source_model: str = "manual"
    mode: str = "story_character"
    created_at: str = ""
    notes: str = ""
    approved: bool = False
    approved_at: str | None = None
    shots: list[Shot] = Field(default_factory=list)


class ResolvedShot(Shot):
    """Shot enriched with resolved disk availability for L0-L3 progressive preview."""

    media_level: MediaLevel = "L0"
    preview_ref_url: str | None = None
    preview_keyframe_urls: list[str] = Field(default_factory=list)
    history_keyframe_images: list[str] = Field(default_factory=list)
    preview_video_url: str | None = None


_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


def _discover_keyframe_files(project_dir: Path, prefix: str) -> list[str]:
    """Return sorted (oldest -> newest) relative paths inside `keyframes/` matching `<prefix>_*`."""
    safe_prefix = Path(prefix.strip()).name
    kf_dir = project_dir / "keyframes"
    if not safe_prefix or not kf_dir.is_dir():
        return []
    matched: list[tuple[float, str]] = []
    for p in kf_dir.glob(f"{safe_prefix}_*"):
        if p.is_file() and p.suffix.lower() in _IMAGE_EXTS:
            try:
                mtime = p.stat().st_mtime
            except OSError:
                mtime = 0.0
            matched.append((mtime, f"keyframes/{p.name}"))
    matched.sort(key=lambda item: (item[0], item[1]))
    return [rel for _mtime, rel in matched]


def _discover_keyframe_history(project_dir: Path, kf: KeyframeItem) -> list[str]:
    """Merge tracked candidates, active keyframe, and disk takes matching `<kf.id>_*`."""
    ordered: list[str] = []
    seen: set[str] = set()

    def _add(rel: str | None) -> None:
        valid = _file_exists(project_dir, rel)
        if valid and valid not in seen:
            seen.add(valid)
            ordered.append(valid)

    for cand in kf.generated_candidates:
        _add(cand)
    _add(kf.selected_keyframe)
    if kf.id.strip():
        for disk_rel in _discover_keyframe_files(project_dir, kf.id):
            _add(disk_rel)
    return ordered


def _discover_shot_keyframe_history(project_dir: Path, shot: Shot) -> list[str]:
    """Collect every generated/dropped keyframe image belonging to `shot` across disk and state."""
    ordered: list[str] = []
    seen: set[str] = set()

    def _add(rel: str | None) -> None:
        valid = _file_exists(project_dir, rel)
        if valid and valid not in seen:
            seen.add(valid)
            ordered.append(valid)

    for kf in shot.keyframes:
        for cand in _discover_keyframe_history(project_dir, kf):
            _add(cand)
    if shot.id.strip():
        for disk_rel in _discover_keyframe_files(project_dir, shot.id):
            _add(disk_rel)
    return ordered


def _file_exists(project_dir: Path, rel_path: str | None) -> str | None:
    if not rel_path:
        return None
    cleaned = rel_path.lstrip("/")
    candidate = (project_dir / cleaned).resolve()
    try:
        candidate.relative_to(project_dir.resolve())
    except ValueError:
        return None
    if candidate.is_file():
        return cleaned
    return None


def _find_convention_media(project_dir: Path, shot_id: str) -> tuple[str | None, list[str], str | None]:
    """Allow manual drop-in under videos/<shot_id>.mp4, keyframes/<shot_id>_*.png, refs/<shot_id>_*.jpg."""
    video_rel = None
    for ext in ("mp4", "mov", "webm"):
        cand = project_dir / "videos" / f"{shot_id}.{ext}"
        if cand.is_file():
            video_rel = f"videos/{shot_id}.{ext}"
            break

    kf_rels: list[str] = []
    kf_dir = project_dir / "keyframes"
    if kf_dir.is_dir():
        for p in sorted(kf_dir.glob(f"{shot_id}*")):
            if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
                kf_rels.append(f"keyframes/{p.name}")

    ref_rel = None
    refs_dir = project_dir / "refs"
    if refs_dir.is_dir():
        for p in sorted(refs_dir.glob(f"{shot_id}*")):
            if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
                ref_rel = f"refs/{p.name}"
                break

    return ref_rel, kf_rels, video_rel


def resolve_shot_media_level(shot: Shot, project_dir: Path, slug: str) -> ResolvedShot:
    """Resolve highest available media tier (L0->L3) by checking actual files on disk."""
    conv_ref, conv_kfs, conv_video = _find_convention_media(project_dir, shot.id)

    video_rel = (
        _file_exists(project_dir, shot.video.aligned_mp4)
        or _file_exists(project_dir, shot.video.raw_mp4)
        or conv_video
    )
    role_order = {"first_frame": 0, "mid_frame": 1, "last_frame": 2}
    ordered_keyframes = sorted(
        enumerate(shot.keyframes),
        key=lambda item: (role_order.get(item[1].role, 1), item[0]),
    )
    kf_rels: list[str] = []
    for _idx, kf in ordered_keyframes:
        existing_kf = _file_exists(project_dir, kf.selected_keyframe)
        if existing_kf:
            kf_rels.append(existing_kf)
    if not kf_rels and conv_kfs:
        kf_rels = conv_kfs

    ref_rel: str | None = None
    for kf in shot.keyframes:
        for ref_item in kf.reference_images:
            existing_ref = _file_exists(project_dir, ref_item.path)
            if existing_ref:
                ref_rel = existing_ref
                break
        if not ref_rel:
            existing_ref = _file_exists(project_dir, kf.selected_ref_hd)
            if existing_ref:
                ref_rel = existing_ref
        if ref_rel:
            break
    if not ref_rel:
        ref_rel = conv_ref

    level: MediaLevel = "L0"
    if video_rel:
        level = "L3"
    elif kf_rels:
        level = "L2"
    elif ref_rel:
        level = "L1"

    def to_media_url(rel: str | None) -> str | None:
        return f"/api/projects/{slug}/media/{rel}" if rel else None

    hydrated_shot = shot.model_copy(deep=True)
    for kf in hydrated_shot.keyframes:
        kf.generated_candidates = _discover_keyframe_history(project_dir, kf)
    shot_history = _discover_shot_keyframe_history(project_dir, hydrated_shot)

    return ResolvedShot(
        **hydrated_shot.model_dump(),
        media_level=level,
        preview_ref_url=to_media_url(ref_rel),
        preview_keyframe_urls=[f"/api/projects/{slug}/media/{r}" for r in kf_rels],
        history_keyframe_images=shot_history,
        preview_video_url=to_media_url(video_rel),
    )


_PROMPT_KEY_ALIASES: dict[str, str] = {
    "image_prompt": "image_prompt",
    "prompt": "image_prompt",
    "positive_prompt": "image_prompt",
    "positive": "image_prompt",
    "正向提示词": "image_prompt",
    "中文提示词": "image_prompt",
    "生图提示词": "image_prompt",
    "正向生图提示词": "image_prompt",
    "图片提示词": "image_prompt",
    "negative_prompt": "negative_prompt",
    "neg_prompt": "negative_prompt",
    "negative": "negative_prompt",
    "负向提示词": "negative_prompt",
    "负向排除词": "negative_prompt",
    "反向提示词": "negative_prompt",
    "prompt_notes": "prompt_notes",
    "notes": "prompt_notes",
    "note": "prompt_notes",
    "说明": "prompt_notes",
    "构图说明": "prompt_notes",
    "构图光影备注": "prompt_notes",
    "光影与构图说明": "prompt_notes",
    "desc": "desc",
    "description": "desc",
    "关键帧描述": "desc",
    "画面描述": "desc",
}

_PROMPT_PATCH_CONTAINER_KEYS = (
    "prompt_patch",
    "patch",
    "updated_prompt",
    "prompt_updates",
    "changes",
    "fields",
)


def _flatten_prompt_text(val: Any, multiline: bool = False) -> Any:
    if isinstance(val, list):
        sep = "\n" if multiline else "，"
        return sep.join(str(x).strip() for x in val if x is not None and str(x).strip())
    return val


class RecommendedKeyframeItem(BaseModel):
    """LLM-recommended single keyframe plan for a shot."""

    role: Literal["first_frame", "last_frame", "mid_frame"] = "first_frame"
    desc: str = ""
    search_queries: list[str] = Field(default_factory=list)
    use_character_anchor: bool = False

    @model_validator(mode="before")
    @classmethod
    def _normalize_fields(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        out = dict(data)
        if not out.get("desc"):
            out["desc"] = out.get("description") or out.get("画面描述") or out.get("关键帧描述") or ""
        return out

    @field_validator("desc", mode="before")
    @classmethod
    def _coerce_desc(cls, value: Any) -> str:
        return "" if value is None else str(value)

    @field_validator("role", mode="before")
    @classmethod
    def _normalize_role(cls, value: Any) -> Literal["first_frame", "last_frame", "mid_frame"]:
        key = re.sub(r"[\s-]+", "_", str(value or "").strip().lower())
        return _KEYFRAME_ROLE_ALIASES.get(key, "first_frame")

    @field_validator("search_queries", mode="before")
    @classmethod
    def _coerce_queries(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            s = value.strip()
            return [s] if s else []
        if isinstance(value, list):
            return [str(x).strip() for x in value if x is not None and str(x).strip()]
        return []


class KeyframeRecommendationOutput(BaseModel):
    """Structured keyframe plan recommended by Qwen4 for one shot."""

    summary: str = ""
    keyframe_strategy: KeyframeStrategy = Field(default_factory=KeyframeStrategy)
    keyframes: list[RecommendedKeyframeItem] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _normalize_aliases(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        out = dict(data)
        if "keyframe_strategy" not in out and isinstance(out.get("strategy"), dict):
            out["keyframe_strategy"] = out["strategy"]
        if "keyframes" not in out and isinstance(out.get("frames"), list):
            out["keyframes"] = out["frames"]
        if not out.get("summary") and out.get("note"):
            out["summary"] = str(out["note"])
        return out

    @field_validator("summary", mode="before")
    @classmethod
    def _coerce_summary(cls, value: Any) -> str:
        return "" if value is None else str(value)


class GeneratedImagePromptOutput(BaseModel):
    """Structured text-to-image prompt generated from a confirmed keyframe description."""

    image_prompt: str = ""
    negative_prompt: str = ""
    prompt_notes: str = ""
    search_queries: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _normalize_aliases(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        out: dict[str, Any] = {}
        for raw_key, val in data.items():
            key_norm = str(raw_key).strip().lower()
            target = (
                _PROMPT_KEY_ALIASES.get(str(raw_key).strip())
                or _PROMPT_KEY_ALIASES.get(key_norm)
                or raw_key
            )
            if target in ("image_prompt", "negative_prompt", "prompt_notes"):
                val = _flatten_prompt_text(val, multiline=False)
            if target not in out or out[target] in (None, ""):
                out[target] = val
        return out

    @field_validator("image_prompt", "negative_prompt", "prompt_notes", mode="before")
    @classmethod
    def _coerce_text(cls, value: Any) -> str:
        if value is None:
            return ""
        return str(_flatten_prompt_text(value))

    @field_validator("search_queries", mode="before")
    @classmethod
    def _coerce_queries(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            s = value.strip()
            return [s] if s else []
        if isinstance(value, list):
            return [str(x).strip() for x in value if x is not None and str(x).strip()]
        return []


class PromptPatch(BaseModel):
    """Partial prompt update proposed by Qwen4 during keyframe prompt co-creation."""

    image_prompt: str | None = None
    negative_prompt: str | None = None
    prompt_notes: str | None = None
    desc: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _normalize_aliases(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        out: dict[str, Any] = {}
        for raw_key, val in data.items():
            key_norm = str(raw_key).strip().lower()
            target = (
                _PROMPT_KEY_ALIASES.get(str(raw_key).strip())
                or _PROMPT_KEY_ALIASES.get(key_norm)
                or raw_key
            )
            if target in ("image_prompt", "negative_prompt", "prompt_notes", "desc") and val is not None:
                val = str(_flatten_prompt_text(val, multiline=(target == "desc")))
            if target not in out or out[target] is None:
                out[target] = val
        return out


class PromptCoCreateLLMOutput(BaseModel):
    """Structured single-turn response returned by Qwen4 during keyframe prompt co-creation."""

    reply: str = ""
    prompt_patch: PromptPatch = Field(default_factory=PromptPatch)
    quick_replies: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _rescue_patch_aliases(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        out = dict(data)
        existing_patch = out.get("prompt_patch")
        has_patch_values = isinstance(existing_patch, dict) and any(
            v is not None and str(v).strip() != "" for v in existing_patch.values()
        )
        if not has_patch_values:
            for alt_key in _PROMPT_PATCH_CONTAINER_KEYS[1:]:
                alt_val = out.get(alt_key)
                if isinstance(alt_val, dict) and any(
                    v is not None and str(v).strip() != "" for v in alt_val.values()
                ):
                    out["prompt_patch"] = alt_val
                    has_patch_values = True
                    break
        if not has_patch_values:
            top_patch: dict[str, Any] = {}
            for raw_k, raw_v in out.items():
                if raw_k in ("reply", "prompt_patch", "quick_replies"):
                    continue
                target = (
                    _PROMPT_KEY_ALIASES.get(str(raw_k).strip())
                    or _PROMPT_KEY_ALIASES.get(str(raw_k).strip().lower())
                )
                if target:
                    top_patch[target] = raw_v
            if top_patch:
                out["prompt_patch"] = top_patch
        return out

    @field_validator("quick_replies", mode="before")
    @classmethod
    def _coerce_quick_replies(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return [line.strip() for line in value.splitlines() if line.strip()]
        if isinstance(value, list):
            return [str(x).strip() for x in value if x is not None and str(x).strip()]
        return []


class PromptCoCreateMessage(BaseModel):
    """Persisted single turn message inside a keyframe prompt co-creation chat."""

    role: Literal["user", "assistant"]
    content: str
    created_at: str = ""
    updated_fields: list[str] = Field(default_factory=list)
    quick_replies: list[str] = Field(default_factory=list)


class PromptCoCreateSession(BaseModel):
    """Persisted keyframe prompt co-creation session stored per keyframe."""

    shot_id: str = ""
    keyframe_id: str = ""
    messages: list[PromptCoCreateMessage] = Field(default_factory=list)
    draft_image_prompt: str = ""
    draft_negative_prompt: str = ""
    draft_prompt_notes: str = ""
    draft_desc: str = ""
    updated_at: str = ""


_VIDEO_PROMPT_KEY_ALIASES: dict[str, str] = {
    "video_prompt": "video_prompt",
    "motion_prompt": "video_prompt",
    "prompt": "video_prompt",
    "运镜提示词": "video_prompt",
    "动态运镜提示词": "video_prompt",
    "视频提示词": "video_prompt",
    "motion_notes": "motion_notes",
    "notes": "motion_notes",
    "note": "motion_notes",
    "运镜说明": "motion_notes",
    "运镜备注": "motion_notes",
    "导演备注": "motion_notes",
}


class VideoPromptPatch(BaseModel):
    """Partial update proposed by Qwen4 during Step 4 video motion prompt co-creation."""

    video_prompt: str | None = None
    motion_notes: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _normalize_aliases(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        out: dict[str, Any] = {}
        for raw_key, val in data.items():
            key_norm = str(raw_key).strip().lower()
            target = (
                _VIDEO_PROMPT_KEY_ALIASES.get(str(raw_key).strip())
                or _VIDEO_PROMPT_KEY_ALIASES.get(key_norm)
                or raw_key
            )
            if target in ("video_prompt", "motion_notes") and val is not None:
                val = str(_flatten_prompt_text(val, multiline=False))
            if target not in out or out[target] is None:
                out[target] = val
        return out


class VideoPromptCoCreateLLMOutput(BaseModel):
    """Structured single-turn response returned by Qwen4 during Step 4 video prompt co-creation."""

    reply: str = ""
    prompt_patch: VideoPromptPatch = Field(default_factory=VideoPromptPatch)
    quick_replies: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _rescue_patch_aliases(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        out = dict(data)
        existing_patch = out.get("prompt_patch")
        has_patch_values = isinstance(existing_patch, dict) and any(
            v is not None and str(v).strip() != "" for v in existing_patch.values()
        )
        if not has_patch_values:
            for alt_key in _PROMPT_PATCH_CONTAINER_KEYS[1:]:
                alt_val = out.get(alt_key)
                if isinstance(alt_val, dict) and any(
                    v is not None and str(v).strip() != "" for v in alt_val.values()
                ):
                    out["prompt_patch"] = alt_val
                    has_patch_values = True
                    break
        if not has_patch_values:
            top_patch: dict[str, Any] = {}
            for raw_k, raw_v in out.items():
                if raw_k in ("reply", "prompt_patch", "quick_replies"):
                    continue
                target = (
                    _VIDEO_PROMPT_KEY_ALIASES.get(str(raw_k).strip())
                    or _VIDEO_PROMPT_KEY_ALIASES.get(str(raw_k).strip().lower())
                )
                if target:
                    top_patch[target] = raw_v
            if top_patch:
                out["prompt_patch"] = top_patch
        return out

    @field_validator("quick_replies", mode="before")
    @classmethod
    def _coerce_quick_replies(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return [line.strip() for line in value.splitlines() if line.strip()]
        if isinstance(value, list):
            return [str(x).strip() for x in value if x is not None and str(x).strip()]
        return []


class VideoPromptCoCreateSession(BaseModel):
    """Persisted Step 4 video motion prompt co-creation session stored per shot."""

    shot_id: str = ""
    messages: list[PromptCoCreateMessage] = Field(default_factory=list)
    draft_video_prompt: str = ""
    draft_motion_notes: str = ""
    updated_at: str = ""


_SB_COCREATE_ALIASES: dict[str, str] = {
    "director_feedback": "director_feedback",
    "feedback": "director_feedback",
    "instructions": "director_feedback",
    "instruction": "director_feedback",
    "修改意见": "director_feedback",
    "重跑要求": "director_feedback",
    "导演意见": "director_feedback",
    "导演指令": "director_feedback",
    "修改方向": "director_feedback",
    "scope": "scope",
    "regen_scope": "scope",
    "range": "scope",
    "重跑范围": "scope",
    "范围": "scope",
    "target_section_ids": "target_section_ids",
    "sections": "target_section_ids",
    "section_ids": "target_section_ids",
    "目标段落": "target_section_ids",
    "段落": "target_section_ids",
    "pacing_note": "pacing_note",
    "note": "pacing_note",
    "pacing": "pacing_note",
    "节奏备注": "pacing_note",
    "分镜策略": "pacing_note",
    "备注": "pacing_note",
}

_SB_PLAN_CONTAINER_KEYS = (
    "plan_patch",
    "storyboard_patch",
    "director_plan",
    "regen_plan",
    "patch",
    "updates",
    "plan",
    "changes",
)


def _normalize_scope_val(value: Any) -> Literal["all", "sections"] | None:
    if value is None:
        return None
    raw = str(value).strip().lower()
    if raw in ("sections", "partial", "part", "部分", "局部", "指定段落"):
        return "sections"
    if raw in ("all", "full", "entire", "整首", "全部", "全局"):
        return "all"
    return None


def _coerce_section_id_list(value: Any) -> list[str] | None:
    if value is None:
        return None
    if isinstance(value, str):
        parts = [p.strip() for p in re.split(r"[,，、\s]+", value) if p.strip()]
        return parts
    if isinstance(value, list):
        return [str(x).strip() for x in value if x is not None and str(x).strip()]
    return []


class StoryboardCoCreatePatch(BaseModel):
    """Partial plan update proposed by Qwen4 when planning a storyboard re-run."""

    director_feedback: str | None = None
    scope: Literal["all", "sections"] | None = None
    target_section_ids: list[str] | None = None
    pacing_note: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _normalize_aliases(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        out: dict[str, Any] = {}
        for raw_k, raw_v in data.items():
            key_norm = str(raw_k).strip().lower()
            target = (
                _SB_COCREATE_ALIASES.get(str(raw_k).strip())
                or _SB_COCREATE_ALIASES.get(key_norm)
                or raw_k
            )
            if target in ("director_feedback", "pacing_note") and raw_v is not None:
                raw_v = str(_flatten_prompt_text(raw_v, multiline=False))
            elif target == "scope":
                raw_v = _normalize_scope_val(raw_v)
            elif target == "target_section_ids":
                raw_v = _coerce_section_id_list(raw_v)
            if target not in out or out[target] is None:
                out[target] = raw_v
        return out


class StoryboardCoCreateLLMOutput(BaseModel):
    """Structured turn response returned by Qwen4 during Step 2 storyboard re-run co-creation."""

    reply: str = ""
    plan_patch: StoryboardCoCreatePatch = Field(default_factory=StoryboardCoCreatePatch)
    quick_replies: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _rescue_patch_aliases(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        out = dict(data)
        existing_patch = out.get("plan_patch")
        has_patch_values = isinstance(existing_patch, dict) and any(
            v is not None and v != "" for v in existing_patch.values()
        )
        if not has_patch_values:
            for alt_key in _SB_PLAN_CONTAINER_KEYS[1:]:
                alt_val = out.get(alt_key)
                if isinstance(alt_val, dict) and any(
                    v is not None and v != "" for v in alt_val.values()
                ):
                    out["plan_patch"] = alt_val
                    has_patch_values = True
                    break
        if not has_patch_values:
            top_patch: dict[str, Any] = {}
            for raw_k, raw_v in out.items():
                if raw_k in ("reply", "plan_patch", "quick_replies"):
                    continue
                target = (
                    _SB_COCREATE_ALIASES.get(str(raw_k).strip())
                    or _SB_COCREATE_ALIASES.get(str(raw_k).strip().lower())
                )
                if target:
                    top_patch[target] = raw_v
            if top_patch:
                out["plan_patch"] = top_patch
        return out

    @field_validator("quick_replies", mode="before")
    @classmethod
    def _coerce_quick_replies(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return [line.strip() for line in value.splitlines() if line.strip()]
        if isinstance(value, list):
            return [str(x).strip() for x in value if x is not None and str(x).strip()]
        return []


class StoryboardCoCreateSession(BaseModel):
    """Persisted Step 2 storyboard re-run planning session per project."""

    messages: list[PromptCoCreateMessage] = Field(default_factory=list)
    draft_director_feedback: str = ""
    draft_scope: Literal["all", "sections"] = "all"
    draft_target_section_ids: list[str] = Field(default_factory=list)
    draft_pacing_note: str = ""
    updated_at: str = ""
    brief_updated_at: str = ""
    storyboard_updated_at: str = ""
    brief_newer_than_session: bool = False
    brief_newer_than_storyboard: bool = False


ReferencePlanStatus = Literal["pending", "adopted", "rejected", "no_match"]


def _coerce_kw_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [p.strip() for p in re.split(r"[,，、\n]+", value) if p.strip()]
    if isinstance(value, list):
        return [str(x).strip() for x in value if x is not None and str(x).strip()]
    return []


class GalleryCandidate(BaseModel):
    """Single vector-matched local reference image hit."""

    path: str = ""
    score: float = 0.0
    top: str = ""
    branch: str = ""
    topic: str = ""
    name: str = ""
    width: int = 0
    height: int = 0
    preview_url: str = ""

    @field_validator("path", "top", "branch", "topic", "name", "preview_url", mode="before")
    @classmethod
    def _coerce_str(cls, value: Any) -> str:
        return "" if value is None else str(value)


class ReferencePlanItem(BaseModel):
    """Single recommended or manual reference need tied to a shot + wishlist metadata."""

    id: str = ""
    shot_id: str = ""
    shot_index: int = 0
    keyframe_id: str = ""
    label: str = ""
    role: RefRole = "subject"
    reason: str = ""
    query_zh: str = ""
    search_keywords: list[str] = Field(default_factory=list)
    keep_keywords: list[str] = Field(default_factory=list)
    suggested_branch: str = ""
    suggested_out_dir: str = ""
    candidates: list[GalleryCandidate] = Field(default_factory=list)
    best_score: float = 0.0
    status: ReferencePlanStatus = "no_match"
    adopted_gallery_path: str | None = None
    adopted_ref_id: str | None = None
    adopted_project_path: str | None = None
    reject_note: str = ""

    @field_validator(
        "id",
        "shot_id",
        "keyframe_id",
        "label",
        "reason",
        "query_zh",
        "suggested_branch",
        "suggested_out_dir",
        "reject_note",
        mode="before",
    )
    @classmethod
    def _coerce_str(cls, value: Any) -> str:
        return "" if value is None else str(value)

    @field_validator("role", mode="before")
    @classmethod
    def _normalize_role(cls, value: Any) -> RefRole:
        raw = str(value or "").strip().lower()
        key = re.sub(r"[\s-]+", "_", raw)
        return _REF_ROLE_ALIASES.get(raw) or _REF_ROLE_ALIASES.get(key, "subject")

    @field_validator("search_keywords", "keep_keywords", mode="before")
    @classmethod
    def _coerce_lists(cls, value: Any) -> list[str]:
        return _coerce_kw_list(value)


class ReferencePlanDocument(BaseModel):
    """Persisted per-project Qwen4 reference recommendation + gallery match ledger."""

    schema_version: str = "1.0"
    project_slug: str = ""
    variant_id: str = ""
    match_threshold: float = 0.46
    summary: str = ""
    source_model: str = ""
    gallery_dir: str = ""
    gallery_count: int = 0
    updated_at: str = ""
    items: list[ReferencePlanItem] = Field(default_factory=list)


_REF_SLOT_ALIASES: dict[str, str] = {
    "shot_id": "shot_id",
    "镜头ID": "shot_id",
    "镜头": "shot_id",
    "label": "label",
    "name": "label",
    "subject": "label",
    "名称": "label",
    "标签": "label",
    "主体": "label",
    "role": "role",
    "类型": "role",
    "角色": "role",
    "reason": "reason",
    "rationale": "reason",
    "原因": "reason",
    "说明": "reason",
    "query_zh": "query_zh",
    "query": "query_zh",
    "vector_query": "query_zh",
    "检索词": "query_zh",
    "中文检索词": "query_zh",
    "search_keywords": "search_keywords",
    "searches": "search_keywords",
    "keywords": "search_keywords",
    "搜索词": "search_keywords",
    "下载关键词": "search_keywords",
    "keep_keywords": "keep_keywords",
    "keep": "keep_keywords",
    "filter_keywords": "keep_keywords",
    "过滤词": "keep_keywords",
    "suggested_branch": "suggested_branch",
    "branch": "suggested_branch",
    "分类": "suggested_branch",
    "suggested_out_dir": "suggested_out_dir",
    "out": "suggested_out_dir",
    "out_dir": "suggested_out_dir",
    "dir": "suggested_out_dir",
    "入库目录": "suggested_out_dir",
}


class RecommendedRefSlot(BaseModel):
    """Single LLM-planned reference need inside a ShotRefPlanChunkOutput."""

    shot_id: str = ""
    label: str = ""
    role: RefRole = "subject"
    reason: str = ""
    query_zh: str = ""
    search_keywords: list[str] = Field(default_factory=list)
    keep_keywords: list[str] = Field(default_factory=list)
    suggested_branch: str = ""
    suggested_out_dir: str = ""

    @model_validator(mode="before")
    @classmethod
    def _normalize_aliases(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        out: dict[str, Any] = {}
        for raw_k, raw_v in data.items():
            k_str = str(raw_k).strip()
            target = _REF_SLOT_ALIASES.get(k_str) or _REF_SLOT_ALIASES.get(k_str.lower()) or k_str
            if target not in out or out[target] in (None, "", []):
                out[target] = raw_v
        return out

    @field_validator(
        "shot_id",
        "label",
        "reason",
        "query_zh",
        "suggested_branch",
        "suggested_out_dir",
        mode="before",
    )
    @classmethod
    def _coerce_str(cls, value: Any) -> str:
        return "" if value is None else str(value)

    @field_validator("role", mode="before")
    @classmethod
    def _normalize_role(cls, value: Any) -> RefRole:
        raw = str(value or "").strip().lower()
        key = re.sub(r"[\s-]+", "_", raw)
        return _REF_ROLE_ALIASES.get(raw) or _REF_ROLE_ALIASES.get(key, "subject")

    @field_validator("search_keywords", "keep_keywords", mode="before")
    @classmethod
    def _coerce_lists(cls, value: Any) -> list[str]:
        return _coerce_kw_list(value)


class ShotRefPlanChunkOutput(BaseModel):
    """Chunked structured output returned by Qwen4 when planning project references."""

    summary: str = ""
    items: list[RecommendedRefSlot] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _coerce_aliases(cls, data: Any) -> Any:
        if isinstance(data, list):
            return {"items": data}
        if not isinstance(data, dict):
            return data
        out = dict(data)
        if "items" not in out:
            for alt in ("recommendations", "refs", "slots", "plan", "list", "需求列表"):
                if isinstance(out.get(alt), list):
                    out["items"] = out[alt]
                    break
        if out.get("summary") is None:
            out["summary"] = ""
        return out
