"""Local MiniMax H3 Video adapter (HTTP 11234 mlx-serve streaming SSE RGB24 + FFmpeg H.264)."""

import asyncio
import base64
import json
import logging
import os
import re
import secrets
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any

import httpx

from mv_studio.providers.base import (
    VideoGenRequest,
    VideoGenResult,
    VideoProgressCallback,
    VideoQualityPreset,
)
from mv_studio.providers.upscaler import _find_binary

logger = logging.getLogger(__name__)

_H3_VIDEO_LOCK = asyncio.Lock()

H3_FPS = 24
H3_FRAME_LADDER: tuple[int, ...] = tuple(17 * k + 5 for k in range(1, 14))

VIDEO_QUALITY_PRESETS: dict[str, dict[str, Any]] = {
    "turbo_preview": {
        "turbo": True,
        "steps": 4,
        "max_frames": 90,
        "label": "快速预览（Turbo 4步）",
    },
    "standard": {
        "turbo": True,
        "steps": 6,
        "max_frames": 158,
        "label": "标准成片（Turbo 6步）",
    },
    "cinema": {
        "turbo": False,
        "steps": 18,
        "max_frames": 226,
        "label": "电影精修（18步高清）",
    },
}

_PREVIEW_DIMENSIONS: dict[str, tuple[int, int]] = {
    "16:9": (768, 448),
    "9:16": (448, 768),
    "1:1": (576, 576),
    "21:9": (896, 384),
    "4:3": (640, 480),
}

_STANDARD_DIMENSIONS: dict[str, tuple[int, int]] = {
    "16:9": (1024, 576),
    "9:16": (576, 1024),
    "1:1": (768, 768),
    "21:9": (1152, 512),
    "4:3": (768, 576),
}

_DATA_KEY_PATTERN = re.compile(rb'(?:^|[{,\s])("data"\s*:\s*")')
_SSE_DATA_LINE_PREFIX = re.compile(rb"(?m)^data:\s?")
_AUDIO_DATA_STRIP_PATTERN = re.compile(rb'("audio_data"\s*:\s*")[^"]*(")')


def snap_video_dim(v: int) -> int:
    """Snap dimension to nearest multiple of 32 within [256, 1280]."""
    snapped = int(round(v / 32.0) * 32)
    return max(256, min(1280, snapped))


def resolve_video_dimensions(
    aspect_ratio: str,
    quality_preset: VideoQualityPreset = "turbo_preview",
) -> tuple[int, int]:
    """Return 32-aligned (width, height) suited to the project aspect ratio and quality tier."""
    table = _PREVIEW_DIMENSIONS if quality_preset == "turbo_preview" else _STANDARD_DIMENSIONS
    w, h = table.get(aspect_ratio or "16:9", table["16:9"])
    return snap_video_dim(w), snap_video_dim(h)


def pick_h3_num_frames(
    duration_s: float,
    quality_preset: VideoQualityPreset = "turbo_preview",
    fps: int = H3_FPS,
) -> int:
    """Pick the nearest frame count on H3's 17*k + 5 ladder capped by quality preset."""
    preset_cfg = VIDEO_QUALITY_PRESETS.get(quality_preset, VIDEO_QUALITY_PRESETS["turbo_preview"])
    max_frames = int(preset_cfg["max_frames"])
    ideal = max(H3_FRAME_LADDER[0], int(round(max(0.5, float(duration_s)) * fps)))
    target = min(ideal, max_frames)
    allowed = [f for f in H3_FRAME_LADDER if f <= max_frames] or [H3_FRAME_LADDER[0]]
    return min(allowed, key=lambda f: (abs(f - target), -f))


def _encode_image_raw_base64(path_str: str) -> str:
    path = Path(path_str)
    if not path.is_file():
        raise FileNotFoundError(f"关键帧图片不存在：{path}")
    return base64.b64encode(path.read_bytes()).decode("ascii")


def _strip_sse_prefixes(raw: bytes) -> bytes:
    text = raw.strip()
    if not text:
        return b""
    # Strip SSE comment / event / id lines and `data:` prefixes line by line
    lines: list[bytes] = []
    for line in text.splitlines():
        s = line.lstrip()
        if not s or s.startswith((b":", b"event:", b"id:", b"retry:")):
            continue
        if s.startswith(b"data:"):
            lines.append(s[5:].lstrip())
        else:
            lines.append(s)
    return b"".join(lines).strip()


def _parse_complete_meta_from_halves(pre_meta: bytes, tail_meta: bytes) -> dict[str, Any]:
    pre_clean = _strip_sse_prefixes(pre_meta)
    tail_clean = _strip_sse_prefixes(tail_meta)
    # Neutralize potentially large audio_data value while keeping valid JSON structure/commas
    tail_clean = _AUDIO_DATA_STRIP_PATTERN.sub(rb"\1\2", tail_clean)
    # Trim any trailing delimiter fragments after top-level closing brace if extra bytes slipped in
    last_brace = tail_clean.rfind(b"}")
    if last_brace != -1:
        tail_clean = tail_clean[: last_brace + 1]
    joined = pre_clean + b'"data":""' + tail_clean
    return json.loads(joined.decode("utf-8", errors="replace"))


async def _notify_progress(
    cb: VideoProgressCallback | None,
    stage: str,
    step: int,
    total: int,
) -> None:
    if cb is None:
        return
    res = cb(stage, step, total)
    if asyncio.iscoroutine(res):
        await res


async def _stream_h3_response_to_rgb(
    resp: httpx.Response,
    rgb_path: Path,
    on_progress: VideoProgressCallback | None = None,
) -> dict[str, Any]:
    """Stream SSE or JSON response from mlx-serve, writing RGB24 bytes directly to disk."""
    buf = bytearray()
    streaming_data = False
    pre_meta = bytearray()
    tail_meta = bytearray()
    collecting_tail = False
    b64_carry = b""
    complete_meta: dict[str, Any] = {}
    rgb_bytes_written = 0

    rgb_path.parent.mkdir(parents=True, exist_ok=True)
    with open(rgb_path, "wb") as rgb_file:

        def _write_b64_segment(seg: bytes) -> None:
            nonlocal b64_carry, rgb_bytes_written
            cleaned = b64_carry + seg.translate(None, b" \t\r\n")
            usable = (len(cleaned) // 4) * 4
            if usable:
                raw_rgb = base64.b64decode(cleaned[:usable])
                rgb_file.write(raw_rgb)
                rgb_bytes_written += len(raw_rgb)
            b64_carry = cleaned[usable:]

        async def _handle_small_event(raw_block: bytes) -> None:
            nonlocal complete_meta, rgb_bytes_written
            payload_bytes = _strip_sse_prefixes(raw_block)
            if not payload_bytes:
                return
            obj = json.loads(payload_bytes.decode("utf-8", errors="replace"))
            ev_type = obj.get("type")
            if ev_type == "progress":
                await _notify_progress(
                    on_progress,
                    str(obj.get("stage") or "生成中"),
                    int(obj.get("step") or 0),
                    int(obj.get("total") or 0),
                )
            elif ev_type == "error" or obj.get("error"):
                raise RuntimeError(f"H3 Video 返回错误：{obj.get('error') or obj}")
            elif ev_type == "complete" or "data" in obj:
                data_b64 = obj.pop("data", "") or ""
                obj.pop("audio_data", None)
                if data_b64:
                    raw_rgb = base64.b64decode(data_b64)
                    rgb_file.write(raw_rgb)
                    rgb_bytes_written += len(raw_rgb)
                complete_meta = obj

        async def _drain_completed_blocks() -> None:
            nonlocal buf
            while True:
                idx_nn = buf.find(b"\n\n")
                idx_rn = buf.find(b"\r\n\r\n")
                if idx_nn == -1 and idx_rn == -1:
                    break
                if idx_nn != -1 and (idx_rn == -1 or idx_nn < idx_rn):
                    sep_idx, sep_len = idx_nn, 2
                else:
                    sep_idx, sep_len = idx_rn, 4
                block = bytes(buf[:sep_idx])
                del buf[: sep_idx + sep_len]
                # Guard: if somehow a block already exceeds safe size with unparsed data, switch won't happen here
                # because we intercept before \n\n arrives; this path only sees small progress/complete blocks.
                await _handle_small_event(block)

        async for chunk in resp.aiter_bytes(chunk_size=131072):
            if not chunk:
                continue

            if collecting_tail:
                tail_meta.extend(chunk)
                continue

            if streaming_data:
                quote_idx = chunk.find(b'"')
                if quote_idx == -1:
                    _write_b64_segment(chunk)
                else:
                    _write_b64_segment(chunk[:quote_idx])
                    if b64_carry:
                        raw_rgb = base64.b64decode(b64_carry)
                        rgb_file.write(raw_rgb)
                        rgb_bytes_written += len(raw_rgb)
                        b64_carry = b""
                    streaming_data = False
                    collecting_tail = True
                    tail_meta.extend(chunk[quote_idx + 1 :])
                continue

            buf.extend(chunk)
            await _drain_completed_blocks()

            match = _DATA_KEY_PATTERN.search(buf)
            if match is not None:
                after_start = match.end(1)
                close_quote = buf.find(b'"', after_start)
                if close_quote == -1 or len(buf) > 262144:
                    pre_meta = bytearray(buf[: match.start(1)])
                    rest = bytes(buf[after_start:])
                    buf.clear()
                    if close_quote == -1:
                        _write_b64_segment(rest)
                        streaming_data = True
                    else:
                        rel_quote = close_quote - after_start
                        _write_b64_segment(rest[:rel_quote])
                        if b64_carry:
                            raw_rgb = base64.b64decode(b64_carry)
                            rgb_file.write(raw_rgb)
                            rgb_bytes_written += len(raw_rgb)
                            b64_carry = b""
                        collecting_tail = True
                        tail_meta.extend(rest[rel_quote + 1 :])
                    continue

        # EOF cleanup
        if streaming_data:
            raise RuntimeError("H3 Video SSE 流在完成帧传输前提前中断。")

        if collecting_tail:
            # Handle optional boundary where tail also ended with \n\n + trailing keepalive
            end_nn = tail_meta.find(b"\n\n")
            tail_block = bytes(tail_meta[:end_nn]) if end_nn != -1 else bytes(tail_meta)
            complete_meta = _parse_complete_meta_from_halves(bytes(pre_meta), tail_block)
            if complete_meta.get("error"):
                raise RuntimeError(f"H3 Video 返回错误：{complete_meta['error']}")
        elif buf:
            await _drain_completed_blocks()
            if buf:
                await _handle_small_event(bytes(buf))

    if rgb_bytes_written == 0:
        raise RuntimeError("H3 Video 未返回任何有效视频帧数据。")
    complete_meta["_rgb_bytes_written"] = rgb_bytes_written
    return complete_meta


async def _run_ffmpeg(args: list[str], op_name: str) -> None:
    ffmpeg = _find_binary("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("未检测到 ffmpeg，无法封装或对齐视频文件。")
    proc = await asyncio.create_subprocess_exec(
        ffmpeg,
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    _stdout, stderr = await proc.communicate()
    if proc.returncode != 0:
        err = stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"{op_name} 失败（ffmpeg exit {proc.returncode}）：{err[:400]}")


async def encode_rgb24_to_mp4(
    rgb_path: Path,
    mp4_path: Path,
    width: int,
    height: int,
    fps: int = H3_FPS,
) -> None:
    """Encode raw RGB24 binary frames into fast-start yuv420p H.264 MP4."""
    mp4_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_mp4 = mp4_path.with_name(f".{mp4_path.stem}.tmp.{secrets.token_hex(4)}.mp4")
    try:
        await _run_ffmpeg(
            [
                "-y",
                "-v",
                "error",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgb24",
                "-s",
                f"{width}x{height}",
                "-r",
                str(fps),
                "-i",
                str(rgb_path),
                "-c:v",
                "libx264",
                "-preset",
                "fast",
                "-crf",
                "18",
                "-pix_fmt",
                "yuv420p",
                "-an",
                "-movflags",
                "+faststart",
                "-f",
                "mp4",
                str(tmp_mp4),
            ],
            op_name="RGB24 转码 MP4",
        )
        os.replace(tmp_mp4, mp4_path)
    finally:
        if tmp_mp4.exists():
            tmp_mp4.unlink(missing_ok=True)


async def align_video_to_duration(
    raw_mp4: Path,
    aligned_mp4: Path,
    actual_duration_s: float,
    target_duration_s: float,
    mode: str,
    fps: int = H3_FPS,
) -> tuple[Path, float]:
    """Align raw clip to exact shot duration without losing FL2V closing frame."""
    actual = max(0.1, float(actual_duration_s))
    target = max(0.25, float(target_duration_s))
    aligned_mp4.parent.mkdir(parents=True, exist_ok=True)
    tmp_mp4 = aligned_mp4.with_name(f".{aligned_mp4.stem}.tmp.{secrets.token_hex(4)}.mp4")

    try:
        if abs(actual - target) <= 0.12:
            shutil.copy2(raw_mp4, tmp_mp4)
            os.replace(tmp_mp4, aligned_mp4)
            return aligned_mp4, 1.0

        # For T2V / I2V where raw is slightly longer than shot, trim excess tail cleanly
        if mode != "fl2v" and 0 < (actual - target) <= 1.2:
            await _run_ffmpeg(
                [
                    "-y",
                    "-v",
                    "error",
                    "-i",
                    str(raw_mp4),
                    "-t",
                    f"{target:.3f}",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "fast",
                    "-crf",
                    "18",
                    "-pix_fmt",
                    "yuv420p",
                    "-r",
                    str(fps),
                    "-an",
                    "-movflags",
                    "+faststart",
                    "-f",
                    "mp4",
                    str(tmp_mp4),
                ],
                op_name="裁剪视频时长",
            )
            os.replace(tmp_mp4, aligned_mp4)
            return aligned_mp4, 1.0

        # Preserve full trajectory (essential for FL2V so end frame lands at shot.end_s)
        pts_factor = target / actual
        speed_factor = round(actual / target, 4)
        await _run_ffmpeg(
            [
                "-y",
                "-v",
                "error",
                "-i",
                str(raw_mp4),
                "-vf",
                f"setpts={pts_factor:.6f}*PTS",
                "-r",
                str(fps),
                "-c:v",
                "libx264",
                "-preset",
                "fast",
                "-crf",
                "18",
                "-pix_fmt",
                "yuv420p",
                "-an",
                "-movflags",
                "+faststart",
                "-f",
                "mp4",
                str(tmp_mp4),
            ],
            op_name="变速对齐分镜时长",
        )
        os.replace(tmp_mp4, aligned_mp4)
        return aligned_mp4, speed_factor
    finally:
        if tmp_mp4.exists():
            tmp_mp4.unlink(missing_ok=True)


class H3VideoProvider:
    """Adapter calling local MiniMax H3 Video mlx-serve (`POST /v1/video/generations`)."""

    supported_modes: set[str] = {"t2v", "i2v", "fl2v"}
    fps: int = H3_FPS

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:11234",
        timeout_s: float = 900.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_s = timeout_s

    async def generate(
        self,
        req: VideoGenRequest,
        on_progress: VideoProgressCallback | None = None,
    ) -> VideoGenResult:
        preset = VIDEO_QUALITY_PRESETS.get(req.quality_preset, VIDEO_QUALITY_PRESETS["turbo_preview"])
        width = snap_video_dim(req.width)
        height = snap_video_dim(req.height)
        num_frames = pick_h3_num_frames(req.duration_s, req.quality_preset, fps=self.fps)
        used_seed = req.seed if req.seed is not None and req.seed >= 0 else secrets.randbelow(2**31)

        payload: dict[str, Any] = {
            "prompt": req.prompt,
            "width": width,
            "height": height,
            "num_frames": num_frames,
            "turbo": bool(preset["turbo"]),
            "steps": int(preset["steps"]),
            "seed": used_seed,
            "stream": True,
        }

        if req.mode in {"i2v", "fl2v"}:
            if not req.first_frame_path:
                raise ValueError(f"{req.mode} 模式必须提供首帧图片路径。")
            payload["first_frame_image"] = _encode_image_raw_base64(req.first_frame_path)

        if req.mode == "fl2v":
            if not req.last_frame_path:
                raise ValueError("fl2v 模式必须提供尾帧图片路径。")
            payload["last_frame_image"] = _encode_image_raw_base64(req.last_frame_path)

        out_mp4 = Path(req.output_mp4_path)
        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        started_at = time.monotonic()

        with tempfile.TemporaryDirectory(prefix="h3_vid_", dir=str(out_mp4.parent)) as tmp_dir:
            rgb_path = Path(tmp_dir) / "frames.rgb"
            timeout = httpx.Timeout(connect=10.0, read=self.timeout_s, write=60.0, pool=10.0)
            async with _H3_VIDEO_LOCK:
                await _notify_progress(on_progress, "提交生成请求", 0, int(preset["steps"]))
                async with httpx.AsyncClient(timeout=timeout) as client:
                    async with client.stream(
                        "POST",
                        f"{self.base_url}/v1/video/generations",
                        json=payload,
                    ) as resp:
                        if resp.status_code >= 400:
                            err_body = (await resp.aread()).decode("utf-8", errors="replace")
                            raise RuntimeError(
                                f"H3 Video HTTP {resp.status_code} 失败：{err_body[:400]}"
                            )
                        meta = await _stream_h3_response_to_rgb(
                            resp,
                            rgb_path,
                            on_progress=on_progress,
                        )

            out_w = int(meta.get("width") or width)
            out_h = int(meta.get("height") or height)
            out_fps = int(meta.get("fps") or self.fps)
            out_frames = int(meta.get("frames") or num_frames)

            expected_min = out_w * out_h * 3
            written = int(meta.get("_rgb_bytes_written") or 0)
            if written < expected_min:
                raise RuntimeError(
                    f"H3 Video 返回帧数据不完整（{written} < 单帧最小字节 {expected_min}）。"
                )
            if out_frames <= 0:
                out_frames = max(1, written // (out_w * out_h * 3))

            await _notify_progress(on_progress, "FFmpeg 封装 MP4", int(preset["steps"]), int(preset["steps"]))
            await encode_rgb24_to_mp4(
                rgb_path=rgb_path,
                mp4_path=out_mp4,
                width=out_w,
                height=out_h,
                fps=out_fps,
            )

        actual_duration_s = round(out_frames / max(1, out_fps), 4)
        logger.info(
            "H3 Video generated %s (%s, %dx%d, %d frames, %dfps, %.2fs) in %.1fs",
            out_mp4.name,
            req.mode,
            out_w,
            out_h,
            out_frames,
            out_fps,
            actual_duration_s,
            time.monotonic() - started_at,
        )
        return VideoGenResult(
            mp4_path=str(out_mp4),
            actual_duration_s=actual_duration_s,
            fps=out_fps,
            frames=out_frames,
        )
