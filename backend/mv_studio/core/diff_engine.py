"""Variant metrics computation and shot-level diff comparison engine."""

from collections import Counter
from mv_studio.core.validator import compute_beat_alignment_ratio
from mv_studio.schemas import (
    DiffReport,
    MusicStructure,
    Shot,
    ShotDiffItem,
    StoryboardDocument,
    VariantMetrics,
)


def compute_variant_metrics(doc: StoryboardDocument, music: MusicStructure | None = None) -> VariantMetrics:
    shots = doc.shots
    if not shots:
        return VariantMetrics(variant_id=doc.variant_id, source_model=doc.source_model)

    durations = [max(0.0, s.end_s - s.start_s) for s in shots]
    chorus_ids = set()
    if music:
        chorus_ids = {sec.id for sec in music.sections if "chorus" in sec.label}
    chorus_durs = [max(0.0, s.end_s - s.start_s) for s in shots if s.section_id in chorus_ids]

    fl2v_count = sum(1 for s in shots if s.keyframe_strategy.video_mode == "fl2v")
    total_kf = sum(max(s.keyframe_strategy.count, len(s.keyframes)) for s in shots)
    trans_counts = Counter(s.transition_out.type for s in shots)

    return VariantMetrics(
        variant_id=doc.variant_id,
        source_model=doc.source_model,
        shot_count=len(shots),
        total_duration_s=round(sum(durations), 2),
        avg_shot_duration_s=round(sum(durations) / len(durations), 2),
        min_shot_duration_s=round(min(durations), 2),
        max_shot_duration_s=round(max(durations), 2),
        chorus_avg_duration_s=round(sum(chorus_durs) / len(chorus_durs), 2) if chorus_durs else None,
        beat_alignment_ratio=compute_beat_alignment_ratio(shots, music),
        fl2v_ratio=round(fl2v_count / len(shots), 4),
        avg_keyframes_per_shot=round(total_kf / len(shots), 2),
        transition_distribution=dict(trans_counts),
    )


def _overlap(a: Shot, b: Shot) -> float:
    return max(0.0, min(a.end_s, b.end_s) - max(a.start_s, b.start_s))


def compare_variants(
    doc_a: StoryboardDocument,
    doc_b: StoryboardDocument,
    music: MusicStructure | None = None,
) -> DiffReport:
    """Compare two storyboard variants on pacing metrics and shot-by-shot alignment."""
    metrics_a = compute_variant_metrics(doc_a, music)
    metrics_b = compute_variant_metrics(doc_b, music)

    shots_a = sorted(doc_a.shots, key=lambda s: s.start_s)
    shots_b = sorted(doc_b.shots, key=lambda s: s.start_s)

    shot_diffs: list[ShotDiffItem] = []
    matched_b: set[str] = set()

    for sa in shots_a:
        best_b: Shot | None = None
        best_ov = 0.0
        for sb in shots_b:
            ov = _overlap(sa, sb)
            if ov > best_ov:
                best_ov = ov
                best_b = sb

        if best_b is None:
            shot_diffs.append(
                ShotDiffItem(
                    time_range=f"{sa.start_s:.2f}s - {sa.end_s:.2f}s",
                    shot_a_id=sa.id,
                    shot_b_id=None,
                    shot_a_summary=sa.visual_desc,
                    shot_b_summary="（无对应镜头）",
                    differences=["B 版本在此时间段缺少镜头"],
                )
            )
            continue

        matched_b.add(best_b.id)
        diffs: list[str] = []
        dur_a = sa.end_s - sa.start_s
        dur_b = best_b.end_s - best_b.start_s
        if abs(dur_a - dur_b) >= 0.4:
            diffs.append(f"镜长差异: {dur_a:.2f}s vs {dur_b:.2f}s")
        if sa.shot_size != best_b.shot_size:
            diffs.append(f"景别: {sa.shot_size} vs {best_b.shot_size}")
        if sa.camera_move != best_b.camera_move:
            diffs.append(f"运镜: {sa.camera_move} vs {best_b.camera_move}")
        if sa.transition_out.type != best_b.transition_out.type:
            diffs.append(f"出镜转场: {sa.transition_out.type} vs {best_b.transition_out.type}")
        if sa.keyframe_strategy.count != best_b.keyframe_strategy.count or sa.keyframe_strategy.video_mode != best_b.keyframe_strategy.video_mode:
            diffs.append(
                f"关键帧策略: {sa.keyframe_strategy.count}帧({sa.keyframe_strategy.video_mode}) "
                f"vs {best_b.keyframe_strategy.count}帧({best_b.keyframe_strategy.video_mode})"
            )
        if sa.visual_desc.strip() != best_b.visual_desc.strip() and not diffs:
            diffs.append("画面描写表述不同")

        shot_diffs.append(
            ShotDiffItem(
                time_range=f"{sa.start_s:.2f}s - {sa.end_s:.2f}s",
                shot_a_id=sa.id,
                shot_b_id=best_b.id,
                shot_a_summary=sa.visual_desc,
                shot_b_summary=best_b.visual_desc,
                differences=diffs or ["基本一致"],
            )
        )

    for sb in shots_b:
        if sb.id not in matched_b:
            shot_diffs.append(
                ShotDiffItem(
                    time_range=f"{sb.start_s:.2f}s - {sb.end_s:.2f}s",
                    shot_a_id=None,
                    shot_b_id=sb.id,
                    shot_a_summary="（无对应镜头）",
                    shot_b_summary=sb.visual_desc,
                    differences=["B 版本新增镜头"],
                )
            )

    return DiffReport(
        variant_a=doc_a.variant_id,
        variant_b=doc_b.variant_id,
        metrics_a=metrics_a,
        metrics_b=metrics_b,
        shot_diffs=shot_diffs,
    )
