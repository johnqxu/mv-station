"""Step 5 FFmpeg full-MV assembly, transition compositing, SRT lyrics export, and background job manager."""

import asyncio
import json
import logging
import os
import secrets
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Awaitable, Callable, Literal

from pydantic import BaseModel, Field

from mv_studio.core.workspace import WorkspaceManager, atomic_write_text, utc_now_iso
from mv_studio.providers.upscaler import _find_binary
from mv_studio.schemas import MusicStructure, Shot, StoryboardDocument
from mv_studio.schemas.storyboard import _find_convention_media

logger = logging.getLogger(__name__)

ExportResolutionPreset = Literal["source", "720p", "1080p"]
ExportProgressCallback = Callable[[str, int, int], Awaitable[None] | None]

_XFADE_MAP: dict[str, str] = {
    "crossfade": "fade",
    "fade_black": "fadeblack",
    "flash_white": "fadewhite",
    "whip_blur": "hblur",
}

_MAX_XFADE_GROUP = 10


class ExportConfig(BaseModel):
    """Parameters controlling final MV assembly."""

    resolution: ExportResolutionPreset = "1080p"
    fps: int = Field(default=24, ge=15, le=60)
    apply_transitions: bool = True
    allow_rough_cut: bool = True
    export_srt: bool = True
    audio_bitrate: str = "192k"
    crf: int = Field(default=18, ge=12, le=30)
    filename_stem: str | None = None


class ExportRecord(BaseModel):
    """Persisted metadata record for one exported MP4 inside exports/."""

    export_id: str
    filename: str
    rel_path: str
    abs_path: str
    srt_rel_path: str | None = None
    created_at: str
    duration_s: float = 0.0
    width: int = 0
    height: int = 0
    fps: int = 24
    file_size_bytes: int = 0
    resolution: str = "1080p"
    shot_count: int = 0
    l3_count: int = 0
    fallback_count: int = 0
    apply_transitions: bool = True
    variant_id: str = ""


class ExportJobState(BaseModel):
    """Serializable background export task polled by frontend."""

    job_id: str
    slug: str
    status: Literal["running", "completed", "failed", "cancelled"] = "running"
    stage: str = "准备合成"
    progress_pct: int = 0
    done_steps: int = 0
    total_steps: int = 0
    config: ExportConfig = Field(default_factory=ExportConfig)
    created_at: str
    finished_at: str | None = None
    record: ExportRecord | None = None
    error: str | None = None


@dataclass
class _TimelineSegment:
    kind: Literal["video", "image", "black"]
    path: Path | None
    shot: Shot | None
    start_s: float
    end_s: float
    duration_s: float
    is_gap: bool = False
    fade_in_black_s: float = 0.0
    fade_out_black_s: float = 0.0
    pad_left_s: float = 0.0
    pad_right_s: float = 0.0


def _ensure_even(v: int) -> int:
    return max(2, v - (v % 2))


def resolve_export_dimensions(
    aspect_ratio: str,
    resolution: ExportResolutionPreset,
    shots: list[Shot] | None = None,
) -> tuple[int, int]:
    """Resolve even target export (width, height) for aspect ratio & preset."""
    if resolution == "source" and shots:
        for s in shots:
            if s.video.width > 0 and s.video.height > 0:
                return _ensure_even(s.video.width), _ensure_even(s.video.height)

    is_vertical = (aspect_ratio or "16:9") == "9:16"
    if resolution == "720p":
        return (720, 1280) if is_vertical else (1280, 720)
    if resolution == "source":
        return (576, 1024) if is_vertical else (1024, 576)
    return (1080, 1920) if is_vertical else (1920, 1080)


def _format_srt_ts(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000.0)))
    hh = ms_total // 3_600_000
    rem = ms_total % 3_600_000
    mm = rem // 60_000
    rem = rem % 60_000
    ss = rem // 1_000
    ms = rem % 1_000
    return f"{hh:02d}:{mm:02d}:{ss:02d},{ms:03d}"


def build_srt_content(music: MusicStructure | None) -> str:
    """Serialize timed lyrics into valid UTF-8 SRT cues, returning '' when empty."""
    if music is None or not music.lyrics:
        return ""
    blocks: list[str] = []
    cue_idx = 0
    for line in music.lyrics:
        text = (line.text or "").strip()
        if not text:
            continue
        start_s = max(0.0, float(line.start_s))
        end_s = max(start_s + 0.25, float(line.end_s))
        cue_idx += 1
        blocks.append(f"{cue_idx}\n{_format_srt_ts(start_s)} --> {_format_srt_ts(end_s)}\n{text}\n")
    return "\n".join(blocks)


def _safe_under_dir(base_dir: Path, rel_path: str | None) -> Path | None:
    cleaned = (rel_path or "").strip().lstrip("/")
    if not cleaned:
        return None
    base_resolved = base_dir.resolve()
    cand = (base_resolved / cleaned).resolve()
    try:
        cand.relative_to(base_resolved)
    except ValueError:
        return None
    return cand if cand.is_file() else None


def _resolve_shot_export_source(
    project_dir: Path,
    shot: Shot,
    allow_rough_cut: bool,
) -> tuple[Literal["video", "image", "black"], Path | None]:
    """Determine best available visual asset for a shot: L3 video -> L2 keyframe -> L1 ref -> black."""
    conv_ref, conv_kfs, conv_vid = _find_convention_media(project_dir, shot.id)

    vid_path = _safe_under_dir(project_dir, shot.video.aligned_mp4)
    if vid_path is None and conv_vid:
        vid_path = _safe_under_dir(project_dir, conv_vid)
    if vid_path is not None:
        return "video", vid_path

    if not allow_rough_cut:
        raise ValueError(f"镜头 #{shot.index:02d} 尚未生成 L3 对齐视频")

    for kf in shot.keyframes:
        p = _safe_under_dir(project_dir, kf.selected_keyframe)
        if p is not None:
            return "image", p
    for rel in conv_kfs:
        p = _safe_under_dir(project_dir, rel)
        if p is not None:
            return "image", p

    for kf in shot.keyframes:
        for ref in kf.reference_images:
            p = _safe_under_dir(project_dir, ref.path)
            if p is not None:
                return "image", p
        p = _safe_under_dir(project_dir, kf.selected_ref_hd)
        if p is not None:
            return "image", p
    if conv_ref:
        p = _safe_under_dir(project_dir, conv_ref)
        if p is not None:
            return "image", p

    return "black", None


async def _run_ffmpeg_cancellable(args: list[str], op_name: str) -> None:
    ffmpeg = _find_binary("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("未检测到 ffmpeg，无法合成成片。")
    proc = await asyncio.create_subprocess_exec(
        ffmpeg,
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        _stdout, stderr = await proc.communicate()
    except asyncio.CancelledError:
        proc.kill()
        await proc.wait()
        raise
    if proc.returncode != 0:
        err = stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"{op_name} 失败（ffmpeg exit {proc.returncode}）：{err[-400:]}")


async def _probe_export_metadata(mp4_path: Path) -> tuple[float, int, int, int]:
    ffprobe = _find_binary("ffprobe")
    if not ffprobe or not mp4_path.is_file():
        return 0.0, 0, 0, 24
    proc = await asyncio.create_subprocess_exec(
        ffprobe,
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=width,height,r_avg_frame_rate:format=duration",
        "-of",
        "json",
        str(mp4_path),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, _stderr = await proc.communicate()
    except asyncio.CancelledError:
        proc.kill()
        await proc.wait()
        raise
    if proc.returncode != 0:
        return 0.0, 0, 0, 24
    try:
        data = json.loads(stdout.decode("utf-8", errors="replace"))
        streams = data.get("streams") or []
        fmt = data.get("format") or {}
        dur = float(fmt.get("duration") or 0.0)
        w = int(streams[0].get("width") or 0) if streams else 0
        h = int(streams[0].get("height") or 0) if streams else 0
        fps = 24
        rate_str = str(streams[0].get("r_avg_frame_rate") or "24/1") if streams else "24/1"
        if "/" in rate_str:
            num, den = rate_str.split("/", 1)
            if float(den) > 0:
                fps = max(1, int(round(float(num) / float(den))))
        return round(dur, 3), w, h, fps
    except Exception:
        return 0.0, 0, 0, 24


def _escape_concat_path(path: Path) -> str:
    return str(path.resolve()).replace("'", "'\\''")


async def _notify(
    cb: ExportProgressCallback | None,
    stage: str,
    done: int,
    total: int,
) -> None:
    if cb is None:
        return
    maybe = cb(stage, done, total)
    if asyncio.iscoroutine(maybe):
        await maybe


def _history_path(workspace: WorkspaceManager, slug: str) -> Path:
    return workspace.project_dir(slug) / "exports" / "history.json"


def list_exports(workspace: WorkspaceManager, slug: str) -> list[ExportRecord]:
    """List exported MP4 records stored under projects/<slug>/exports/, newest first."""
    pdir = workspace.project_dir(slug)
    exports_dir = pdir / "exports"
    hpath = _history_path(workspace, slug)

    records: list[ExportRecord] = []
    seen_files: set[str] = set()
    if hpath.is_file():
        try:
            raw = json.loads(hpath.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                for item in raw:
                    rec = ExportRecord.model_validate(item)
                    target = _safe_under_dir(exports_dir, rec.filename)
                    if target is None:
                        continue
                    rec.file_size_bytes = target.stat().st_size
                    rec.abs_path = str(target)
                    records.append(rec)
                    seen_files.add(rec.filename)
        except Exception as exc:
            logger.warning("Failed reading exports history for %s: %s", slug, exc)

    # Also surface any manually placed or untracked .mp4 files inside exports/
    if exports_dir.is_dir():
        for mp4 in sorted(exports_dir.glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True):
            if mp4.name.startswith(".") or mp4.name in seen_files:
                continue
            srt_cand = mp4.with_suffix(".srt")
            records.append(
                ExportRecord(
                    export_id=f"exp_{mp4.stem}",
                    filename=mp4.name,
                    rel_path=f"exports/{mp4.name}",
                    abs_path=str(mp4.resolve()),
                    srt_rel_path=f"exports/{srt_cand.name}" if srt_cand.is_file() else None,
                    created_at=utc_now_iso(),
                    file_size_bytes=mp4.stat().st_size,
                )
            )
    return records


def _save_export_record(workspace: WorkspaceManager, slug: str, record: ExportRecord) -> None:
    existing = [r for r in list_exports(workspace, slug) if r.filename != record.filename]
    merged = [record] + existing
    atomic_write_text(
        _history_path(workspace, slug),
        json.dumps([r.model_dump() for r in merged], ensure_ascii=False, indent=2),
    )


def resolve_export_download_file(workspace: WorkspaceManager, slug: str, filename: str) -> Path:
    """Safely resolve an exported .mp4 or .srt inside exports/."""
    clean_name = Path(filename).name
    if clean_name != filename or not clean_name or clean_name.startswith("."):
        raise ValueError("非法导出文件名。")
    ext = Path(clean_name).suffix.lower()
    if ext not in {".mp4", ".srt"}:
        raise ValueError("仅允许访问 .mp4 或 .srt 导出文件。")
    exports_dir = workspace.project_dir(slug) / "exports"
    target = _safe_under_dir(exports_dir, clean_name)
    if target is None:
        raise FileNotFoundError(f"导出文件不存在：{clean_name}")
    return target


def delete_export(workspace: WorkspaceManager, slug: str, filename: str) -> list[ExportRecord]:
    """Delete an exported .mp4 (and matching .srt) cleanly."""
    target = resolve_export_download_file(workspace, slug, filename)
    target.unlink(missing_ok=True)
    if target.suffix.lower() == ".mp4":
        srt_cand = target.with_suffix(".srt")
        if srt_cand.is_file():
            srt_cand.unlink(missing_ok=True)

    remaining = [r for r in list_exports(workspace, slug) if r.filename != target.name]
    atomic_write_text(
        _history_path(workspace, slug),
        json.dumps([r.model_dump() for r in remaining], ensure_ascii=False, indent=2),
    )
    return remaining


async def render_project_export(
    workspace: WorkspaceManager,
    slug: str,
    config: ExportConfig | None = None,
    on_progress: ExportProgressCallback | None = None,
) -> ExportRecord:
    """Assemble full MV with beat-accurate transitions, music audio, and optional SRT."""
    cfg_req = config or ExportConfig()
    ffmpeg = _find_binary("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("本机未找到 ffmpeg，请先安装 ffmpeg 再导出完整成片。")

    proj = workspace.get_project(slug)
    brief = workspace.load_brief(slug)
    music = workspace.load_music_structure(slug)
    doc = workspace.load_active_storyboard(slug)
    if doc is None or not doc.shots:
        raise ValueError("当前项目尚无生效分镜脚本，无法合成导出。")

    pdir = workspace.project_dir(slug)
    shots = sorted(doc.shots, key=lambda s: (s.start_s, s.index))
    aspect_ratio = brief.aspect_ratio or proj.aspect_ratio or "16:9"
    width, height = resolve_export_dimensions(aspect_ratio, cfg_req.resolution, shots)
    fps = cfg_req.fps

    # Resolve visual media per shot
    l3_count = 0
    fallback_count = 0
    unready_shots: list[str] = []
    resolved_sources: list[tuple[Shot, Literal["video", "image", "black"], Path | None]] = []

    for shot in shots:
        try:
            kind, asset_path = _resolve_shot_export_source(pdir, shot, allow_rough_cut=cfg_req.allow_rough_cut)
        except ValueError:
            unready_shots.append(f"#{shot.index:02d}")
            continue
        if kind == "video":
            l3_count += 1
        else:
            fallback_count += 1
        resolved_sources.append((shot, kind, asset_path))

    if unready_shots:
        preview = "、".join(unready_shots[:8])
        suffix = f" 等共 {len(unready_shots)} 镜" if len(unready_shots) > 8 else ""
        raise ValueError(
            f"以下镜头尚未生成视频成片，无法严苛导出：{preview}{suffix}。如需先出预览成片，请开启「允许关键帧垫片粗剪」。"
        )

    # Build gap-free timeline segments covering 0 -> total_duration
    segments: list[_TimelineSegment] = []
    cursor = 0.0
    for idx, (shot, kind, asset_path) in enumerate(resolved_sources):
        s0 = max(cursor, float(shot.start_s))
        s1 = max(s0 + 0.1, float(shot.end_s))
        if s0 - cursor > 0.05:
            gap_dur = round(s0 - cursor, 3)
            segments.append(
                _TimelineSegment(
                    kind="black",
                    path=None,
                    shot=None,
                    start_s=cursor,
                    end_s=s0,
                    duration_s=gap_dur,
                    is_gap=True,
                )
            )
        else:
            s0 = cursor
        dur = round(max(0.1, s1 - s0), 3)
        seg = _TimelineSegment(
            kind=kind,
            path=asset_path,
            shot=shot,
            start_s=s0,
            end_s=round(s0 + dur, 3),
            duration_s=dur,
        )
        if idx == 0 and cfg_req.apply_transitions and shot.transition_in.type == "fade_black":
            seg.fade_in_black_s = round(min(shot.transition_in.duration_s or 0.4, dur * 0.4), 3)
        if idx == len(resolved_sources) - 1 and cfg_req.apply_transitions and shot.transition_out.type == "fade_black":
            seg.fade_out_black_s = round(min(shot.transition_out.duration_s or 0.4, dur * 0.4), 3)
        segments.append(seg)
        cursor = seg.end_s

    audio_path: Path | None = None
    if proj.audio_file:
        audio_cand = _safe_under_dir(pdir, proj.audio_file)
        if audio_cand is not None:
            audio_path = audio_cand

    song_end = float(music.duration_s) if music and music.duration_s > 0 else cursor
    if song_end - cursor > 0.15:
        segments.append(
            _TimelineSegment(
                kind="black",
                path=None,
                shot=None,
                start_s=cursor,
                end_s=song_end,
                duration_s=round(song_end - cursor, 3),
                is_gap=True,
            )
        )
        cursor = song_end

    total_target_dur = round(cursor, 3)

    # Determine pairwise transitions & split into xfade groups bounded by cuts / cap
    boundaries: list[tuple[str, float]] = []
    for i in range(len(segments) - 1):
        left = segments[i]
        right = segments[i + 1]
        if not cfg_req.apply_transitions or left.is_gap or right.is_gap or left.shot is None or right.shot is None:
            boundaries.append(("cut", 0.0))
            continue

        chosen = right.shot.transition_in if right.shot.transition_in.type != "cut" else left.shot.transition_out
        xfade_name = _XFADE_MAP.get(chosen.type)
        if not xfade_name:
            boundaries.append(("cut", 0.0))
            continue
        req_dur = float(chosen.duration_s) if chosen.duration_s > 0 else 0.35
        eff_dur = round(min(req_dur, left.duration_s * 0.35, right.duration_s * 0.35, 1.0), 3)
        if eff_dur < 0.08:
            boundaries.append(("cut", 0.0))
        else:
            boundaries.append((xfade_name, eff_dur))

    # Build xfade groups capped at _MAX_XFADE_GROUP so no transition overlaps across group cuts
    groups: list[list[int]] = []
    current_group: list[int] = [0]
    for i in range(1, len(segments)):
        b_name, _b_dur = boundaries[i - 1]
        if b_name != "cut" and len(current_group) < _MAX_XFADE_GROUP:
            current_group.append(i)
        else:
            if b_name != "cut":
                boundaries[i - 1] = ("cut", 0.0)
            groups.append(current_group)
            current_group = [i]
    groups.append(current_group)

    # Assign zero-drift symmetric pad_left / pad_right
    for i, (_t_name, t_dur) in enumerate(boundaries):
        if t_dur > 0:
            half = round(t_dur / 2.0, 3)
            segments[i].pad_right_s = half
            segments[i + 1].pad_left_s = half

    exports_dir = pdir / "exports"
    exports_dir.mkdir(parents=True, exist_ok=True)
    stamp = utc_now_iso().replace(":", "").replace("-", "").replace("+0000", "Z").replace("T", "_")[:15]
    raw_stem = (cfg_req.filename_stem or f"{slug}_{cfg_req.resolution}_{stamp}").strip()
    clean_stem = "".join(c if c.isalnum() or c in {"-", "_"} else "_" for c in raw_stem).strip("_") or f"{slug}_export"
    out_filename = f"{clean_stem}.mp4"
    out_path = exports_dir / out_filename
    if out_path.exists():
        out_filename = f"{clean_stem}_{secrets.token_hex(2)}.mp4"
        out_path = exports_dir / out_filename

    total_work = len(segments) + sum(1 for g in groups if len(g) > 1) + 1
    done_work = 0

    with tempfile.TemporaryDirectory(prefix="mv_export_") as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        norm_paths: list[Path] = []

        # Step A: normalize every segment to exact frame-accurate H.264 clip with padding
        for idx, seg in enumerate(segments):
            await _notify(
                on_progress,
                f"标准化分镜片段 {idx + 1}/{len(segments)}...",
                done_work,
                total_work,
            )
            norm_dur = round(seg.duration_s + seg.pad_left_s + seg.pad_right_s, 3)
            seg_out = tmp_dir / f"seg_{idx:03d}.mp4"

            filters: list[str] = [
                f"scale={width}:{height}:force_original_aspect_ratio=increase",
                f"crop={width}:{height}",
                "setsar=1",
                f"fps={fps}",
                "format=yuv420p",
            ]
            if seg.fade_in_black_s > 0.05:
                filters.append(f"fade=t=in:st=0:d={seg.fade_in_black_s:.3f}")
            if seg.fade_out_black_s > 0.05:
                fade_st = max(0.0, seg.duration_s - seg.fade_out_black_s)
                filters.append(f"fade=t=out:st={fade_st:.3f}:d={seg.fade_out_black_s:.3f}")

            if seg.kind == "video" and seg.path is not None:
                stop_extra = round(seg.pad_right_s + 1.0, 3)
                if seg.pad_left_s > 0:
                    filters.append(
                        f"tpad=start_mode=clone:start_duration={seg.pad_left_s:.3f}:stop_mode=clone:stop_duration={stop_extra:.3f}"
                    )
                else:
                    filters.append(f"tpad=stop_mode=clone:stop_duration={stop_extra:.3f}")
                filters.append(f"trim=duration={norm_dur:.3f}")
                filters.append("setpts=PTS-STARTPTS")
                cmd = [
                    "-y",
                    "-v",
                    "error",
                    "-i",
                    str(seg.path),
                    "-vf",
                    ",".join(filters),
                    "-an",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-crf",
                    "14",
                    "-r",
                    str(fps),
                    "-video_track_timescale",
                    str(fps * 1000),
                    str(seg_out),
                ]
            elif seg.kind == "image" and seg.path is not None:
                cmd = [
                    "-y",
                    "-v",
                    "error",
                    "-loop",
                    "1",
                    "-framerate",
                    str(fps),
                    "-t",
                    f"{norm_dur:.3f}",
                    "-i",
                    str(seg.path),
                    "-vf",
                    ",".join(filters),
                    "-an",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-crf",
                    "14",
                    "-r",
                    str(fps),
                    "-video_track_timescale",
                    str(fps * 1000),
                    str(seg_out),
                ]
            else:
                cmd = [
                    "-y",
                    "-v",
                    "error",
                    "-f",
                    "lavfi",
                    "-t",
                    f"{norm_dur:.3f}",
                    "-i",
                    f"color=c=black:s={width}x{height}:r={fps}",
                    "-vf",
                    ",".join(filters),
                    "-an",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-crf",
                    "14",
                    "-r",
                    str(fps),
                    "-video_track_timescale",
                    str(fps * 1000),
                    str(seg_out),
                ]

            await _run_ffmpeg_cancellable(cmd, op_name=f"预处理片段 #{idx + 1}")
            norm_paths.append(seg_out)
            done_work += 1

        # Step B: composite each transition group via zero-drift xfade
        group_files: list[Path] = []
        for g_idx, grp in enumerate(groups):
            if len(grp) == 1:
                group_files.append(norm_paths[grp[0]])
                continue

            await _notify(
                on_progress,
                f"合成转场组 {g_idx + 1}/{len(groups)} ({len(grp)} 镜)...",
                done_work,
                total_work,
            )
            grp_out = tmp_dir / f"group_{g_idx:03d}.mp4"
            cmd = ["-y", "-v", "error"]
            for seg_i in grp:
                cmd.extend(["-i", str(norm_paths[seg_i])])

            filter_lines: list[str] = []
            for local_i in range(len(grp)):
                filter_lines.append(f"[{local_i}:v]settb=1/{fps * 1000},fps={fps},format=yuv420p[vin{local_i}]")

            prev_label = "vin0"
            cum_nominal_dur = segments[grp[0]].duration_s
            for local_i in range(1, len(grp)):
                prev_seg_idx = grp[local_i - 1]
                xfade_name, t_dur = boundaries[prev_seg_idx]
                offset_s = max(0.0, round(cum_nominal_dur - t_dur / 2.0, 3))
                out_label = "vout" if local_i == len(grp) - 1 else f"vx{local_i}"
                filter_lines.append(
                    f"[{prev_label}][vin{local_i}]xfade=transition={xfade_name}:duration={t_dur:.3f}:offset={offset_s:.3f}[{out_label}]"
                )
                prev_label = out_label
                cum_nominal_dur += segments[grp[local_i]].duration_s

            cmd.extend(
                [
                    "-filter_complex",
                    ";".join(filter_lines),
                    "-map",
                    "[vout]",
                    "-an",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-crf",
                    "14",
                    "-r",
                    str(fps),
                    "-video_track_timescale",
                    str(fps * 1000),
                    str(grp_out),
                ]
            )
            await _run_ffmpeg_cancellable(cmd, op_name=f"渲染转场组 #{g_idx + 1}")
            group_files.append(grp_out)
            done_work += 1

        # Step C: concat groups + mux master music track + optional SRT soft subtitles
        await _notify(on_progress, "混流音乐音轨与封装成片 MP4...", done_work, total_work)
        concat_txt = tmp_dir / "concat.txt"
        concat_txt.write_text(
            "".join(f"file '{_escape_concat_path(gf)}'\n" for gf in group_files),
            encoding="utf-8",
        )

        srt_rel_path: str | None = None
        srt_tmp_path: Path | None = None
        if cfg_req.export_srt:
            srt_text = build_srt_content(music)
            if srt_text:
                srt_filename = Path(out_filename).with_suffix(".srt").name
                srt_abs = exports_dir / srt_filename
                atomic_write_text(srt_abs, srt_text)
                srt_rel_path = f"exports/{srt_filename}"
                srt_tmp_path = srt_abs

        tmp_final_mp4 = exports_dir / f".{Path(out_filename).stem}.tmp.{secrets.token_hex(4)}.mp4"
        try:
            final_cmd = [
                "-y",
                "-v",
                "error",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_txt),
            ]
            if audio_path is not None:
                final_cmd.extend(["-i", str(audio_path)])
            if srt_tmp_path is not None:
                final_cmd.extend(["-sub_charenc", "UTF-8", "-i", str(srt_tmp_path)])

            final_cmd.extend(["-map", "0:v:0"])
            if audio_path is not None:
                final_cmd.extend(["-map", "1:a:0"])
            if srt_tmp_path is not None:
                sub_input_idx = 2 if audio_path is not None else 1
                final_cmd.extend(["-map", f"{sub_input_idx}:s:0", "-c:s", "mov_text", "-metadata:s:s:0", "language=chi"])

            final_cmd.extend(
                [
                    "-c:v",
                    "libx264",
                    "-preset",
                    "medium",
                    "-crf",
                    str(cfg_req.crf),
                    "-pix_fmt",
                    "yuv420p",
                    "-r",
                    str(fps),
                ]
            )
            if audio_path is not None:
                final_cmd.extend(["-c:a", "aac", "-b:a", cfg_req.audio_bitrate])
            final_cmd.extend(["-t", f"{total_target_dur:.3f}", "-movflags", "+faststart", str(tmp_final_mp4)])

            await _run_ffmpeg_cancellable(final_cmd, op_name="整片混流封装 MP4")
            os.replace(tmp_final_mp4, out_path)
        finally:
            if tmp_final_mp4.exists():
                tmp_final_mp4.unlink(missing_ok=True)

    probe_dur, probe_w, probe_h, probe_fps = await _probe_export_metadata(out_path)
    record = ExportRecord(
        export_id=f"exp_{secrets.token_hex(4)}",
        filename=out_filename,
        rel_path=f"exports/{out_filename}",
        abs_path=str(out_path.resolve()),
        srt_rel_path=srt_rel_path,
        created_at=utc_now_iso(),
        duration_s=probe_dur or total_target_dur,
        width=probe_w or width,
        height=probe_h or height,
        fps=probe_fps or fps,
        file_size_bytes=out_path.stat().st_size,
        resolution=cfg_req.resolution,
        shot_count=len(resolved_sources),
        l3_count=l3_count,
        fallback_count=fallback_count,
        apply_transitions=cfg_req.apply_transitions,
        variant_id=doc.variant_id,
    )
    _save_export_record(workspace, slug, record)
    await _notify(on_progress, "导出完成", total_work, total_work)
    return record


class ExportJobManager:
    """Manages per-project background FFmpeg full-MV export tasks."""

    def __init__(self, workspace: WorkspaceManager) -> None:
        self.workspace = workspace
        self._jobs_by_slug: dict[str, ExportJobState] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}

    def get_job(self, slug: str) -> ExportJobState | None:
        return self._jobs_by_slug.get(slug)

    def discard_project(self, slug: str) -> None:
        """Drop finished job state after the project's media has been replaced."""
        self._jobs_by_slug.pop(slug, None)
        self._tasks.pop(slug, None)

    async def start_export(
        self,
        slug: str,
        config: ExportConfig | None = None,
    ) -> tuple[ExportJobState, bool]:
        self.workspace.get_project(slug)
        existing = self._jobs_by_slug.get(slug)
        existing_task = self._tasks.get(slug)
        if existing is not None and existing.status == "running" and existing_task and not existing_task.done():
            return existing, False

        cfg_req = config or ExportConfig()
        # Validate upfront so immediate 400 errors surface cleanly on POST
        doc = self.workspace.load_active_storyboard(slug)
        if doc is None or not doc.shots:
            raise ValueError("当前项目尚无生效分镜脚本，无法导出。")
        if not cfg_req.allow_rough_cut:
            pdir = self.workspace.project_dir(slug)
            missing = []
            for s in doc.shots:
                try:
                    _resolve_shot_export_source(pdir, s, allow_rough_cut=False)
                except ValueError:
                    missing.append(f"#{s.index:02d}")
            if missing:
                preview = "、".join(missing[:8])
                raise ValueError(
                    f"以下镜头尚未生成 L3 视频片段：{preview}。若要使用关键帧先导出粗剪预览，请开启「允许关键帧垫片粗剪」。"
                )

        job = ExportJobState(
            job_id=f"expjob_{secrets.token_hex(6)}",
            slug=slug,
            status="running",
            stage="准备合成素材...",
            progress_pct=2,
            done_steps=0,
            total_steps=len(doc.shots) + 2,
            config=cfg_req,
            created_at=utc_now_iso(),
        )
        self._jobs_by_slug[slug] = job
        task = asyncio.create_task(self._run(slug, job), name=f"mv_export_{slug}")
        self._tasks[slug] = task
        return job, True

    async def _run(self, slug: str, job: ExportJobState) -> None:
        async def _on_prog(stage: str, done: int, total: int) -> None:
            job.stage = stage
            job.done_steps = done
            job.total_steps = max(1, total)
            job.progress_pct = min(99, max(2, int(round((done / float(job.total_steps)) * 100))))

        try:
            record = await render_project_export(
                workspace=self.workspace,
                slug=slug,
                config=job.config,
                on_progress=_on_prog,
            )
            job.record = record
            job.status = "completed"
            job.stage = f"合成完成：{record.filename}"
            job.progress_pct = 100
            job.finished_at = utc_now_iso()
        except asyncio.CancelledError:
            job.status = "cancelled"
            job.stage = "已取消导出"
            job.finished_at = utc_now_iso()
        except Exception as exc:
            logger.exception("Export failed for slug=%s", slug)
            job.status = "failed"
            job.error = str(exc)
            job.stage = f"导出失败：{exc}"
            job.finished_at = utc_now_iso()

    async def cancel_job(self, slug: str) -> ExportJobState | None:
        job = self._jobs_by_slug.get(slug)
        if job is None:
            return None
        task = self._tasks.get(slug)
        if task is not None and not task.done():
            task.cancel()
        if job.status == "running":
            job.status = "cancelled"
            job.stage = "正在停止导出..."
            job.finished_at = utc_now_iso()
        return job

    async def shutdown(self) -> None:
        for task in list(self._tasks.values()):
            if not task.done():
                task.cancel()
        for task in list(self._tasks.values()):
            try:
                await task
            except BaseException:
                pass
        self._tasks.clear()
