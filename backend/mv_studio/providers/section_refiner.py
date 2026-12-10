"""Qwen4 semantic section verification, boundary refinement, and deterministic guardrails."""

import json
import math
import re
from difflib import SequenceMatcher
from typing import Any

from mv_studio.core.audio_analyzer import MOOD_BY_ROLE, _estimate_lrc_instrumental_gap_start
from mv_studio.core.workspace import WorkspaceManager
from mv_studio.providers.base import LLMProvider
from mv_studio.schemas import (
    BriefConfig,
    MusicSection,
    MusicStructure,
    ProjectConfig,
    RefinedSectionsPlan,
    SectionHistory,
    SectionReasonItem,
)

VOCAL_ROLES = {"verse", "pre_chorus", "chorus", "bridge"}
SINGLETON_UNNUMBERED_ROLES = {"intro", "outro", "bridge"}


def _compute_effective_audio_end(music: MusicStructure, silence_threshold: float = 0.08) -> float:
    """Return the last timestamp where normalized RMS >= silence_threshold (+0.25s tail)."""
    active = [pt.t for pt in music.energy_curve if pt.rms >= silence_threshold]
    if not active:
        return round(music.duration_s, 3)
    return round(min(music.duration_s, active[-1] + 0.25), 3)


def _aggregate_energy_1s(music: MusicStructure) -> list[dict[str, float | int]]:
    """Aggregate fine-grained RMS curve into compact 1-second buckets for LLM consumption."""
    if not music.energy_curve:
        return []
    buckets: dict[int, list[float]] = {}
    for pt in music.energy_curve:
        sec_idx = max(0, int(math.floor(pt.t)))
        buckets.setdefault(sec_idx, []).append(pt.rms)
    return [
        {
            "s": sec_idx,
            "avg": round(sum(vals) / len(vals), 3),
            "max": round(max(vals), 3),
        }
        for sec_idx, vals in sorted(buckets.items())
    ]


def _compact_song_guide(song_guide: dict[str, Any]) -> dict[str, Any]:
    raw_sections = song_guide.get("sections", {}) or {}
    compact_sections: dict[str, dict[str, str]] = {}
    for role_key, info in raw_sections.items():
        if isinstance(info, dict):
            compact_sections[role_key] = {
                "name_zh": str(info.get("name_zh", "")),
                "musical_role": str(info.get("musical_role", "")),
            }
    return {
        "sections": compact_sections,
        "typical_blueprints": song_guide.get("typical_blueprints", {}),
    }


def _detect_lrc_instrumental_gaps(music: MusicStructure) -> list[dict[str, Any]]:
    """Detect >=2.8s mid-song instrumental turnarounds hidden inside LRC inter-line spans."""
    if music.lyrics_alignment_source != "lrc" or len(music.lyrics) < 3:
        return []

    gaps: list[dict[str, Any]] = []
    for idx, ln in enumerate(music.lyrics[:-1]):
        estimated = _estimate_lrc_instrumental_gap_start(
            music.lyrics,
            idx,
            downbeats=music.downbeats,
        )
        if estimated is None:
            continue
        gap_start, typical_line_s = estimated
        span = ln.end_s - ln.start_s
        gap_dur = round(ln.end_s - gap_start, 3)

        avg_e, _ = _range_energy(music, gap_start, ln.end_s, effective_end=None)
        if avg_e < 0.08:
            continue

        gaps.append(
            {
                "lyric_index": idx,
                "after_lyric": ln.text,
                "start_s": gap_start,
                "end_s": round(ln.end_s, 3),
                "duration_s": gap_dur,
                "note": (
                    f"LRC 无行尾时间；该句跨度 {span:.2f}s 远超常规句长 {typical_line_s:.2f}s，"
                    f"后半段 {gap_start:.2f}s-{ln.end_s:.2f}s 为疑似纯器乐过门/间奏"
                ),
            }
        )

    return gaps


_PUNCT_WS_RE = re.compile(r"[\s，。！？、,.!?;:\"'`~·()（）【】—\-]+")


def _norm_lyric(text: str) -> str:
    return _PUNCT_WS_RE.sub("", text.strip().lower())


def _line_similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    return SequenceMatcher(None, a, b).ratio()


def _resolve_dsp_baseline_sections(
    workspace: WorkspaceManager,
    slug: str,
    music: MusicStructure,
) -> list[MusicSection]:
    """Always return the latest auto_analyze DSP sections as baseline to avoid LLM snowball drift."""
    history = workspace.load_section_history(slug)
    for snap in reversed(history.snapshots):
        if snap.source == "auto_analyze" and snap.sections:
            return snap.sections
    return music.sections


def _analyze_lyric_repetition(music: MusicStructure) -> dict[str, Any]:
    """Summarize symmetrical full-cycle repeats and recurring 4-line vocal blocks for LLM stability."""
    lyrics = music.lyrics
    n = len(lyrics)
    if n < 4:
        return {
            "line_count": n,
            "is_full_cycle_repeat": False,
            "cycle_length_lines": None,
            "block_groups": [],
            "note": "歌词行数不足以判定循环重复结构。",
        }

    normed = [_norm_lyric(ln.text) for ln in lyrics]

    # 1. Check exact/near-exact full two-half cycle (e.g., 16 lines = 8 + 8)
    is_full_cycle = False
    cycle_len: int | None = None
    if n >= 8 and n % 2 == 0:
        half = n // 2
        sims = [_line_similarity(normed[i], normed[i + half]) for i in range(half)]
        if (sum(sims) / half) >= 0.78:
            is_full_cycle = True
            cycle_len = half

    # 2. Cluster recurring 4-line blocks
    block_groups: list[dict[str, Any]] = []
    if n >= 8:
        blocks: list[tuple[int, int]] = []
        pos = 0
        while pos + 4 <= n:
            blocks.append((pos, pos + 4))
            pos += 4

        # Check block-level average line similarity
        assigned = [False] * len(blocks)
        clusters: list[list[int]] = []
        for b_idx, (s_i, _e_i) in enumerate(blocks):
            if assigned[b_idx]:
                continue
            assigned[b_idx] = True
            cluster = [b_idx]
            for c_idx in range(b_idx + 1, len(blocks)):
                if assigned[c_idx]:
                    continue
                s_j, _e_j = blocks[c_idx]
                pair_sim = sum(_line_similarity(normed[s_i + k], normed[s_j + k]) for k in range(4)) / 4.0
                if pair_sim >= 0.75:
                    assigned[c_idx] = True
                    cluster.append(c_idx)
            clusters.append(cluster)

        for grp_idx, cluster in enumerate(clusters):
            first_s, first_e = blocks[cluster[0]]
            block_groups.append(
                {
                    "group_id": f"G{grp_idx + 1}",
                    "occurrences": len(cluster),
                    "preview": lyrics[first_s].text,
                    "instances": [
                        {
                            "lines": f"{blocks[c][0] + 1}-{blocks[c][1]}",
                            "start_s": round(lyrics[blocks[c][0]].start_s, 3),
                            "end_s": round(lyrics[blocks[c][1] - 1].end_s, 3),
                        }
                        for c in cluster
                    ],
                }
            )

    notes: list[str] = []
    if is_full_cycle and cycle_len is not None:
        notes.append(
            f"整曲共 {n} 句，第 {cycle_len + 1}-{n} 句与第 1-{cycle_len} 句呈完整 2 轮对称循环（A1-B1-A2-B2）；"
            "请按循环周期严格对称切分，避免把第二轮前半段并入第一轮末尾。"
        )
    max_occ = max((g["occurrences"] for g in block_groups), default=0)
    min_occ = min((g["occurrences"] for g in block_groups), default=0)
    if max_occ > min_occ and max_occ >= 3:
        top_groups = [g["group_id"] for g in block_groups if g["occurrences"] == max_occ]
        notes.append(
            f"重复次数最多的是 {', '.join(top_groups)}（共出现 {max_occ} 次），通常为核心副歌（chorus）并注意末段连续重复需拆段。"
        )

    return {
        "line_count": n,
        "is_full_cycle_repeat": is_full_cycle,
        "cycle_length_lines": cycle_len,
        "block_groups": block_groups,
        "note": " ".join(notes) if notes else "未检测到规则 4 句循环重复。",
    }


def _build_section_refine_context(
    cfg: ProjectConfig,
    music: MusicStructure,
    brief: BriefConfig,
    song_guide: dict[str, Any],
    dsp_sections: list[MusicSection],
) -> dict[str, Any]:
    effective_end = _compute_effective_audio_end(music)
    gaps = _detect_lrc_instrumental_gaps(music)
    gap_by_idx = {item["lyric_index"]: item for item in gaps}
    formatted_lyrics: list[dict[str, Any]] = []
    last_idx = len(music.lyrics) - 1
    for idx, ln in enumerate(music.lyrics):
        row = ln.model_dump()
        row["index"] = idx + 1
        est_end = ln.end_s
        if idx in gap_by_idx:
            est_end = gap_by_idx[idx]["start_s"]
            row["estimated_vocal_end_s"] = est_end
        elif music.lyrics_alignment_source == "lrc" and idx == last_idx and (ln.end_s - ln.start_s) > 6.0:
            est_end = min(ln.end_s, round(ln.start_s + 4.8, 3))
        line_avg_e, _ = _range_energy(music, ln.start_s, est_end, effective_end=effective_end)
        row["avg_energy"] = line_avg_e
        formatted_lyrics.append(row)

    return {
        "title": cfg.title,
        "duration_s": round(music.duration_s, 3),
        "bpm": music.bpm,
        "effective_audio_end_s": effective_end,
        "downbeats": music.downbeats[:160],
        "energy_1s": _aggregate_energy_1s(music),
        "lyrics_alignment_source": music.lyrics_alignment_source,
        "lyrics": formatted_lyrics,
        "lyric_repetition_analysis": _analyze_lyric_repetition(music),
        "detected_instrumental_gaps": [
            {k: v for k, v in item.items() if k != "lyric_index"}
            for item in gaps
        ],
        "dsp_draft_sections": [
            {
                "id": sec.id,
                "label": sec.label,
                "start_s": sec.start_s,
                "end_s": sec.end_s,
                "avg_energy": sec.avg_energy,
                "peak_energy": sec.peak_energy,
            }
            for sec in dsp_sections
        ],
        "brief_hints": {
            "theme": brief.theme,
            "visual_style": brief.visual_style,
            "custom_notes": brief.custom_notes,
        },
        "song_structure_guide": _compact_song_guide(song_guide),
    }


def _range_energy(
    music: MusicStructure,
    start_s: float,
    end_s: float,
    effective_end: float | None = None,
) -> tuple[float, float]:
    """Recompute real avg_energy and peak_energy from measured RMS curve."""
    if not music.energy_curve:
        return 0.5, 1.0

    active_hi = end_s
    if effective_end is not None and effective_end > start_s + 1.0:
        active_hi = min(end_s, effective_end)

    pts_active = [pt.rms for pt in music.energy_curve if start_s <= pt.t <= active_hi]
    pts_full = [pt.rms for pt in music.energy_curve if start_s <= pt.t <= end_s]

    if not pts_full:
        mid = (start_s + end_s) * 0.5
        nearest = min(music.energy_curve, key=lambda pt: abs(pt.t - mid))
        return round(nearest.rms, 3), round(nearest.rms, 3)

    avg_source = pts_active or pts_full
    return round(sum(avg_source) / len(avg_source), 3), round(max(pts_full), 3)


def _sanitize_refined_sections(
    plan: RefinedSectionsPlan,
    music: MusicStructure,
) -> tuple[list[MusicSection], list[SectionReasonItem]]:
    """Apply deterministic timeline guardrails so LLM boundaries stay contiguous, timed, and energy-faithful."""
    if not plan.sections:
        raise ValueError("模型未能输出有效的乐段列表。")

    duration_s = round(music.duration_s, 3)
    raw_items: list[dict[str, Any]] = []
    for item in sorted(plan.sections, key=lambda s: (s.start_s, s.end_s)):
        s_t = round(max(0.0, min(duration_s, float(item.start_s))), 3)
        e_t = round(max(0.0, min(duration_s, float(item.end_s))), 3)
        if e_t <= s_t:
            continue
        raw_items.append(
            {
                "role": item.role,
                "start_s": s_t,
                "end_s": e_t,
                "reason": (item.reason or "").strip(),
            }
        )

    if not raw_items:
        raise ValueError("模型输出的乐段时间区间全部无效。")

    # LRC has no true line-end timestamps. When a long final vocal line is
    # followed by an instrumental gap, do not let an acoustic/LLM cut place
    # the estimated sung tail inside the interlude. Limit corrections to the
    # matching gap and a small window so genuine instrumental sections remain intact.
    if music.lyrics_alignment_source == "lrc":
        gaps = _detect_lrc_instrumental_gaps(music)
        for idx in range(1, len(raw_items)):
            prev = raw_items[idx - 1]
            cur = raw_items[idx]
            if prev["role"] not in VOCAL_ROLES or cur["role"] != "interlude":
                continue
            boundary = float(cur["start_s"])
            candidates = []
            for gap in gaps:
                gap_start = float(gap["start_s"])
                gap_end = float(gap["end_s"])
                delta = gap_start - boundary
                if (
                    abs(gap_end - float(cur["end_s"])) <= 0.75
                    and -0.8 <= delta <= 4.5
                    and gap_start > float(prev["start_s"]) + 1.5
                    and gap_start < float(cur["end_s"]) - 1.5
                ):
                    candidates.append((abs(delta), gap_start))
            if candidates:
                corrected = min(candidates)[1]
                prev["end_s"] = corrected
                cur["start_s"] = corrected

    # Gently snap non-leading vocal section starts to exact LRC/SRT lyric starts within 0.6s
    if music.lyrics_alignment_source in ("lrc", "srt") and music.lyrics:
        for idx in range(1, len(raw_items)):
            cur = raw_items[idx]
            if cur["role"] not in VOCAL_ROLES:
                continue
            nearest_ln = min(music.lyrics, key=lambda ln: abs(ln.start_s - cur["start_s"]))
            if abs(nearest_ln.start_s - cur["start_s"]) <= 0.6:
                snapped = round(nearest_ln.start_s, 3)
                if snapped > raw_items[idx - 1]["start_s"] + 1.0 and snapped < cur["end_s"] - 1.0:
                    cur["start_s"] = snapped
                    raw_items[idx - 1]["end_s"] = snapped

    # Enforce strict contiguous coverage from 0.0 to duration_s
    raw_items[0]["start_s"] = 0.0
    for idx in range(1, len(raw_items)):
        prev = raw_items[idx - 1]
        cur = raw_items[idx]
        if abs(cur["start_s"] - prev["end_s"]) > 1e-4:
            if (
                cur["role"] in VOCAL_ROLES
                and cur["start_s"] > prev["start_s"] + 1.5
                and cur["start_s"] < cur["end_s"] - 1.5
            ):
                prev["end_s"] = cur["start_s"]
            else:
                cur["start_s"] = prev["end_s"]
    raw_items[-1]["end_s"] = duration_s

    # Merge degenerate slices shorter than 1.5s
    idx = 0
    while len(raw_items) > 1 and idx < len(raw_items):
        cur = raw_items[idx]
        if (cur["end_s"] - cur["start_s"]) < 1.5:
            if idx == 0:
                raw_items[1]["start_s"] = cur["start_s"]
                raw_items.pop(0)
            else:
                raw_items[idx - 1]["end_s"] = cur["end_s"]
                raw_items.pop(idx)
                idx = max(0, idx - 1)
            continue
        idx += 1

    raw_items[0]["start_s"] = 0.0
    raw_items[-1]["end_s"] = duration_s

    # Suppress hallucinated outro if full-range RMS energy is silent (< 0.08)
    if len(raw_items) >= 2 and raw_items[-1]["role"] == "outro":
        full_avg, _ = _range_energy(
            music,
            raw_items[-1]["start_s"],
            raw_items[-1]["end_s"],
            effective_end=None,
        )
        if full_avg < 0.08:
            raw_items[-2]["end_s"] = raw_items[-1]["end_s"]
            raw_items.pop()

    effective_end = _compute_effective_audio_end(music)
    role_counts: dict[str, int] = {}
    sections: list[MusicSection] = []
    reasons: list[SectionReasonItem] = []

    for idx, item in enumerate(raw_items):
        role = item["role"]
        role_counts[role] = role_counts.get(role, 0) + 1
        if role in SINGLETON_UNNUMBERED_ROLES and role_counts[role] == 1:
            label = role
        else:
            label = f"{role}_{role_counts[role]}"

        avg_e, peak_e = _range_energy(
            music,
            item["start_s"],
            item["end_s"],
            effective_end=effective_end,
        )
        sec_id = f"sec_{idx + 1}"
        sections.append(
            MusicSection(
                id=sec_id,
                label=label,
                start_s=round(item["start_s"], 3),
                end_s=round(item["end_s"], 3),
                avg_energy=avg_e,
                peak_energy=peak_e,
                mood=MOOD_BY_ROLE.get(role, "balanced"),
            )
        )
        reasons.append(
            SectionReasonItem(
                id=sec_id,
                label=label,
                reason=item["reason"],
            )
        )

    return sections, reasons


async def refine_sections_with_llm(
    workspace: WorkspaceManager,
    llm: LLMProvider,
    slug: str,
    model: str | None = None,
) -> tuple[MusicStructure, SectionHistory, str, list[SectionReasonItem], str]:
    """Use local Qwen4 (or configured LLMProvider) to semantically verify & refine song sections."""
    cfg = workspace.get_project(slug)
    music = workspace.load_music_structure(slug)
    if music is None:
        raise ValueError("尚未分析音乐结构，请先运行乐理分析（analyze）。")

    brief = workspace.load_brief(slug)
    song_guide = workspace.get_song_structure_guide()
    system_prompt = workspace.get_section_refine_system_prompt()
    used_model = model or getattr(llm, "default_model", "local-llm")
    dsp_sections = _resolve_dsp_baseline_sections(workspace, slug, music)

    context = _build_section_refine_context(cfg, music, brief, song_guide, dsp_sections)
    target_example = {
        "summary": "保留前奏与间奏，将尾段连唱的两遍副歌拆分为 chorus_2 与 chorus_3，并将静音尾白并入终段避免伪尾奏。",
        "sections": [
            {
                "role": "intro",
                "start_s": 0.0,
                "end_s": music.lyrics[0].start_s if music.lyrics else round(min(15.0, music.duration_s * 0.2), 2),
                "reason": "首句歌词开唱前的纯器乐前奏",
            }
        ],
    }

    user_prompt = "\n".join(
        [
            f"请对歌曲《{cfg.title}》的 DSP 初版乐段进行语义校验与边界校正，输出覆盖 0.0s 到 {music.duration_s:.3f}s 全曲的完整乐段序列。",
            f"\n### 音乐数据、带时间戳歌词与 DSP 初版乐段\n{json.dumps(context, ensure_ascii=False)}",
            f"\n### 输出 JSON 结构示范\n{json.dumps(target_example, ensure_ascii=False, indent=2)}",
        ]
    )

    plan = await llm.complete_json(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        schema=RefinedSectionsPlan,
        model=model,
        temperature=0.0,
        seed=42,
        enable_thinking=True,
        reasoning_effort="medium",
    )

    refined_sections, reasons = _sanitize_refined_sections(plan, music)

    # Record snapshot BEFORE overwriting music_structure.json so existing state becomes v1 if untracked
    history = workspace.record_section_snapshot(
        slug,
        refined_sections,
        source="llm_refine",
        note=f"千问语义校正 ({len(refined_sections)} 段)",
    )
    music.sections = refined_sections
    workspace.save_music_structure(slug, music)

    return music, history, (plan.summary or "").strip(), reasons, used_model
