"""Project-level reusable character, prop, scene, and style reference assets."""

from __future__ import annotations

import secrets
import tempfile
from pathlib import Path
from typing import Literal

from mv_studio.core.workspace import WorkspaceManager, utc_now_iso
from mv_studio.providers.keyframe_planner import _infer_default_ref_label
from mv_studio.providers.upscaler import LocalImageUpscaler, UpscaleResult
from mv_studio.schemas import ProjectAssetItem, RefRole

MAX_PROJECT_ASSETS = 32


def _find_asset(assets: list[ProjectAssetItem], asset_id: str) -> tuple[int, ProjectAssetItem]:
    for idx, item in enumerate(assets):
        if item.id == asset_id:
            return idx, item
    raise FileNotFoundError(f"未找到项目共享资产：{asset_id}")


async def attach_uploaded_project_asset(
    workspace: WorkspaceManager,
    upscaler: LocalImageUpscaler,
    slug: str,
    raw_bytes: bytes,
    filename: str = "asset.png",
    auto_upscale: bool = True,
    label: str = "",
    role: RefRole | str = "subject",
    description: str = "",
    aliases: list[str] | None = None,
    enabled: bool = True,
) -> tuple[ProjectAssetItem, UpscaleResult]:
    """Validate, normalize, and persist one reusable project reference image."""
    workspace.get_project(slug)
    if not raw_bytes:
        raise ValueError("上传的项目参考图文件为空。")
    if len(raw_bytes) > 25 * 1024 * 1024:
        raise ValueError("项目参考图体积不能超过 25MB。")

    assets = workspace.load_project_assets(slug)
    if len(assets) >= MAX_PROJECT_ASSETS:
        raise ValueError(f"每个项目最多保存 {MAX_PROJECT_ASSETS} 张共享资产，请先移除部分旧图。")

    stamp = secrets.token_hex(4)
    asset_id = f"asset_{stamp}"
    ext = Path(filename or "asset.png").suffix.lower()
    if ext not in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
        ext = ".png"
    rel_path = f"assets/{asset_id}.png"
    dst_path = workspace.project_dir(slug) / rel_path
    dst_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="mv-project-asset-") as tmpdir:
        src_tmp = Path(tmpdir) / f"upload{ext}"
        src_tmp.write_bytes(raw_bytes)
        upscale_res = await upscaler.ensure_hd(
            src_tmp,
            dst_path,
            min_short_edge=768 if auto_upscale else 1,
            min_long_edge=1280 if auto_upscale else 1,
            force_upscale=False,
        )

    clean_label = (label or "").strip()[:48] or _infer_default_ref_label(filename) or "未命名资产"
    now = utc_now_iso()
    item = ProjectAssetItem(
        id=asset_id,
        path=rel_path,
        label=clean_label,
        role=role,
        source="project_asset",
        description=(description or "").strip()[:1200],
        aliases=aliases or [],
        orig_width=upscale_res.orig_width,
        orig_height=upscale_res.orig_height,
        width=upscale_res.width,
        height=upscale_res.height,
        upscaled=upscale_res.upscaled,
        upscale_method=upscale_res.method,
        enabled=enabled,
        created_at=now,
        updated_at=now,
    )
    assets.append(item)
    workspace.save_project_assets(slug, assets)
    return item, upscale_res


def update_project_asset(
    workspace: WorkspaceManager,
    slug: str,
    asset_id: str,
    *,
    label: str | None = None,
    role: RefRole | str | None = None,
    description: str | None = None,
    aliases: list[str] | None = None,
    enabled: bool | None = None,
    move: Literal["up", "down"] | None = None,
) -> ProjectAssetItem:
    assets = workspace.load_project_assets(slug)
    idx, item = _find_asset(assets, asset_id)
    if label is not None:
        cleaned = label.strip()[:48]
        if not cleaned:
            raise ValueError("资产名称不能为空。")
        item.label = cleaned
    if role is not None:
        item.role = ProjectAssetItem(role=role).role
    if description is not None:
        item.description = description.strip()[:1200]
    if aliases is not None:
        item.aliases = ProjectAssetItem(aliases=aliases).aliases
    if enabled is not None:
        item.enabled = bool(enabled)
    item.updated_at = utc_now_iso()
    assets[idx] = item

    if move in ("up", "down"):
        target_idx = idx - 1 if move == "up" else idx + 1
        if 0 <= target_idx < len(assets):
            assets[idx], assets[target_idx] = assets[target_idx], assets[idx]

    workspace.save_project_assets(slug, assets)
    return item


def delete_project_asset(workspace: WorkspaceManager, slug: str, asset_id: str) -> None:
    assets = workspace.load_project_assets(slug)
    idx, item = _find_asset(assets, asset_id)
    assets.pop(idx)
    workspace.save_project_assets(slug, assets)

    rel = item.path.strip().lstrip("/")
    if not rel:
        return
    pdir = workspace.project_dir(slug)
    asset_root = (pdir / "assets").resolve()
    target = (pdir / rel).resolve()
    try:
        target.relative_to(asset_root)
    except ValueError as exc:
        raise ValueError("项目资产图片路径非法。") from exc
    if target.is_file() and target.name != "project_assets.json":
        target.unlink()
