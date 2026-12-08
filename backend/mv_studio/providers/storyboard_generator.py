"""Storyboard generation workflow orchestrating prompt, knowledge layers, chunking, and LLM output."""

import json
from typing import Any

from mv_studio.core.validator import snap_to_nearest_beat
from mv_studio.core.workspace import WorkspaceManager, utc_now_iso
from mv_studio.providers.base import LLMProvider
from mv_studio.schemas import (
    BriefConfig,
    ModeConfig,
    MusicSection,
    MusicStructure,
    Shot,
    StoryboardChunkOutput,
    StoryboardDocument,
)


def _group_sections_into_chunks(
    music: MusicStructure,
    max_chunk_s: float = 45.0,
) -> list[tuple[float, float, list[MusicSection]]]:
    """Group contiguous song sections into windows <= max_chunk_s to prevent output token truncation."""
    duration_s = round(music.duration_s, 3)
    if duration_s <= 0:
        return [(0.0, 0.0, list(music.sections))]

    if not music.sections:
        chunks: list[tuple[float, float, list[MusicSection]]] = []
        t = 0.0
        while t < duration_s - 0.5:
            hi = round(min(duration_s, t + max_chunk_s), 3)
            if duration_s - hi < 6.0:
                hi = duration_s
            chunks.append((round(t, 3), hi, []))
            t = hi
        return chunks or [(0.0, duration_s, [])]

    chunks = []
    cur_secs: list[MusicSection] = []
    cur_start = round(music.sections[0].start_s, 3)

    for sec in music.sections:
        if not cur_secs:
            cur_secs = [sec]
            cur_start = round(sec.start_s, 3)
            continue
        projected_span = sec.end_s - cur_start
        if projected_span <= max_chunk_s:
            cur_secs.append(sec)
        else:
            chunks.append((cur_start, round(cur_secs[-1].end_s, 3), cur_secs))
            cur_secs = [sec]
            cur_start = round(sec.start_s, 3)

    if cur_secs:
        chunks.append((cur_start, round(cur_secs[-1].end_s, 3), cur_secs))

    # Guarantee exact boundary span across [0.0, duration_s]
    chunks[0] = (0.0, chunks[0][1], chunks[0][2])
    chunks[-1] = (chunks[-1][0], duration_s, chunks[-1][2])
    return chunks


def _format_chunk_music_summary(
    music: MusicStructure,
    start_s: float,
    end_s: float,
    chunk_sections: list[MusicSection],
) -> dict[str, Any]:
    pad = 0.5
    return {
        "window_start_s": start_s,
        "window_end_s": end_s,
        "window_duration_s": round(end_s - start_s, 3),
        "total_duration_s": round(music.duration_s, 3),
        "bpm": music.bpm,
        "downbeats": [db for db in music.downbeats if (start_s - pad) <= db <= (end_s + pad)],
        "beats": [b for b in music.beats if (start_s - pad) <= b <= (end_s + pad)],
        "energy_peaks": [pk for pk in music.peaks if start_s <= pk <= end_s],
        "sections": [sec.model_dump() for sec in chunk_sections],
        "lyrics": [
            ln.model_dump()
            for ln in music.lyrics
            if ln.end_s >= (start_s - 0.2) and ln.start_s <= (end_s + 0.2)
        ],
    }


def _relevant_song_guide(
    song_guide: dict[str, Any],
    chunk_sections: list[MusicSection],
) -> dict[str, Any]:
    all_sections = song_guide.get("sections", {}) or {}
    if not chunk_sections:
        return all_sections
    needed_roles: set[str] = set()
    for sec in chunk_sections:
        for role in ("pre_chorus", "chorus", "verse", "interlude", "intro", "bridge", "outro"):
            if sec.label == role or sec.label.startswith(f"{role}_"):
                needed_roles.add(role)
                break
    filtered = {k: v for k, v in all_sections.items() if k in needed_roles}
    return filtered or all_sections


def _resolve_section_id(shot: Shot, sections: list[MusicSection]) -> str:
    if not sections:
        return shot.section_id or "sec_1"
    valid_ids = {sec.id for sec in sections}
    if shot.section_id in valid_ids:
        return shot.section_id
    # Match label if LLM put 'chorus_1' instead of 'sec_3'
    for sec in sections:
        if shot.section_id and (shot.section_id == sec.label or shot.section_id.startswith(f"{sec.label}_")):
            return sec.id
    mid = (shot.start_s + shot.end_s) * 0.5
    for idx, sec in enumerate(sections):
        is_last = idx == len(sections) - 1
        if sec.start_s <= mid <= sec.end_s if is_last else sec.start_s <= mid < sec.end_s:
            return sec.id
    return sections[-1].id if mid >= sections[-1].end_s else sections[0].id


async def generate_storyboard_with_llm(
    workspace: WorkspaceManager,
    llm: LLMProvider,
    slug: str,
    variant_id: str | None = None,
    model: str | None = None,
    snap_beats: bool = True,
) -> StoryboardDocument:
    """Generate a complete StoryboardDocument in section chunks to avoid token truncation."""
    cfg = workspace.get_project(slug)
    music = workspace.load_music_structure(slug)
    if music is None:
        raise ValueError("尚未分析音乐结构，请先运行乐理分析（analyze）。")

    brief: BriefConfig = workspace.load_brief(slug)
    mode: ModeConfig | None = workspace.get_mode(cfg.mode)
    lexicon = workspace.get_lexicon()
    compact_lexicon = {
        "lighting_styles": lexicon.get("lighting_styles", []),
        "banned_abstract_words": lexicon.get("banned_abstract_words", []),
    }
    song_guide = workspace.get_song_structure_guide()
    examples = workspace.list_examples(mode_id=cfg.mode, limit=1)
    base_system = workspace.get_storyboard_system_prompt(cfg.mode)

    target_variant = variant_id or workspace.next_variant_id(slug, "qwen4")
    source_model = model or getattr(llm, "default_model", "local-llm")

    chunks = _group_sections_into_chunks(music, max_chunk_s=45.0)
    total_chunks = len(chunks)
    all_shots: list[Shot] = []
    chunk_notes: list[str] = []

    require_anchor = not brief.no_protagonist
    brief_prompt_data: dict[str, Any] = brief.model_dump()
    if brief.no_protagonist:
        brief_prompt_data.pop("protagonist", None)
        brief_prompt_data["character_mode"] = (
            "无主角模式：无需限定单一主角一致性，所有关键帧 use_character_anchor 必须为 false；"
            "画面聚焦场景奇观、群像局部、装备材质与光影运动。"
        )

    for c_idx, (c_start, c_end, c_sections) in enumerate(chunks):
        first_sec_id = c_sections[0].id if c_sections else "sec_1"
        chunk_example = {
            "notes": f"第 {c_idx + 1}/{total_chunks} 段分镜规划简述",
            "shots": [
                {
                    "section_id": first_sec_id,
                    "start_s": c_start,
                    "end_s": round(min(c_end, c_start + 3.5), 3),
                    "lyric": "对应歌词或氛围",
                    "visual_desc": "全景，具体主体、材质、环境光影与摄影机运动描述（45-90字）",
                    "shot_size": "wide",
                    "camera_move": "slow_push_in",
                    "energy": 0.65,
                    "transition_in": {"type": "fade_black" if c_idx == 0 else "cut", "duration_s": 0.4 if c_idx == 0 else 0.0, "beat_locked": True},
                    "transition_out": {"type": "cut", "duration_s": 0.0, "beat_locked": True},
                    "keyframe_strategy": {
                        "count": 2,
                        "video_mode": "fl2v",
                        "rationale": "景别与光影明显推进，双帧驱动 FL2V",
                    },
                    "keyframes": [
                        {
                            "role": "first_frame",
                            "desc": "首帧具体构图与光影描述（30-65字）",
                            "search_queries": ["cinematic wide shot steel warship ocean"],
                            "use_character_anchor": require_anchor,
                        },
                        {
                            "role": "last_frame",
                            "desc": "尾帧推进后构图与高光变化（30-65字）",
                            "search_queries": ["close up ocean wave golden backlight"],
                            "use_character_anchor": require_anchor,
                        },
                    ],
                }
            ],
        }

        user_parts = [
            (
                f"请为歌曲《{cfg.title}》生成第 {c_idx + 1}/{total_chunks} 时间段的分镜脚本。\n"
                f"【本段区间硬性要求】本段必须只覆盖 {c_start:.3f}s 到 {c_end:.3f}s，首个镜头 start_s={c_start:.3f}，"
                f"最后一个镜头 end_s={c_end:.3f}，镜头之间严密衔接无空缺。\n"
                "请输出紧凑 JSON，只保留与画面、节拍、转场和关键帧描述有关的必要字段。"
            ),
            f"\n### 当前 MV 模式\n{json.dumps(mode.model_dump() if mode else {'id': cfg.mode}, ensure_ascii=False)}",
            f"\n### 导演创作简报\n{json.dumps(brief_prompt_data, ensure_ascii=False)}",
            f"\n### 光影推荐与禁用抽象词\n{json.dumps(compact_lexicon, ensure_ascii=False)}",
            f"\n### 本段相关曲式与 MV 画面倾向\n{json.dumps(_relevant_song_guide(song_guide, c_sections), ensure_ascii=False)}",
            f"\n### 本段音乐结构、节拍与歌词\n{json.dumps(_format_chunk_music_summary(music, c_start, c_end, c_sections), ensure_ascii=False)}",
        ]

        if all_shots:
            prev_tail = [
                {
                    "start_s": s.start_s,
                    "end_s": s.end_s,
                    "shot_size": s.shot_size,
                    "camera_move": s.camera_move,
                    "transition_out": s.transition_out.type,
                    "visual_desc": s.visual_desc,
                }
                for s in all_shots[-2:]
            ]
            user_parts.append(
                f"\n### 前一段末尾镜头参考（请保持叙事、视角与转场连贯衔接）\n{json.dumps(prev_tail, ensure_ascii=False)}"
            )
        elif examples:
            user_parts.append(
                f"\n### 黄金范例参考\n{json.dumps(examples, ensure_ascii=False)}"
            )

        user_parts.append(
            f"\n### 目标 JSON 输出格式示范（StoryboardChunkOutput）\n{json.dumps(chunk_example, ensure_ascii=False)}"
        )

        chunk_doc = await llm.complete_json(
            system_prompt=base_system,
            user_prompt="\n".join(user_parts),
            schema=StoryboardChunkOutput,
            model=model,
            temperature=0.35,
            enable_thinking=False,
            max_tokens=10240,
        )

        if chunk_doc.notes and chunk_doc.notes.strip():
            chunk_notes.append(chunk_doc.notes.strip())

        chunk_shots = [s for s in chunk_doc.shots if s.end_s > s.start_s + 0.15]
        chunk_shots.sort(key=lambda s: s.start_s)
        for s_idx, shot in enumerate(chunk_shots):
            shot.start_s = round(max(c_start, min(c_end, shot.start_s)), 3)
            shot.end_s = round(max(c_start, min(c_end, shot.end_s)), 3)
            if s_idx == 0:
                shot.start_s = c_start
            if s_idx == len(chunk_shots) - 1:
                shot.end_s = c_end
            if shot.end_s > shot.start_s + 0.15:
                all_shots.append(shot)

    if not all_shots:
        raise ValueError("模型未能生成有效分镜镜头，请重试或检查简报与乐段设置。")

    duration_s = round(music.duration_s, 3)
    all_shots.sort(key=lambda s: (s.start_s, s.end_s))

    cleaned_shots: list[Shot] = []
    for shot in all_shots:
        s_t = 0.0 if not cleaned_shots else cleaned_shots[-1].end_s
        if s_t >= duration_s - 0.45:
            break
        e_t = round(min(duration_s, shot.end_s), 3)
        if e_t <= s_t + 0.45:
            continue
        if snap_beats and music.beats and e_t < duration_s - 0.5:
            snapped = snap_to_nearest_beat(e_t, music.beats, max_delta=0.22)
            if s_t + 0.5 < snapped < duration_s - 0.5:
                e_t = round(snapped, 3)
        shot.start_s = s_t
        shot.end_s = e_t
        cleaned_shots.append(shot)

    if not cleaned_shots:
        fallback = all_shots[0]
        fallback.start_s = 0.0
        fallback.end_s = duration_s
        cleaned_shots = [fallback]

    cleaned_shots[0].start_s = 0.0
    cleaned_shots[-1].end_s = duration_s
    if len(cleaned_shots) >= 2 and (cleaned_shots[-1].end_s - cleaned_shots[-1].start_s) < 0.5:
        cleaned_shots[-2].end_s = duration_s
        cleaned_shots.pop()

    for idx, shot in enumerate(cleaned_shots):
        shot.index = idx + 1
        shot.id = f"shot_{idx + 1:03d}"
        shot.section_id = _resolve_section_id(shot, music.sections)
        for k_idx, kf in enumerate(shot.keyframes):
            kf.id = f"{shot.id}_kf_{k_idx + 1}"
            if brief.no_protagonist:
                kf.use_character_anchor = False

    return StoryboardDocument(
        schema_version="1.0",
        variant_id=target_variant,
        source_model=source_model,
        mode=cfg.mode,
        created_at=utc_now_iso(),
        notes=" | ".join(chunk_notes) if chunk_notes else "基于乐理结构与导演简报自动分块生成",
        shots=cleaned_shots,
    )
