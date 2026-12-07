"""Tests for workspace initialization, mode seeding, variants, and L0-L3 file resolution."""

from pathlib import Path
import pytest

from mv_studio.core.workspace import utc_now_iso
from mv_studio.schemas import (
    BriefConfig,
    KeyframeItem,
    KeyframeStrategy,
    Shot,
    StoryboardDocument,
    resolve_shot_media_level,
)


def test_workspace_seeds_modes_and_lexicon(tmp_workspace):
    _settings, ws = tmp_workspace
    modes = ws.list_modes()
    mode_ids = {m.id for m in modes}
    assert {"story_character", "visual_impact"}.issubset(mode_ids)

    lex = ws.get_lexicon()
    assert "shot_sizes" in lex
    assert "banned_abstract_words" in lex

    guide = ws.get_song_structure_guide()
    assert set(guide.get("sections", {}).keys()) == {
        "intro",
        "verse",
        "pre_chorus",
        "chorus",
        "interlude",
        "bridge",
        "outro",
    }


def test_project_crud_and_variant_switching(tmp_workspace, synthetic_song_wav: Path):
    _settings, ws = tmp_workspace
    cfg = ws.create_project(
        title="Neon Rain",
        mode="story_character",
        audio_src_path=synthetic_song_wav,
        lyrics_text="[00:01.00]雨滴落在霓虹路灯下\n[00:05.00]她独自走向天桥尽头",
        brief=BriefConfig(theme="雨夜追忆", aspect_ratio="16:9"),
    )
    assert cfg.slug == "neon-rain"
    assert ws.load_brief(cfg.slug).theme == "雨夜追忆"

    shot = Shot(
        id="shot_001",
        index=1,
        section_id="sec_1",
        start_s=0.0,
        end_s=4.0,
        lyric="雨滴落在霓虹路灯下",
        visual_desc="全景，黑风衣女孩站在潮湿街头路灯冷光下仰望天际线",
        shot_size="wide",
        camera_move="slow_push_in",
        keyframe_strategy=KeyframeStrategy(count=2, video_mode="fl2v", rationale="起止角度变化"),
        keyframes=[KeyframeItem(id="shot_001_kf_1", role="first_frame", desc="首帧构图")],
    )

    doc_f = StoryboardDocument(
        variant_id="frontier_v1",
        source_model="codex",
        mode="story_character",
        created_at=utc_now_iso(),
        shots=[shot],
    )
    doc_q = StoryboardDocument(
        variant_id="qwen4_v1",
        source_model="qwen4",
        mode="story_character",
        created_at=utc_now_iso(),
        shots=[shot],
    )

    ws.save_variant(cfg.slug, doc_f, activate=True)
    ws.save_variant(cfg.slug, doc_q, activate=False)
    assert ws.list_variants(cfg.slug) == ["frontier_v1", "qwen4_v1"]
    assert ws.load_active_storyboard(cfg.slug).variant_id == "frontier_v1"

    ws.switch_active_variant(cfg.slug, "qwen4_v1")
    assert ws.load_active_storyboard(cfg.slug).variant_id == "qwen4_v1"


def test_path_traversal_rejected_and_l0_to_l3_resolution(tmp_workspace, synthetic_song_wav: Path):
    _settings, ws = tmp_workspace
    cfg = ws.create_project(title="Tier Test", audio_src_path=synthetic_song_wav)
    pdir = ws.project_dir(cfg.slug)

    with pytest.raises(PermissionError):
        ws.safe_resolve_media(cfg.slug, "../../etc/passwd")

    shot = Shot(
        id="shot_001",
        index=1,
        section_id="sec_1",
        start_s=0.0,
        end_s=3.5,
        visual_desc="全景雨夜街道",
    )

    # L0 by default
    assert resolve_shot_media_level(shot, pdir, cfg.slug).media_level == "L0"

    # Drop convention ref image -> L1
    (pdir / "refs" / "shot_001_ref.jpg").write_bytes(b"fake-jpg")
    res_l1 = resolve_shot_media_level(shot, pdir, cfg.slug)
    assert res_l1.media_level == "L1"
    assert res_l1.preview_ref_url == f"/api/projects/{cfg.slug}/media/refs/shot_001_ref.jpg"

    # Drop convention keyframe -> L2
    (pdir / "keyframes" / "shot_001_kf1.png").write_bytes(b"fake-png")
    res_l2 = resolve_shot_media_level(shot, pdir, cfg.slug)
    assert res_l2.media_level == "L2"
    assert len(res_l2.preview_keyframe_urls) == 1

    # Drop convention video -> L3
    (pdir / "videos" / "shot_001.mp4").write_bytes(b"fake-mp4")
    res_l3 = resolve_shot_media_level(shot, pdir, cfg.slug)
    assert res_l3.media_level == "L3"
    assert res_l3.preview_video_url == f"/api/projects/{cfg.slug}/media/videos/shot_001.mp4"
