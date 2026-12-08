"""Local image dimension probing and interpolation upscaling (FFmpeg Lanczos3+CAS / Real-ESRGAN)."""

import asyncio
import json
import os
import shutil
import struct
import tempfile
from pathlib import Path
from pydantic import BaseModel


class UpscaleResult(BaseModel):
    """Result of checking an image's resolution and optionally upscaling it to HD."""

    output_path: str
    orig_width: int
    orig_height: int
    width: int
    height: int
    upscaled: bool
    method: str = "native"


def _find_binary(name: str) -> str | None:
    found = shutil.which(name)
    if found:
        return found
    for prefix in ("/opt/homebrew/bin", "/usr/local/bin", "/usr/bin"):
        cand = Path(prefix) / name
        if cand.is_file():
            return str(cand)
    return None


def _probe_image_header(path: Path) -> tuple[int, int]:
    """Pure-Python PNG/JPEG dimension reader used if ffprobe is unavailable."""
    data = path.read_bytes()
    if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n":
        w, h = struct.unpack(">II", data[16:24])
        if w > 0 and h > 0:
            return int(w), int(h)
    if len(data) >= 4 and data[:2] == b"\xff\xd8":
        idx = 2
        n = len(data)
        while idx + 4 < n:
            if data[idx] != 0xFF:
                idx += 1
                continue
            marker = data[idx + 1]
            idx += 2
            if marker in (0xD8, 0xD9) or (0xD0 <= marker <= 0xD7):
                continue
            if idx + 2 > n:
                break
            seg_len = struct.unpack(">H", data[idx : idx + 2])[0]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB) and idx + 7 <= n:
                h, w = struct.unpack(">HH", data[idx + 3 : idx + 7])
                if w > 0 and h > 0:
                    return int(w), int(h)
            idx += seg_len
    raise ValueError(f"无法识别参考图尺寸或图片格式不受支持：{path.name}")


async def _run_exec(*cmd: str) -> tuple[int, bytes, bytes]:
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await proc.communicate()
    return proc.returncode or 0, stdout, stderr


class LocalImageUpscaler:
    """Checks image resolution and performs high-quality interpolation upscaling when needed."""

    def __init__(self) -> None:
        self.ffmpeg = _find_binary("ffmpeg")
        self.ffprobe = _find_binary("ffprobe")
        self.realesrgan = _find_binary("realesrgan-ncnn-vulkan")

    async def probe_dimensions(self, path: Path) -> tuple[int, int]:
        if self.ffprobe:
            rc, out, _err = await _run_exec(
                self.ffprobe,
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=width,height",
                "-of",
                "json",
                str(path),
            )
            if rc == 0 and out:
                try:
                    info = json.loads(out.decode("utf-8", errors="ignore"))
                    streams = info.get("streams") or []
                    if streams:
                        w = int(streams[0].get("width") or 0)
                        h = int(streams[0].get("height") or 0)
                        if w > 0 and h > 0:
                            return w, h
                except Exception:
                    pass
        return _probe_image_header(path)

    async def ensure_hd(
        self,
        src_path: str | Path,
        dst_path: str | Path,
        min_short_edge: int = 768,
        min_long_edge: int = 1280,
        max_edge: int = 2048,
        force_upscale: bool = False,
    ) -> UpscaleResult:
        src = Path(src_path).resolve()
        dst = Path(dst_path).resolve()
        if not src.is_file():
            raise FileNotFoundError(f"参考图源文件不存在：{src}")

        orig_w, orig_h = await self.probe_dimensions(src)
        min_side = min(orig_w, orig_h)
        max_side = max(orig_w, orig_h)
        needs_upscale = force_upscale or min_side < min_short_edge or max_side < min_long_edge

        target_w, target_h = orig_w, orig_h
        do_upscale = False
        if needs_upscale and max_side < max_edge:
            if force_upscale:
                scale = min(2.0, max_edge / max_side)
            else:
                scale = max(min_short_edge / min_side, min_long_edge / max_side)
                if max_side * scale > max_edge:
                    scale = max_edge / max_side
            if scale > 1.02:
                target_w = max(2, int(round(orig_w * scale / 2.0) * 2))
                target_h = max(2, int(round(orig_h * scale / 2.0) * 2))
                do_upscale = True

        dst.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=f".{dst.name}.", suffix=".png", dir=str(dst.parent))
        os.close(fd)
        tmp_out = Path(tmp_name)

        try:
            method = "native"
            if do_upscale and self.realesrgan:
                rc, _out, _err = await _run_exec(
                    self.realesrgan,
                    "-i",
                    str(src),
                    "-o",
                    str(tmp_out),
                    "-s",
                    "2",
                )
                if rc == 0 and tmp_out.is_file() and tmp_out.stat().st_size > 0:
                    method = "realesrgan"

            if method == "native":
                if not self.ffmpeg:
                    shutil.copy2(src, tmp_out)
                    os.replace(tmp_out, dst)
                    return UpscaleResult(
                        output_path=str(dst),
                        orig_width=orig_w,
                        orig_height=orig_h,
                        width=orig_w,
                        height=orig_h,
                        upscaled=False,
                        method="copy_only",
                    )

                cmd = [self.ffmpeg, "-y", "-v", "error", "-i", str(src)]
                if do_upscale:
                    vf = f"scale={target_w}:{target_h}:flags=lanczos+accurate_rnd+full_chroma_int,cas=strength=0.45,format=rgb24"
                    cmd.extend(["-vf", vf])
                    method = "lanczos_cas"
                else:
                    cmd.extend(["-vf", "format=rgb24"])
                cmd.extend(["-frames:v", "1", str(tmp_out)])

                rc, _out, err = await _run_exec(*cmd)
                if rc != 0 or not tmp_out.is_file() or tmp_out.stat().st_size == 0:
                    detail = err.decode("utf-8", errors="ignore").strip()
                    raise RuntimeError(f"FFmpeg 参考图处理失败：{detail or f'exit {rc}'}")

            final_w, final_h = await self.probe_dimensions(tmp_out)
            os.replace(tmp_out, dst)
            return UpscaleResult(
                output_path=str(dst),
                orig_width=orig_w,
                orig_height=orig_h,
                width=final_w,
                height=final_h,
                upscaled=do_upscale,
                method=method,
            )
        except Exception:
            if tmp_out.exists():
                tmp_out.unlink()
            raise
