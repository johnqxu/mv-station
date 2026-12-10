"""Tests for Qwen4 semantic section refinement and deterministic timeline guardrails."""

import asyncio
from pathlib import Path
from typing import Any

from mv_studio.core.workspace import WorkspaceManager
from mv_studio.providers.section_refiner import refine_sections_with_llm
from mv_studio.schemas import (
    EnergyPoint,
    LyricLine,
    MusicSection,
    MusicStructure,
    RefinedSectionsPlan,
)


class FakeSectionLLM:
    def __init__(self, raw_payload: dict[str, Any], default_model: str = "fake-qwen4") -> None:
        self.raw_payload = raw_payload
        self.default_model = default_model
        self.last_kwargs: dict[str, Any] = {}

    async def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        schema,
        images=None,
        model=None,
        **kwargs,
    ):
        assert "duration_s" in user_prompt
        self.last_kwargs = kwargs
        return schema.model_validate(self.raw_payload)


def _seed_project_with_music(
    ws: WorkspaceManager,
    slug: str = "refine-test",
    duration_s: float = 60.0,
    silence_tail_from: float | None = None,
) -> MusicStructure:
    ws.create_project(title="Refine Test", slug=slug, mode="story_character")
    curve: list[EnergyPoint] = []
    t = 0.0
    while t <= duration_s + 1e-6:
        if silence_tail_from is not None and t >= silence_tail_from:
            rms = 0.01
        elif t < 10.0:
            rms = 0.25
        elif t < 24.0:
            rms = 0.45
        elif t < 38.0:
            rms = 0.85
        elif t < 42.0:
            rms = 0.35
        else:
            rms = 0.88
        curve.append(EnergyPoint(t=round(t, 2), rms=rms))
        t += 0.25

    music = MusicStructure(
        audio_path="audio/song.wav",
        duration_s=duration_s,
        bpm=120.0,
        downbeats=[0.0, 2.0, 4.0, 10.0, 24.0, 38.0, 42.0],
        energy_curve=curve,
        lyrics_alignment_source="lrc",
        lyrics=[
            LyricLine(start_s=10.0, end_s=17.0, text="第一句主歌歌词"),
            LyricLine(start_s=17.0, end_s=24.0, text="情绪逐渐爬坡"),
            LyricLine(start_s=24.0, end_s=38.0, text="高燃副歌第一轮"),
            LyricLine(start_s=42.0, end_s=58.0, text="高燃副歌第二轮"),
        ],
        sections=[
            MusicSection(id="sec_1", label="intro", start_s=0.0, end_s=10.0, avg_energy=0.25, peak_energy=0.25),
            MusicSection(id="sec_2", label="verse_1", start_s=10.0, end_s=60.0, avg_energy=0.65, peak_energy=0.88),
        ],
    )
    ws.save_music_structure(slug, music)
    return music


def test_refine_sections_normalization_snapping_energy_and_rollback(tmp_workspace):
    _settings, ws = tmp_workspace
    _seed_project_with_music(ws, slug="song-norm", duration_s=60.0)

    # Deliberately mix Chinese/numbered aliases, slightly offset boundary (10.3s vs 10.0s LRC),
    # a 0.8s degenerate micro-slice, and a gap between 38.0 and 38.5.
    fake_llm = FakeSectionLLM(
        {
            "summary": "补全导歌、双副歌与短过门间奏。",
            "sections": [
                {"role": "序曲", "start_s": 0.0, "end_s": 10.3, "reason": "纯器乐前奏"},
                {"role": "verse_1", "start_s": 10.3, "end_s": 17.0, "reason": "叙事开篇"},
                {"role": "预副歌", "start_s": 17.0, "end_s": 24.1, "reason": "爬坡蓄力"},
                {"role": "Chorus_1", "start_s": 24.1, "end_s": 38.0, "reason": "首轮高潮"},
                {"role": "verse", "start_s": 38.0, "end_s": 38.8, "reason": "碎片应被合并"},
                {"role": "间奏", "start_s": 38.8, "end_s": 42.2, "reason": "3.4秒短过门"},
                {"role": "副歌", "start_s": 42.2, "end_s": 61.5, "reason": "终极合唱"},
            ],
        }
    )

    music, history, summary, reasons, used_model = asyncio.run(
        refine_sections_with_llm(ws, fake_llm, "song-norm")
    )

    assert used_model == "fake-qwen4"
    assert "补全导歌" in summary
    labels = [s.label for s in music.sections]
    assert labels == ["intro", "verse_1", "pre_chorus_1", "chorus_1", "interlude_1", "chorus_2"]

    # Boundary snapping & strict contiguous closure
    assert music.sections[0].start_s == 0.0
    assert music.sections[1].start_s == 10.0  # snapped from 10.3 -> exact 10.0 LRC
    assert music.sections[2].start_s == 17.0
    assert music.sections[3].start_s == 24.0  # snapped from 24.1 -> exact 24.0 LRC
    assert music.sections[5].start_s == 42.0  # snapped from 42.2 -> exact 42.0 LRC
    assert music.sections[-1].end_s == 60.0
    for i in range(1, len(music.sections)):
        assert music.sections[i].start_s == music.sections[i - 1].end_s

    # Energy must be computed from curve, not LLM defaults
    assert 0.24 <= music.sections[0].avg_energy <= 0.26
    assert music.sections[3].avg_energy >= 0.80

    # Snapshot history preserves pre-existing DSP state as v1 and records v2 llm_refine
    assert [s.version_id for s in history.snapshots] == ["v1", "v2"]
    assert history.snapshots[1].source == "llm_refine"
    assert history.active_version_id == "v2"
    assert len(reasons) == len(music.sections)

    rolled_music, rolled_hist = ws.rollback_sections("song-norm")
    assert rolled_hist.active_version_id == "v1"
    assert [s.label for s in rolled_music.sections] == ["intro", "verse_1"]


def test_refine_sections_suppresses_silent_fake_outro(tmp_workspace):
    _settings, ws = tmp_workspace
    _seed_project_with_music(ws, slug="silent-tail", duration_s=60.0, silence_tail_from=52.0)

    fake_llm = FakeSectionLLM(
        {
            "summary": "尝试识别结尾。",
            "sections": [
                {"role": "intro", "start_s": 0.0, "end_s": 10.0, "reason": "前奏"},
                {"role": "verse", "start_s": 10.0, "end_s": 24.0, "reason": "主歌"},
                {"role": "chorus", "start_s": 24.0, "end_s": 52.0, "reason": "副歌"},
                {"role": "outro", "start_s": 52.0, "end_s": 60.0, "reason": "误标静音尾白"},
            ],
        }
    )

    music, _history, _summary, reasons, _used_model = asyncio.run(
        refine_sections_with_llm(ws, fake_llm, "silent-tail")
    )

    assert [s.label for s in music.sections] == ["intro", "verse_1", "chorus_1"]
    assert music.sections[-1].end_s == 60.0
    assert len(reasons) == 3


def test_detect_lrc_instrumental_gaps_finds_mid_song_turnaround_and_skips_last_line(tmp_workspace):
    from mv_studio.providers.section_refiner import _detect_lrc_instrumental_gaps

    _settings, ws = tmp_workspace
    ws.create_project(title="Gap Detect", slug="gap-detect", mode="story_character")
    curve = [EnergyPoint(t=round(i * 0.25, 2), rms=0.65) for i in range(441)]  # 0..110s
    music = MusicStructure(
        audio_path="audio/song.wav",
        duration_s=110.0,
        bpm=118.0,
        downbeats=[49.25, 51.316, 53.383, 55.449],
        energy_curve=curve,
        lyrics_alignment_source="lrc",
        lyrics=[
            LyricLine(start_s=17.6, end_s=21.8, text="主歌第一句"),
            LyricLine(start_s=21.8, end_s=26.0, text="主歌第二句"),
            LyricLine(start_s=43.0, end_s=47.1, text="副歌倒数第二句"),
            LyricLine(start_s=47.1, end_s=55.3, text="为祖国 决胜疆场"),
            LyricLine(start_s=55.3, end_s=59.5, text="第二段开唱"),
            LyricLine(start_s=95.0, end_s=110.0, text="终曲末句"),
        ],
        sections=[
            MusicSection(id="sec_1", label="intro", start_s=0.0, end_s=17.6, avg_energy=0.65, peak_energy=0.65),
            MusicSection(id="sec_2", label="chorus_1", start_s=17.6, end_s=110.0, avg_energy=0.65, peak_energy=0.65),
        ],
    )
    ws.save_music_structure("gap-detect", music)

    gaps = _detect_lrc_instrumental_gaps(music)
    assert len(gaps) == 1
    assert gaps[0]["after_lyric"] == "为祖国 决胜疆场"
    assert gaps[0]["start_s"] == 51.316
    assert gaps[0]["end_s"] == 55.3
    assert gaps[0]["duration_s"] >= 3.5

    class _PromptCaptureLLM:
        default_model = "fake-capture"
        captured_prompt = ""

        async def complete_json(self, system_prompt, user_prompt, schema, images=None, model=None, **kwargs):
            self.captured_prompt = user_prompt
            self.last_kwargs = kwargs
            return schema.model_validate(
                {
                    "summary": "保留中段过门。",
                    "sections": [
                        {"role": "intro", "start_s": 0.0, "end_s": 17.6, "reason": "前奏"},
                        {"role": "verse", "start_s": 17.6, "end_s": 43.0, "reason": "主歌"},
                        {"role": "chorus", "start_s": 43.0, "end_s": 51.316, "reason": "副歌"},
                        {"role": "interlude", "start_s": 51.316, "end_s": 55.3, "reason": "过门"},
                        {"role": "verse", "start_s": 55.3, "end_s": 110.0, "reason": "第二段"},
                    ],
                }
            )

    llm = _PromptCaptureLLM()
    refined_music, _, _, _, _ = asyncio.run(refine_sections_with_llm(ws, llm, "gap-detect"))
    assert "detected_instrumental_gaps" in llm.captured_prompt
    assert '"estimated_vocal_end_s": 51.316' in llm.captured_prompt
    assert llm.last_kwargs.get("temperature") == 0.0
    assert llm.last_kwargs.get("seed") == 42
    assert llm.last_kwargs.get("enable_thinking") is True
    assert llm.last_kwargs.get("reasoning_effort") == "medium"
    assert [s.label for s in refined_music.sections] == ["intro", "verse_1", "chorus_1", "interlude_1", "verse_2"]


def test_refine_sections_uses_dsp_baseline_preventing_snowball_drift(tmp_workspace):
    import json as _json

    _settings, ws = tmp_workspace
    music = _seed_project_with_music(ws, slug="no-drift", duration_s=60.0)
    # Seed explicit auto_analyze snapshot as v1 baseline (intro + chorus_1)
    dsp_baseline = [
        MusicSection(id="sec_1", label="intro", start_s=0.0, end_s=10.0, avg_energy=0.25, peak_energy=0.25),
        MusicSection(id="sec_2", label="chorus_1", start_s=10.0, end_s=60.0, avg_energy=0.65, peak_energy=0.88),
    ]
    ws.record_section_snapshot("no-drift", dsp_baseline, source="auto_analyze", note="DSP基准")
    music.sections = dsp_baseline
    ws.save_music_structure("no-drift", music)

    captured_drafts: list[list[dict[str, Any]]] = []

    class _DraftRecorderLLM:
        default_model = "fake-drift-check"

        async def complete_json(self, system_prompt, user_prompt, schema, images=None, model=None, **kwargs):
            marker = "### 音乐数据、带时间戳歌词与 DSP 初版乐段\n"
            tail = "### 输出 JSON 结构示范"
            raw_json = user_prompt.split(marker, 1)[1].split(tail, 1)[0].strip()
            ctx = _json.loads(raw_json)
            captured_drafts.append(ctx["dsp_draft_sections"])
            return schema.model_validate(
                {
                    "summary": "每次都应基于最初DSP快照。",
                    "sections": [
                        {"role": "intro", "start_s": 0.0, "end_s": 10.0, "reason": "前奏"},
                        {"role": "verse", "start_s": 10.0, "end_s": 24.0, "reason": "主歌"},
                        {"role": "chorus", "start_s": 24.0, "end_s": 60.0, "reason": "副歌"},
                    ],
                }
            )

    llm = _DraftRecorderLLM()
    asyncio.run(refine_sections_with_llm(ws, llm, "no-drift"))
    asyncio.run(refine_sections_with_llm(ws, llm, "no-drift"))

    assert len(captured_drafts) == 2
    assert [s["label"] for s in captured_drafts[0]] == ["intro", "chorus_1"]
    assert [s["label"] for s in captured_drafts[1]] == ["intro", "chorus_1"]


def test_analyze_lyric_repetition_detects_full_cycle_and_triple_chorus(tmp_workspace):
    from mv_studio.providers.section_refiner import _analyze_lyric_repetition

    # 1. Symmetrical 16-line 2-cycle march (like 人民海军向前进 with slight final word change)
    half_lines = [
        "红旗飞舞随风扬",
        "我们的歌声多嘹亮",
        "人民海军向前进",
        "保卫祖国海洋信心强",
        "爱护军舰像爱护自己的眼睛一样",
        "保卫和平保海疆",
        "我们有毛主席英明领导",
        "谁敢来侵犯就让它灭亡",
    ]
    cycle_lyrics = []
    t = 9.71
    for rep in range(2):
        for idx, txt in enumerate(half_lines):
            actual = "保卫和平保海防" if (rep == 1 and idx == 5) else txt
            cycle_lyrics.append(LyricLine(start_s=round(t, 2), end_s=round(t + 4.3, 2), text=actual))
            t += 4.3

    cycle_music = MusicStructure(
        audio_path="audio/navy.mp3",
        duration_s=80.0,
        bpm=112.0,
        lyrics_alignment_source="lrc",
        lyrics=cycle_lyrics,
    )
    rep_cycle = _analyze_lyric_repetition(cycle_music)
    assert rep_cycle["is_full_cycle_repeat"] is True
    assert rep_cycle["cycle_length_lines"] == 8
    assert len(rep_cycle["block_groups"]) == 2
    assert all(g["occurrences"] == 2 for g in rep_cycle["block_groups"])

    # 2. Asymmetric 20-line march (2 verses + 3 choruses like 强军战歌)
    v_block = ["听吧 新征程号角吹响", "强军目标 召唤在前方", "国要强 我们就要担当", "战旗上写满铁血荣光"]
    c_block = ["将士们 听党指挥", "能打胜仗 作风优良", "不惧强敌 敢较量", "为祖国 决胜疆场"]
    march_texts = v_block + c_block + v_block + c_block + c_block
    march_lyrics = [
        LyricLine(start_s=17.6 + i * 4.2, end_s=17.6 + (i + 1) * 4.2, text=txt)
        for i, txt in enumerate(march_texts)
    ]
    march_music = MusicStructure(
        audio_path="audio/army.mp3",
        duration_s=114.0,
        bpm=117.5,
        lyrics_alignment_source="lrc",
        lyrics=march_lyrics,
    )
    rep_march = _analyze_lyric_repetition(march_music)
    assert rep_march["is_full_cycle_repeat"] is False
    occ_counts = sorted(g["occurrences"] for g in rep_march["block_groups"])
    assert occ_counts == [2, 3]


def test_sanitize_aligns_interlude_start_after_lrc_sung_tail():
    from mv_studio.providers.section_refiner import _sanitize_refined_sections

    lyrics = [
        LyricLine(start_s=70.93, end_s=74.14, text="副歌第一句"),
        LyricLine(start_s=74.14, end_s=78.32, text="副歌第二句"),
        LyricLine(start_s=78.32, end_s=84.56, text="副歌第三句"),
        LyricLine(start_s=84.56, end_s=92.43, text="副歌第四句"),
        LyricLine(start_s=92.43, end_s=128.21, text="副歌末句拖音后进入长间奏"),
        LyricLine(start_s=128.21, end_s=135.30, text="下一段主歌"),
    ]
    music = MusicStructure(
        audio_path="audio/song.m4a",
        duration_s=156.36,
        bpm=120.0,
        downbeats=[97.388],
        energy_curve=[EnergyPoint(t=round(i * 0.25, 2), rms=0.65) for i in range(626)],
        lyrics_alignment_source="lrc",
        lyrics=lyrics,
    )
    plan = RefinedSectionsPlan.model_validate(
        {
            "summary": "声学边界略早，需校正副歌尾音归属。",
            "sections": [
                {"role": "verse", "start_s": 0.0, "end_s": 70.93, "reason": "主歌"},
                {"role": "chorus", "start_s": 70.93, "end_s": 95.388, "reason": "副歌"},
                {"role": "interlude", "start_s": 95.388, "end_s": 128.21, "reason": "间奏"},
                {"role": "verse", "start_s": 128.21, "end_s": 156.36, "reason": "下一段"},
            ],
        }
    )

    sections, _reasons = _sanitize_refined_sections(plan, music)

    assert sections[1].label == "chorus_1"
    assert sections[1].end_s == 97.388
    assert sections[2].label == "interlude_1"
    assert sections[2].start_s == 97.388
    assert sections[2].end_s == 128.21
