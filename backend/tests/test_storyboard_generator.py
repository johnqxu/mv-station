"""Tests for chunked storyboard generation, tolerant schemas, length recovery, and stitching."""

import asyncio
import json
from typing import Any

from mv_studio.providers.llm_openai import OpenAICompatibleLLMProvider
from mv_studio.providers.storyboard_generator import (
    _group_sections_into_chunks,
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
