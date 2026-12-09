"""Storyboard generation workflow orchestrating prompt, knowledge layers, chunking, and LLM output."""

import json
import re
from typing import Any, Literal

from mv_studio.core.validator import snap_to_nearest_beat, validate_storyboard
from mv_studio.core.workspace import WorkspaceManager, utc_now_iso
from mv_studio.providers.base import LLMProvider
from mv_studio.schemas import (
    BriefConfig,
    ModeConfig,
    MusicSection,
    MusicStructure,
    PromptCoCreateMessage,
    Shot,
    StoryboardChunkOutput,
    StoryboardCoCreateLLMOutput,
    StoryboardCoCreatePatch,
    StoryboardCoCreateSession,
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


def _next_available_shot_id(used_ids: set[str], start_counter: int = 1) -> tuple[str, int]:
    num = start_counter
    for existing in used_ids:
        m = re.match(r"^shot_(\d+)$", existing)
        if m:
            num = max(num, int(m.group(1)) + 1)
    while f"shot_{num:03d}" in used_ids:
        num += 1
    cand = f"shot_{num:03d}"
    used_ids.add(cand)
    return cand, num + 1


def _stitch_window_shots(
    raw_shots: list[Shot],
    win_start: float,
    win_end: float,
    music: MusicStructure,
    snap_beats: bool,
) -> list[Shot]:
    """Ensure contiguous beat-snapped coverage across `[win_start, win_end]` with no gaps or overlaps."""
    lo = round(win_start, 3)
    hi = round(win_end, 3)
    if hi <= lo + 0.15:
        return []
    candidates = [s for s in raw_shots if s.end_s > s.start_s + 0.15]
    candidates.sort(key=lambda s: (s.start_s, s.end_s))
    if not candidates:
        return []

    cleaned: list[Shot] = []
    for shot in candidates:
        s_t = lo if not cleaned else cleaned[-1].end_s
        if s_t >= hi - 0.45:
            break
        e_t = round(min(hi, max(lo + 0.5, shot.end_s)), 3)
        if e_t <= s_t + 0.45:
            continue
        if snap_beats and music.beats and e_t < hi - 0.5:
            snapped = snap_to_nearest_beat(e_t, music.beats, max_delta=0.22)
            if s_t + 0.5 < snapped < hi - 0.5:
                e_t = round(snapped, 3)
        shot.start_s = s_t
        shot.end_s = e_t
        cleaned.append(shot)

    if not cleaned:
        fallback = candidates[0]
        fallback.start_s = lo
        fallback.end_s = hi
        cleaned = [fallback]

    cleaned[0].start_s = lo
    cleaned[-1].end_s = hi
    if len(cleaned) >= 2 and (cleaned[-1].end_s - cleaned[-1].start_s) < 0.5:
        cleaned[-2].end_s = hi
        cleaned.pop()
    return cleaned


def _group_span_sections_into_chunks(
    span_start: float,
    span_end: float,
    sections: list[MusicSection],
    max_chunk_s: float = 45.0,
) -> list[tuple[float, float, list[MusicSection]]]:
    """Chunk an arbitrary time span [span_start, span_end] alongside overlapping sections."""
    lo = round(span_start, 3)
    hi = round(span_end, 3)
    in_span = [
        sec
        for sec in sections
        if sec.end_s > lo + 0.05 and sec.start_s < hi - 0.05
    ]
    if (hi - lo) <= max_chunk_s or not in_span:
        chunks: list[tuple[float, float, list[MusicSection]]] = []
        t = lo
        while t < hi - 0.5:
            next_t = round(min(hi, t + max_chunk_s), 3)
            if hi - next_t < 6.0:
                next_t = hi
            c_secs = [s for s in in_span if s.end_s > t + 0.05 and s.start_s < next_t - 0.05]
            chunks.append((round(t, 3), next_t, c_secs))
            t = next_t
        return chunks or [(lo, hi, in_span)]

    chunks = []
    cur_secs: list[MusicSection] = []
    cur_start = lo
    for idx, sec in enumerate(in_span):
        sec_end = hi if idx == len(in_span) - 1 else round(min(hi, sec.end_s), 3)
        if not cur_secs:
            cur_secs = [sec]
            continue
        if (sec_end - cur_start) <= max_chunk_s:
            cur_secs.append(sec)
        else:
            prev_end = round(min(hi, cur_secs[-1].end_s), 3)
            chunks.append((cur_start, prev_end, cur_secs))
            cur_secs = [sec]
            cur_start = prev_end
    if cur_secs:
        chunks.append((cur_start, hi, cur_secs))
    chunks[0] = (lo, chunks[0][1], chunks[0][2])
    chunks[-1] = (chunks[-1][0], hi, chunks[-1][2])
    return chunks


def _format_brief_for_prompt(brief: BriefConfig) -> str:
    """Render BriefConfig as clear unescaped Markdown so styling and negative rules stay prominent."""
    pacing_labels = {
        "narrative": "舒展叙事 (narrative)",
        "balanced": "均衡节奏 (balanced)",
        "beat_driven": "踩点快剪 (beat_driven)",
    }
    blocks: list[str] = []
    if brief.theme.strip():
        blocks.append(f"#### 1. 主题与核心故事线 (theme)\n{brief.theme.strip()}")
    if brief.visual_style.strip():
        blocks.append(
            "#### 2. 视觉风格与材质肌理【最高优先级硬约束，每镜必落实；明确排除的质感或拍法严禁出现】(visual_style)\n"
            + brief.visual_style.strip()
        )
    if brief.color_palette.strip():
        blocks.append(
            "#### 3. 色板基调与光影规则【最高优先级硬约束，严禁擅加冲突滤镜】(color_palette)\n"
            + brief.color_palette.strip()
        )
    if brief.no_protagonist:
        blocks.append(
            "#### 4. 角色模式\n"
            "无主角模式：无需限定单一主角一致性，所有关键帧 use_character_anchor 必须为 false；"
            "画面聚焦场景奇观、群像局部、装备材质与光影运动。"
        )
    elif brief.protagonist.strip():
        blocks.append(f"#### 4. 主角外观设定\n{brief.protagonist.strip()}")
    if brief.custom_notes.strip():
        blocks.append(
            "#### 5. 结构调度与禁忌要求【必须严格遵守，禁违背禁忌项】(custom_notes)\n"
            + brief.custom_notes.strip()
        )
    blocks.append(
        "#### 6. 剪辑节奏与画幅\n"
        f"剪辑节奏偏好：{pacing_labels.get(brief.pacing_preference, brief.pacing_preference)} · "
        f"画幅比例：{brief.aspect_ratio}"
    )
    return "\n\n".join(blocks)


async def generate_storyboard_with_llm(
    workspace: WorkspaceManager,
    llm: LLMProvider,
    slug: str,
    variant_id: str | None = None,
    model: str | None = None,
    snap_beats: bool = True,
    director_feedback: str | None = None,
    target_section_ids: list[str] | None = None,
    reference_current_storyboard: bool = True,
) -> StoryboardDocument:
    """Generate a full or section-scoped StoryboardDocument from music, brief, and optional director instructions."""
    cfg = workspace.get_project(slug)
    music = workspace.load_music_structure(slug)
    if music is None:
        raise ValueError("尚未分析音乐结构，请先运行乐理分析（analyze）。")

    brief: BriefConfig = workspace.load_brief(slug)
    mode: ModeConfig | None = workspace.get_mode(cfg.mode)
    lexicon = workspace.get_lexicon()
    has_brief_style = bool(brief.visual_style.strip() or brief.color_palette.strip())
    compact_lexicon: dict[str, Any] = {
        "banned_abstract_words": lexicon.get("banned_abstract_words", []),
    }
    if has_brief_style:
        compact_lexicon["lighting_rule"] = (
            "光影、材质与色温已由上方「导演创作简报」明确限定，严禁套用赛博/霓虹等简报未要求的预设光影。"
        )
    else:
        compact_lexicon["lighting_styles"] = lexicon.get("lighting_styles", [])
    song_guide = workspace.get_song_structure_guide()
    examples = workspace.list_examples(mode_id=cfg.mode, limit=1)
    base_system = workspace.get_storyboard_system_prompt(cfg.mode)

    target_variant = variant_id or workspace.next_variant_id(slug, "qwen4")
    source_model = model or getattr(llm, "default_model", "local-llm")

    existing_doc = workspace.load_active_storyboard(slug)
    existing_shots = list(existing_doc.shots) if existing_doc else []
    valid_sec_ids = [sec.id for sec in music.sections]
    wanted_set: set[str] = set()
    if target_section_ids:
        raw_wanted = {str(s).strip() for s in target_section_ids if str(s).strip()}
        wanted_set = {sid for sid in valid_sec_ids if sid in raw_wanted}

    partial_mode = (
        bool(wanted_set)
        and bool(valid_sec_ids)
        and len(wanted_set) < len(valid_sec_ids)
        and bool(existing_shots)
    )

    require_anchor = not brief.no_protagonist
    brief_markdown = _format_brief_for_prompt(brief)

    cleaned_feedback = (director_feedback or "").strip()

    async def _generate_window_chunks(
        chunk_specs: list[tuple[float, float, list[MusicSection]]],
        tail_before_run: list[Shot],
        head_after_run: list[Shot],
        existing_in_run: list[Shot],
    ) -> tuple[list[Shot], list[str]]:
        total_chunks = len(chunk_specs)
        window_shots: list[Shot] = []
        notes: list[str] = []

        for c_idx, (c_start, c_end, c_sections) in enumerate(chunk_specs):
            first_sec_id = c_sections[0].id if c_sections else (
                list(wanted_set)[0] if partial_mode and wanted_set else "sec_1"
            )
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
                        "transition_in": {
                            "type": "fade_black" if (c_idx == 0 and c_start <= 0.1) else "cut",
                            "duration_s": 0.4 if (c_idx == 0 and c_start <= 0.1) else 0.0,
                            "beat_locked": True,
                        },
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
            ]
            if cleaned_feedback:
                user_parts.append(
                    f"\n### 导演本轮重跑修改意见（必须优先落实）\n{cleaned_feedback}"
                )

            user_parts.extend(
                [
                    (
                        "\n### 导演创作简报（最高创作约束：视觉风格、材质肌理、色板光影、结构规则与禁忌必须严格执行）\n"
                        + brief_markdown
                    ),
                    f"\n### 当前 MV 模式\n{json.dumps(mode.model_dump() if mode else {'id': cfg.mode}, ensure_ascii=False)}",
                    f"\n### 禁用抽象词与光影限制\n{json.dumps(compact_lexicon, ensure_ascii=False)}",
                    f"\n### 本段相关曲式与 MV 画面倾向\n{json.dumps(_relevant_song_guide(song_guide, c_sections), ensure_ascii=False)}",
                    f"\n### 本段音乐结构、节拍与歌词\n{json.dumps(_format_chunk_music_summary(music, c_start, c_end, c_sections), ensure_ascii=False)}",
                ]
            )

            prev_context_shots = (window_shots[-2:] if window_shots else tail_before_run[-2:])
            if prev_context_shots:
                prev_tail = [
                    {
                        "start_s": s.start_s,
                        "end_s": s.end_s,
                        "shot_size": s.shot_size,
                        "camera_move": s.camera_move,
                        "transition_out": s.transition_out.type,
                        "visual_desc": s.visual_desc,
                    }
                    for s in prev_context_shots
                ]
                user_parts.append(
                    f"\n### 前一段末尾镜头参考（请保持叙事、视角与转场连贯衔接）\n{json.dumps(prev_tail, ensure_ascii=False)}"
                )
            elif examples and c_idx == 0:
                user_parts.append(
                    f"\n### 黄金范例参考\n{json.dumps(examples, ensure_ascii=False)}"
                )

            if c_idx == total_chunks - 1 and head_after_run:
                next_head = [
                    {
                        "start_s": s.start_s,
                        "end_s": s.end_s,
                        "shot_size": s.shot_size,
                        "camera_move": s.camera_move,
                        "transition_in": s.transition_in.type,
                        "visual_desc": s.visual_desc,
                    }
                    for s in head_after_run[:2]
                ]
                user_parts.append(
                    f"\n### 后接保留镜头参考（请自然衔接至后续镜头）\n{json.dumps(next_head, ensure_ascii=False)}"
                )

            if reference_current_storyboard and existing_in_run:
                cur_overlap = [
                    {
                        "index": s.index,
                        "start_s": s.start_s,
                        "end_s": s.end_s,
                        "shot_size": s.shot_size,
                        "camera_move": s.camera_move,
                        "visual_desc": s.visual_desc[:100],
                    }
                    for s in existing_in_run
                    if s.end_s > c_start + 0.05 and s.start_s < c_end - 0.05
                ]
                if cur_overlap:
                    user_parts.append(
                        "\n### 当前时间段原有分镜参考（仅作节奏与时间轴对照；凡与最新版「导演创作简报」的视觉风格、材质肌理、色板光影、禁忌或本轮修改意见冲突的旧镜头，严禁照抄，必须按最新简报彻底重写）\n"
                        + json.dumps(cur_overlap[:16], ensure_ascii=False)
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
                notes.append(chunk_doc.notes.strip())

            c_shots = [s for s in chunk_doc.shots if s.end_s > s.start_s + 0.15]
            c_shots.sort(key=lambda s: s.start_s)
            for s_idx, shot in enumerate(c_shots):
                shot.start_s = round(max(c_start, min(c_end, shot.start_s)), 3)
                shot.end_s = round(max(c_start, min(c_end, shot.end_s)), 3)
                if s_idx == 0:
                    shot.start_s = c_start
                if s_idx == len(c_shots) - 1:
                    shot.end_s = c_end
                if shot.end_s > shot.start_s + 0.15:
                    window_shots.append(shot)

        return window_shots, notes

    if partial_mode:
        # Partition existing shots cleanly into preserved vs target runs so keyframes & videos stay untouched
        sorted_existing = sorted(existing_shots, key=lambda s: (s.start_s, s.index))
        preserved_shots: list[Shot] = []
        target_runs: list[tuple[float, float, list[MusicSection], list[Shot], list[Shot], list[Shot]]] = []

        # Build runs from existing shots
        runs: list[tuple[bool, list[Shot]]] = []
        for s in sorted_existing:
            sec_id = _resolve_section_id(s, music.sections)
            in_target = sec_id in wanted_set
            if not runs or runs[-1][0] != in_target:
                runs.append((in_target, [s]))
            else:
                runs[-1][1].append(s)

        for r_idx, (is_target, run_list) in enumerate(runs):
            if not is_target:
                preserved_shots.extend(s.model_copy(deep=True) for s in run_list)
                continue
            prev_list = runs[r_idx - 1][1] if r_idx > 0 else []
            next_list = runs[r_idx + 1][1] if r_idx + 1 < len(runs) else []
            run_start = round(prev_list[-1].end_s, 3) if prev_list else round(run_list[0].start_s, 3)
            run_end = round(next_list[0].start_s, 3) if next_list else round(max(run_list[-1].end_s, music.duration_s), 3)
            run_secs = [
                sec
                for sec in music.sections
                if sec.id in wanted_set and sec.end_s > run_start + 0.05 and sec.start_s < run_end - 0.05
            ]
            target_runs.append((run_start, run_end, run_secs, prev_list, next_list, run_list))

        if not target_runs:
            # Edge case: selected sections had no shots in existing storyboard
            for sec in music.sections:
                if sec.id in wanted_set:
                    target_runs.append((sec.start_s, sec.end_s, [sec], [], [], []))

        all_new_shots: list[Shot] = []
        all_notes: list[str] = []
        used_ids = {s.id for s in preserved_shots}
        next_num = 1

        for run_start, run_end, run_secs, prev_list, next_list, old_run_list in target_runs:
            chunk_specs = _group_span_sections_into_chunks(run_start, run_end, run_secs)
            raw_new, notes = await _generate_window_chunks(
                chunk_specs=chunk_specs,
                tail_before_run=prev_list,
                head_after_run=next_list,
                existing_in_run=old_run_list,
            )
            stitched = _stitch_window_shots(raw_new, run_start, run_end, music, snap_beats)
            if not stitched:
                # Fallback to keeping existing run if LLM produced nothing valid
                for old_s in old_run_list:
                    preserved_shots.append(old_s.model_copy(deep=True))
                    used_ids.add(old_s.id)
                continue
            for ns in stitched:
                new_id, next_num = _next_available_shot_id(used_ids, next_num)
                ns.id = new_id
                ns.section_id = _resolve_section_id(ns, run_secs or music.sections)
                for k_idx, kf in enumerate(ns.keyframes):
                    kf.id = f"{ns.id}_kf_{k_idx + 1}"
                    if brief.no_protagonist:
                        kf.use_character_anchor = False
                all_new_shots.append(ns)
            all_notes.extend(notes)

        merged_shots = preserved_shots + all_new_shots
        merged_shots.sort(key=lambda s: (s.start_s, s.end_s))
        for idx, shot in enumerate(merged_shots):
            shot.index = idx + 1

        scope_label = "、".join(clean_id for clean_id in valid_sec_ids if clean_id in wanted_set)
        return StoryboardDocument(
            schema_version="1.0",
            variant_id=target_variant,
            source_model=source_model,
            mode=cfg.mode,
            created_at=utc_now_iso(),
            notes=f"局部重跑段落 [{scope_label}]" + (f" | {' | '.join(all_notes)}" if all_notes else ""),
            shots=merged_shots,
        )

    # Full-song generation mode
    chunks = _group_sections_into_chunks(music, max_chunk_s=45.0)
    all_shots, chunk_notes = await _generate_window_chunks(
        chunk_specs=chunks,
        tail_before_run=[],
        head_after_run=[],
        existing_in_run=existing_shots,
    )

    if not all_shots:
        raise ValueError("模型未能生成有效分镜镜头，请重试或检查简报与乐段设置。")

    duration_s = round(music.duration_s, 3)
    cleaned_shots = _stitch_window_shots(all_shots, 0.0, duration_s, music, snap_beats)
    if not cleaned_shots:
        fallback = all_shots[0]
        fallback.start_s = 0.0
        fallback.end_s = duration_s
        cleaned_shots = [fallback]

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


_SB_PLAN_RESCUE_HINTS = (
    "建议",
    "重跑",
    "重写",
    "重做",
    "保留",
    "段落",
    "副歌",
    "前奏",
    "主歌",
    "间奏",
    "尾奏",
    "sec_",
    "改为",
    "换成",
    "调整",
    "节奏",
    "方案",
    "方向",
    "加入",
    "强化",
)


def _should_rescue_storyboard_plan_patch(user_message: str, reply_text: str) -> bool:
    if len(reply_text.strip()) >= 24 and any(tok in reply_text for tok in _SB_PLAN_RESCUE_HINTS):
        return True
    return any(tok in user_message for tok in ("重跑", "重写", "重做", "改成", "换成", "保留", "副歌", "前奏", "段落", "节奏"))


async def _extract_storyboard_plan_patch_from_reply(
    llm: LLMProvider,
    base_drafts: dict[str, Any],
    user_message: str,
    reply_text: str,
    valid_section_ids: list[str],
    model: str | None = None,
) -> StoryboardCoCreatePatch:
    """Fallback pass when LLM describes storyboard re-run direction in `reply` without filling `plan_patch`."""
    extract_prompt = "\n".join(
        [
            "上一轮对话中你面向导演给出了分镜重跑方案，但没有把调整内容填入 plan_patch。",
            f"原草稿：\n{json.dumps(base_drafts, ensure_ascii=False, indent=2)}",
            f"可选段落 ID 列表：{json.dumps(valid_section_ids, ensure_ascii=False)}",
            f"导演指令：{user_message}",
            f"你的口头回复：{reply_text}",
            "请把你在回复中建议的分镜修改指令（director_feedback）、重跑范围（scope: all 或 sections）及目标段落 ID（target_section_ids）填入 StoryboardCoCreatePatch JSON。",
        ]
    )
    try:
        return await llm.complete_json(
            system_prompt="你是精准的分镜方案提取助手，只返回合法 StoryboardCoCreatePatch JSON。",
            user_prompt=extract_prompt,
            schema=StoryboardCoCreatePatch,
            model=model,
            temperature=0.1,
            enable_thinking=False,
            max_tokens=1536,
        )
    except Exception:
        return StoryboardCoCreatePatch()


def _apply_storyboard_plan_patch(
    drafts: dict[str, Any],
    patch: StoryboardCoCreatePatch,
    valid_section_ids: set[str],
) -> list[str]:
    updated: list[str] = []
    if patch.director_feedback is not None:
        cleaned = patch.director_feedback.strip()
        if cleaned != drafts["director_feedback"]:
            drafts["director_feedback"] = cleaned
            updated.append("director_feedback")
    if patch.pacing_note is not None:
        cleaned = patch.pacing_note.strip()
        if cleaned != drafts["pacing_note"]:
            drafts["pacing_note"] = cleaned
            updated.append("pacing_note")
    if patch.scope is not None and patch.scope != drafts["scope"]:
        drafts["scope"] = patch.scope
        updated.append("scope")
    if patch.target_section_ids is not None:
        filtered = [sid for sid in patch.target_section_ids if sid in valid_section_ids]
        if filtered != drafts["target_section_ids"]:
            drafts["target_section_ids"] = filtered
            updated.append("target_section_ids")
            if filtered and patch.scope is None and drafts["scope"] != "sections":
                drafts["scope"] = "sections"
                if "scope" not in updated:
                    updated.append("scope")
    return updated


async def cocreate_storyboard_regen_turn(
    workspace: WorkspaceManager,
    llm: LLMProvider,
    slug: str,
    user_message: str,
    current_director_feedback: str | None = None,
    current_scope: Literal["all", "sections"] | None = None,
    current_target_section_ids: list[str] | None = None,
    current_pacing_note: str | None = None,
    model: str | None = None,
) -> tuple[StoryboardCoCreateSession, PromptCoCreateMessage, list[str], str]:
    """Run one Qwen4 planning turn before triggering storyboard regeneration."""
    cleaned_msg = (user_message or "").strip()
    if not cleaned_msg:
        raise ValueError("请输入你想与千问讨论的分镜修改要求。")

    cfg = workspace.get_project(slug)
    music = workspace.load_music_structure(slug)
    if music is None:
        raise ValueError("尚未分析音乐结构，请先在第 1 步完成音乐解析。")
    brief = workspace.load_brief(slug)
    mode = workspace.get_mode(cfg.mode)
    lexicon = workspace.get_lexicon()
    pdir = workspace.project_dir(slug)
    doc = workspace.load_active_storyboard(slug)
    shots = list(doc.shots) if doc else []
    validation = validate_storyboard(doc, music=music, mode=mode, lexicon=lexicon) if doc else None

    valid_section_ids = {sec.id for sec in music.sections}
    section_summary: list[dict[str, Any]] = []
    for sec in music.sections:
        sec_shots = [s for s in shots if _resolve_section_id(s, music.sections) == sec.id]
        l2_or_l3 = 0
        for s in sec_shots:
            has_vid = bool(s.video.aligned_mp4 and (pdir / s.video.aligned_mp4).is_file())
            has_kf = any(bool(k.selected_keyframe and (pdir / k.selected_keyframe).is_file()) for k in s.keyframes)
            if has_vid or has_kf:
                l2_or_l3 += 1
        section_summary.append(
            {
                "id": sec.id,
                "label": sec.label,
                "time_range_s": [round(sec.start_s, 2), round(sec.end_s, 2)],
                "mood": sec.mood,
                "shot_count": len(sec_shots),
                "l2_l3_protected_shots": l2_or_l3,
            }
        )

    session = workspace.load_storyboard_cocreate(slug)
    drafts: dict[str, Any] = {
        "director_feedback": (
            current_director_feedback
            if current_director_feedback is not None
            else session.draft_director_feedback
        ),
        "scope": (
            current_scope
            if current_scope is not None
            else session.draft_scope
        ),
        "target_section_ids": (
            [sid for sid in current_target_section_ids if sid in valid_section_ids]
            if current_target_section_ids is not None
            else [sid for sid in session.draft_target_section_ids if sid in valid_section_ids]
        ),
        "pacing_note": (
            current_pacing_note
            if current_pacing_note is not None
            else session.draft_pacing_note
        ),
    }

    brief_context: dict[str, Any] = {
        "no_protagonist": brief.no_protagonist,
        "theme": brief.theme,
        "visual_style": brief.visual_style,
        "color_palette": brief.color_palette,
        "pacing_preference": brief.pacing_preference,
        "aspect_ratio": brief.aspect_ratio,
        "custom_notes": brief.custom_notes,
    }
    if not brief.no_protagonist and brief.protagonist.strip():
        brief_context["protagonist"] = brief.protagonist

    current_shots_sample = [
        {
            "index": s.index,
            "section_id": s.section_id,
            "camera_move": s.camera_move,
            "visual_desc": s.visual_desc[:90],
        }
        for s in shots[:12]
    ]

    context_block = {
        "project_title": cfg.title,
        "mode": mode.name if mode else cfg.mode,
        "duration_s": round(music.duration_s, 2),
        "bpm": round(music.bpm, 1),
        "no_protagonist": brief.no_protagonist,
        "brief_newer_than_storyboard": session.brief_newer_than_storyboard,
        "brief": brief_context,
        "total_shots": len(shots),
        "sections_status": section_summary,
        "current_shots_sample": current_shots_sample,
        "validation_summary": (
            {
                "error_count": validation.error_count,
                "warning_count": validation.warning_count,
                "beat_alignment_ratio": validation.beat_alignment_ratio,
                "top_issues": [iss.message for iss in validation.issues[:6]],
            }
            if validation
            else None
        ),
    }

    full_system = "\n\n".join(
        [
            workspace.get_storyboard_cocreate_system_prompt(),
            f"### 当前分镜版本与段落资产概览\n{json.dumps(context_block, ensure_ascii=False)}",
        ]
    )

    history: list[dict[str, str]] = []
    for msg in session.messages[-10:]:
        content = msg.content
        if msg.role == "assistant" and msg.updated_fields:
            content = f"{content}\n[已同步重跑方案字段: {', '.join(msg.updated_fields)}]"
        history.append({"role": msg.role, "content": content})

    user_prompt = "\n\n".join(
        [
            f"### 当前重跑方案草稿\n{json.dumps(drafts, ensure_ascii=False, indent=2)}",
            f"### 导演本轮需求\n{cleaned_msg}",
            (
                '### 请仅输出合法 JSON 对象\n'
                '提醒：只要你在 reply 中给出了分镜修改方向、节奏调整或建议重跑某些段落，就必须同步写入 `plan_patch`！'
            ),
        ]
    )

    used_model = model or getattr(llm, "default_model", "local-llm")
    output = await llm.complete_json(
        system_prompt=full_system,
        user_prompt=user_prompt,
        schema=StoryboardCoCreateLLMOutput,
        model=model,
        history=history,
        temperature=0.4,
        enable_thinking=False,
        max_tokens=2048,
    )

    reply_text = output.reply.strip() or "已根据当前分镜状态更新重跑方案。"
    updated_fields = _apply_storyboard_plan_patch(drafts, output.plan_patch, valid_section_ids)
    if not updated_fields and _should_rescue_storyboard_plan_patch(cleaned_msg, reply_text):
        rescued = await _extract_storyboard_plan_patch_from_reply(
            llm=llm,
            base_drafts=drafts,
            user_message=cleaned_msg,
            reply_text=reply_text,
            valid_section_ids=[s.id for s in music.sections],
            model=model,
        )
        updated_fields = _apply_storyboard_plan_patch(drafts, rescued, valid_section_ids)

    now = utc_now_iso()
    user_msg_obj = PromptCoCreateMessage(role="user", content=cleaned_msg, created_at=now)
    assistant_msg_obj = PromptCoCreateMessage(
        role="assistant",
        content=reply_text,
        created_at=now,
        updated_fields=updated_fields,
        quick_replies=[q for q in output.quick_replies if q][:4],
    )

    session.messages.extend([user_msg_obj, assistant_msg_obj])
    session.draft_director_feedback = drafts["director_feedback"]
    session.draft_scope = drafts["scope"]
    session.draft_target_section_ids = drafts["target_section_ids"]
    session.draft_pacing_note = drafts["pacing_note"]
    session.updated_at = now
    workspace.save_storyboard_cocreate(slug, session)
    refreshed = workspace.load_storyboard_cocreate(slug)

    return refreshed, assistant_msg_obj, updated_fields, used_model
