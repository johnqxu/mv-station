"""Storyboard, shot, keyframe, transition, and L0-L3 progressive resolution schemas."""

from pathlib import Path
from typing import Any, Literal
from pydantic import BaseModel, Field

TransitionType = Literal["cut", "crossfade", "fade_black", "flash_white", "whip_blur"]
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


class KeyframeItem(BaseModel):
    """Single keyframe plan and associated visual assets."""

    id: str
    role: Literal["first_frame", "last_frame", "mid_frame"] = "first_frame"
    desc: str
    search_queries: list[str] = Field(default_factory=list)
    ref_candidates: list[dict[str, Any]] = Field(default_factory=list)
    selected_ref_hd: str | None = None
    use_character_anchor: bool = False
    generated_candidates: list[str] = Field(default_factory=list)
    selected_keyframe: str | None = None
    status: str = "planned"


class KeyframeStrategy(BaseModel):
    """LLM-planned keyframe strategy adapted to shot dynamics and video model."""

    count: int = Field(default=1, ge=1, le=4)
    video_mode: Literal["t2v", "i2v", "fl2v"] = "i2v"
    rationale: str = ""


class VideoSpec(BaseModel):
    """Generated video clip tracking for a shot."""

    provider: str = "minimax_h3_video"
    status: str = "pending"
    raw_mp4: str | None = None
    aligned_mp4: str | None = None
    speed_factor: float = 1.0
    seed: int | None = None


class Shot(BaseModel):
    """Single storyboard shot aligned to musical time."""

    id: str
    index: int
    section_id: str = ""
    start_s: float
    end_s: float
    lyric: str = ""
    visual_desc: str
    shot_size: str = "medium"
    camera_move: str = "static"
    energy: float = 0.5
    transition_in: TransitionSpec = Field(default_factory=TransitionSpec)
    transition_out: TransitionSpec = Field(default_factory=TransitionSpec)
    keyframe_strategy: KeyframeStrategy = Field(default_factory=KeyframeStrategy)
    keyframes: list[KeyframeItem] = Field(default_factory=list)
    video: VideoSpec = Field(default_factory=VideoSpec)


class StoryboardDocument(BaseModel):
    """Full storyboard document persisted in script/variants/*.json and script/active.json."""

    schema_version: str = "1.0"
    variant_id: str
    source_model: str = "manual"
    mode: str = "story_character"
    created_at: str
    notes: str = ""
    shots: list[Shot] = Field(default_factory=list)


class ResolvedShot(Shot):
    """Shot enriched with resolved disk availability for L0-L3 progressive preview."""

    media_level: MediaLevel = "L0"
    preview_ref_url: str | None = None
    preview_keyframe_urls: list[str] = Field(default_factory=list)
    preview_video_url: str | None = None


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
    kf_rels: list[str] = []
    for kf in shot.keyframes:
        existing_kf = _file_exists(project_dir, kf.selected_keyframe)
        if existing_kf:
            kf_rels.append(existing_kf)
    if not kf_rels and conv_kfs:
        kf_rels = conv_kfs

    ref_rel: str | None = None
    for kf in shot.keyframes:
        existing_ref = _file_exists(project_dir, kf.selected_ref_hd)
        if existing_ref:
            ref_rel = existing_ref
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

    return ResolvedShot(
        **shot.model_dump(),
        media_level=level,
        preview_ref_url=to_media_url(ref_rel),
        preview_keyframe_urls=[f"/api/projects/{slug}/media/{r}" for r in kf_rels],
        preview_video_url=to_media_url(video_rel),
    )
