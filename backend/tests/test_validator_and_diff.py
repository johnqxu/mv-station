"""Tests for storyboard validator, beat alignment, diff comparison, and eval logging."""

from mv_studio.core.diff_engine import compare_variants
from mv_studio.core.validator import snap_to_nearest_beat, validate_storyboard
from mv_studio.core.workspace import utc_now_iso
from mv_studio.schemas import (
    EvalLogEntry,
    KeyframeStrategy,
    ModeConfig,
    MusicSection,
    MusicStructure,
    Shot,
    StoryboardDocument,
    TransitionSpec,
)


def _sample_music() -> MusicStructure:
    return MusicStructure(
        audio_path="audio/song.wav",
        duration_s=12.0,
        bpm=120.0,
        beats=[0.5 * i for i in range(25)],
        downbeats=[0.0, 2.0, 4.0, 6.0, 8.0, 10.0],
        sections=[
            MusicSection(id="sec_1", label="intro", start_s=0.0, end_s=4.0, avg_energy=0.2, peak_energy=0.3),
            MusicSection(id="sec_2", label="chorus_1", start_s=4.0, end_s=12.0, avg_energy=0.85, peak_energy=1.0),
        ],
    )


def test_validator_catches_overlap_offbeat_and_abstract_words(tmp_workspace):
    _settings, ws = tmp_workspace
    music = _sample_music()
    mode: ModeConfig = ws.get_mode("visual_impact")
    lexicon = ws.get_lexicon()

    doc = StoryboardDocument(
        variant_id="bad_v1",
        mode="visual_impact",
        created_at=utc_now_iso(),
        shots=[
            Shot(
                id="shot_001",
                index=1,
                section_id="sec_1",
                start_s=0.0,
                end_s=2.25,  # 0.25s away from nearest 2.0/2.5 beat -> off beat
                visual_desc="主角仿佛感受到命运的羁绊",
                transition_out=TransitionSpec(type="cut", beat_locked=True),
                keyframe_strategy=KeyframeStrategy(count=1, video_mode="fl2v"),  # warns count < 2
            ),
            Shot(
                id="shot_002",
                index=2,
                section_id="sec_2",
                start_s=2.0,  # overlaps shot_001
                end_s=12.0,
                visual_desc="霓虹街道高速推进",
            ),
        ],
    )

    report = validate_storyboard(doc, music=music, mode=mode, lexicon=lexicon)
    codes = {i.code for i in report.issues}
    assert not report.valid
    assert "SHOT_OVERLAP" in codes
    assert "OFF_BEAT_CUT" in codes
    assert "FL2V_KEYFRAME_COUNT" in codes
    assert "ABSTRACT_WORDING" in codes
    assert snap_to_nearest_beat(2.12, music.beats) == 2.0


def test_diff_engine_and_eval_log(tmp_workspace, synthetic_song_wav):
    _settings, ws = tmp_workspace
    cfg = ws.create_project(title="Diff Demo", audio_src_path=synthetic_song_wav)
    music = _sample_music()

    doc_a = StoryboardDocument(
        variant_id="frontier_v1",
        source_model="codex",
        mode="story_character",
        created_at=utc_now_iso(),
        shots=[
            Shot(
                id="shot_001",
                index=1,
                section_id="sec_1",
                start_s=0.0,
                end_s=4.0,
                visual_desc="全景雨夜高架桥路灯",
                shot_size="wide",
                camera_move="slow_push_in",
                keyframe_strategy=KeyframeStrategy(count=2, video_mode="fl2v"),
            ),
            Shot(
                id="shot_002",
                index=2,
                section_id="sec_2",
                start_s=4.0,
                end_s=6.0,
                visual_desc="特写霓虹雨滴溅落",
                shot_size="close_up",
                camera_move="fast_push_in",
                keyframe_strategy=KeyframeStrategy(count=2, video_mode="fl2v"),
            ),
        ],
    )

    doc_b = StoryboardDocument(
        variant_id="qwen4_v1",
        source_model="qwen4",
        mode="story_character",
        created_at=utc_now_iso(),
        shots=[
            Shot(
                id="shot_001",
                index=1,
                section_id="sec_1",
                start_s=0.0,
                end_s=6.0,
                visual_desc="中景街头人物行走",
                shot_size="medium",
                camera_move="static",
                keyframe_strategy=KeyframeStrategy(count=1, video_mode="i2v"),
            ),
        ],
    )

    diff = compare_variants(doc_a, doc_b, music=music)
    assert diff.metrics_a.shot_count == 2
    assert diff.metrics_b.shot_count == 1
    assert diff.metrics_a.chorus_avg_duration_s == 2.0
    assert len(diff.shot_diffs) == 2

    entry = EvalLogEntry(
        timestamp=utc_now_iso(),
        variant_a="frontier_v1",
        variant_b="qwen4_v1",
        critique="千问副歌未拆分",
        metrics_snapshot={"frontier_v1": diff.metrics_a, "qwen4_v1": diff.metrics_b},
    )
    ws.append_eval_log(cfg.slug, entry)
    logs = ws.list_eval_logs(cfg.slug)
    assert len(logs) == 1
    assert logs[0].critique == "千问副歌未拆分"
