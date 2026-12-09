"""Tests for chunked storyboard generation, tolerant schemas, length recovery, and stitching."""

import asyncio
import json
import os
import time
from typing import Any

from mv_studio.providers.llm_openai import OpenAICompatibleLLMProvider
from mv_studio.providers.storyboard_generator import (
    _group_sections_into_chunks,
    cocreate_storyboard_regen_turn,
    generate_storyboard_with_llm,
)
from mv_studio.schemas import (
    BriefConfig,
    KeyframeItem,
    KeyframeStrategy,
    LyricLine,
    MusicSection,
    MusicStructure,
    Shot,
    StoryboardChunkOutput,
    StoryboardDocument,
    TransitionSpec,
)


def test_storyboard_schema_tolerates_aliases_strings_and_clamping():
    shot = Shot.model_validate(
        {
            "section_id": None,
            "start_s": 0.0,
            "end_s": 4.0,
            "lyric": None,
            "description": "全景深蓝军港破晓雾气与甲板倒影",
            "energy": 1.8,
            "transition_in": "hard_cut",
            "transition_out": {"type": "whip_pan", "duration_s": None},
            "keyframe_strategy": {"count": 9, "video_mode": "FL2VA", "rationale": None},
            "keyframes": [
                {
                    "role": "start_frame",
                    "desc": "清晨军港甲板冷蓝水膜",
                    "search_queries": "warship deck misty dawn",
                },
                {
                    "role": "closing",
                    "desc": "镜头推进到舰艏锚链特写",
                    "search_queries": ["steel ship bow ocean"],
                },
            ],
        }
    )

    assert shot.visual_desc == "全景深蓝军港破晓雾气与甲板倒影"
    assert shot.lyric == ""
    assert shot.section_id == ""
    assert shot.energy == 1.0
    assert shot.transition_in.type == "cut"
    assert shot.transition_out.type == "whip_blur"
    assert shot.transition_out.duration_s == 0.0
    assert shot.keyframe_strategy.count == 4
    assert shot.keyframe_strategy.video_mode == "fl2v"
    assert shot.keyframes[0].role == "first_frame"
    assert shot.keyframes[0].search_queries == ["warship deck misty dawn"]
    assert shot.keyframes[1].role == "last_frame"

    doc = StoryboardDocument.model_validate({"shots": [shot.model_dump()]})
    assert len(doc.shots) == 1
    assert isinstance(TransitionSpec(type="dissolve"), TransitionSpec)
    assert KeyframeItem(role="middle", desc="x").role == "mid_frame"
    assert KeyframeStrategy(count=0, video_mode="single").model_dump() == {
        "count": 1,
        "video_mode": "i2v",
        "rationale": "",
    }


def test_group_sections_into_chunks_scales_with_song_length():
    m24 = MusicStructure(
        audio_path="a.wav",
        duration_s=24.0,
        bpm=120.0,
        sections=[
            MusicSection(id="sec_1", label="intro", start_s=0.0, end_s=8.0, avg_energy=0.3, peak_energy=0.4),
            MusicSection(id="sec_2", label="chorus_1", start_s=8.0, end_s=24.0, avg_energy=0.8, peak_energy=1.0),
        ],
    )
    assert len(_group_sections_into_chunks(m24, max_chunk_s=45.0)) == 1

    m80 = MusicStructure(
        audio_path="a.wav",
        duration_s=80.0,
        bpm=112.0,
        sections=[
            MusicSection(id="sec_1", label="intro", start_s=0.0, end_s=9.71, avg_energy=0.3, peak_energy=0.5),
            MusicSection(id="sec_2", label="verse_1", start_s=9.71, end_s=26.65, avg_energy=0.55, peak_energy=0.8),
            MusicSection(id="sec_3", label="chorus_1", start_s=26.65, end_s=43.68, avg_energy=0.50, peak_energy=0.9),
            MusicSection(id="sec_4", label="verse_2", start_s=43.68, end_s=60.97, avg_energy=0.57, peak_energy=0.85),
            MusicSection(id="sec_5", label="chorus_2", start_s=60.97, end_s=80.0, avg_energy=0.51, peak_energy=1.0),
        ],
    )
    chunks_80 = _group_sections_into_chunks(m80, max_chunk_s=45.0)
    assert len(chunks_80) == 2
    assert chunks_80[0][0] == 0.0 and chunks_80[0][1] == 43.68
    assert chunks_80[1][0] == 43.68 and chunks_80[1][1] == 80.0

    m114 = MusicStructure(
        audio_path="a.wav",
        duration_s=114.286,
        bpm=117.5,
        sections=[
            MusicSection(id="sec_1", label="intro", start_s=0.0, end_s=17.6, avg_energy=0.5, peak_energy=0.9),
            MusicSection(id="sec_2", label="verse_1", start_s=17.6, end_s=34.7, avg_energy=0.5, peak_energy=0.9),
            MusicSection(id="sec_3", label="chorus_1", start_s=34.7, end_s=51.32, avg_energy=0.64, peak_energy=1.0),
            MusicSection(id="sec_4", label="interlude_1", start_s=51.32, end_s=55.3, avg_energy=0.52, peak_energy=0.9),
            MusicSection(id="sec_5", label="verse_2", start_s=55.3, end_s=71.9, avg_energy=0.47, peak_energy=0.84),
            MusicSection(id="sec_6", label="chorus_2", start_s=71.9, end_s=88.5, avg_energy=0.64, peak_energy=1.0),
            MusicSection(id="sec_7", label="chorus_3", start_s=88.5, end_s=114.286, avg_energy=0.63, peak_energy=1.0),
        ],
    )
    chunks_114 = _group_sections_into_chunks(m114, max_chunk_s=45.0)
    assert len(chunks_114) == 3
    assert chunks_114[0][0] == 0.0 and chunks_114[-1][1] == 114.286


def test_chunked_storyboard_generation_stitches_boundaries_and_context(tmp_workspace):
    _settings, ws = tmp_workspace
    ws.create_project(
        title="Chunk Test",
        slug="chunk-test",
        mode="visual_impact",
        brief=BriefConfig(theme="海军编队破浪", pacing_preference="beat_driven"),
    )
    music = MusicStructure(
        audio_path="audio/song.wav",
        duration_s=80.0,
        bpm=120.0,
        beats=[round(i * 0.5, 2) for i in range(161)],
        downbeats=[round(i * 2.0, 2) for i in range(41)],
        lyrics=[
            LyricLine(start_s=10.0, end_s=20.0, text="红旗飞舞随风扬"),
            LyricLine(start_s=50.0, end_s=70.0, text="人民海军向前进"),
        ],
        sections=[
            MusicSection(id="sec_1", label="intro", start_s=0.0, end_s=10.0, avg_energy=0.3, peak_energy=0.4),
            MusicSection(id="sec_2", label="verse_1", start_s=10.0, end_s=40.0, avg_energy=0.5, peak_energy=0.7),
            MusicSection(id="sec_3", label="chorus_1", start_s=40.0, end_s=80.0, avg_energy=0.85, peak_energy=1.0),
        ],
    )
    ws.save_music_structure("chunk-test", music)

    class _FakeChunkLLM:
        default_model = "fake-chunk-qwen4"
        prompts: list[str] = []

        async def complete_json(self, system_prompt, user_prompt, schema, images=None, model=None, **kwargs):
            self.prompts.append(user_prompt)
            assert schema is StoryboardChunkOutput
            assert kwargs.get("max_tokens", 0) >= 10240
            assert kwargs.get("enable_thinking") is False
            if len(self.prompts) == 1:
                return schema.model_validate(
                    {
                        "notes": "第一段开篇与主歌",
                        "shots": [
                            {
                                "section_id": "intro",  # label instead of sec_1 -> auto resolved!
                                "start_s": 0.0,
                                "end_s": 10.05,
                                "visual_desc": "全景深海清晨钢甲水膜反光缓推",
                                "shot_size": "wide",
                                "camera_move": "slow_push_in",
                                "transition_in": "fade_black",
                                "keyframes": [{"role": "start", "desc": "清晨甲板水膜"}],
                            },
                            {
                                "section_id": "sec_2",
                                "start_s": 10.05,
                                "end_s": 40.0,
                                "lyric": "红旗飞舞随风扬",
                                "visual_desc": "低空贴浪跟拍驱逐舰舰艏劈开白色浪墙",
                                "shot_size": "medium_wide",
                                "camera_move": "tracking_follow",
                                "transition_out": "whip_pan",
                                "keyframe_strategy": {"count": 2, "video_mode": "fl2va"},
                                "keyframes": [
                                    {"role": "first_frame", "desc": "舰艏贴海疾驰"},
                                    {"role": "last_frame", "desc": "浪花炸裂逆光"},
                                ],
                            },
                        ],
                    }
                )
            # Chunk 2 must receive previous chunk's tail shots summary for continuity
            assert "前一段末尾镜头参考" in user_prompt
            return schema.model_validate(
                {
                    "notes": "第二段副歌爆发",
                    "shots": [
                        {
                            "section_id": "",  # missing -> auto resolved by midpoint to sec_3!
                            "start_s": 40.0,
                            "end_s": 80.0,
                            "lyric": "人民海军向前进",
                            "visual_desc": "高空航拍三舰三角编队全速劈开冷蓝海面尾迹",
                            "shot_size": "extreme_wide",
                            "camera_move": "pull_out",
                            "keyframes": [{"role": "first_frame", "desc": "三舰三角编队破浪"}],
                        }
                    ],
                }
            )

    llm = _FakeChunkLLM()
    doc = asyncio.run(generate_storyboard_with_llm(ws, llm, "chunk-test", snap_beats=True))

    assert len(llm.prompts) == 2
    assert len(doc.shots) == 3
    assert doc.shots[0].id == "shot_001" and doc.shots[0].start_s == 0.0
    assert doc.shots[0].section_id == "sec_1"
    assert doc.shots[1].start_s == doc.shots[0].end_s == 10.0  # snapped 10.05 -> beat 10.0
    assert doc.shots[1].transition_out.type == "whip_blur"
    assert doc.shots[1].keyframe_strategy.video_mode == "fl2v"
    assert doc.shots[2].section_id == "sec_3"
    assert doc.shots[2].start_s == doc.shots[1].end_s
    assert doc.shots[2].end_s == 80.0
    assert doc.shots[1].keyframes[0].id == "shot_002_kf_1"


def test_openai_provider_recovers_from_length_truncation_without_reinjecting_broken_json(monkeypatch):
    captured_payloads: list[dict[str, Any]] = []

    class _FakeResp:
        def __init__(self, body: dict[str, Any]) -> None:
            self._body = body

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, Any]:
            return self._body

    class _FakeAsyncClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args) -> None:
            return None

        async def post(self, url, headers=None, json=None):
            captured_payloads.append(json)
            if len(captured_payloads) == 1:
                return _FakeResp(
                    {
                        "choices": [
                            {
                                "finish_reason": "length",
                                "message": {"content": '{"notes": "cut off", "shots": [{"start_s": 0.0'},
                            }
                        ]
                    }
                )
            return _FakeResp(
                {
                    "choices": [
                        {
                            "finish_reason": "stop",
                            "message": {
                                "content": json_lib.dumps(
                                    {
                                        "notes": "compact ok",
                                        "shots": [
                                            {"start_s": 0.0, "end_s": 4.0, "visual_desc": "全景钢甲甲板水膜反光"}
                                        ],
                                    },
                                    ensure_ascii=False,
                                )
                            },
                        }
                    ]
                }
            )

    import mv_studio.providers.llm_openai as llm_mod

    json_lib = json
    monkeypatch.setattr(llm_mod.httpx, "AsyncClient", _FakeAsyncClient)

    provider = OpenAICompatibleLLMProvider(base_url="http://127.0.0.1:8003/v1", default_model="qwen4")
    res = asyncio.run(
        provider.complete_json("sys", "usr", schema=StoryboardChunkOutput, max_tokens=4096)
    )

    assert len(captured_payloads) == 2
    assert captured_payloads[0]["max_tokens"] == 4096
    assert captured_payloads[1]["max_tokens"] >= 12288
    # Truncated assistant JSON must NOT be fed back into messages
    assert all(m.get("role") != "assistant" for m in captured_payloads[1]["messages"])
    assert res.shots[0].visual_desc == "全景钢甲甲板水膜反光"


def test_storyboard_stitching_drops_zero_duration_trailing_shot(tmp_workspace):
    from mv_studio.core.validator import validate_storyboard

    _settings, ws = tmp_workspace
    ws.create_project(
        title="Tail Fix Test",
        slug="tail-fix",
        mode="visual_impact",
        brief=BriefConfig(theme="海洋钢铁", pacing_preference="beat_driven"),
    )
    music = MusicStructure(
        audio_path="audio/song.wav",
        duration_s=20.0,
        bpm=120.0,
        beats=[round(i * 0.5, 2) for i in range(41)],
        downbeats=[round(i * 2.0, 2) for i in range(11)],
        sections=[
            MusicSection(id="sec_1", label="intro", start_s=0.0, end_s=8.0, avg_energy=0.3, peak_energy=0.4),
            MusicSection(id="sec_2", label="chorus_1", start_s=8.0, end_s=20.0, avg_energy=0.85, peak_energy=1.0),
        ],
    )
    ws.save_music_structure("tail-fix", music)

    class _TailOverflowLLM:
        default_model = "fake-tail-qwen4"

        async def complete_json(self, system_prompt, user_prompt, schema, images=None, model=None, **kwargs):
            # Shot 2 already ends at 19.95s, Shot 3 is a 0.05s/overlapping trailing fragment
            return schema.model_validate(
                {
                    "notes": "含溢出尾镜测试",
                    "shots": [
                        {
                            "section_id": "sec_1",
                            "start_s": 0.0,
                            "end_s": 8.0,
                            "visual_desc": "全景冷灰钢甲板雾气弥漫缓慢推进",
                            "shot_size": "wide",
                            "camera_move": "slow_push_in",
                            "keyframes": [{"role": "first_frame", "desc": "甲板冷灰水膜"}],
                        },
                        {
                            "section_id": "sec_2",
                            "start_s": 8.0,
                            "end_s": 19.8,
                            "visual_desc": "航拍三舰编队破浪前行尾迹划开海面",
                            "shot_size": "extreme_wide",
                            "camera_move": "fast_push_in",
                            "keyframes": [{"role": "first_frame", "desc": "三舰三角编队"}],
                        },
                        {
                            "section_id": "sec_2",
                            "start_s": 19.8,
                            "end_s": 20.0,  # < 0.5s sliver after previous shot -> must merge cleanly
                            "visual_desc": "红旗特写定格",
                            "shot_size": "close_up",
                            "camera_move": "static",
                            "keyframes": [{"role": "first_frame", "desc": "红旗定格"}],
                        },
                    ],
                }
            )

    doc = asyncio.run(generate_storyboard_with_llm(ws, _TailOverflowLLM(), "tail-fix"))
    report = validate_storyboard(
        doc,
        music=music,
        mode=ws.get_mode("visual_impact"),
        lexicon=ws.get_lexicon(),
    )
    assert report.valid is True
    assert report.error_count == 0
    assert doc.shots[0].start_s == 0.0
    assert doc.shots[-1].end_s == 20.0
    assert all((s.end_s - s.start_s) >= 0.5 for s in doc.shots)


def test_storyboard_no_protagonist_forces_use_character_anchor_false(tmp_workspace):
    _settings, ws = tmp_workspace
    ws.create_project(
        title="No Protagonist Test",
        slug="no-protag-sb",
        mode="story_character",
        brief=BriefConfig(no_protagonist=True, theme="全舰队奇观", protagonist="旧残留主角描述"),
    )
    music = MusicStructure(
        audio_path="audio/song.wav",
        duration_s=12.0,
        bpm=120.0,
        beats=[round(i * 0.5, 2) for i in range(25)],
        sections=[MusicSection(id="sec_1", label="intro", start_s=0.0, end_s=12.0, avg_energy=0.5, peak_energy=0.8)],
    )
    ws.save_music_structure("no-protag-sb", music)

    captured_prompts: list[str] = []

    class _AnchorLeakLLM:
        default_model = "fake-no-protag-sb"

        async def complete_json(self, system_prompt, user_prompt, schema, images=None, model=None, **kwargs):
            captured_prompts.append(user_prompt)
            return schema.model_validate(
                {
                    "notes": "无主角分镜",
                    "shots": [
                        {
                            "section_id": "sec_1",
                            "start_s": 0.0,
                            "end_s": 12.0,
                            "visual_desc": "大远景钢甲舰队驶出晨雾军港",
                            "keyframes": [
                                {"role": "first_frame", "desc": "军港航拍", "use_character_anchor": True},
                                {"role": "last_frame", "desc": "舰艏破浪", "use_character_anchor": True},
                            ],
                        }
                    ],
                }
            )

    doc = asyncio.run(generate_storyboard_with_llm(ws, _AnchorLeakLLM(), "no-protag-sb"))
    assert "旧残留主角描述" not in captured_prompts[0]
    assert "无主角模式" in captured_prompts[0]
    assert all(not kf.use_character_anchor for s in doc.shots for kf in s.keyframes)


def test_partial_section_regeneration_preserves_untouched_shots_and_assets(tmp_workspace):
    _settings, ws = tmp_workspace
    ws.create_project(
        title="Partial Regen MV",
        slug="partial-regen",
        mode="visual_impact",
        brief=BriefConfig(theme="深海护航编队", visual_style="冷峻航拍与金属特写"),
    )
    music = MusicStructure(
        audio_path="audio/song.wav",
        duration_s=16.0,
        bpm=120.0,
        beats=[round(i * 0.5, 2) for i in range(33)],
        sections=[
            MusicSection(id="sec_1", label="intro", start_s=0.0, end_s=8.0, avg_energy=0.3, peak_energy=0.5),
            MusicSection(id="sec_2", label="chorus_1", start_s=8.0, end_s=16.0, avg_energy=0.85, peak_energy=0.95),
        ],
    )
    ws.save_music_structure("partial-regen", music)

    # Create real asset files on disk so L2/L3 protection counts & references remain intact
    pdir = ws.project_dir("partial-regen")
    (pdir / "keyframes").mkdir(parents=True, exist_ok=True)
    (pdir / "videos").mkdir(parents=True, exist_ok=True)
    (pdir / "keyframes/shot_001_k1.png").write_bytes(b"fake-png")
    (pdir / "videos/shot_001.mp4").write_bytes(b"fake-mp4")

    preserved_shot = Shot.model_validate(
        {
            "id": "shot_001",
            "index": 1,
            "section_id": "sec_1",
            "start_s": 0.0,
            "end_s": 8.0,
            "visual_desc": "保留的第一段清晨军港雷达画面",
            "shot_size": "wide",
            "camera_move": "slow_push_in",
            "keyframes": [
                {
                    "role": "first_frame",
                    "desc": "清晨军港甲板",
                    "selected_keyframe": "keyframes/shot_001_k1.png",
                    "image_confirmed": True,
                }
            ],
            "video": {
                "aligned_mp4": "videos/shot_001.mp4",
                "status": "done",
            },
        }
    )
    old_sec2_shot = Shot.model_validate(
        {
            "id": "shot_002",
            "index": 2,
            "section_id": "sec_2",
            "start_s": 8.0,
            "end_s": 16.0,
            "visual_desc": "旧副歌平淡远景",
        }
    )
    ws.save_variant(
        "partial-regen",
        StoryboardDocument(
            project_slug="partial-regen",
            variant_id="base_v1",
            shots=[preserved_shot, old_sec2_shot],
        ),
        activate=True,
    )

    captured_prompts: list[str] = []

    class _PartialRegenLLM:
        default_model = "fake-partial-regen"

        async def complete_json(self, system_prompt, user_prompt, schema, images=None, model=None, **kwargs):
            captured_prompts.append(user_prompt)
            return schema.model_validate(
                {
                    "notes": "重写副歌段落",
                    "shots": [
                        {
                            "section_id": "sec_2",
                            "start_s": 8.0,
                            "end_s": 12.0,
                            "visual_desc": "极速俯冲航拍驱逐舰编队劈开白浪",
                            "shot_size": "extreme_wide",
                            "camera_move": "fast_push_in",
                            "keyframes": [{"role": "first_frame", "desc": "编队俯冲劈浪"}],
                        },
                        {
                            "section_id": "sec_2",
                            "start_s": 12.0,
                            "end_s": 16.0,
                            "visual_desc": "舰炮仰拍金属炮管逆光快切",
                            "shot_size": "close_up",
                            "camera_move": "tilt_up",
                            "keyframes": [{"role": "first_frame", "desc": "炮管逆光特写"}],
                        },
                    ],
                }
            )

    doc = asyncio.run(
        generate_storyboard_with_llm(
            ws,
            _PartialRegenLLM(),
            "partial-regen",
            director_feedback="副歌节奏拉快并改成高燃俯冲航拍",
            target_section_ids=["sec_2"],
            reference_current_storyboard=True,
        )
    )

    assert len(captured_prompts) == 1
    assert "副歌节奏拉快并改成高燃俯冲航拍" in captured_prompts[0]
    assert "旧副歌平淡远景" in captured_prompts[0]
    assert len(doc.shots) == 3

    # Untouched sec_1 shot keeps its ID, description, keyframe selection/confirmation, and video!
    first = doc.shots[0]
    assert first.id == "shot_001"
    assert first.index == 1
    assert first.visual_desc == "保留的第一段清晨军港雷达画面"
    assert first.keyframes[0].selected_keyframe == "keyframes/shot_001_k1.png"
    assert first.keyframes[0].image_confirmed is True
    assert first.video.aligned_mp4 == "videos/shot_001.mp4"

    # Regenerated sec_2 shots receive non-colliding IDs, sorted timestamps covering 8..16
    assert doc.shots[1].id != "shot_001"
    assert doc.shots[2].id != "shot_001"
    assert doc.shots[1].id != doc.shots[2].id
    assert doc.shots[1].index == 2
    assert doc.shots[2].index == 3
    assert doc.shots[1].start_s == 8.0
    assert doc.shots[2].end_s == 16.0


def test_storyboard_cocreate_turn_empty_patch_rescue_and_persistence(tmp_workspace):
    _settings, ws = tmp_workspace
    ws.create_project(title="CoCreate SB", slug="cocreate-sb", mode="visual_impact")
    music = MusicStructure(
        audio_path="audio/song.wav",
        duration_s=20.0,
        bpm=120.0,
        beats=[round(i * 0.5, 2) for i in range(41)],
        sections=[
            MusicSection(id="sec_1", label="intro", start_s=0.0, end_s=10.0, avg_energy=0.3, peak_energy=0.4),
            MusicSection(id="sec_2", label="chorus_1", start_s=10.0, end_s=20.0, avg_energy=0.85, peak_energy=0.95),
        ],
    )
    ws.save_music_structure("cocreate-sb", music)

    class _RescueCoCreateLLM:
        default_model = "fake-qwen4-sb"

        def __init__(self) -> None:
            self.turn = 0

        async def complete_json(self, system_prompt, user_prompt, schema, images=None, model=None, **kwargs):
            self.turn += 1
            if schema.__name__ == "StoryboardCoCreateLLMOutput":
                if self.turn == 1:
                    # Simulate model replying conversationally with an empty patch -> triggers rescue extractor
                    return schema.model_validate(
                        {
                            "reply": "建议只重做副歌 sec_2，保留前面已做好的前奏；副歌加入俯冲航拍并加快切镜。",
                            "storyboard_patch": {},
                            "quick_replies": ["好，只重做副歌 sec_2"],
                        }
                    )
                return schema.model_validate(
                    {
                        "reply": "已进一步补充夜雨霓虹光影指令，可直接点击右侧确认重生成。",
                        "storyboard_patch": {
                            "director_feedback": "只重做副歌：夜雨甲板霓虹反射 + 俯冲航拍快切",
                            "scope": "sections",
                            "target_section_ids": ["sec_2"],
                            "pacing_note": "踩鼓点 1.8~2.4s 快速切镜",
                        },
                        "quick_replies": [],
                    }
                )
            # Second call in turn 1 is _extract_storyboard_plan_patch_from_reply
            return schema.model_validate(
                {
                    "scope": "sections",
                    "target_section_ids": ["sec_2"],
                    "director_feedback": "保留前奏，副歌加入俯冲航拍并加快切镜",
                    "pacing_note": "副歌快切",
                }
            )

    llm = _RescueCoCreateLLM()
    sess1, msg1, updated1, _model1 = asyncio.run(
        cocreate_storyboard_regen_turn(
            ws,
            llm,
            "cocreate-sb",
            "前奏别动，副歌想更有冲击力",
        )
    )
    assert "sec_2" in sess1.draft_target_section_ids
    assert sess1.draft_scope == "sections"
    assert "俯冲航拍" in sess1.draft_director_feedback
    assert "director_feedback" in updated1
    assert msg1.role == "assistant"

    sess2, _msg2, updated2, _model2 = asyncio.run(
        cocreate_storyboard_regen_turn(
            ws,
            llm,
            "cocreate-sb",
            "加上夜雨霓虹反射质感",
            current_director_feedback=sess1.draft_director_feedback,
            current_scope=sess1.draft_scope,
            current_target_section_ids=sess1.draft_target_section_ids,
        )
    )
    assert "夜雨甲板霓虹反射" in sess2.draft_director_feedback
    assert "director_feedback" in updated2
    history_path = ws.project_dir("cocreate-sb") / "script" / "storyboard_cocreate_history.json"
    assert history_path.is_file()

    cleared = ws.clear_storyboard_cocreate("cocreate-sb")
    assert cleared.messages == []
    assert cleared.draft_scope == "all"
    assert cleared.draft_target_section_ids == []


def test_storyboard_prompt_prioritizes_brief_markdown_and_suppresses_conflicting_defaults(tmp_workspace):
    _settings, ws = tmp_workspace
    ws.create_project(
        title="Material Authority MV",
        slug="material-auth",
        mode="visual_impact",
        brief=BriefConfig(
            no_protagonist=True,
            theme="平时与战时同轴对比蒙太奇",
            visual_style="ARRI大画幅胶片颗粒；材质肌理只写正常使用痕迹，明确不写锈蚀",
            color_palette="主色钢青灰与军绿迷彩；禁止暖黄滤镜统一全片",
            custom_notes="前奏固定机位三脚架不动，严禁使用运动镜头抢戏",
        ),
    )
    music = MusicStructure(
        audio_path="audio/song.wav",
        duration_s=16.0,
        bpm=120.0,
        beats=[round(i * 0.5, 2) for i in range(33)],
        sections=[
            MusicSection(id="sec_1", label="intro", start_s=0.0, end_s=8.0, avg_energy=0.3, peak_energy=0.4),
            MusicSection(id="sec_2", label="chorus_1", start_s=8.0, end_s=16.0, avg_energy=0.85, peak_energy=0.95),
        ],
    )
    ws.save_music_structure("material-auth", music)
    ws.save_variant(
        "material-auth",
        StoryboardDocument(
            project_slug="material-auth",
            variant_id="old_v1",
            shots=[
                Shot.model_validate(
                    {
                        "id": "shot_001",
                        "index": 1,
                        "section_id": "sec_1",
                        "start_s": 0.0,
                        "end_s": 16.0,
                        "visual_desc": "旧分镜：舰体钢青灰盐雾腐蚀斑驳锈迹质感",
                    }
                )
            ],
        ),
        activate=True,
    )

    captured_user_prompts: list[str] = []
    captured_sys_prompts: list[str] = []

    class _CaptureLLM:
        default_model = "fake-capture"

        async def complete_json(self, system_prompt, user_prompt, schema, images=None, model=None, **kwargs):
            captured_sys_prompts.append(system_prompt)
            captured_user_prompts.append(user_prompt)
            return schema.model_validate(
                {
                    "notes": "按最新材质规则重绘",
                    "shots": [
                        {
                            "section_id": "sec_1",
                            "start_s": 0.0,
                            "end_s": 8.0,
                            "visual_desc": "全景，固定机位拍摄哨位手电光束穿透冷蓝晨雾，漆面磨出亮层",
                            "shot_size": "wide",
                            "camera_move": "static",
                            "keyframes": [{"role": "first_frame", "desc": "冷蓝晨雾中哨位亮层细节"}],
                        },
                        {
                            "section_id": "sec_2",
                            "start_s": 8.0,
                            "end_s": 16.0,
                            "visual_desc": "特写，炮口内壁烧灼发暗与握把漆面磨亮交替呈现硬光高反差",
                            "shot_size": "close_up",
                            "camera_move": "fast_push_in",
                            "keyframes": [{"role": "first_frame", "desc": "炮口烧灼纹理微距"}],
                        },
                    ],
                }
            )

    # 1. With reference_current_storyboard=False: old shots omitted entirely
    asyncio.run(
        generate_storyboard_with_llm(
            ws,
            _CaptureLLM(),
            "material-auth",
            reference_current_storyboard=False,
        )
    )
    p1 = captured_user_prompts[-1]
    assert "### 导演创作简报" in p1
    assert p1.index("### 导演创作简报") < p1.index("### 当前 MV 模式")
    assert "材质肌理只写正常使用痕迹，明确不写锈蚀" in p1
    assert "禁止暖黄滤镜统一全片" in p1
    assert "前奏固定机位三脚架不动" in p1
    assert "湿润霓虹冷暖对撞" not in p1
    assert "旧分镜：舰体钢青灰盐雾腐蚀斑驳锈迹质感" not in p1
    assert "以「导演创作简报」为最高创作权威" in captured_sys_prompts[-1]

    # 2. With reference_current_storyboard=True: conflict rewrite warning is included
    asyncio.run(
        generate_storyboard_with_llm(
            ws,
            _CaptureLLM(),
            "material-auth",
            reference_current_storyboard=True,
        )
    )
    p2 = captured_user_prompts[-1]
    assert "旧分镜：舰体钢青灰盐雾腐蚀斑驳锈迹质感" in p2
    assert "严禁照抄，必须按最新简报彻底重写" in p2


def test_storyboard_cocreate_sees_latest_brief_and_flags_stale_session(tmp_workspace):
    _settings, ws = tmp_workspace
    ws.create_project(
        title="Freshness Test",
        slug="fresh-sb",
        mode="visual_impact",
        brief=BriefConfig(
            no_protagonist=True,
            visual_style="ARRI胶片质感，只写正常使用痕迹，禁写锈蚀",
            color_palette="钢青灰与冷蓝探照灯体积光",
            custom_notes="前奏固定机位禁止推拉",
        ),
    )
    music = MusicStructure(
        audio_path="audio/song.wav",
        duration_s=12.0,
        bpm=120.0,
        beats=[round(i * 0.5, 2) for i in range(25)],
        sections=[MusicSection(id="sec_1", label="intro", start_s=0.0, end_s=12.0, avg_energy=0.3, peak_energy=0.4)],
    )
    ws.save_music_structure("fresh-sb", music)
    ws.save_variant(
        "fresh-sb",
        StoryboardDocument(
            project_slug="fresh-sb",
            variant_id="v1",
            shots=[
                Shot.model_validate(
                    {
                        "id": "shot_001",
                        "index": 1,
                        "section_id": "sec_1",
                        "start_s": 0.0,
                        "end_s": 12.0,
                        "visual_desc": "全景，舰体盐雾腐蚀斑驳纹理",
                    }
                )
            ],
        ),
        activate=True,
    )

    pdir = ws.project_dir("fresh-sb")
    now = time.time()
    # Set storyboard & session back by 120s, brief.yaml to current time
    os.utime(pdir / "script" / "active.json", (now - 120, now - 120))
    os.utime(pdir / "brief.yaml", (now, now))

    captured_sys: list[str] = []

    class _CoCreateCaptureLLM:
        default_model = "fake-qwen4-ctx"

        async def complete_json(self, system_prompt, user_prompt, schema, images=None, model=None, **kwargs):
            captured_sys.append(system_prompt)
            return schema.model_validate(
                {
                    "reply": "已对比最新简报，建议去除旧版盐雾腐蚀写法。",
                    "plan_patch": {
                        "director_feedback": "按最新简报去掉盐雾腐蚀描写并改为漆面磨亮使用痕迹",
                        "scope": "all",
                    },
                    "quick_replies": ["按此方案重跑整首"],
                }
            )

    pre_sess = ws.load_storyboard_cocreate("fresh-sb")
    assert pre_sess.brief_newer_than_storyboard is True
    assert pre_sess.brief_newer_than_session is False  # no session file yet

    sess, _msg, _updated, _model = asyncio.run(
        cocreate_storyboard_regen_turn(
            ws,
            _CoCreateCaptureLLM(),
            "fresh-sb",
            "为什么旧分镜还是有腐蚀写法？",
        )
    )
    assert "ARRI胶片质感，只写正常使用痕迹，禁写锈蚀" in captured_sys[0]
    assert "钢青灰与冷蓝探照灯体积光" in captured_sys[0]
    assert "前奏固定机位禁止推拉" in captured_sys[0]
    assert '"brief_newer_than_storyboard": true' in captured_sys[0]
    assert sess.brief_newer_than_session is False

    # Now simulate user editing brief.yaml AFTER the co-create session was saved
    os.utime(pdir / "brief.yaml", (now + 300, now + 300))
    stale_sess = ws.load_storyboard_cocreate("fresh-sb")
    assert stale_sess.brief_newer_than_session is True
    assert stale_sess.brief_newer_than_storyboard is True
