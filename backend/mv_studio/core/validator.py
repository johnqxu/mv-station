"""Storyboard validator and beat-snapping utilities."""

from typing import Any
from mv_studio.schemas import (
    ModeConfig,
    MusicStructure,
    Shot,
    StoryboardDocument,
    ValidationIssue,
    ValidationReport,
)


def snap_to_nearest_beat(t: float, beats: list[float], max_delta: float = 0.25) -> float:
    """Snap timestamp t to nearest musical beat within max_delta seconds."""
    if not beats:
        return round(t, 3)
    nearest = min(beats, key=lambda b: abs(b - t))
    if abs(nearest - t) <= max_delta:
        return round(nearest, 3)
    return round(t, 3)


def is_beat_aligned(t: float, beats: list[float], tolerance_s: float = 0.18) -> bool:
    if not beats:
        return True
    nearest = min(beats, key=lambda b: abs(b - t))
    return abs(nearest - t) <= tolerance_s


def _section_base_label(section_id: str, music: MusicStructure | None) -> str:
    label = section_id
    if music:
        for sec in music.sections:
            if sec.id == section_id:
                label = sec.label
                break
    for base in ("pre_chorus", "chorus", "verse", "interlude", "intro", "bridge", "outro"):
        if label.startswith(base):
            return base
    return label


def compute_beat_alignment_ratio(shots: list[Shot], music: MusicStructure | None, tolerance_s: float = 0.18) -> float:
    if not shots or not music or not music.beats:
        return 0.0
    locked_cuts = [s.end_s for s in shots[:-1] if s.transition_out.beat_locked]
    if not locked_cuts:
        locked_cuts = [s.end_s for s in shots[:-1]]
    if not locked_cuts:
        return 1.0
    aligned = sum(1 for cut in locked_cuts if is_beat_aligned(cut, music.beats, tolerance_s))
    return round(aligned / len(locked_cuts), 4)


def validate_storyboard(
    doc: StoryboardDocument,
    music: MusicStructure | None = None,
    mode: ModeConfig | None = None,
    lexicon: dict[str, Any] | None = None,
) -> ValidationReport:
    """Validate storyboard timing, beat alignment, mode pacing bounds, and banned abstract wording."""
    issues: list[ValidationIssue] = []

    if not doc.shots:
        issues.append(
            ValidationIssue(
                severity="error",
                shot_id=None,
                code="EMPTY_STORYBOARD",
                message="分镜脚本为空，至少需要 1 个镜头。",
            )
        )
        return ValidationReport(valid=False, error_count=1, warning_count=0, issues=issues)

    banned_words: list[str] = []
    if lexicon:
        banned_words = [str(w) for w in lexicon.get("banned_abstract_words", [])]

    shots = sorted(doc.shots, key=lambda s: (s.start_s, s.index))
    for i, shot in enumerate(shots):
        duration = shot.end_s - shot.start_s
        if duration <= 0.05:
            issues.append(
                ValidationIssue(
                    severity="error",
                    shot_id=shot.id,
                    code="INVALID_DURATION",
                    message=f"镜头 #{shot.index} ({shot.id}) 结束时间必须大于开始时间。",
                )
            )

        if i > 0:
            prev = shots[i - 1]
            if shot.start_s < prev.end_s - 0.02:
                issues.append(
                    ValidationIssue(
                        severity="error",
                        shot_id=shot.id,
                        code="SHOT_OVERLAP",
                        message=f"镜头 #{shot.index} ({shot.start_s:.2f}s) 与上一镜结束 ({prev.end_s:.2f}s) 存在时间重叠。",
                    )
                )
            elif shot.start_s - prev.end_s > 0.3:
                issues.append(
                    ValidationIssue(
                        severity="warning",
                        shot_id=shot.id,
                        code="TIMELINE_GAP",
                        message=f"镜头 #{shot.index} 与上一镜之间存在 {shot.start_s - prev.end_s:.2f}s 空白间隙。",
                    )
                )

        if music and shot.end_s > music.duration_s + 0.5:
            issues.append(
                ValidationIssue(
                    severity="error",
                    shot_id=shot.id,
                    code="EXCEEDS_AUDIO_DURATION",
                    message=f"镜头 #{shot.index} 结束时间 ({shot.end_s:.2f}s) 超出音频总时长 ({music.duration_s:.2f}s)。",
                )
            )

        if shot.keyframe_strategy.video_mode == "fl2v" and shot.keyframe_strategy.count < 2:
            issues.append(
                ValidationIssue(
                    severity="warning",
                    shot_id=shot.id,
                    code="FL2V_KEYFRAME_COUNT",
                    message=f"镜头 #{shot.index} 使用 FL2V 模式，建议 keyframe_strategy.count >= 2。",
                )
            )

        if music and music.beats and i < len(shots) - 1 and shot.transition_out.beat_locked:
            if not is_beat_aligned(shot.end_s, music.beats, tolerance_s=0.18):
                nearest = min(music.beats, key=lambda b: abs(b - shot.end_s))
                issues.append(
                    ValidationIssue(
                        severity="warning",
                        shot_id=shot.id,
                        code="OFF_BEAT_CUT",
                        message=f"镜头 #{shot.index} 切点 {shot.end_s:.2f}s 未贴近节拍（最近拍点 {nearest:.2f}s）。",
                    )
                )

        if mode and mode.section_duration_ranges:
            base_label = _section_base_label(shot.section_id, music)
            bounds = mode.section_duration_ranges.get(base_label)
            if bounds and (duration < bounds[0] - 0.35 or duration > bounds[1] + 0.8):
                issues.append(
                    ValidationIssue(
                        severity="warning",
                        shot_id=shot.id,
                        code="MODE_DURATION_OUT_OF_RANGE",
                        message=(
                            f"镜头 #{shot.index} 时长 {duration:.2f}s 超出模式 {mode.id} "
                            f"对 {base_label} 的建议区间 [{bounds[0]:.1f}s, {bounds[1]:.1f}s]。"
                        ),
                    )
                )

        for word in banned_words:
            if word and word in shot.visual_desc:
                issues.append(
                    ValidationIssue(
                        severity="warning",
                        shot_id=shot.id,
                        code="ABSTRACT_WORDING",
                        message=f"镜头 #{shot.index} 画面描述包含抽象词「{word}」，建议改为可拍摄具象描写。",
                    )
                )

    errors = sum(1 for item in issues if item.severity == "error")
    warnings = sum(1 for item in issues if item.severity == "warning")
    beat_ratio = compute_beat_alignment_ratio(shots, music)

    return ValidationReport(
        valid=errors == 0,
        error_count=errors,
        warning_count=warnings,
        beat_alignment_ratio=beat_ratio,
        issues=issues,
    )
