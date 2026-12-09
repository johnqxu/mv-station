#!/usr/bin/env python3
"""Persistent CN-CLIP + ChromaDB worker process run inside the gallery .venv."""

import contextlib
import glob
import json
import os
import sys
from pathlib import Path

_REAL_STDOUT = sys.stdout
# Prevent noisy HF/torch/Chroma logs from corrupting the JSON-lines protocol on stdout.
sys.stdout = sys.stderr

MODEL_ID = "OFA-Sys/chinese-clip-vit-base-patch16"


def _emit(payload: dict) -> None:
    _REAL_STDOUT.write(json.dumps(payload, ensure_ascii=False) + "\n")
    _REAL_STDOUT.flush()


class GalleryRuntime:
    def __init__(self, gallery_root: Path) -> None:
        self.root = gallery_root.resolve()
        self.db_dir = self.root / ".index" / "chroma"
        self.hf_dir = self.root / ".index" / "hf"
        os.environ.setdefault("HF_HOME", str(self.hf_dir))
        os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
        self._proc = None
        self._model = None
        self._torch = None
        self._pil_image = None
        self._client = None

    def _get_collection(self):
        import chromadb

        if self._client is None:
            self._client = chromadb.PersistentClient(path=str(self.db_dir))
        return self._client.get_collection("gallery")

    def _ensure_clip(self):
        if self._model is not None and self._proc is not None:
            return
        import torch
        from PIL import Image
        from transformers import ChineseCLIPModel, ChineseCLIPProcessor

        with contextlib.redirect_stdout(sys.stderr):
            snaps = sorted(
                glob.glob(
                    str(
                        self.hf_dir
                        / "hub"
                        / "models--OFA-Sys--chinese-clip-vit-base-patch16"
                        / "snapshots"
                        / "*"
                    )
                )
            )
            model_src = snaps[-1] if snaps else MODEL_ID
            local_only = bool(snaps)
            self._proc = ChineseCLIPProcessor.from_pretrained(
                model_src,
                local_files_only=local_only,
            )
            self._model = ChineseCLIPModel.from_pretrained(
                model_src,
                local_files_only=local_only,
            ).eval()
        self._torch = torch
        self._pil_image = Image

    def handle_info(self) -> dict:
        coll = self._get_collection()
        total = coll.count()
        data = coll.get(include=["metadatas"])
        counts: dict[tuple[str, str, str], dict] = {}
        branches: set[str] = set()
        for meta in data.get("metadatas") or []:
            if not isinstance(meta, dict):
                continue
            top = str(meta.get("top") or "")
            branch = str(meta.get("branch") or "")
            topic = str(meta.get("topic") or "")
            rel = str(meta.get("path") or "")
            is_noise = bool(meta.get("noise", False))
            if (
                branch
                and not is_noise
                and not branch.startswith("_")
                and Path(branch).suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff"}
            ):
                branches.add(branch)
            key = (top, branch, topic)
            entry = counts.get(key)
            if entry is None:
                parent_rel = Path(rel).parent.as_posix() if rel else ""
                if parent_rel == ".":
                    parent_rel = ""
                counts[key] = {
                    "top": top,
                    "branch": branch,
                    "topic": topic,
                    "count": 1,
                    "dir_hint": parent_rel,
                }
            else:
                entry["count"] += 1

        topics = sorted(
            counts.values(),
            key=lambda item: (item["top"], item["branch"], item["topic"]),
        )
        return {
            "ok": True,
            "count": total,
            "branches": sorted(branches),
            "topics": topics,
        }

    def _build_where(self, branch: str | None, topic: str | None, no_noise: bool):
        conds: list[dict] = []
        if branch:
            conds.append({"branch": {"$eq": branch}})
        if topic:
            conds.append({"topic": {"$eq": topic}})
        if no_noise:
            conds.append({"noise": {"$eq": False}})
        if not conds:
            return None
        if len(conds) == 1:
            return conds[0]
        return {"$and": conds}

    def _read_dimensions(self, rel_path: str) -> tuple[int, int]:
        full = (self.root / rel_path).resolve()
        if not full.is_file():
            return 0, 0
        try:
            with self._pil_image.open(full) as im:
                return int(im.width), int(im.height)
        except Exception:
            return 0, 0

    def handle_search_batch(self, items: list[dict]) -> dict:
        if not items:
            return {"ok": True, "results": []}

        self._ensure_clip()
        coll = self._get_collection()
        total_docs = coll.count()
        if total_docs == 0:
            return {"ok": True, "results": [[] for _ in items]}

        texts = [str(item.get("query") or "").strip() or "图片" for item in items]
        batch_inputs = self._proc(text=texts, padding=True, return_tensors="pt")
        with self._torch.no_grad():
            feats = self._model.get_text_features(**batch_inputs).pooler_output
            feats = feats / feats.norm(dim=-1, keepdim=True)
        embeddings = feats.numpy().tolist()

        results: list[list[dict]] = []
        for idx, item in enumerate(items):
            n = max(1, min(30, int(item.get("n") or 8)))
            branch = (item.get("branch") or "").strip() or None
            topic = (item.get("topic") or "").strip() or None
            no_noise = bool(item.get("no_noise", True))
            emb = [embeddings[idx]]

            merged: dict[str, dict] = {}

            def _run_query(where_clause):
                res = coll.query(
                    query_embeddings=emb,
                    n_results=min(n * 2, total_docs),
                    where=where_clause,
                    include=["metadatas", "distances"],
                )
                metas = (res.get("metadatas") or [[]])[0]
                dists = (res.get("distances") or [[]])[0]
                for meta, dist in zip(metas, dists):
                    if not isinstance(meta, dict):
                        continue
                    rel = str(meta.get("path") or "")
                    if not rel:
                        continue
                    full = (self.root / rel).resolve()
                    try:
                        full.relative_to(self.root)
                    except ValueError:
                        continue
                    if not full.is_file():
                        continue
                    score = round(max(0.0, 1.0 - float(dist)), 4)
                    prev = merged.get(rel)
                    if prev is None or score > prev["score"]:
                        w, h = self._read_dimensions(rel)
                        merged[rel] = {
                            "path": rel,
                            "score": score,
                            "top": str(meta.get("top") or ""),
                            "branch": str(meta.get("branch") or ""),
                            "topic": str(meta.get("topic") or ""),
                            "name": str(meta.get("name") or ""),
                            "noise": bool(meta.get("noise", False)),
                            "width": w,
                            "height": h,
                        }

            filtered_where = self._build_where(branch, topic, no_noise)
            _run_query(filtered_where)

            # Fallback to unfiltered (respecting no_noise) when filtered query is too sparse or weak
            if branch or topic:
                best_so_far = max((v["score"] for v in merged.values()), default=0.0)
                if len(merged) < n or best_so_far < 0.45:
                    _run_query(self._build_where(None, None, no_noise))

            ranked = sorted(merged.values(), key=lambda x: x["score"], reverse=True)[:n]
            results.append(ranked)

        return {"ok": True, "results": results}


def main() -> int:
    if len(sys.argv) < 2:
        _emit({"ok": False, "error": "missing gallery root argument"})
        return 1

    runtime = GalleryRuntime(Path(sys.argv[1]))
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            cmd = req.get("cmd")
            if cmd == "ping":
                _emit({"ok": True})
            elif cmd == "info":
                _emit(runtime.handle_info())
            elif cmd == "search_batch":
                _emit(runtime.handle_search_batch(req.get("queries") or []))
            else:
                _emit({"ok": False, "error": f"unknown cmd: {cmd}"})
        except Exception as exc:
            _emit({"ok": False, "error": f"{type(exc).__name__}: {exc}"})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
