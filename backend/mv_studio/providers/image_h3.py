"""Local MiniMax H3 Image adapter (HTTP 8004 for txt2img, generate.sh CLI for --reference)."""

import asyncio
import base64
import logging
import os
import re
import secrets
import shutil
import tempfile
from pathlib import Path
import httpx

from mv_studio.providers.base import ImageGenRequest, ReferenceSlot

_H3_IMAGE_LOCK = asyncio.Lock()
logger = logging.getLogger(__name__)


def _snap_dim(v: int) -> int:
    """Snap dimension to nearest multiple of 32 within [256, 4096] required by serve.py & CLI."""
    snapped = int(round(v / 32.0) * 32)
    return max(256, min(4096, snapped))


def _atomic_write_bytes(dest: Path, raw: bytes) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{dest.name}.", dir=str(dest.parent))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(raw)
        os.replace(tmp_name, dest)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


_REF_ROLE_HINTS: dict[str, str] = {
    "subject": "主体外观与细节",
    "scene": "场景建筑与环境",
    "style": "色调与光影氛围",
    "composition": "构图与镜头机位",
    "character": "人物外观特征",
    "first_frame": "首帧主体",
    "last_frame": "尾帧主体",
}


def _format_reference_prompt(prompt: str, references: list[ReferenceSlot] | int) -> str:
    if isinstance(references, int):
        if references <= 0:
            return prompt
        slots = [ReferenceSlot(path=f"ref_{i + 1}.png", role="subject") for i in range(references)]
    else:
        slots = list(references)

    if not slots:
        return prompt
    if re.search(r"<Picture\s+\d+>", prompt, flags=re.IGNORECASE):
        return prompt

    parts: list[str] = []
    for idx, slot in enumerate(slots, 1):
        lbl = (slot.label or "").strip()
        role_hint = _REF_ROLE_HINTS.get(slot.role, "画面特征")
        if lbl:
            parts.append(f"<Picture {idx}>（{lbl}，参考{role_hint}）")
        else:
            parts.append(f"<Picture {idx}>（参考{role_hint}）")
    joined = " 与 ".join(parts)
    return (
        f"严格依据并保留 {joined} 中的真实实体外观、比例与细节特征（自动去除参考图自带的任何文字或水印），"
        f"按以下镜头画面与光影氛围渲染：{prompt}"
    )


class H3ImageProvider:
    """Adapter calling local MiniMax H3 Image HTTP (port 8004) or multi-reference CLI."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8004",
        cli_path: Path | None = None,
        model: str = "minimax-h3-image",
        timeout_s: float = 300.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.cli_path = cli_path if cli_path and Path(cli_path).is_file() else None
        self.model = model
        self.timeout_s = timeout_s
        self.supports_multi_reference = self.cli_path is not None
        self.max_references = 16 if self.cli_path is not None else 0

    async def _generate_via_cli(
        self,
        prompt: str,
        width: int,
        height: int,
        seed: int,
        references: list[ReferenceSlot],
        out_path: Path,
    ) -> None:
        assert self.cli_path is not None
        ref_paths = [Path(r.path).resolve() for r in references]
        ref_prompt = _format_reference_prompt(prompt, references)
        logger.info(
            "H3 CLI generating %dx%d with %d reference(s): %s",
            width,
            height,
            len(ref_paths),
            [p.name for p in ref_paths],
        )
        out_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=f".{out_path.name}.", suffix=".png", dir=str(out_path.parent))
        os.close(fd)
        tmp_png = Path(tmp_name)

        cmd = [
            str(self.cli_path),
            f"--prompt={ref_prompt}",
            "--width",
            str(width),
            "--height",
            str(height),
            "--seed",
            str(seed),
            "--dit-mode",
            "stream",
            "--output",
            str(tmp_png),
        ]
        for ref in ref_paths:
            cmd.extend(["--reference", str(ref)])

        env = dict(os.environ)
        env.setdefault("H3_ASYNC", "1")
        env.setdefault("H3_PREFETCH", "1")

        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=env,
            )
            try:
                _stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=self.timeout_s)
            except asyncio.TimeoutError as exc:
                proc.kill()
                await proc.wait()
                raise RuntimeError("MiniMax H3 CLI 参考图生图超时。") from exc
            except asyncio.CancelledError:
                proc.kill()
                await proc.wait()
                raise

            if proc.returncode != 0 or not tmp_png.is_file() or tmp_png.stat().st_size == 0:
                detail = stderr.decode("utf-8", errors="ignore").strip()[-400:]
                raise RuntimeError(f"MiniMax H3 参考图生图失败：{detail or f'exit {proc.returncode}'}")

            os.replace(tmp_png, out_path)
        except BaseException:
            if tmp_png.exists():
                tmp_png.unlink()
            raise

    async def generate(self, req: ImageGenRequest) -> str:
        prompt = (req.prompt or "").replace("\0", " ").strip()
        if not prompt:
            raise ValueError("生图提示词不能为空。")

        w = _snap_dim(req.width)
        h = _snap_dim(req.height)
        used_seed = req.seed if req.seed is not None and req.seed >= 0 else secrets.randbelow(2**31)
        out_path = Path(req.output_path)

        valid_refs = [
            r.model_copy(update={"path": str(Path(r.path).resolve())})
            for r in (req.references or [])
            if r.path and Path(r.path).is_file()
        ][:16]

        if valid_refs and self.cli_path is not None:
            async with _H3_IMAGE_LOCK:
                await self._generate_via_cli(
                    prompt=prompt,
                    width=w,
                    height=h,
                    seed=used_seed,
                    references=valid_refs,
                    out_path=out_path,
                )
            return str(out_path)

        payload = {
            "model": self.model,
            "prompt": prompt,
            "size": f"{w}x{h}",
            "seed": used_seed,
            "n": 1,
            "response_format": "b64_json",
        }
        url = f"{self.base_url}/v1/images/generations"

        encoded_b64: str | None = None
        async with _H3_IMAGE_LOCK:
            async with httpx.AsyncClient(timeout=self.timeout_s) as client:
                for attempt in range(6):
                    resp = await client.post(url, json=payload)
                    if resp.status_code == 503 and attempt < 5:
                        await asyncio.sleep(2.0)
                        continue
                    if resp.status_code >= 400:
                        detail = ""
                        try:
                            detail = resp.json().get("error", {}).get("message", "")
                        except Exception:
                            detail = resp.text[:240]
                        raise RuntimeError(f"MiniMax H3 Image 返回 HTTP {resp.status_code}: {detail}")
                    data = resp.json().get("data") or []
                    if not data or not isinstance(data[0], dict) or not data[0].get("b64_json"):
                        raise RuntimeError("MiniMax H3 Image 响应缺少 data[0].b64_json。")
                    encoded_b64 = str(data[0]["b64_json"])
                    break

        if not encoded_b64:
            raise RuntimeError("MiniMax H3 Image 多次重试后仍忙 (HTTP 503)。")

        img_bytes = base64.b64decode(encoded_b64)
        _atomic_write_bytes(out_path, img_bytes)
        return str(out_path)
