"""Qwen4 reference recommendation, vector gallery matching, director confirmation, and wishlist export."""

import json
import re
import secrets
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import quote

from mv_studio.core.workspace import WorkspaceManager, utc_now_iso
from mv_studio.providers.base import LLMProvider
from mv_studio.providers.keyframe_planner import (
    _append_or_replace_reference,
    _find_keyframe,
    _find_shot_with_neighbors,
    _sync_legacy_ref_fields,
)
from mv_studio.providers.ref_gallery import LocalGalleryProvider
from mv_studio.providers.upscaler import LocalImageUpscaler
from mv_studio.schemas import (
    GalleryCandidate,
    KeyframeItem,
    KeyframeReferenceItem,
    ReferencePlanDocument,
    ReferencePlanItem,
    ReferencePlanStatus,
    RefRole,
    ShotRefPlanChunkOutput,
    StoryboardDocument,
)

DEFAULT_MATCH_THRESHOLD = 0.46


def gallery_preview_url(rel_path: str) -> str:
    cleaned = (rel_path or "").strip().lstrip("/")
    if not cleaned:
        return ""
    return f"/api/gallery/media/{quote(cleaned, safe='/')}"


def _norm_label(text: str) -> str:
    return re.sub(r"[\s\-_·:：/]+", "", (text or "").strip().lower())


def _next_plan_item_id(used_ids: set[str], counter: int = 1) -> tuple[str, int]:
    idx = max(1, counter)
    while f"req_{idx:03d}" in used_ids:
        idx += 1
    cand = f"req_{idx:03d}"
    used_ids.add(cand)
    return cand, idx + 1


def _to_gallery_candidates(hits: list[dict[str, Any]], limit: int = 8) -> list[GalleryCandidate]:
    out: list[GalleryCandidate] = []
    for hit in hits[:limit]:
        rel = str(hit.get("path") or "").strip().lstrip("/")
        if not rel:
            continue
        out.append(
            GalleryCandidate(
                path=rel,
                score=round(float(hit.get("score") or 0.0), 4),
                top=str(hit.get("top") or ""),
                branch=str(hit.get("branch") or ""),
                topic=str(hit.get("topic") or ""),
                name=str(hit.get("name") or ""),
                width=int(hit.get("width") or 0),
                height=int(hit.get("height") or 0),
                preview_url=gallery_preview_url(rel),
            )
        )
    return out


def enrich_reference_plan(plan: ReferencePlanDocument | None) -> dict[str, Any]:
    """Attach preview URLs and aggregate status counts for API & UI consumers."""
    if plan is None:
        return {
            "plan": None,
            "stats": {
                "total": 0,
                "pending": 0,
                "adopted": 0,
                "rejected": 0,
                "no_match": 0,
                "missing_count": 0,
            },
        }

    copied = plan.model_copy(deep=True)
    pending = adopted = rejected = no_match = 0
    for item in copied.items:
        for cand in item.candidates:
            cand.preview_url = gallery_preview_url(cand.path)
        if item.status == "adopted":
            adopted += 1
        elif item.status == "pending":
            pending += 1
        elif item.status == "rejected":
            rejected += 1
        else:
            no_match += 1

    return {
        "plan": copied,
        "stats": {
            "total": len(copied.items),
            "pending": pending,
            "adopted": adopted,
            "rejected": rejected,
            "no_match": no_match,
            "missing_count": rejected + no_match,
        },
    }


def _recompute_status_for_score(
    current_status: ReferencePlanStatus,
    best_score: float,
    threshold: float,
    *,
    force_reevaluate_rejected: bool = False,
    top_hit_changed: bool = False,
) -> ReferencePlanStatus:
    if current_status == "adopted":
        return "adopted"
    if current_status == "rejected" and not (force_reevaluate_rejected or top_hit_changed):
        return "rejected"
    return "pending" if best_score >= threshold else "no_match"


async def recommend_project_references(
    workspace: WorkspaceManager,
    llm: LLMProvider,
    gallery: LocalGalleryProvider | None,
    slug: str,
    *,
    shot_ids: list[str] | None = None,
    match_threshold: float = DEFAULT_MATCH_THRESHOLD,
    overwrite: bool = False,
    model: str | None = None,
) -> ReferencePlanDocument:
    """Use Qwen4 to plan visual references per shot, then vector-match against local gallery."""
    cfg = workspace.get_project(slug)
    brief = workspace.load_brief(slug)
    doc = workspace.load_active_storyboard(slug)
    if doc is None or not doc.shots:
        raise ValueError("当前项目尚无生效分镜脚本，请先在第 2 步生成文字分镜。")

    threshold = round(max(0.2, min(0.9, float(match_threshold))), 3)
    shot_by_id = {s.id: s for s in doc.shots}
    wanted_shot_ids = (
        [sid for sid in shot_ids if sid in shot_by_id] if shot_ids else [s.id for s in doc.shots]
    )
    if not wanted_shot_ids:
        raise ValueError("未找到指定分镜镜头。")
    wanted_set = set(wanted_shot_ids)

    gallery_available = bool(gallery and gallery.is_available())
    gallery_dir_str = str(gallery.gallery_dir) if gallery and gallery.gallery_dir else ""
    gallery_count = 0
    branches: list[str] = []
    topic_hints: list[dict[str, Any]] = []
    if gallery_available and gallery is not None:
        info = await gallery.info()
        gallery_count = int(info.get("count") or 0)
        branches = list(info.get("branches") or [])
        for t in info.get("topics") or []:
            if isinstance(t, dict) and not str(t.get("topic") or "").startswith("_") and not str(
                t.get("branch") or ""
            ).startswith("_"):
                topic_hints.append(
                    {
                        "branch": t.get("branch", ""),
                        "topic": t.get("topic", ""),
                        "dir_hint": t.get("dir_hint", ""),
                        "count": t.get("count", 0),
                    }
                )

    existing_plan = workspace.load_reference_plan(slug)
    kept_items: list[ReferencePlanItem] = []
    if existing_plan is not None and not overwrite:
        for item in existing_plan.items:
            if item.shot_id not in shot_by_id:
                continue
            if item.shot_id not in wanted_set:
                kept_items.append(item.model_copy(deep=True))
            elif item.status == "adopted":
                kept_items.append(item.model_copy(deep=True))

    used_ids = {item.id for item in kept_items if item.id}
    id_counter = 1
    for item in kept_items:
        item.shot_index = shot_by_id[item.shot_id].index

    target_shots = [shot_by_id[sid] for sid in wanted_shot_ids]
    target_shots.sort(key=lambda s: s.index)

    system_prompt = "\n\n".join(
        [
            workspace.get_ref_recommend_system_prompt(),
            "### 导演创作简报参考\n"
            + json.dumps(
                {
                    "project_title": cfg.title,
                    "no_protagonist": brief.no_protagonist,
                    "theme": brief.theme[:400],
                    "visual_style": brief.visual_style[:500],
                    "color_palette": brief.color_palette[:400],
                },
                ensure_ascii=False,
            ),
            "### 本地向量参考图库现状与目录树\n"
            + json.dumps(
                {
                    "gallery_available": gallery_available,
                    "total_images": gallery_count,
                    "branches": branches,
                    "topics_sample": topic_hints[:30],
                },
                ensure_ascii=False,
            ),
        ]
    )

    used_model = model or getattr(llm, "default_model", "local-llm")
    chunk_size = 8
    planned_slots: list[tuple[str, Any]] = []
    chunk_summaries: list[str] = []

    async def _plan_chunk_with_fallback(
        sub_chunk: list[Any],
        start_num: int,
    ) -> list[tuple[ShotRefPlanChunkOutput, list[Any]]]:
        shots_payload = [
            {
                "shot_id": s.id,
                "index": s.index,
                "section_id": s.section_id,
                "shot_size": s.shot_size,
                "camera_move": s.camera_move,
                "visual_desc": s.visual_desc,
                "keyframe_descs": [k.desc for k in s.keyframes[:2] if k.desc.strip()],
            }
            for s in sub_chunk
        ]
        user_prompt = "\n\n".join(
            [
                (
                    f"请为以下 {len(sub_chunk)} 条分镜（共 {len(target_shots)} 镜中的第 "
                    f"{start_num}–{start_num + len(sub_chunk) - 1} 镜）规划视觉参考图需求清单。"
                ),
                f"### 待规划分镜\n{json.dumps(shots_payload, ensure_ascii=False)}",
                "提示：同主体的多个镜头尽量复用完全一致的 `label` 与 `suggested_out_dir`，便于缺图时合并批量下载、有图时一键同步采纳；`query_zh` 请控制在 8–22 字具体画面描述。",
            ]
        )
        try:
            out = await llm.complete_json(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                schema=ShotRefPlanChunkOutput,
                model=model,
                temperature=0.3,
                enable_thinking=False,
                max_tokens=4096,
            )
            return [(out, sub_chunk)]
        except Exception as exc:
            msg = str(exc)
            is_mem_or_len = any(
                tok in msg for tok in ("507", "内存", "Insufficient", "Memory", "context", "length")
            )
            if len(sub_chunk) >= 4 and is_mem_or_len:
                mid = len(sub_chunk) // 2
                left = await _plan_chunk_with_fallback(sub_chunk[:mid], start_num)
                right = await _plan_chunk_with_fallback(sub_chunk[mid:], start_num + mid)
                return left + right
            raise

    for start in range(0, len(target_shots), chunk_size):
        chunk = target_shots[start : start + chunk_size]
        sub_results = await _plan_chunk_with_fallback(chunk, start + 1)
        for out, sub_chunk in sub_results:
            if out.summary.strip():
                chunk_summaries.append(out.summary.strip())

            chunk_ids = {s.id for s in sub_chunk}
            for raw_slot in out.items:
                target_sid = raw_slot.shot_id.strip()
                if target_sid not in chunk_ids:
                    # Fallback by index match like "shot_1" or "#1" or number
                    num_m = re.search(r"(\d+)", target_sid)
                    matched = None
                    if num_m:
                        idx_val = int(num_m.group(1))
                        matched = next((s.id for s in sub_chunk if s.index == idx_val), None)
                    target_sid = matched or sub_chunk[0].id
                planned_slots.append((target_sid, raw_slot))

    new_items: list[ReferencePlanItem] = []
    for target_sid, slot in planned_slots:
        shot = shot_by_id[target_sid]
        new_id, id_counter = _next_plan_item_id(used_ids, id_counter)
        label = (slot.label or "").strip()[:32] or (slot.query_zh or "").strip()[:16] or f"镜头{shot.index}参考"
        query_zh = (slot.query_zh or "").strip() or label
        searches = list(dict.fromkeys(s.strip() for s in slot.search_keywords if s.strip()))
        if not searches:
            searches = [query_zh]
        keeps = list(dict.fromkeys(k.strip().lower() for k in slot.keep_keywords if k.strip()))
        kf_id = shot.keyframes[0].id if shot.keyframes else ""
        branch = slot.suggested_branch.strip()
        if branches and branch and branch not in branches:
            # Keep closest substring match from gallery branches when Qwen adds extra words
            branch_hit = next((b for b in branches if b in branch or branch in b), "")
            branch = branch_hit
        out_dir = (slot.suggested_out_dir or "").strip().strip("/")
        new_items.append(
            ReferencePlanItem(
                id=new_id,
                shot_id=target_sid,
                shot_index=shot.index,
                keyframe_id=kf_id,
                label=label,
                role=slot.role,
                reason=(slot.reason or "").strip(),
                query_zh=query_zh,
                search_keywords=searches,
                keep_keywords=keeps,
                suggested_branch=branch,
                suggested_out_dir=out_dir,
                candidates=[],
                best_score=0.0,
                status="no_match",
            )
        )

    if gallery_available and gallery is not None and new_items:
        batch_queries = [
            {
                "query": item.query_zh or item.label,
                "branch": item.suggested_branch or None,
                "n": 8,
                "no_noise": True,
            }
            for item in new_items
        ]
        batch_hits = await gallery.search_batch(batch_queries)
        for item, hits in zip(new_items, batch_hits):
            cands = _to_gallery_candidates(hits, limit=8)
            item.candidates = cands
            item.best_score = round(max((c.score for c in cands), default=0.0), 4)
            item.status = "pending" if item.best_score >= threshold else "no_match"

    all_items = kept_items + new_items
    all_items.sort(key=lambda it: (it.shot_index, it.id))

    plan = ReferencePlanDocument(
        schema_version="1.0",
        project_slug=slug,
        variant_id=doc.variant_id,
        match_threshold=threshold,
        summary=" | ".join(chunk_summaries)[:400] or f"共生成 {len(all_items)} 条参考图推荐需求",
        source_model=used_model,
        gallery_dir=gallery_dir_str,
        gallery_count=gallery_count,
        updated_at=utc_now_iso(),
        items=all_items,
    )
    return workspace.save_reference_plan(slug, plan)


async def rematch_reference_plan(
    workspace: WorkspaceManager,
    gallery: LocalGalleryProvider | None,
    slug: str,
    *,
    item_id: str | None = None,
    query_zh: str | None = None,
    branch: str | None = None,
    match_threshold: float | None = None,
    only_unresolved: bool = True,
) -> ReferencePlanDocument:
    """Re-query local vector gallery for one item or unresolved items without re-running Qwen4."""
    if gallery is None or not gallery.is_available():
        raise RuntimeError("本地向量参考图库不可用，无法执行检索。")

    plan = workspace.load_reference_plan(slug)
    if plan is None:
        raise FileNotFoundError("当前项目尚未生成参考图推荐清单，请先点击「千问推荐参考图」。")

    threshold = (
        round(max(0.2, min(0.9, float(match_threshold))), 3)
        if match_threshold is not None
        else plan.match_threshold
    )
    plan.match_threshold = threshold

    info = await gallery.info()
    plan.gallery_count = int(info.get("count") or 0)
    plan.gallery_dir = str(gallery.gallery_dir or "")

    targets: list[ReferencePlanItem] = []
    if item_id:
        item = next((it for it in plan.items if it.id == item_id), None)
        if item is None:
            raise FileNotFoundError(f"未找到参考图需求项：{item_id}")
        if query_zh is not None and query_zh.strip():
            item.query_zh = query_zh.strip()
        if branch is not None:
            item.suggested_branch = branch.strip()
        targets = [item]
    else:
        for it in plan.items:
            if it.status == "adopted":
                continue
            if not only_unresolved or it.status in ("no_match", "rejected", "pending"):
                targets.append(it)

    if targets:
        queries = [
            {
                "query": it.query_zh or it.label,
                "branch": it.suggested_branch or None,
                "n": 8,
                "no_noise": True,
            }
            for it in targets
        ]
        batch_hits = await gallery.search_batch(queries)
        for it, hits in zip(targets, batch_hits):
            prev_top_path = it.candidates[0].path if it.candidates else None
            cands = _to_gallery_candidates(hits, limit=8)
            new_top_path = cands[0].path if cands else None
            it.candidates = cands
            it.best_score = round(max((c.score for c in cands), default=0.0), 4)
            it.status = _recompute_status_for_score(
                it.status,
                it.best_score,
                threshold,
                force_reevaluate_rejected=bool(item_id),
                top_hit_changed=(new_top_path != prev_top_path and new_top_path is not None),
            )

    plan.updated_at = utc_now_iso()
    return workspace.save_reference_plan(slug, plan)


async def attach_gallery_reference_to_keyframe(
    workspace: WorkspaceManager,
    gallery: LocalGalleryProvider | None,
    upscaler: LocalImageUpscaler,
    slug: str,
    shot_id: str,
    kf_id: str,
    gallery_path: str,
    *,
    label: str = "",
    role: RefRole | str = "subject",
    auto_upscale: bool = True,
    replace: bool = False,
) -> tuple[StoryboardDocument, KeyframeItem, KeyframeReferenceItem]:
    """Copy a confirmed image from the local vector gallery into project refs/ (auto-creating kf1 if needed)."""
    if gallery is None or not gallery.is_available():
        raise RuntimeError("本地向量参考图库不可用。")

    src_path = gallery.resolve_image_path(gallery_path)
    doc = workspace.load_active_storyboard(slug)
    if doc is None:
        raise ValueError("当前项目尚无生效分镜脚本。")

    shot_idx, shot, _p, _n = _find_shot_with_neighbors(doc, shot_id)
    brief = workspace.load_brief(slug)
    target_kf_id = (kf_id or "").strip()

    if not target_kf_id or not any(k.id == target_kf_id for k in shot.keyframes):
        if shot.keyframes:
            target_kf_id = shot.keyframes[0].id
        else:
            target_kf_id = f"{shot.id}_kf_1"
            shot.keyframes.append(
                KeyframeItem(
                    id=target_kf_id,
                    role="first_frame",
                    desc=shot.visual_desc,
                    use_character_anchor=not brief.no_protagonist,
                )
            )
            doc.shots[shot_idx] = shot
            workspace.save_variant(slug, doc, activate=True)

    _shot_idx2, shot2, _p2, _n2 = _find_shot_with_neighbors(doc, shot_id)
    _kf_idx, kf = _find_keyframe(shot2, target_kf_id)
    clean_kf = workspace._validate_slug(kf.id)
    stamp = secrets.token_hex(4)
    rel_path = f"refs/{clean_kf}_ref_{stamp}.png"
    dst_path = workspace.project_dir(slug) / rel_path
    dst_path.parent.mkdir(parents=True, exist_ok=True)

    min_short = 768 if auto_upscale else 1
    min_long = 1280 if auto_upscale else 1
    with tempfile.TemporaryDirectory(prefix="mv-ref-gal-") as tmpdir:
        tmp_copy = Path(tmpdir) / f"src{src_path.suffix.lower()}"
        tmp_copy.write_bytes(src_path.read_bytes())
        upscale_res = await upscaler.ensure_hd(
            tmp_copy,
            dst_path,
            min_short_edge=min_short,
            min_long_edge=min_long,
            force_upscale=False,
        )

    clean_label = (label or "").strip()[:32] or src_path.stem[:32]
    ref_item = KeyframeReferenceItem(
        id=f"ref_{stamp}",
        path=rel_path,
        label=clean_label,
        role=role,
        source="local_gallery",
        orig_width=upscale_res.orig_width,
        orig_height=upscale_res.orig_height,
        width=upscale_res.width,
        height=upscale_res.height,
        upscaled=upscale_res.upscaled,
        upscale_method=upscale_res.method,
    )
    saved_doc, updated_kf = _append_or_replace_reference(
        workspace,
        slug,
        shot_id,
        target_kf_id,
        ref_item,
        replace=replace,
    )
    return saved_doc, updated_kf, ref_item


def _detach_adopted_ref_from_shot(
    workspace: WorkspaceManager,
    slug: str,
    item: ReferencePlanItem,
) -> StoryboardDocument | None:
    """Unbind a plan item's adopted reference from its shot keyframe and remove orphaned file under refs/."""
    doc = workspace.load_active_storyboard(slug)
    if doc is None:
        return None
    updated_doc: StoryboardDocument | None = None
    removed_paths: list[str] = []
    if item.adopted_ref_id:
        try:
            s_idx, s_obj, _p, _n = _find_shot_with_neighbors(doc, item.shot_id)
            k_idx, k_obj = _find_keyframe(s_obj, item.keyframe_id)
            kept: list[KeyframeReferenceItem] = []
            for r in k_obj.reference_images:
                if r.id == item.adopted_ref_id:
                    if r.path:
                        removed_paths.append(r.path)
                else:
                    kept.append(r)
            if len(kept) != len(k_obj.reference_images):
                k_obj.reference_images = kept
                _sync_legacy_ref_fields(k_obj)
                s_obj.keyframes[k_idx] = k_obj
                doc.shots[s_idx] = s_obj
                updated_doc = workspace.save_variant(slug, doc, activate=True)
        except (FileNotFoundError, ValueError):
            pass

    if item.adopted_project_path and item.adopted_project_path not in removed_paths:
        removed_paths.append(item.adopted_project_path)

    active_doc = updated_doc or doc
    still_referenced = {
        r.path
        for s in active_doc.shots
        for kf in s.keyframes
        for r in kf.reference_images
        if r.path
    }
    pdir = workspace.project_dir(slug)
    refs_root = (pdir / "refs").resolve()
    for rel in removed_paths:
        if not rel or rel in still_referenced:
            continue
        cand = (pdir / rel.lstrip("/")).resolve()
        try:
            cand.relative_to(refs_root)
        except ValueError:
            continue
        if cand.is_file():
            cand.unlink()
    return updated_doc


async def adopt_gallery_reference(
    workspace: WorkspaceManager,
    gallery: LocalGalleryProvider | None,
    upscaler: LocalImageUpscaler,
    slug: str,
    item_id: str,
    gallery_path: str,
    *,
    keyframe_id: str | None = None,
    auto_upscale: bool = True,
    apply_to_same_label: bool = False,
) -> tuple[ReferencePlanDocument, StoryboardDocument]:
    """Director confirms a gallery hit for a plan item (and optionally all matching-label items)."""
    plan = workspace.load_reference_plan(slug)
    if plan is None:
        raise FileNotFoundError("参考图推荐清单不存在。")

    primary = next((it for it in plan.items if it.id == item_id), None)
    if primary is None:
        raise FileNotFoundError(f"未找到参考图需求项：{item_id}")

    targets = [primary]
    if apply_to_same_label and primary.label.strip():
        norm = _norm_label(primary.label)
        for it in plan.items:
            if it.id != primary.id and it.status != "adopted" and _norm_label(it.label) == norm:
                targets.append(it)

    latest_doc: StoryboardDocument | None = None
    for idx, it in enumerate(targets):
        preferred_kf = keyframe_id if (idx == 0 and keyframe_id) else it.keyframe_id
        # Remove previously adopted ref on this plan item if switching to a new image
        if it.adopted_ref_id and it.status == "adopted" and it.adopted_ref_id != "":
            _detach_adopted_ref_from_shot(workspace, slug, it)

        saved_doc, updated_kf, ref_item = await attach_gallery_reference_to_keyframe(
            workspace=workspace,
            gallery=gallery,
            upscaler=upscaler,
            slug=slug,
            shot_id=it.shot_id,
            kf_id=preferred_kf,
            gallery_path=gallery_path,
            label=it.label,
            role=it.role,
            auto_upscale=auto_upscale,
            replace=False,
        )
        latest_doc = saved_doc
        it.keyframe_id = updated_kf.id
        it.status = "adopted"
        it.adopted_gallery_path = gallery_path
        it.adopted_ref_id = ref_item.id
        it.adopted_project_path = ref_item.path
        it.reject_note = ""

    plan.updated_at = utc_now_iso()
    saved_plan = workspace.save_reference_plan(slug, plan)
    assert latest_doc is not None
    return saved_plan, latest_doc


def update_reference_plan_item(
    workspace: WorkspaceManager,
    slug: str,
    item_id: str,
    *,
    status: ReferencePlanStatus | None = None,
    reject_note: str | None = None,
    label: str | None = None,
    query_zh: str | None = None,
    search_keywords: list[str] | None = None,
    keep_keywords: list[str] | None = None,
    suggested_branch: str | None = None,
    suggested_out_dir: str | None = None,
    unadopt: bool = False,
) -> tuple[ReferencePlanDocument, StoryboardDocument | None]:
    """Reject candidates, edit metadata/keywords, or un-adopt a confirmed reference."""
    plan = workspace.load_reference_plan(slug)
    if plan is None:
        raise FileNotFoundError("参考图推荐清单不存在。")

    item = next((it for it in plan.items if it.id == item_id), None)
    if item is None:
        raise FileNotFoundError(f"未找到参考图需求项：{item_id}")

    updated_doc: StoryboardDocument | None = None
    if unadopt and item.status == "adopted":
        updated_doc = _detach_adopted_ref_from_shot(workspace, slug, item)
        item.adopted_gallery_path = None
        item.adopted_ref_id = None
        item.adopted_project_path = None
        if status is None:
            item.status = "pending" if item.best_score >= plan.match_threshold else "no_match"

    if label is not None and label.strip():
        item.label = label.strip()[:32]
    if query_zh is not None and query_zh.strip():
        item.query_zh = query_zh.strip()
    if search_keywords is not None:
        item.search_keywords = [s.strip() for s in search_keywords if s and s.strip()]
    if keep_keywords is not None:
        item.keep_keywords = [k.strip() for k in keep_keywords if k and k.strip()]
    if suggested_branch is not None:
        item.suggested_branch = suggested_branch.strip()
    if suggested_out_dir is not None:
        item.suggested_out_dir = suggested_out_dir.strip().strip("/")
    if reject_note is not None:
        item.reject_note = reject_note.strip()
    if status is not None and status != "adopted":
        item.status = status

    plan.updated_at = utc_now_iso()
    saved_plan = workspace.save_reference_plan(slug, plan)
    return saved_plan, updated_doc


async def add_manual_reference_plan_item(
    workspace: WorkspaceManager,
    gallery: LocalGalleryProvider | None,
    slug: str,
    *,
    shot_id: str,
    label: str,
    role: RefRole = "subject",
    query_zh: str = "",
    search_keywords: list[str] | None = None,
    keep_keywords: list[str] | None = None,
    suggested_branch: str = "",
    suggested_out_dir: str = "",
    reason: str = "",
) -> ReferencePlanDocument:
    """Create a manual reference requirement (immediately searches local gallery if available)."""
    doc = workspace.load_active_storyboard(slug)
    if doc is None:
        raise ValueError("当前项目尚无生效分镜脚本。")
    shot = next((s for s in doc.shots if s.id == shot_id), None)
    if shot is None:
        raise ValueError(f"未找到分镜镜头：{shot_id}")

    plan = workspace.load_reference_plan(slug)
    if plan is None:
        plan = ReferencePlanDocument(
            schema_version="1.0",
            project_slug=slug,
            variant_id=doc.variant_id,
            match_threshold=DEFAULT_MATCH_THRESHOLD,
            summary="手动创建的参考图需求清单",
            source_model="manual",
            updated_at=utc_now_iso(),
            items=[],
        )

    used_ids = {it.id for it in plan.items if it.id}
    new_id, _next = _next_plan_item_id(used_ids, len(plan.items) + 1)
    clean_label = (label or "").strip()[:32] or f"镜头{shot.index}需求"
    clean_query = (query_zh or "").strip() or clean_label
    searches = [s.strip() for s in (search_keywords or []) if s.strip()] or [clean_query]
    keeps = [k.strip().lower() for k in (keep_keywords or []) if k.strip()]

    cands: list[GalleryCandidate] = []
    best_score = 0.0
    if gallery and gallery.is_available():
        hits = await gallery.search(
            clean_query,
            branch=suggested_branch.strip() or None,
            limit=8,
            no_noise=True,
        )
        cands = _to_gallery_candidates(hits, limit=8)
        best_score = round(max((c.score for c in cands), default=0.0), 4)
        info = await gallery.info()
        plan.gallery_count = int(info.get("count") or 0)
        plan.gallery_dir = str(gallery.gallery_dir or "")

    item = ReferencePlanItem(
        id=new_id,
        shot_id=shot.id,
        shot_index=shot.index,
        keyframe_id=shot.keyframes[0].id if shot.keyframes else "",
        label=clean_label,
        role=role,
        reason=(reason or "").strip() or "导演手动补充参考图需求",
        query_zh=clean_query,
        search_keywords=searches,
        keep_keywords=keeps,
        suggested_branch=suggested_branch.strip(),
        suggested_out_dir=suggested_out_dir.strip().strip("/"),
        candidates=cands,
        best_score=best_score,
        status="pending" if best_score >= plan.match_threshold else "no_match",
    )
    plan.items.append(item)
    plan.items.sort(key=lambda it: (it.shot_index, it.id))
    plan.updated_at = utc_now_iso()
    return workspace.save_reference_plan(slug, plan)


def delete_reference_plan_item(
    workspace: WorkspaceManager,
    slug: str,
    item_id: str,
) -> ReferencePlanDocument:
    plan = workspace.load_reference_plan(slug)
    if plan is None:
        raise FileNotFoundError("参考图推荐清单不存在。")
    next_items = [it for it in plan.items if it.id != item_id]
    if len(next_items) == len(plan.items):
        raise FileNotFoundError(f"未找到参考图需求项：{item_id}")
    plan.items = next_items
    plan.updated_at = utc_now_iso()
    return workspace.save_reference_plan(slug, plan)


def build_missing_reference_wishlist(
    workspace: WorkspaceManager,
    slug: str,
    *,
    dedupe: bool = True,
    include_pending: bool = False,
) -> dict[str, Any]:
    """Compile all missing (no_match / rejected) reference needs into an agent-ready download manifest."""
    cfg = workspace.get_project(slug)
    brief = workspace.load_brief(slug)
    plan = workspace.load_reference_plan(slug)
    if plan is None:
        return {
            "schema_version": "1.0",
            "project_slug": slug,
            "project_title": cfg.title,
            "generated_at": utc_now_iso(),
            "match_threshold": DEFAULT_MATCH_THRESHOLD,
            "gallery_dir": "",
            "deduped": dedupe,
            "summary": {
                "total_plan_items": 0,
                "adopted_count": 0,
                "no_match_count": 0,
                "rejected_count": 0,
                "pending_count": 0,
                "task_count": 0,
            },
            "download_tasks": [],
        }

    included_statuses = {"no_match", "rejected"}
    if include_pending:
        included_statuses.add("pending")

    selected = [it for it in plan.items if it.status in included_statuses]
    style_hint = " / ".join(
        x for x in (brief.visual_style.strip()[:160], brief.color_palette.strip()[:120]) if x
    )

    tasks: list[dict[str, Any]] = []
    if dedupe:
        grouped: dict[tuple[str, str], list[ReferencePlanItem]] = {}
        for it in selected:
            out_dir = (it.suggested_out_dir or "").strip().strip("/") or "04-其他"
            key = (_norm_label(it.label) or it.id, out_dir)
            grouped.setdefault(key, []).append(it)

        for idx, ((_norm_k, out_dir), group) in enumerate(grouped.items(), start=1):
            searches: list[str] = []
            keeps: list[str] = []
            reasons: list[str] = []
            notes: list[str] = []
            shot_indices: list[int] = []
            shot_ids: list[str] = []
            item_ids: list[str] = []
            statuses: list[str] = []
            queries_zh: list[str] = []
            for it in group:
                item_ids.append(it.id)
                if it.shot_index and it.shot_index not in shot_indices:
                    shot_indices.append(it.shot_index)
                if it.shot_id and it.shot_id not in shot_ids:
                    shot_ids.append(it.shot_id)
                if it.status not in statuses:
                    statuses.append(it.status)
                if it.query_zh and it.query_zh not in queries_zh:
                    queries_zh.append(it.query_zh)
                for s in it.search_keywords:
                    if s and s not in searches:
                        searches.append(s)
                for k in it.keep_keywords:
                    if k and k not in keeps:
                        keeps.append(k)
                if it.reason and it.reason not in reasons:
                    reasons.append(it.reason)
                if it.reject_note and it.reject_note not in notes:
                    notes.append(it.reject_note)

            head = group[0]
            if not searches:
                searches = [head.query_zh or head.label]
            tasks.append(
                {
                    "id": f"wish_{idx:03d}",
                    "label": head.label,
                    "out": out_dir,
                    "branch": head.suggested_branch,
                    "role": head.role,
                    "status_breakdown": statuses,
                    "query_zh": queries_zh[0] if queries_zh else head.label,
                    "searches": searches[:6],
                    "keep": keeps[:10],
                    "per_cat": 12,
                    "min_short_edge": 1080,
                    "aspect_ratio": brief.aspect_ratio or cfg.aspect_ratio,
                    "reason": "；".join(reasons[:2]),
                    "director_note": "；".join(notes),
                    "visual_style_hint": style_hint,
                    "shot_indices": sorted(shot_indices),
                    "shot_ids": shot_ids,
                    "plan_item_ids": item_ids,
                }
            )
    else:
        for idx, it in enumerate(selected, start=1):
            out_dir = (it.suggested_out_dir or "").strip().strip("/") or "04-其他"
            searches = list(it.search_keywords) or [it.query_zh or it.label]
            tasks.append(
                {
                    "id": f"wish_{idx:03d}",
                    "label": it.label,
                    "out": out_dir,
                    "branch": it.suggested_branch,
                    "role": it.role,
                    "status_breakdown": [it.status],
                    "query_zh": it.query_zh or it.label,
                    "searches": searches[:6],
                    "keep": list(it.keep_keywords)[:10],
                    "per_cat": 12,
                    "min_short_edge": 1080,
                    "aspect_ratio": brief.aspect_ratio or cfg.aspect_ratio,
                    "reason": it.reason,
                    "director_note": it.reject_note,
                    "visual_style_hint": style_hint,
                    "shot_indices": [it.shot_index] if it.shot_index else [],
                    "shot_ids": [it.shot_id] if it.shot_id else [],
                    "plan_item_ids": [it.id],
                }
            )

    return {
        "schema_version": "1.0",
        "project_slug": slug,
        "project_title": cfg.title,
        "generated_at": utc_now_iso(),
        "match_threshold": plan.match_threshold,
        "gallery_dir": plan.gallery_dir,
        "deduped": dedupe,
        "summary": {
            "total_plan_items": len(plan.items),
            "adopted_count": sum(1 for i in plan.items if i.status == "adopted"),
            "no_match_count": sum(1 for i in plan.items if i.status == "no_match"),
            "rejected_count": sum(1 for i in plan.items if i.status == "rejected"),
            "pending_count": sum(1 for i in plan.items if i.status == "pending"),
            "task_count": len(tasks),
        },
        "download_tasks": tasks,
    }


def render_wishlist_markdown(wishlist: dict[str, Any]) -> str:
    """Format missing reference wishlist as actionable Markdown for human/agent review."""
    summary = wishlist.get("summary") or {}
    lines = [
        f"# 参考图缺失需求清单 · {wishlist.get('project_title', '')} ({wishlist.get('project_slug', '')})",
        "",
        f"- 生成时间：{wishlist.get('generated_at', '')}",
        f"- 向量相似度阈值：{wishlist.get('match_threshold', DEFAULT_MATCH_THRESHOLD)}",
        f"- 总需求：{summary.get('total_plan_items', 0)} · 已采纳：{summary.get('adopted_count', 0)} · 无匹配：{summary.get('no_match_count', 0)} · 未被采纳：{summary.get('rejected_count', 0)} · **待下载项：{summary.get('task_count', 0)}**",
        "",
    ]
    tasks = wishlist.get("download_tasks") or []
    if not tasks:
        lines.append("当前所有参考图需求均已采纳就绪，没有缺失项。")
        return "\n".join(lines) + "\n"

    for idx, t in enumerate(tasks, start=1):
        shots_str = ", ".join(f"#{n}" for n in (t.get("shot_indices") or [])) or "-"
        status_str = " / ".join(t.get("status_breakdown") or [])
        lines.extend(
            [
                f"## {idx}. {t.get('label', '')}  `[{status_str}]`",
                f"- **建议入库目录 (`out`)**：`{t.get('out', '')}`"
                + (f"（分支：`{t.get('branch')}`）" if t.get("branch") else ""),
                f"- **关联分镜**：{shots_str}（画幅 `{t.get('aspect_ratio', '16:9')}`，短边建议 ≥ {t.get('min_short_edge', 1080)}px）",
                f"- **中文检索描述 (`query_zh`)**：{t.get('query_zh', '')}",
                f"- **批量搜索关键词 (`searches`)**：{', '.join(t.get('searches') or [])}",
                f"- **过滤保留词 (`keep`)**：{', '.join(t.get('keep') or []) or '（无额外限制）'}",
            ]
        )
        if t.get("reason"):
            lines.append(f"- **用途说明**：{t['reason']}")
        if t.get("director_note"):
            lines.append(f"- **导演拒绝旧图原因 / 补充要求**：{t['director_note']}")
        lines.append("")

    lines.extend(
        [
            "---",
            "下载完成后可在 `图库素材/` 运行重建索引：",
            "```bash",
            ".venv/bin/python .index/build_index.py --rebuild",
            "```",
            "随后在 MV 导演台点击「重新检索图库」即可自动命中新下载素材。",
            "",
        ]
    )
    return "\n".join(lines)
