"""Local CN-CLIP + ChromaDB reference gallery provider (`图库素材`)."""

import asyncio
import json
import re
from pathlib import Path
from typing import Any

from mv_studio.core.workspace import atomic_write_text

_ALLOWED_IMAGE_EXTS = frozenset({".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff"})
_SAFE_STEM_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,95}$")


class LocalGalleryProvider:
    """Manages a persistent subprocess inside the gallery venv for instant CN-CLIP vector search."""

    def __init__(self, gallery_dir: Path | None) -> None:
        self.gallery_dir = Path(gallery_dir).resolve() if gallery_dir else None
        self._worker_script = Path(__file__).resolve().with_name("_gallery_worker.py")
        self._proc: asyncio.subprocess.Process | None = None
        self._lock = asyncio.Lock()

    @property
    def venv_python(self) -> Path | None:
        if self.gallery_dir is None:
            return None
        cand = self.gallery_dir / ".venv" / "bin" / "python"
        return cand if cand.is_file() else None

    @property
    def chroma_dir(self) -> Path | None:
        if self.gallery_dir is None:
            return None
        return self.gallery_dir / ".index" / "chroma"

    def is_available(self) -> bool:
        return bool(
            self.gallery_dir
            and self.gallery_dir.is_dir()
            and self.chroma_dir
            and self.chroma_dir.is_dir()
            and self.venv_python is not None
            and self._worker_script.is_file()
        )

    async def _ensure_worker(self) -> asyncio.subprocess.Process:
        if not self.is_available():
            raise RuntimeError("本地向量参考图库不可用，请检查 ~/Works/图库素材/.index 与 .venv。")
        if self._proc is not None and self._proc.returncode is None:
            return self._proc
        assert self.venv_python is not None and self.gallery_dir is not None
        self._proc = await asyncio.create_subprocess_exec(
            str(self.venv_python),
            str(self._worker_script),
            str(self.gallery_dir),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            limit=4 * 1024 * 1024,
        )
        return self._proc

    async def _reset_worker(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is not None and proc.returncode is None:
            try:
                proc.terminate()
                await asyncio.wait_for(proc.wait(), timeout=2.0)
            except Exception:
                proc.kill()

    async def _rpc(self, payload: dict[str, Any], timeout: float = 45.0) -> dict[str, Any]:
        async with self._lock:
            last_err: Exception | None = None
            for attempt in range(2):
                proc = await self._ensure_worker()
                if proc.stdin is None or proc.stdout is None:
                    await self._reset_worker()
                    continue
                try:
                    line = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
                    proc.stdin.write(line)
                    await proc.stdin.drain()
                    raw_out = await asyncio.wait_for(proc.stdout.readline(), timeout=timeout)
                    if not raw_out:
                        stderr_tail = ""
                        if proc.stderr is not None:
                            try:
                                stderr_bytes = await asyncio.wait_for(proc.stderr.read(2048), timeout=0.5)
                                stderr_tail = stderr_bytes.decode("utf-8", errors="ignore").strip()
                            except Exception:
                                pass
                        raise RuntimeError(f"图库检索进程意外退出 {stderr_tail}".strip())
                    resp = json.loads(raw_out.decode("utf-8"))
                    if not resp.get("ok"):
                        raise RuntimeError(resp.get("error") or "图库检索返回错误")
                    return resp
                except Exception as exc:
                    last_err = exc
                    await self._reset_worker()
                    if attempt == 1:
                        break
            raise RuntimeError(f"本地向量图库查询失败：{last_err}")

    async def info(self) -> dict[str, Any]:
        return await self._rpc({"cmd": "info"}, timeout=20.0)

    async def search(
        self,
        query: str,
        *,
        branch: str | None = None,
        topic: str | None = None,
        limit: int = 8,
        no_noise: bool = True,
    ) -> list[dict[str, Any]]:
        results = await self.search_batch(
            [
                {
                    "query": query,
                    "branch": branch,
                    "topic": topic,
                    "n": limit,
                    "no_noise": no_noise,
                }
            ]
        )
        return results[0] if results else []

    async def search_batch(self, queries: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
        if not queries:
            return []
        resp = await self._rpc({"cmd": "search_batch", "queries": queries}, timeout=90.0)
        return list(resp.get("results") or [[] for _ in queries])

    def resolve_image_path(self, rel_path: str) -> Path:
        if not self.gallery_dir:
            raise FileNotFoundError("未配置参考图库目录。")
        cleaned = (rel_path or "").strip().lstrip("/")
        if not cleaned:
            raise ValueError("参考图相对路径不能为空。")
        parts = Path(cleaned).parts
        if any(part.startswith(".") or part == ".." for part in parts):
            raise PermissionError("非法参考图路径。")
        root = self.gallery_dir.resolve()
        candidate = (root / cleaned).resolve()
        try:
            candidate.relative_to(root)
        except ValueError as exc:
            raise PermissionError("参考图路径越界。") from exc
        if candidate.suffix.lower() not in _ALLOWED_IMAGE_EXTS:
            raise PermissionError("仅支持访问图库中的图片文件。")
        if not candidate.is_file():
            raise FileNotFoundError(f"图库中未找到该图片：{cleaned}")
        return candidate

    def save_wishlist_files(self, stem: str, json_text: str, md_text: str) -> dict[str, str]:
        if not self.gallery_dir or not self.gallery_dir.is_dir():
            raise RuntimeError("参考图库目录不存在，无法直接写入 requests/。")
        clean_stem = re.sub(r"[^a-zA-Z0-9._-]+", "_", (stem or "").strip()).strip("._-")
        if not clean_stem or not _SAFE_STEM_RE.match(clean_stem):
            clean_stem = "mv_ref_wishlist"
        req_dir = self.gallery_dir / "requests"
        req_dir.mkdir(parents=True, exist_ok=True)
        json_path = req_dir / f"{clean_stem}.json"
        md_path = req_dir / f"{clean_stem}.md"
        atomic_write_text(json_path, json_text)
        atomic_write_text(md_path, md_text)
        return {
            "requests_dir": str(req_dir),
            "json_path": str(json_path),
            "md_path": str(md_path),
        }

    async def close(self) -> None:
        async with self._lock:
            proc = self._proc
            self._proc = None
            if proc is not None:
                try:
                    if proc.stdin is not None:
                        proc.stdin.close()
                except Exception:
                    pass
                if proc.returncode is None:
                    try:
                        await asyncio.wait_for(proc.wait(), timeout=2.0)
                    except Exception:
                        proc.terminate()
                        try:
                            await asyncio.wait_for(proc.wait(), timeout=1.0)
                        except Exception:
                            proc.kill()
