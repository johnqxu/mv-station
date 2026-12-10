"""Audio intelligence engine: BPM, beats, downbeats, RMS energy, sections, and lyric alignment."""

import re
import subprocess
import tempfile
from pathlib import Path

import librosa
import numpy as np
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.ndimage import median_filter

from mv_studio.schemas import EnergyPoint, LyricLine, MusicSection, MusicStructure

LRC_TAG_RE = re.compile(r"\[(\d{1,3}):(\d{2})(?:[.:](\d{1,3}))?\]")
SRT_TIME_RE = re.compile(
    r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2})[,.](\d{3})"
)


def _load_audio_mono(audio_path: Path, sr: int = 22050) -> tuple[np.ndarray, int]:
    """Load audio as mono float32 waveform, falling back to ffmpeg decode if needed."""
    try:
        y, loaded_sr = librosa.load(str(audio_path), sr=sr, mono=True)
        if y.size > 0:
            return y.astype(np.float32), int(loaded_sr)
    except Exception:
        pass

    with tempfile.TemporaryDirectory(prefix="mvstudio-audio-") as tmpdir:
        wav_path = Path(tmpdir) / "decoded.wav"
        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            str(audio_path),
            "-ac",
            "1",
            "-ar",
            str(sr),
            "-f",
            "wav",
            str(wav_path),
        ]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        y, loaded_sr = librosa.load(str(wav_path), sr=sr, mono=True)
        return y.astype(np.float32), int(loaded_sr)


def _parse_lrc_timestamp(mm: str, ss: str, frac: str | None) -> float:
    minutes = int(mm)
    seconds = int(ss)
    if frac is None:
        ms = 0.0
    elif len(frac) == 1:
        ms = int(frac) * 0.1
    elif len(frac) == 2:
        ms = int(frac) * 0.01
    else:
        ms = int(frac[:3]) * 0.001
    return round(minutes * 60.0 + seconds + ms, 3)


def _parse_srt_timestamp(hh: str, mm: str, ss: str, ms: str) -> float:
    return round(int(hh) * 3600.0 + int(mm) * 60.0 + int(ss) + int(ms) * 0.001, 3)


def _parse_timed_lyrics_only(text: str | None, duration_s: float) -> tuple[list[LyricLine], str] | None:
    """Parse LRC or SRT timed lyrics prior to sectioning; return None if untimed/empty."""
    if not text or not text.strip():
        return None
    raw_lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not raw_lines:
        return None

    # 1. Try LRC
    lrc_entries: list[tuple[float, str]] = []
    for line in raw_lines:
        tags = list(LRC_TAG_RE.finditer(line))
        if not tags:
            continue
        lyric_body = LRC_TAG_RE.sub("", line).strip()
        if not lyric_body:
            continue
        for match in tags:
            ts = _parse_lrc_timestamp(match.group(1), match.group(2), match.group(3))
            if ts < duration_s:
                lrc_entries.append((ts, lyric_body))

    if lrc_entries:
        lrc_entries.sort(key=lambda item: item[0])
        parsed: list[LyricLine] = []
        for idx, (start_s, body) in enumerate(lrc_entries):
            next_s = lrc_entries[idx + 1][0] if idx + 1 < len(lrc_entries) else duration_s
            end_s = min(duration_s, max(start_s + 0.5, next_s))
            parsed.append(LyricLine(start_s=round(start_s, 3), end_s=round(end_s, 3), text=body))
        return parsed, "lrc"

    # 2. Try SRT
    blocks = re.split(r"\n\s*\n", text.strip())
    srt_lines: list[LyricLine] = []
    for block in blocks:
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        for i, ln in enumerate(lines):
            m = SRT_TIME_RE.search(ln)
            if m:
                start_s = _parse_srt_timestamp(m.group(1), m.group(2), m.group(3), m.group(4))
                end_s = _parse_srt_timestamp(m.group(5), m.group(6), m.group(7), m.group(8))
                body = " ".join(lines[i + 1 :]).strip()
                if body:
                    srt_lines.append(
                        LyricLine(
                            start_s=round(min(start_s, duration_s), 3),
                            end_s=round(min(max(end_s, start_s + 0.3), duration_s), 3),
                            text=body,
                        )
                    )
                break
    if srt_lines:
        srt_lines.sort(key=lambda item: item.start_s)
        return srt_lines, "srt"

    return None


def parse_lyrics(
    text: str | None,
    duration_s: float,
    sections: list[MusicSection],
) -> tuple[list[LyricLine], str]:
    """Parse LRC, SRT, or plain lyrics text into timed LyricLine items."""
    if not text or not text.strip():
        return [], "none"

    timed = _parse_timed_lyrics_only(text, duration_s)
    if timed is not None:
        return timed

    raw_lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not raw_lines:
        return [], "none"

    # Fallback: distribute plain lyrics across non-intro/outro vocal span
    vocal_start = 0.0
    vocal_end = duration_s
    if len(sections) >= 3:
        if sections[0].label == "intro":
            vocal_start = min(sections[0].end_s, duration_s * 0.25)
        if sections[-1].label == "outro":
            vocal_end = max(vocal_start + 1.0, sections[-1].start_s)

    span = max(1.0, vocal_end - vocal_start)
    step = span / len(raw_lines)
    estimated = [
        LyricLine(
            start_s=round(vocal_start + i * step, 3),
            end_s=round(min(duration_s, vocal_start + (i + 1) * step), 3),
            text=line,
        )
        for i, line in enumerate(raw_lines)
    ]
    return estimated, "plain_estimated"


def _estimate_downbeats(beats: list[float], onset_env: np.ndarray, hop_length: int, sr: int) -> list[float]:
    if len(beats) < 4:
        return beats[:]
    beat_frames = librosa.time_to_frames(np.array(beats), sr=sr, hop_length=hop_length)
    beat_frames = np.clip(beat_frames, 0, max(0, len(onset_env) - 1))
    scores = [float(np.mean(onset_env[beat_frames[phase::4]])) for phase in range(4)]
    best_phase = int(np.argmax(scores))
    return [round(beats[i], 3) for i in range(best_phase, len(beats), 4)]


def _compute_energy_curve(y: np.ndarray, sr: int, step_s: float = 0.25) -> tuple[list[EnergyPoint], np.ndarray, np.ndarray]:
    hop_length = 512
    rms = librosa.feature.rms(y=y, frame_length=2048, hop_length=hop_length)[0]
    if rms.size == 0:
        return [], np.array([0.0]), np.array([0.0])
    max_rms = float(np.percentile(rms, 99)) or float(np.max(rms)) or 1.0
    norm_rms = np.clip(rms / max_rms, 0.0, 1.0)
    times = librosa.frames_to_time(np.arange(len(norm_rms)), sr=sr, hop_length=hop_length)

    duration_s = float(len(y)) / sr
    sample_t = np.arange(0.0, duration_s + 1e-6, step_s)
    interp_rms = np.interp(sample_t, times, norm_rms)
    curve = [EnergyPoint(t=round(float(t), 2), rms=round(float(val), 4)) for t, val in zip(sample_t, interp_rms)]
    return curve, times, norm_rms


MOOD_BY_ROLE = {
    "intro": "atmospheric_opening",
    "verse": "narrative_steady",
    "pre_chorus": "building_tension",
    "chorus": "high_energy_climax",
    "interlude": "instrumental_transition",
    "bridge": "reflective_contrast",
    "outro": "fading_closure",
}


def _has_vocals_in_window(
    start_s: float,
    end_s: float,
    timed_lyrics: list[LyricLine],
    duration_s: float,
    is_lrc: bool = False,
) -> bool:
    """Return True if timed singing overlaps [start_s, end_s] (capping unclosed LRC line spans)."""
    for idx, ln in enumerate(timed_lyrics):
        is_last = idx == len(timed_lyrics) - 1
        span = ln.end_s - ln.start_s
        if (is_lrc and span > 6.0) or (is_last and ln.end_s >= duration_s - 0.05):
            effective_end = min(ln.end_s, ln.start_s + 4.8)
        else:
            effective_end = ln.end_s
        overlap = min(end_s, effective_end) - max(start_s, ln.start_s)
        if overlap >= 0.8:
            return True
    return False


def _find_effective_audio_end(
    rms_times: np.ndarray,
    norm_rms: np.ndarray,
    duration_s: float,
    silence_threshold: float = 0.08,
) -> float:
    """Find the last active non-silent timestamp so trailing silence does not skew outro energy."""
    if rms_times.size == 0 or norm_rms.size == 0:
        return duration_s
    active_idx = np.where(norm_rms >= silence_threshold)[0]
    if active_idx.size == 0:
        return duration_s
    last_t = float(rms_times[int(active_idx[-1])])
    return round(min(duration_s, last_t + 0.25), 3)


def _snap_boundaries_to_lyrics(
    split_points: list[float],
    timed_lyrics: list[LyricLine],
    duration_s: float,
    max_snap_s: float = 2.6,
) -> list[float]:
    """Align acoustic section cuts to nearby lyric phrase starts so sung lines are never split mid-phrase."""
    if not timed_lyrics or len(split_points) <= 2:
        return split_points

    snapped: list[float] = [split_points[0]]
    n_lyrics = len(timed_lyrics)

    for b in split_points[1:-1]:
        chosen = b
        matched_inside = False
        for i, ln in enumerate(timed_lyrics):
            is_last = i == n_lyrics - 1
            eff_end = min(duration_s, ln.start_s + 5.0) if (is_last and ln.end_s >= duration_s - 0.05) else ln.end_s
            if ln.start_s + 0.3 < b < eff_end - 0.3:
                matched_inside = True
                mid = (ln.start_s + eff_end) * 0.5
                next_ln = timed_lyrics[i + 1] if i + 1 < n_lyrics else None
                if b >= mid and next_ln is not None and abs(next_ln.start_s - b) <= max_snap_s:
                    chosen = next_ln.start_s
                elif abs(ln.start_s - b) <= max_snap_s:
                    chosen = ln.start_s
                elif next_ln is not None and abs(next_ln.start_s - b) <= max_snap_s:
                    chosen = next_ln.start_s
                break

        if not matched_inside:
            nearest = min(timed_lyrics, key=lambda ln: abs(ln.start_s - b))
            if abs(nearest.start_s - b) <= 1.0:
                chosen = nearest.start_s

        chosen = round(chosen, 3)
        if chosen - snapped[-1] >= 3.0 and duration_s - chosen >= 3.0:
            snapped.append(chosen)

    snapped.append(split_points[-1])
    return snapped


def _estimate_lrc_instrumental_gap_start(
    timed_lyrics: list[LyricLine],
    lyric_index: int,
    downbeats: list[float] | None = None,
    min_gap_s: float = 2.8,
) -> tuple[float, float] | None:
    """Estimate the sung-tail end inside a long LRC line span.

    LRC ``end_s`` is normally the next line's start, not the actual vocal end.
    Returns ``(gap_start, typical_line_s)`` when the remaining span is long
    enough to be an instrumental gap; nearby downbeats refine the estimate.
    """
    if lyric_index < 0 or lyric_index >= len(timed_lyrics) - 1:
        return None
    ln = timed_lyrics[lyric_index]
    non_last_spans = [
        item.end_s - item.start_s
        for item in timed_lyrics[:-1]
        if 0.5 < (item.end_s - item.start_s) <= 6.5
    ]
    # A plain median is easily biased downward by title/credit metadata and
    # short refrain lines. A mildly upper quantile better represents a full
    # sung phrase while remaining robust to unusually long instrumental spans.
    typical_line_s = float(np.percentile(non_last_spans, 65)) if non_last_spans else 4.5
    typical_line_s = min(5.2, max(3.2, typical_line_s))
    span = ln.end_s - ln.start_s
    if span < typical_line_s + min_gap_s:
        return None

    estimated_end = round(ln.start_s + typical_line_s, 3)
    gap_start = estimated_end
    candidates = [
        db
        for db in (downbeats or [])
        if abs(db - estimated_end) <= 0.8
        and (ln.start_s + 2.5) <= db <= (ln.end_s - min_gap_s)
    ]
    if candidates:
        gap_start = round(min(candidates, key=lambda db: abs(db - estimated_end)), 3)
    if ln.end_s - gap_start < min_gap_s:
        return None
    return gap_start, typical_line_s


def _insert_instrumental_interlude_splits(
    split_points: list[float],
    timed_lyrics: list[LyricLine],
    duration_s: float,
    min_gap_s: float = 3.0,
    downbeats: list[float] | None = None,
    is_lrc: bool = False,
) -> list[float]:
    """Split out >=3s instrumental turnarounds sitting between two lyric sections."""
    if not timed_lyrics or len(split_points) <= 2:
        return split_points

    result: list[float] = [split_points[0]]
    for b in split_points[1:-1]:
        if b - result[-1] >= 2.5:
            result.append(b)
        prev_lns = [ln for ln in timed_lyrics if ln.start_s <= b + 0.3]
        next_lns = [ln for ln in timed_lyrics if ln.start_s > b + 0.3]
        if prev_lns and next_lns:
            prev_ln = prev_lns[-1]
            next_ln = next_lns[0]
            if is_lrc:
                estimated = _estimate_lrc_instrumental_gap_start(
                    timed_lyrics,
                    len(prev_lns) - 1,
                    downbeats=downbeats,
                    min_gap_s=min_gap_s,
                )
                if estimated is not None:
                    gap_start = estimated[0]
                    # Preserve a short sung/tail fragment before the instrumental gap;
                    # the role labeller can merge it back into the preceding vocal section.
                    if (
                        gap_start - result[-1] >= 0.75
                        and next_ln.start_s - gap_start >= min_gap_s
                        and duration_s - gap_start >= 3.0
                    ):
                        result.append(round(gap_start, 3))
            if (b - prev_ln.start_s) >= 3.0 and (next_ln.start_s - b) >= min_gap_s:
                cand = round(next_ln.start_s, 3)
                if cand - result[-1] >= min_gap_s and duration_s - cand >= 3.0:
                    result.append(cand)

    result.append(split_points[-1])
    return result


def _label_sections(
    raw_sections: list[tuple[float, float, float, float]],
    duration_s: float,
    timed_lyrics: list[LyricLine] | None = None,
    effective_audio_end: float | None = None,
    rms_times: np.ndarray | None = None,
    norm_rms: np.ndarray | None = None,
    beats: list[float] | None = None,
    is_lrc: bool = False,
) -> list[MusicSection]:
    n = len(raw_sections)
    if n == 0:
        return [
            MusicSection(
                id="sec_1",
                label="main",
                start_s=0.0,
                end_s=round(duration_s, 3),
                avg_energy=0.5,
                peak_energy=1.0,
                mood="balanced",
            )
        ]

    has_timed = bool(timed_lyrics)
    energies = [s[2] for s in raw_sections]
    med_energy = float(np.median(energies))

    # Determine coarse role for each raw acoustic segment
    vocal_indices: list[int] = []
    coarse: list[str] = ["verse"] * n
    for idx, (start_s, end_s, avg_e, _peak_e) in enumerate(raw_sections):
        seg_dur = end_s - start_s
        has_vocals = (
            _has_vocals_in_window(start_s, end_s, timed_lyrics, duration_s, is_lrc=is_lrc)
            if timed_lyrics
            else True
        )

        if idx == 0 and n >= 3 and ((has_timed and not has_vocals) or avg_e < max(0.55, med_energy * 0.96)):
            coarse[idx] = "intro"
        elif (
            idx == n - 1
            and n >= 3
            and avg_e >= 0.08
            and (
                (has_timed and not has_vocals and seg_dur >= 4.0)
                or (not has_timed and avg_e < max(0.55, med_energy))
            )
        ):
            coarse[idx] = "outro"
        elif has_timed and not has_vocals and seg_dur >= 3.0 and avg_e >= 0.08 and 0 < idx < n - 1:
            coarse[idx] = "interlude"
        else:
            vocal_indices.append(idx)

    # Classify vocal segments into chorus vs verse using relative energy spread
    if vocal_indices:
        v_energies = [raw_sections[i][2] for i in vocal_indices]
        e_min = min(v_energies)
        e_max = max(v_energies)
        spread = e_max - e_min
        if spread >= 0.05:
            for idx in vocal_indices:
                rel_e = (raw_sections[idx][2] - e_min) / spread
                coarse[idx] = "chorus" if rel_e >= 0.52 else "verse"
        else:
            cutoff = float(np.percentile(v_energies, 65))
            for idx in vocal_indices:
                coarse[idx] = "chorus" if raw_sections[idx][2] >= cutoff else "verse"

    # Merge adjacent segments sharing the same coarse role (unless combined span > 44s)
    merged: list[tuple[str, float, float, float, float]] = []
    for idx, (start_s, end_s, avg_e, peak_e) in enumerate(raw_sections):
        role = coarse[idx]
        if merged and merged[-1][0] == role and (end_s - merged[-1][1]) <= 44.0:
            prev_role, p_start, p_end, p_avg, p_peak = merged[-1]
            p_dur = max(0.01, p_end - p_start)
            c_dur = max(0.01, end_s - start_s)
            new_avg = (p_avg * p_dur + avg_e * c_dur) / (p_dur + c_dur)
            merged[-1] = (prev_role, p_start, end_s, new_avg, max(p_peak, peak_e))
        else:
            merged.append((role, start_s, end_s, avg_e, peak_e))

    # Fold pure trailing silence (< 0.08 avg energy) into the preceding section rather than faking an outro
    if len(merged) >= 2 and merged[-1][3] < 0.08:
        prev_role, p_s, _p_e, p_avg, p_peak = merged[-2]
        _, _, t_e, _, t_peak = merged[-1]
        merged[-2] = (prev_role, p_s, t_e, p_avg, max(p_peak, t_peak))
        merged.pop()

    # Absorb short (<6s) vocal dips sandwiched directly between two chorus segments
    i = 1
    while i < len(merged) - 1:
        role, s_t, e_t, avg_e, peak_e = merged[i]
        if (
            role == "verse"
            and (e_t - s_t) < 6.0
            and merged[i - 1][0] == "chorus"
            and merged[i + 1][0] == "chorus"
            and (merged[i + 1][2] - merged[i - 1][1]) <= 44.0
        ):
            _, p_s, p_e, p_avg, p_peak = merged[i - 1]
            _, n_s, n_e, n_avg, n_peak = merged[i + 1]
            d1, d2, d3 = max(0.01, p_e - p_s), max(0.01, e_t - s_t), max(0.01, n_e - n_s)
            comb_avg = (p_avg * d1 + avg_e * d2 + n_avg * d3) / (d1 + d2 + d3)
            merged[i - 1 : i + 2] = [("chorus", p_s, n_e, comb_avg, max(p_peak, peak_e, n_peak))]
        else:
            i += 1

    # Refine pre_chorus (rising >=6s transition immediately before chorus) and bridge
    vocal_merged_e = [m[3] for m in merged if m[0] in ("verse", "chorus")]
    if vocal_merged_e:
        vm_min, vm_max = min(vocal_merged_e), max(vocal_merged_e)
        vm_spread = vm_max - vm_min
        seen_chorus = False
        verse_seen = 0
        for idx_m, (role, s_t, e_t, avg_e, peak_e) in enumerate(merged):
            if role == "chorus":
                seen_chorus = True
                continue
            if role == "verse":
                verse_seen += 1
                dur = e_t - s_t
                rel_e = (avg_e - vm_min) / vm_spread if vm_spread >= 0.05 else 0.0
                prev_is_chorus = idx_m > 0 and merged[idx_m - 1][0] == "chorus"
                next_is_chorus = idx_m + 1 < len(merged) and merged[idx_m + 1][0] == "chorus"
                if next_is_chorus and not prev_is_chorus and 6.0 <= dur <= 14.0 and rel_e >= 0.30 and idx_m > 0:
                    merged[idx_m] = ("pre_chorus", s_t, e_t, avg_e, peak_e)
                elif seen_chorus and next_is_chorus and verse_seen >= 3 and idx_m >= len(merged) - 3 and rel_e < 0.35:
                    merged[idx_m] = ("bridge", s_t, e_t, avg_e, peak_e)

    counts: dict[str, int] = {}
    sections: list[MusicSection] = []
    for idx, (role, start_s, end_s, avg_e, peak_e) in enumerate(merged):
        if role in ("intro", "outro", "bridge"):
            label = role
        else:
            counts[role] = counts.get(role, 0) + 1
            label = f"{role}_{counts[role]}"

        sections.append(
            MusicSection(
                id=f"sec_{idx + 1}",
                label=label,
                start_s=round(start_s, 3),
                end_s=round(end_s, 3),
                avg_energy=round(avg_e, 3),
                peak_energy=round(peak_e, 3),
                mood=MOOD_BY_ROLE.get(role, "balanced"),
            )
        )
    return sections


def _segment_sections(
    y: np.ndarray,
    sr: int,
    duration_s: float,
    downbeats: list[float],
    rms_times: np.ndarray,
    norm_rms: np.ndarray,
    timed_lyrics: list[LyricLine] | None = None,
    beats: list[float] | None = None,
    is_lrc: bool = False,
) -> list[MusicSection]:
    hop_length = 512
    # Short clips don't need complex agglomerative clustering
    if duration_s < 18.0 or len(downbeats) < 4:
        split_points = [0.0]
        if duration_s >= 12.0 and downbeats:
            mid_candidates = [db for db in downbeats if 0.25 * duration_s <= db <= 0.75 * duration_s]
            if mid_candidates:
                split_points.append(mid_candidates[0])
            if duration_s >= 18.0 and len(mid_candidates) > 1:
                split_points.append(mid_candidates[-1])
        elif duration_s >= 8.0:
            split_points.append(round(duration_s * 0.4, 3))
        split_points.append(round(duration_s, 3))
    else:
        mfcc = librosa.feature.mfcc(y=y, sr=sr, n_mfcc=13, hop_length=hop_length)
        chroma = librosa.feature.chroma_cqt(y=y, sr=sr, hop_length=hop_length)
        feats = np.vstack([mfcc, chroma])

        db_frames = librosa.time_to_frames(np.array(downbeats), sr=sr, hop_length=hop_length)
        db_frames = np.unique(np.clip(db_frames, 0, feats.shape[1] - 1))
        if len(db_frames) < 4:
            split_points = [0.0, round(duration_s * 0.35, 3), round(duration_s * 0.75, 3), round(duration_s, 3)]
        else:
            bounds_frames = librosa.util.fix_frames(db_frames, x_min=0, x_max=feats.shape[1], pad=True)
            sync_feats = librosa.util.sync(feats, bounds_frames, pad=False, aggregate=np.mean).T
            sync_feats = (sync_feats - sync_feats.mean(axis=0)) / (sync_feats.std(axis=0) + 1e-6)
            target_k = max(4, min(8, int(round(duration_s / 28.0)) + 2))
            target_k = min(target_k, sync_feats.shape[0])
            if target_k >= 2 and sync_feats.shape[0] >= 3:
                linked = linkage(sync_feats, method="ward")
                labels = fcluster(linked, t=target_k, criterion="maxclust")
                labels = median_filter(labels, size=min(3, len(labels)))
                raw_bounds = [0.0]
                bound_times = librosa.frames_to_time(bounds_frames[:-1], sr=sr, hop_length=hop_length)
                for idx in range(1, len(labels)):
                    if labels[idx] != labels[idx - 1]:
                        t_bound = float(bound_times[idx])
                        if t_bound - raw_bounds[-1] >= 6.0 and duration_s - t_bound >= 5.0:
                            raw_bounds.append(round(t_bound, 3))
                raw_bounds.append(round(duration_s, 3))
                split_points = raw_bounds
            else:
                split_points = [0.0, round(duration_s, 3)]

    if timed_lyrics:
        split_points = _snap_boundaries_to_lyrics(split_points, timed_lyrics, duration_s)
        split_points = _insert_instrumental_interlude_splits(
            split_points,
            timed_lyrics,
            duration_s,
            downbeats=downbeats,
            is_lrc=is_lrc,
        )

    effective_end = _find_effective_audio_end(rms_times, norm_rms, duration_s)
    raw_sections: list[tuple[float, float, float, float]] = []
    for i in range(len(split_points) - 1):
        s_t = split_points[i]
        e_t = split_points[i + 1]
        if e_t <= s_t:
            continue
        active_hi = min(e_t, effective_end) if effective_end > s_t + 1.0 else e_t
        mask_active = (rms_times >= s_t) & (rms_times <= active_hi)
        mask_full = (rms_times >= s_t) & (rms_times <= e_t)
        seg_rms = norm_rms[mask_active] if np.any(mask_active) else (
            norm_rms[mask_full] if np.any(mask_full) else np.array([0.5])
        )
        full_rms = norm_rms[mask_full] if np.any(mask_full) else seg_rms
        raw_sections.append((s_t, e_t, float(np.mean(seg_rms)), float(np.max(full_rms))))

    return _label_sections(
        raw_sections,
        duration_s,
        timed_lyrics=timed_lyrics,
        effective_audio_end=effective_end,
        rms_times=rms_times,
        norm_rms=norm_rms,
        beats=beats,
        is_lrc=is_lrc,
    )


def _compute_waveform_peaks(y: np.ndarray, buckets: int = 400) -> list[float]:
    if y.size == 0:
        return []
    n_buckets = min(buckets, y.size)
    chunks = np.array_split(np.abs(y), n_buckets)
    peaks = np.array([float(np.max(chunk)) if chunk.size else 0.0 for chunk in chunks])
    max_p = float(np.max(peaks)) or 1.0
    return [round(float(p / max_p), 4) for p in peaks]


def analyze_audio(
    audio_path: Path,
    audio_rel_path: str,
    lyrics_text: str | None = None,
) -> MusicStructure:
    """Analyze audio tempo, beats, downbeats, RMS energy, sections, waveform, and lyrics."""
    y, sr = _load_audio_mono(audio_path, sr=22050)
    duration_s = round(float(len(y)) / sr, 3)

    hop_length = 512
    onset_env = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop_length)
    tempo, beat_frames = librosa.beat.beat_track(
        onset_envelope=onset_env,
        sr=sr,
        hop_length=hop_length,
        trim=False,
    )
    tempo_val = float(np.asarray(tempo).reshape(-1)[0]) if np.asarray(tempo).size else 120.0
    if tempo_val <= 0 or np.isnan(tempo_val):
        tempo_val = 120.0

    beat_times = librosa.frames_to_time(beat_frames, sr=sr, hop_length=hop_length)
    beats = [round(float(t), 3) for t in beat_times if 0.0 <= t <= duration_s]
    downbeats = _estimate_downbeats(beats, onset_env, hop_length, sr)

    energy_curve, rms_times, norm_rms = _compute_energy_curve(y, sr, step_s=0.25)

    # Energy surge peaks (potential Drop / punchy cut markers)
    peaks: list[float] = []
    if len(energy_curve) > 4:
        vals = np.array([pt.rms for pt in energy_curve])
        diff = np.diff(vals, prepend=vals[0])
        threshold = float(np.percentile(diff, 92))
        for i in range(1, len(energy_curve) - 1):
            if diff[i] >= max(0.12, threshold) and vals[i] >= 0.55:
                t_val = energy_curve[i].t
                if not peaks or t_val - peaks[-1] >= 2.0:
                    peaks.append(t_val)

    pre_timed = _parse_timed_lyrics_only(lyrics_text, duration_s)
    timed_lyrics = pre_timed[0] if pre_timed else None
    is_lrc = bool(pre_timed and pre_timed[1] == "lrc")

    sections = _segment_sections(
        y,
        sr,
        duration_s,
        downbeats,
        rms_times,
        norm_rms,
        timed_lyrics=timed_lyrics,
        beats=beats,
        is_lrc=is_lrc,
    )
    if pre_timed is not None:
        lyrics, lyrics_source = pre_timed
    else:
        lyrics, lyrics_source = parse_lyrics(lyrics_text, duration_s, sections)
    waveform_peaks = _compute_waveform_peaks(y, buckets=400)

    return MusicStructure(
        audio_path=audio_rel_path,
        duration_s=duration_s,
        sample_rate=sr,
        bpm=round(tempo_val, 2),
        beats=beats,
        downbeats=downbeats,
        energy_curve=energy_curve,
        peaks=peaks,
        sections=sections,
        lyrics=lyrics,
        lyrics_alignment_source=lyrics_source,
        waveform_peaks=waveform_peaks,
    )
