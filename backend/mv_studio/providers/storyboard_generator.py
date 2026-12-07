"""Storyboard generation workflow orchestrating prompt, knowledge layers, and LLM output."""

import json
from typing import Any

from mv_studio.core.validator import snap_to_nearest_beat
from mv_studio.core.workspace import WorkspaceManager, utc_now_iso
from mv_studio.providers.base import LLMProvider
from mv_studio.schemas import (
    BriefConfig,
    ModeConfig,
    MusicStructure,
    StoryboardDocument,
)


def _format_music_summary(music: MusicStructure) -> dict[str, Any]:
    return {
        "duration_s": music.duration_s,
        "bpm": music.bpm,
        "downbeats": music.downbeats[:180],
        "beats_sample": music.beats[:240],
        "energy_peaks": music.peaks[:40],
        "sections": [sec.model_dump() for sec in music.sections],
        "lyrics": [ln.model_dump() for ln in music.lyrics],
    }


async def generate_storyboard_with_llm(
    workspace: WorkspaceManager,
    llm: LLMProvider,
    slug: str,
    variant_id: str | None = None,
    model: str | None = None,
    snap_beats: bool = True,
) -> StoryboardDocument:
    """Generate a complete StoryboardDocument from music analysis, brief, mode, and 4-layer knowledge."""
    cfg = workspace.get_project(slug)
    music = workspace.load_music_structure(slug)
    if music is None:
        raise ValueError("尚未分析音乐结构，请先运行乐理分析（analyze）。")

    brief: BriefConfig = workspace.load_brief(slug)
    mode: ModeConfig | None = workspace.get_mode(cfg.mode)
    lexicon = workspace.get_lexicon()
    song_guide = workspace.get_song_structure_guide()
    examples = workspace.list_examples(mode_id=cfg.mode, limit=2)
    base_system = workspace.get_storyboard_system_prompt(cfg.mode)

    target_variant = variant_id or workspace.next_variant_id(slug, "qwen4")
    source_model = model or getattr(llm, "default_model", "local-llm")

    schema_example = {
        "schema_version": "1.0",
        "variant_id": target_variant,
        "source_model": source_model,
        "mode": cfg.mode,
        "created_at": utc_now_iso(),
        "notes": "基于乐理结构与导演简报自动生成",
        "shots": [
            {
                "id": "shot_001",
                "index": 1,
                "section_id": music.sections[0].id if music.sections else "sec_1",
                "start_s": 0.0,
                "end_s": 4.0,
                "lyric": "（对应歌词或氛围）",
                "visual_desc": "全景，具体人物/场景/光影/动作描写",
                "shot_size": "wide",
                "camera_move": "slow_push_in",
                "energy": 0.3,
                "transition_in": {"type": "fade_black", "duration_s": 0.5, "beat_locked": True},
                "transition_out": {"type": "cut", "duration_s": 0.0, "beat_locked": True},
                "keyframe_strategy": {
                    "count": 2,
                    "video_mode": "fl2v",
                    "rationale": "首尾状态或景别有明显变化，采用首尾两帧驱动 FL2VA",
                },
                "keyframes": [
                    {
                        "id": "shot_001_kf_1",
                        "role": "first_frame",
                        "desc": "首帧具体构图与光影描述",
                        "search_queries": ["cinematic wide shot rain neon street"],
                        "use_character_anchor": bool(mode and mode.require_character_anchor),
                    },
                    {
                        "id": "shot_001_kf_2",
                        "role": "last_frame",
                        "desc": "尾帧具体构图与光影变化描述",
                        "search_queries": ["close up portrait rain neon reflection"],
                        "use_character_anchor": bool(mode and mode.require_character_anchor),
                    },
                ],
            }
        ],
    }

    user_parts = [
        f"请为歌曲《{cfg.title}》生成完整 MV 分镜脚本，必须覆盖 0.0s 到 {music.duration_s:.2f}s 全曲，镜头之间连续无大段空缺。",
        f"\n### 当前 MV 模式\n{json.dumps(mode.model_dump() if mode else {'id': cfg.mode}, ensure_ascii=False, indent=2)}",
        f"\n### 导演创作简报\n{json.dumps(brief.model_dump(), ensure_ascii=False, indent=2)}",
        f"\n### 可用视觉词典与禁用抽象词\n{json.dumps(lexicon, ensure_ascii=False, indent=2)}",
        f"\n### 歌曲结构与 MV 画面倾向知识库\n{json.dumps(song_guide.get('sections', {}), ensure_ascii=False, indent=2)}",
        f"\n### 音乐结构与节拍歌词数据\n{json.dumps(_format_music_summary(music), ensure_ascii=False)}",
    ]
    if examples:
        user_parts.append(
            f"\n### 黄金范例参考（请学习其节奏把控与具象化描写）\n{json.dumps(examples, ensure_ascii=False)}"
        )
    user_parts.append(
        f"\n### 目标 JSON 结构示范（请保持相同字段结构，设置 variant_id='{target_variant}'）\n{json.dumps(schema_example, ensure_ascii=False, indent=2)}"
    )

    doc = await llm.complete_json(
        system_prompt=base_system,
        user_prompt="\n".join(user_parts),
        schema=StoryboardDocument,
        model=model,
    )

    doc.variant_id = target_variant
    doc.source_model = source_model
    doc.mode = cfg.mode
    doc.created_at = utc_now_iso()

    # Post-process shot indexing, continuity, and gentle beat snapping
    doc.shots.sort(key=lambda s: s.start_s)
    for idx, shot in enumerate(doc.shots):
        shot.index = idx + 1
        if not shot.id:
            shot.id = f"shot_{idx + 1:03d}"
        if idx == 0:
            shot.start_s = 0.0
        else:
            shot.start_s = doc.shots[idx - 1].end_s
        if idx == len(doc.shots) - 1:
            shot.end_s = music.duration_s
        elif snap_beats and music.beats:
            snapped = snap_to_nearest_beat(shot.end_s, music.beats, max_delta=0.22)
            if snapped > shot.start_s + 0.5:
                shot.end_s = snapped
        for k_idx, kf in enumerate(shot.keyframes):
            if not kf.id:
                kf.id = f"{shot.id}_kf_{k_idx + 1}"

    return doc
