"""Step 3 services: per-shot keyframe recommendation, image prompt generation, and Qwen4 prompt co-creation."""

import json
import logging
import os
import re
import secrets
import tempfile
from pathlib import Path
from typing import Any

from mv_studio.core.workspace import WorkspaceManager, utc_now_iso
from mv_studio.providers.base import (
    ImageGenProvider,
    ImageGenRequest,
    LLMProvider,
    RefCandidate,
    ReferenceSlot,
)
from mv_studio.providers.ref_search import WebRefSearchProvider
from mv_studio.providers.upscaler import LocalImageUpscaler, UpscaleResult
from mv_studio.schemas import (
    BriefConfig,
    GeneratedImagePromptOutput,
    KeyframeItem,
    KeyframeRecommendationOutput,
    KeyframeReferenceItem,
    MusicSection,
    MusicStructure,
    ProjectAssetItem,
    ProjectConfig,
    PromptCoCreateLLMOutput,
    PromptCoCreateMessage,
    PromptCoCreateSession,
    PromptPatch,
    RefRole,
    RecommendedKeyframeItem,
    Shot,
    StoryboardDocument,
)
from mv_studio.schemas.storyboard import _discover_keyframe_history

logger = logging.getLogger(__name__)
MAX_KEYFRAME_REFERENCES = 8
_PICTURE_TAG_RE = re.compile(r"<Picture\s+(\d+)\s*>", re.IGNORECASE)

# Face-detail rendering is deliberately limited to shots where facial pixels matter.
# Wide shots keep their original composition, and hand/foot close-ups must not opt in
# merely because their shot size is "close_up".
_FACE_DETAIL_SHOT_SIZES = {"medium", "medium_close", "close_up", "extreme_close"}
_FACE_DETAIL_TEXT_RE = re.compile(
    r"面部|脸庞|脸部|五官|双眼|眼睛|眼神|目光|嘴唇|下颌|耳钉|耳环|回头|"
    r"面向镜头|面对镜头|正视|表情|泪眼|眼泪|喊话|face|portrait|eyes?",
    re.IGNORECASE,
)
_BODY_ONLY_SHOT_RE = re.compile(
    r"手部特写|脚部特写|鞋跟特写|膝以下|膝盖以下|背影|背对镜头|面朝江面|"
    r"(?:仅|只|画面仅截取|画面只拍)[^。；\n]{0,24}(?:手|(?<!三)脚|鞋|膝|腿)",
    re.IGNORECASE,
)
_FACE_REFERENCE_RE = re.compile(
    r"面部|脸|人脸|五官|头像|人像|肖像|face|portrait|headshot",
    re.IGNORECASE,
)
_WARDROBE_REFERENCE_RE = re.compile(
    r"全身|服装|衣服|装束|穿搭|风衣|外套|裙|鞋|wardrobe|outfit|costume|full.?body",
    re.IGNORECASE,
)
_FACE_ANGLE_HINTS: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (("正面", "面向镜头", "面对镜头", "正视"), ("正面", "前视", "front")),
    (("侧身", "侧脸", "侧面", "回头"), ("侧面", "侧脸", "侧身", "profile", "side")),
    (("半侧", "斜侧", "45度", "45°"), ("半侧", "斜侧", "45度", "45°", "three quarter")),
)
_FACE_PROMPT_REPLACEMENTS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"(?:黑色微湿长发|黑色长发|微湿长发|长发|侧风吹乱发丝|发丝)[^。；\n]{0,36}?遮住(?:半张脸|半脸)"),
        "几缕微湿发丝停在脸侧，双眼与主要五官完整露出",
    ),
    (
        re.compile(r"面部无硬阴影(?:边界)?[，,]?\s*仅灰阶渐变(?:无明暗边界)?"),
        "面部柔和补光并保留自然明暗层次",
    ),
    (re.compile(r"面部仅灰阶渐变(?:无明暗边界)?"), "面部柔和补光并保留自然明暗层次"),
    (re.compile(r"面部(?:无硬阴影边界|无硬阴影|零硬阴影)"), "面部柔和补光并保留自然明暗层次"),
)
_FACE_DETAIL_PROMPT_SUFFIX = (
    "人物面部为主要对焦点，眼睛、眼神、鼻翼与嘴唇轮廓清晰，睫毛和发丝细节可辨；"
    "柔和补光保留自然面部明暗层次，雾效、胶片颗粒与 halation 仅作用于环境，不降低面部清晰度，避免过度磨皮；"
    "若面部参考图包含多个角度，只采用与当前镜头人物朝向一致的角度。"
)

_REF_ROLE_LABELS_ZH: dict[str, str] = {
    "subject": "主体/物体",
    "scene": "场景/环境",
    "style": "色调/风格",
    "composition": "构图/机位",
    "character": "人物/角色",
}

_GENERIC_REF_FILENAMES = {
    "image",
    "img",
    "upload",
    "ref",
    "reference",
    "screenshot",
    "photo",
    "pic",
    "picture",
    "downloaded",
    "untitled",
}

_GENERIC_REF_PREFIX_RE = re.compile(
    r"^(?:img|wx|dsc|pxl|screenshot|image|photo|微信图片|截屏)[_\-\s]*\d[\d_\-\s]*$",
    re.IGNORECASE,
)
_PURE_HEX_OR_NUM_RE = re.compile(r"^[0-9a-f_\-\s]{4,}$", re.IGNORECASE)

PROMPT_FIELD_ORDER = (
    "image_prompt",
    "negative_prompt",
    "prompt_notes",
    "desc",
)

_REPLY_EDIT_HINTS = (
    "已更新",
    "已优化",
    "已修改",
    "已调整",
    "已改成",
    "已改为",
    "已加入",
    "已强化",
    "已精简",
    "建议改为",
    "调整为",
    "提示词",
    "景别",
    "光影",
    "色调",
    "构图",
    "负向",
)

_USER_EDIT_HINTS = (
    "改",
    "换",
    "加",
    "补",
    "调",
    "删",
    "精简",
    "强化",
    "突出",
    "优化",
    "统一",
    "提炼",
    "同步",
    "方案",
)


def _brief_context(brief: BriefConfig, cfg: ProjectConfig) -> dict[str, Any]:
    data = brief.model_dump()
    if brief.no_protagonist:
        data.pop("protagonist", None)
        data["character_mode"] = "无主角模式（免主角设定，禁止固定人物锚定，use_character_anchor 必须为 false）"
    else:
        data["character_mode"] = "固定主角模式（出现主角时围绕 protagonist 保持外观一致）"
    data["aspect_ratio"] = brief.aspect_ratio or cfg.aspect_ratio
    return data


def _find_shot_with_neighbors(
    doc: StoryboardDocument,
    shot_id: str,
) -> tuple[int, Shot, Shot | None, Shot | None]:
    for idx, shot in enumerate(doc.shots):
        if shot.id == shot_id:
            prev_shot = doc.shots[idx - 1] if idx > 0 else None
            next_shot = doc.shots[idx + 1] if idx + 1 < len(doc.shots) else None
            return idx, shot, prev_shot, next_shot
    raise FileNotFoundError(f"未找到分镜镜头：{shot_id}")


def _find_keyframe(shot: Shot, kf_id: str) -> tuple[int, KeyframeItem]:
    for idx, kf in enumerate(shot.keyframes):
        if kf.id == kf_id:
            return idx, kf
    raise FileNotFoundError(f"未找到关键帧：{kf_id}")


def _section_map(music: MusicStructure | None) -> dict[str, MusicSection]:
    if music is None:
        return {}
    return {sec.id: sec for sec in music.sections}


def _shot_context_summary(
    shot: Shot | None,
    sections_by_id: dict[str, MusicSection],
) -> dict[str, Any] | None:
    if shot is None:
        return None
    sec = sections_by_id.get(shot.section_id)
    return {
        "id": shot.id,
        "index": shot.index,
        "time_range_s": [round(shot.start_s, 2), round(shot.end_s, 2)],
        "duration_s": round(shot.end_s - shot.start_s, 2),
        "section": sec.label if sec else shot.section_id,
        "section_mood": sec.mood if sec else "",
        "lyric": shot.lyric,
        "visual_desc": shot.visual_desc,
        "shot_size": shot.shot_size,
        "camera_move": shot.camera_move,
        "energy": shot.energy,
        "transition_in": shot.transition_in.type,
        "transition_out": shot.transition_out.type,
        "current_strategy": shot.keyframe_strategy.model_dump(),
    }


def _should_rescue_empty_patch(user_message: str, reply_text: str) -> bool:
    if len(reply_text.strip()) >= 35 and any(tok in reply_text for tok in _REPLY_EDIT_HINTS):
        return True
    if any(tok in user_message for tok in _USER_EDIT_HINTS):
        return True
    return False


def _apply_prompt_patch(
    base_drafts: dict[str, str],
    patch: PromptPatch,
) -> tuple[dict[str, str], list[str]]:
    merged = dict(base_drafts)
    updated_fields: list[str] = []
    for field in PROMPT_FIELD_ORDER:
        val = getattr(patch, field)
        if val is None:
            continue
        cleaned = val.strip()
        if not cleaned:
            continue
        if merged.get(field, "").strip() != cleaned:
            merged[field] = cleaned
            updated_fields.append(field)
    return merged, updated_fields


def _sync_legacy_ref_fields(kf: KeyframeItem) -> None:
    """Keep single-ref legacy fields in lockstep with reference_images[0]."""
    if kf.reference_images:
        first = kf.reference_images[0]
        kf.selected_ref_hd = first.path
        kf.ref_source = first.source
        kf.ref_orig_width = first.orig_width
        kf.ref_orig_height = first.orig_height
        kf.ref_width = first.width
        kf.ref_height = first.height
        kf.ref_upscaled = first.upscaled
        kf.ref_upscale_method = first.upscale_method
    else:
        kf.selected_ref_hd = None
        kf.ref_source = ""
        kf.ref_orig_width = 0
        kf.ref_orig_height = 0
        kf.ref_width = 0
        kf.ref_height = 0
        kf.ref_upscaled = False
        kf.ref_upscale_method = ""


def _infer_default_ref_label(raw_name: str) -> str:
    """Extract a clean short object/scene label when non-generic, otherwise empty string."""
    cleaned = (raw_name or "").strip()
    if not cleaned:
        return ""
    # Strip extension if it looks like a filename
    if re.search(r"\.[a-z0-9]{2,5}$", cleaned, re.IGNORECASE):
        cleaned = Path(cleaned).stem.strip()
    cleaned = cleaned.strip(" _-.,;:")
    if not cleaned:
        return ""
    lowered = cleaned.lower()
    if lowered in _GENERIC_REF_FILENAMES:
        return ""
    if _GENERIC_REF_PREFIX_RE.match(cleaned) or _PURE_HEX_OR_NUM_RE.match(cleaned):
        return ""
    return cleaned[:24]


def _collect_valid_ref_entries(
    project_dir: Path,
    kf: KeyframeItem,
) -> list[tuple[KeyframeReferenceItem, Path]]:
    """Resolve existing, path-safe reference image entries on disk (ordered for <Picture N>)."""
    raw_items = list(kf.reference_images)
    if not raw_items and kf.selected_ref_hd and kf.selected_ref_hd.strip():
        raw_items = [
            KeyframeReferenceItem(
                id="ref_1",
                path=kf.selected_ref_hd.strip(),
                label="",
                role="subject",
                source=kf.ref_source or "upload",
                orig_width=kf.ref_orig_width,
                orig_height=kf.ref_orig_height,
                width=kf.ref_width,
                height=kf.ref_height,
                upscaled=kf.ref_upscaled,
                upscale_method=kf.ref_upscale_method,
            )
        ]

    resolved_root = project_dir.resolve()
    entries: list[tuple[KeyframeReferenceItem, Path]] = []
    for item in raw_items:
        rel = (item.path or "").strip().lstrip("/")
        if not rel:
            continue
        abs_path = (project_dir / rel).resolve()
        try:
            abs_path.relative_to(resolved_root)
        except ValueError:
            continue
        if abs_path.is_file():
            entries.append((item, abs_path))
        if len(entries) >= MAX_KEYFRAME_REFERENCES:
            break
    return entries


_KEYFRAME_ROLE_ORDER = {"first_frame": 0, "mid_frame": 1, "last_frame": 2}


def _collect_effective_ref_entries(
    project_dir: Path,
    shot: Shot,
    kf: KeyframeItem,
    project_assets: list[ProjectAssetItem] | None = None,
) -> tuple[list[tuple[KeyframeReferenceItem, Path]], bool]:
    """Return keyframe references first, then enabled reusable project assets."""
    own = _collect_valid_ref_entries(project_dir, kf)
    inherited_refs = not own
    local_entries = own
    if inherited_refs:
        local_entries = []
        ordered_siblings = sorted(
            enumerate(shot.keyframes),
            key=lambda item: (_KEYFRAME_ROLE_ORDER.get(item[1].role, 1), item[0]),
        )
        seen_local_paths: set[str] = set()
        for _idx, sibling in ordered_siblings:
            if sibling.id == kf.id:
                continue
            for item, abs_path in _collect_valid_ref_entries(project_dir, sibling):
                key = str(abs_path)
                if key in seen_local_paths:
                    continue
                seen_local_paths.add(key)
                local_entries.append((item, abs_path))
                if len(local_entries) >= MAX_KEYFRAME_REFERENCES:
                    break
            if len(local_entries) >= MAX_KEYFRAME_REFERENCES:
                break

    inherited_refs = inherited_refs and bool(local_entries)
    entries = list(local_entries)
    seen_paths = {str(abs_path) for _item, abs_path in entries}
    asset_root = (project_dir / "assets").resolve()
    for asset in project_assets or []:
        if len(entries) >= MAX_KEYFRAME_REFERENCES:
            break
        if not asset.enabled:
            continue
        rel = (asset.path or "").strip().lstrip("/")
        if not rel:
            continue
        abs_path = (project_dir / rel).resolve()
        try:
            abs_path.relative_to(asset_root)
        except ValueError:
            continue
        key = str(abs_path)
        if key in seen_paths or not abs_path.is_file():
            continue
        item = asset.model_copy(deep=True, update={"source": "project_asset"})
        entries.append((item, abs_path))
        seen_paths.add(key)
    return entries, inherited_refs


def _build_reference_context(
    ref_entries: list[tuple[KeyframeReferenceItem, Path]],
) -> tuple[list[dict[str, Any]], list[str]]:
    """Build structured <Picture N> metadata list and ordered file paths for Qwen4-VL."""
    meta: list[dict[str, Any]] = []
    abs_paths: list[str] = []
    for idx, (item, abs_path) in enumerate(ref_entries, 1):
        meta.append(
            {
                "index": idx,
                "tag": f"<Picture {idx}>",
                "id": item.id,
                "label": item.label,
                "role": item.role,
                "role_label": _REF_ROLE_LABELS_ZH.get(item.role, "主体/物体"),
                "source": item.source,
                "scope": "project" if item.source == "project_asset" else "keyframe",
                "description": item.description,
                "aliases": item.aliases,
                "resolution": f"{item.width}x{item.height}" if item.width and item.height else "",
            }
        )
        abs_paths.append(str(abs_path))
    return meta, abs_paths


def _format_ref_picture_hint(ref_meta: list[dict[str, Any]]) -> str:
    """Format concise human/LLM checklist of attached <Picture N> references."""
    if not ref_meta:
        return ""
    lines = ["### 已挂载的画面参考图（按顺序传入本轮图像输入，生图提示词中请显式写明 <Picture N>）："]
    for m in ref_meta:
        lbl = f" · 标注对象：{m['label']}" if m.get("label") else ""
        scope = "项目共享资产" if m.get("scope") == "project" else "当前帧/同镜参考图"
        description = f" · 描述：{m['description'][:240]}" if m.get("description") else ""
        aliases = f" · 匹配别名：{'、'.join(m['aliases'])}" if m.get("aliases") else ""
        lines.append(f"- {m['tag']}：范围={scope} · 用途={m['role_label']}{lbl}{description}{aliases}")
    lines.append("项目共享资产只有在当前帧画面确实相关时才引用；不得为了用完图片而加入无关人物、物品或场景。")
    return "\n".join(lines)


def _is_face_detail_shot(shot: Shot, kf: KeyframeItem, prompt: str, use_character_anchor: bool) -> bool:
    """Return True only for character shots where a visible face is an intended detail."""
    if not use_character_anchor or shot.shot_size not in _FACE_DETAIL_SHOT_SIZES:
        return False
    match_text = f"{shot.visual_desc}\n{kf.desc}\n{prompt}"
    return bool(_FACE_DETAIL_TEXT_RE.search(match_text)) and not _BODY_ONLY_SHOT_RE.search(match_text)


def _enhance_face_detail_prompt(prompt: str) -> str:
    """Remove face-softening/obstruction clauses without changing the saved director prompt."""
    enhanced = prompt
    for pattern, replacement in _FACE_PROMPT_REPLACEMENTS:
        enhanced = pattern.sub(replacement, enhanced)
    enhanced = re.sub(r"[ \t]{2,}", " ", enhanced)
    enhanced = re.sub(r"，\s*，", "，", enhanced).strip()
    if _FACE_DETAIL_PROMPT_SUFFIX not in enhanced:
        enhanced = f"{enhanced}\n{_FACE_DETAIL_PROMPT_SUFFIX}".strip()
    return enhanced


def _face_reference_score(item: KeyframeReferenceItem, match_text: str) -> int:
    metadata = f"{item.label}\n{item.description}\n{' '.join(item.aliases)}".casefold()
    score = 100 if _FACE_REFERENCE_RE.search(metadata) else 0
    for shot_hints, reference_hints in _FACE_ANGLE_HINTS:
        if any(hint in match_text for hint in shot_hints) and any(hint in metadata for hint in reference_hints):
            score += 20
    return score


def _prioritize_face_references(
    entries: list[tuple[KeyframeReferenceItem, Path]],
    shot: Shot,
    match_text: str,
) -> list[tuple[KeyframeReferenceItem, Path]]:
    """Limit shared assets to one face, optional wardrobe, and one scene for facial shots."""
    character_positions = [idx for idx, (item, _path) in enumerate(entries) if item.role == "character"]
    if not character_positions:
        return entries

    best_character = max(
        character_positions,
        key=lambda idx: _face_reference_score(entries[idx][0], match_text),
    )
    has_face_reference = any(_face_reference_score(entries[idx][0], match_text) >= 100 for idx in character_positions)
    wardrobe_kept = False
    scene_kept = False
    prioritized: list[tuple[KeyframeReferenceItem, Path]] = []

    for idx, (item, abs_path) in enumerate(entries):
        # Explicit keyframe/local references are director choices and remain untouched.
        if item.source != "project_asset":
            prioritized.append((item, abs_path))
            continue
        if item.role == "character":
            metadata = f"{item.label}\n{item.description}\n{' '.join(item.aliases)}"
            keep_wardrobe = (
                shot.shot_size == "medium"
                and has_face_reference
                and idx != best_character
                and not wardrobe_kept
                and bool(_WARDROBE_REFERENCE_RE.search(metadata))
            )
            if idx == best_character or keep_wardrobe:
                prioritized.append((item, abs_path))
                wardrobe_kept = wardrobe_kept or keep_wardrobe
            continue
        if item.role == "scene":
            if not scene_kept:
                prioritized.append((item, abs_path))
                scene_kept = True
            continue
        prioritized.append((item, abs_path))
    return prioritized


def _filter_generation_references(
    ref_entries: list[tuple[KeyframeReferenceItem, Path]],
    prompt: str,
    shot: Shot,
    kf: KeyframeItem,
    use_character_anchor: bool,
    face_priority: bool = False,
) -> tuple[list[tuple[KeyframeReferenceItem, Path]], str]:
    """Keep relevant project assets and remap every surviving <Picture N> tag."""
    referenced_indexes = {int(match.group(1)) for match in _PICTURE_TAG_RE.finditer(prompt)}
    match_text = f"{shot.visual_desc}\n{kf.desc}\n{prompt}".casefold()
    selected: list[tuple[KeyframeReferenceItem, Path]] = []
    selected_old_indexes: list[int] = []

    for old_index, (item, abs_path) in enumerate(ref_entries, 1):
        is_project_asset = item.source == "project_asset"
        keep = True
        if is_project_asset:
            if referenced_indexes:
                keep = old_index in referenced_indexes
            else:
                terms = [item.label, *item.aliases]
                keep = any(term.strip() and term.strip().casefold() in match_text for term in terms)
                keep = keep or (item.role == "character" and use_character_anchor)
        if not keep:
            continue
        selected.append((item, abs_path))
        selected_old_indexes.append(old_index)

    if face_priority:
        prioritized = _prioritize_face_references(selected, shot, match_text)
        kept_positions = {id(abs_path) for _item, abs_path in prioritized}
        selected_old_indexes = [
            old_index
            for old_index, (_item, abs_path) in zip(selected_old_indexes, selected)
            if id(abs_path) in kept_positions
        ]
        selected = prioritized

    index_map = {old_index: new_index for new_index, old_index in enumerate(selected_old_indexes, 1)}

    def remap_tag(match: re.Match[str]) -> str:
        new_index = index_map.get(int(match.group(1)))
        return f"<Picture {new_index}>" if new_index is not None else ""

    remapped_prompt = _PICTURE_TAG_RE.sub(remap_tag, prompt)
    remapped_prompt = re.sub(r"[ \t]{2,}", " ", remapped_prompt).strip()
    return selected, remapped_prompt


async def recommend_shot_keyframes(
    workspace: WorkspaceManager,
    llm: LLMProvider,
    slug: str,
    shot_id: str,
    model: str | None = None,
) -> tuple[StoryboardDocument, str, str]:
    """Use Qwen4 to recommend keyframe strategy and concrete keyframe descriptions for a single shot."""
    cfg = workspace.get_project(slug)
    brief = workspace.load_brief(slug)
    doc = workspace.load_active_storyboard(slug)
    if doc is None:
        raise ValueError("当前项目尚无生效分镜脚本，请先完成第 2 步。")

    music = workspace.load_music_structure(slug)
    mode = workspace.get_mode(cfg.mode)
    lexicon = workspace.get_lexicon()
    sections_by_id = _section_map(music)

    shot_idx, shot, prev_shot, next_shot = _find_shot_with_neighbors(doc, shot_id)

    user_context = {
        "project_title": cfg.title,
        "mode": mode.model_dump() if mode else {"id": cfg.mode},
        "brief": _brief_context(brief, cfg),
        "shot": _shot_context_summary(shot, sections_by_id),
        "prev_shot": _shot_context_summary(prev_shot, sections_by_id),
        "next_shot": _shot_context_summary(next_shot, sections_by_id),
        "lighting_styles": lexicon.get("lighting_styles", []),
        "banned_abstract_words": lexicon.get("banned_abstract_words", []),
    }

    system_prompt = workspace.get_keyframe_recommend_system_prompt()
    user_prompt = "\n".join(
        [
            "请为以下文字分镜推荐最合适的关键帧规划与每帧画面描述：",
            json.dumps(user_context, ensure_ascii=False, indent=2),
        ]
    )

    used_model = model or getattr(llm, "default_model", "local-llm")
    output = await llm.complete_json(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        schema=KeyframeRecommendationOutput,
        model=model,
        temperature=0.35,
        enable_thinking=True,
        reasoning_effort="low",
        max_tokens=4096,
    )

    strategy = output.keyframe_strategy.model_copy()
    raw_items = list(output.keyframes)
    fallback_desc = shot.visual_desc.strip() or "中景，主体与环境光影定格画面"

    if strategy.video_mode == "fl2v":
        if not raw_items:
            raw_items = [
                RecommendedKeyframeItem(role="first_frame", desc=fallback_desc),
                RecommendedKeyframeItem(
                    role="last_frame",
                    desc=f"{fallback_desc}，随后镜头推近展开主体动态与光影高潮",
                ),
            ]
        elif len(raw_items) == 1:
            first_desc = raw_items[0].desc.strip() or fallback_desc
            raw_items.append(
                RecommendedKeyframeItem(
                    role="last_frame",
                    desc=f"{first_desc}，随后镜头推进转换构图并强化主光源高光",
                    search_queries=list(raw_items[0].search_queries),
                    use_character_anchor=raw_items[0].use_character_anchor,
                )
            )
    elif not raw_items:
        raw_items = [RecommendedKeyframeItem(role="first_frame", desc=fallback_desc)]

    raw_items = raw_items[:4]
    strategy.count = max(1, min(4, len(raw_items)))

    old_by_id = {kf.id: kf for kf in shot.keyframes}
    new_keyframes: list[KeyframeItem] = []

    for idx, rec in enumerate(raw_items):
        kf_id = f"{shot.id}_kf_{idx + 1}"
        role = rec.role
        if strategy.video_mode == "fl2v" and len(raw_items) >= 2:
            if idx == 0:
                role = "first_frame"
            elif idx == len(raw_items) - 1:
                role = "last_frame"
        elif len(raw_items) == 1:
            role = "first_frame"

        desc_text = (getattr(rec, "desc", "") or "").strip() or fallback_desc
        queries = [q for q in (getattr(rec, "search_queries", []) or []) if q][:2]
        use_anchor = False if brief.no_protagonist else bool(getattr(rec, "use_character_anchor", False))

        prev_kf = old_by_id.get(kf_id)
        same_desc = prev_kf is not None and prev_kf.desc.strip() == desc_text

        new_keyframes.append(
            KeyframeItem(
                id=kf_id,
                role=role,
                desc=desc_text,
                search_queries=queries or (list(prev_kf.search_queries) if prev_kf else []),
                ref_candidates=list(prev_kf.ref_candidates) if prev_kf else [],
                reference_images=list(prev_kf.reference_images) if prev_kf else [],
                selected_ref_hd=prev_kf.selected_ref_hd if prev_kf else None,
                ref_source=prev_kf.ref_source if prev_kf else "",
                ref_orig_width=prev_kf.ref_orig_width if prev_kf else 0,
                ref_orig_height=prev_kf.ref_orig_height if prev_kf else 0,
                ref_width=prev_kf.ref_width if prev_kf else 0,
                ref_height=prev_kf.ref_height if prev_kf else 0,
                ref_upscaled=prev_kf.ref_upscaled if prev_kf else False,
                ref_upscale_method=prev_kf.ref_upscale_method if prev_kf else "",
                use_character_anchor=use_anchor,
                generated_candidates=_discover_keyframe_history(workspace.project_dir(slug), prev_kf) if prev_kf else [],
                selected_keyframe=prev_kf.selected_keyframe if prev_kf else None,
                status=prev_kf.status if prev_kf else "planned",
                image_prompt=prev_kf.image_prompt if same_desc else "",
                negative_prompt=prev_kf.negative_prompt if same_desc else "",
                prompt_notes=prev_kf.prompt_notes if same_desc else "",
                desc_confirmed=prev_kf.desc_confirmed if same_desc else False,
                prompt_confirmed=prev_kf.prompt_confirmed if same_desc else False,
                image_confirmed=prev_kf.image_confirmed if same_desc else False,
            )
        )

    shot.keyframe_strategy = strategy
    shot.keyframes = new_keyframes
    doc.shots[shot_idx] = shot

    saved = workspace.save_variant(slug, doc, activate=True)
    summary = output.summary.strip() or f"已为镜头 #{shot.index} 推荐 {len(new_keyframes)} 张关键帧方案。"
    return saved, summary, used_model


async def generate_keyframe_image_prompt(
    workspace: WorkspaceManager,
    llm: LLMProvider,
    slug: str,
    shot_id: str,
    kf_id: str,
    desc_override: str | None = None,
    confirm_desc: bool = True,
    model: str | None = None,
) -> tuple[StoryboardDocument, KeyframeItem, str]:
    """Generate structured text-to-image prompts from a confirmed keyframe description."""
    cfg = workspace.get_project(slug)
    brief = workspace.load_brief(slug)
    doc = workspace.load_active_storyboard(slug)
    if doc is None:
        raise ValueError("当前项目尚无生效分镜脚本。")

    music = workspace.load_music_structure(slug)
    lexicon = workspace.get_lexicon()
    sections_by_id = _section_map(music)

    shot_idx, shot, prev_shot, next_shot = _find_shot_with_neighbors(doc, shot_id)
    kf_idx, kf = _find_keyframe(shot, kf_id)

    if desc_override is not None:
        kf.desc = desc_override.strip()
    if confirm_desc:
        kf.desc_confirmed = True
    if not kf.desc.strip():
        raise ValueError("请先填写关键帧画面描述后再生成图片提示词。")

    peer_keyframes = [
        {
            "id": other.id,
            "role": other.role,
            "desc": other.desc,
            **({"image_prompt": other.image_prompt[:500]} if other.image_prompt.strip() else {}),
        }
        for other in shot.keyframes
        if other.id != kf.id and other.desc.strip()
    ]

    pdir = workspace.project_dir(slug)
    ref_entries, inherited_refs = _collect_effective_ref_entries(
        pdir, shot, kf, workspace.load_project_assets(slug)
    )
    ref_meta, ref_abs_paths = _build_reference_context(ref_entries)

    user_context = {
        "project_title": cfg.title,
        "brief": _brief_context(brief, cfg),
        "shot": _shot_context_summary(shot, sections_by_id),
        "prev_shot": _shot_context_summary(prev_shot, sections_by_id),
        "next_shot": _shot_context_summary(next_shot, sections_by_id),
        "target_keyframe": {
            "id": kf.id,
            "role": kf.role,
            "confirmed_desc": kf.desc,
            "use_character_anchor": False if brief.no_protagonist else kf.use_character_anchor,
        },
        "reference_images": ref_meta,
        "reference_images_inherited_from_shot": inherited_refs,
        "peer_keyframes_in_same_shot": peer_keyframes,
        "lighting_styles": lexicon.get("lighting_styles", []),
        "banned_abstract_words": lexicon.get("banned_abstract_words", []),
    }

    system_prompt = workspace.get_keyframe_prompt_system_prompt()
    prompt_parts = [
        "请根据导演确认的关键帧描述与上下镜头上下文，生成可直接用于生图的提示词：",
        json.dumps(user_context, ensure_ascii=False, indent=2),
    ]
    if ref_meta:
        prompt_parts.append(_format_ref_picture_hint(ref_meta))
        prompt_parts.append(
            "请仔细查看以上附带参考图，在 image_prompt 中用 <Picture N> 绑定当前帧实际需要的参考图实体。"
            "当前帧自有或同镜继承的参考图继续遵循原有一致性要求；项目共享资产仅在与当前帧的主体、人物、物品、场景或风格直接相关时引用，"
            "无关资产不要写入 <Picture N>，也不要把其中的人物或物品强行加入画面。"
            "若已引用参考图的实景实体与文字描述冲突，以参考图实体为准，并保留景别、运镜、雾效、光线与胶片影调。"
        )
        if inherited_refs:
            prompt_parts.append(
                "注意：部分参考图挂载在同镜其他关键帧上并已自动共享给当前帧。"
                "请保持当前帧景别、运镜、视角变化及同行关键帧连续性；若对应物体因景别推进而未在本帧出镜，则无需强行写入。"
            )
    user_prompt = "\n\n".join(prompt_parts)

    used_model = model or getattr(llm, "default_model", "local-llm")
    output = await llm.complete_json(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        schema=GeneratedImagePromptOutput,
        images=ref_abs_paths or None,
        model=model,
        temperature=0.3,
        enable_thinking=False,
        max_tokens=2048,
    )

    kf.image_prompt = output.image_prompt.strip() or kf.desc
    kf.negative_prompt = output.negative_prompt.strip()
    kf.prompt_notes = output.prompt_notes.strip()
    if not kf.search_queries and output.search_queries:
        kf.search_queries = output.search_queries[:2]
    kf.prompt_confirmed = False

    shot.keyframes[kf_idx] = kf
    doc.shots[shot_idx] = shot
    saved = workspace.save_variant(slug, doc, activate=True)

    # Keep any existing prompt co-creation draft aligned with newly generated prompt
    chat_path = workspace.project_dir(slug) / "keyframes" / "prompt_chats" / f"{workspace._validate_slug(kf.id)}.json"
    if chat_path.is_file():
        session = workspace.load_keyframe_prompt_chat(slug, kf.id)
        session.shot_id = shot.id
        session.keyframe_id = kf.id
        session.draft_image_prompt = kf.image_prompt
        session.draft_negative_prompt = kf.negative_prompt
        session.draft_prompt_notes = kf.prompt_notes
        session.draft_desc = kf.desc
        session.updated_at = utc_now_iso()
        workspace.save_keyframe_prompt_chat(slug, kf.id, session)

    return saved, kf, used_model


async def _extract_prompt_patch_from_reply(
    llm: LLMProvider,
    base_drafts: dict[str, str],
    user_message: str,
    reply_text: str,
    no_protagonist: bool,
    model: str | None,
) -> PromptPatch | None:
    """Fallback pass when LLM discusses prompt improvements in prose but leaves prompt_patch empty."""
    mode_hint = "（当前为无主角模式，不得添加固定单一主角人设）" if no_protagonist else ""
    extract_system = (
        "你是生图提示词同步助手。你的唯一任务是把「导演与AI最新这一轮达成的提示词修改方案」"
        "提取整理为合法的 PromptPatch JSON，供右侧提示词草稿区实时刷新。\n"
        f"规则：只更新本轮明确调整的字段（输出修改后的完整中文自然语言文本{mode_hint}）；"
        "未涉及的字段填 null；直接输出 JSON，不要解释。"
    )
    extract_user = "\n".join(
        [
            f"### 原提示词草稿\n{json.dumps(base_drafts, ensure_ascii=False, indent=2)}",
            f"\n### 导演本轮需求\n{user_message}",
            f"\n### 千问本轮回复\n{reply_text}",
            '\n### 输出 PromptPatch JSON（字段限 image_prompt, negative_prompt, prompt_notes, desc）',
        ]
    )
    try:
        return await llm.complete_json(
            system_prompt=extract_system,
            user_prompt=extract_user,
            schema=PromptPatch,
            model=model,
            temperature=0.1,
            enable_thinking=False,
        )
    except Exception:
        return None


async def cocreate_keyframe_prompt_turn(
    workspace: WorkspaceManager,
    llm: LLMProvider,
    slug: str,
    shot_id: str,
    kf_id: str,
    user_message: str,
    current_image_prompt: str | None = None,
    current_negative_prompt: str | None = None,
    current_prompt_notes: str | None = None,
    current_desc: str | None = None,
    model: str | None = None,
) -> tuple[PromptCoCreateSession, PromptCoCreateMessage, list[str], str]:
    """Run one multi-turn prompt co-creation turn with Qwen4 and persist history."""
    cleaned_msg = (user_message or "").strip()
    if not cleaned_msg:
        raise ValueError("请输入你希望优化提示词的具体要求。")

    cfg = workspace.get_project(slug)
    brief = workspace.load_brief(slug)
    doc = workspace.load_active_storyboard(slug)
    if doc is None:
        raise ValueError("当前项目尚无生效分镜脚本。")

    music = workspace.load_music_structure(slug)
    lexicon = workspace.get_lexicon()
    sections_by_id = _section_map(music)

    _shot_idx, shot, prev_shot, next_shot = _find_shot_with_neighbors(doc, shot_id)
    _kf_idx, kf = _find_keyframe(shot, kf_id)

    session = workspace.load_keyframe_prompt_chat(slug, kf_id)
    base_drafts = {
        "image_prompt": (
            current_image_prompt
            if current_image_prompt is not None
            else (session.draft_image_prompt or kf.image_prompt)
        ),
        "negative_prompt": (
            current_negative_prompt
            if current_negative_prompt is not None
            else (session.draft_negative_prompt or kf.negative_prompt)
        ),
        "prompt_notes": (
            current_prompt_notes
            if current_prompt_notes is not None
            else (session.draft_prompt_notes or kf.prompt_notes)
        ),
        "desc": (
            current_desc
            if current_desc is not None
            else (session.draft_desc or kf.desc)
        ),
    }

    pdir = workspace.project_dir(slug)
    ref_entries, _inherited_refs = _collect_effective_ref_entries(
        pdir, shot, kf, workspace.load_project_assets(slug)
    )
    ref_meta, ref_abs_paths = _build_reference_context(ref_entries)

    context_block = {
        "project_title": cfg.title,
        "brief": _brief_context(brief, cfg),
        "shot": _shot_context_summary(shot, sections_by_id),
        "prev_shot": _shot_context_summary(prev_shot, sections_by_id),
        "next_shot": _shot_context_summary(next_shot, sections_by_id),
        "keyframe_role": kf.role,
        "reference_images": ref_meta,
        "banned_abstract_words": lexicon.get("banned_abstract_words", []),
    }

    full_system = "\n\n".join(
        [
            workspace.get_keyframe_prompt_cocreate_system_prompt(),
            f"### 当前分镜与导演简报上下文\n{json.dumps(context_block, ensure_ascii=False)}",
        ]
    )

    history: list[dict[str, str]] = []
    for msg in session.messages[-10:]:
        content = msg.content
        if msg.role == "assistant" and msg.updated_fields:
            content = f"{content}\n[已同步右侧提示词字段: {', '.join(msg.updated_fields)}]"
        history.append({"role": msg.role, "content": content})

    user_sections = [
        f"### 当前提示词草稿\n{json.dumps(base_drafts, ensure_ascii=False, indent=2)}",
    ]
    if ref_meta:
        user_sections.append(_format_ref_picture_hint(ref_meta))
    user_sections.extend(
        [
            f"### 导演本轮优化要求\n{cleaned_msg}",
            (
                '### 请仅输出合法 JSON 对象\n'
                '提醒：只要你在 reply 中给出了提示词优化建议或改动方案，就必须把修订后的完整内容同步写入 prompt_patch！'
                + (
                    ' 如有参考图，请在修订后的 image_prompt 中保持或显式写入 <Picture 1>、<Picture 2> 等标记绑定对应对象。'
                    '项目共享资产只在当前帧确实相关时引用，不得强行加入无关人物、物品或场景。'
                    if ref_meta
                    else ''
                )
                + '\n示例：{"reply": "...", "prompt_patch": {"image_prompt": "修订后的完整正向提示词"}, "quick_replies": ["...", "..."]}'
            ),
        ]
    )
    user_prompt = "\n\n".join(user_sections)

    used_model = model or getattr(llm, "default_model", "local-llm")
    output = await llm.complete_json(
        system_prompt=full_system,
        user_prompt=user_prompt,
        schema=PromptCoCreateLLMOutput,
        images=ref_abs_paths or None,
        model=model,
        history=history,
        temperature=0.5,
        enable_thinking=True,
        reasoning_effort="low",
        max_tokens=3072,
    )

    merged_drafts, updated_fields = _apply_prompt_patch(base_drafts, output.prompt_patch)
    if not updated_fields and _should_rescue_empty_patch(cleaned_msg, output.reply):
        rescued = await _extract_prompt_patch_from_reply(
            llm=llm,
            base_drafts=base_drafts,
            user_message=cleaned_msg,
            reply_text=output.reply,
            no_protagonist=brief.no_protagonist,
            model=model,
        )
        if rescued is not None:
            merged_drafts, updated_fields = _apply_prompt_patch(base_drafts, rescued)

    clean_quick = [q.strip() for q in output.quick_replies if q and q.strip()][:3]

    now = utc_now_iso()
    user_entry = PromptCoCreateMessage(
        role="user",
        content=cleaned_msg,
        created_at=now,
    )
    assistant_entry = PromptCoCreateMessage(
        role="assistant",
        content=output.reply.strip() or "已结合你的要求优化提示词草稿。",
        created_at=now,
        updated_fields=updated_fields,
        quick_replies=clean_quick,
    )

    session.shot_id = shot.id
    session.keyframe_id = kf.id
    session.messages.extend([user_entry, assistant_entry])
    if len(session.messages) > 40:
        session.messages = session.messages[-40:]
    session.draft_image_prompt = merged_drafts["image_prompt"]
    session.draft_negative_prompt = merged_drafts["negative_prompt"]
    session.draft_prompt_notes = merged_drafts["prompt_notes"]
    session.draft_desc = merged_drafts["desc"]
    session.updated_at = now
    workspace.save_keyframe_prompt_chat(slug, kf_id, session)

    return session, assistant_entry, updated_fields, used_model


async def _fuse_prompt_with_references(
    llm: LLMProvider,
    current_prompt: str,
    keyframe_desc: str,
    ref_entries: list[tuple[KeyframeReferenceItem, Path]],
    no_protagonist: bool,
) -> str | None:
    """Ask Qwen4-VL to bind attached references into <Picture N> tags and resolve entity conflicts."""
    ref_meta, ref_abs_paths = _build_reference_context(ref_entries)
    if not ref_meta or not ref_abs_paths:
        return None

    mode_rule = (
        "当前为无主角模式，严禁引入固定单一主角人设。"
        if no_protagonist
        else "保持导演设定的主角一致性（如有）。"
    )
    fuse_system = (
        "你是电影摄影指导兼 MiniMax H3 Image 多参考图提示词融合专家。\n"
        "用户挂载了 1 张或多张参考图片（按 <Picture 1>、<Picture 2>…… 顺序传入），"
        "但当前生图提示词尚未写入 <Picture N> 引用标记，可能导致主体形态与参考图真实实体冲突。\n"
        "请把用户的当前生图提示词改写为**正确绑定所需参考图**的 80–160 字流畅中文视觉提示词：\n"
        "1. 仔细查看附带的参考图，用 `<Picture 1>`、`<Picture 2>`…… 锁定对应的真实人物、建筑、物体、装备或氛围；"
        "当前帧/同镜参考图按原要求绑定，项目共享资产只在当前帧确实相关时引用，不得强行加入无关内容；\n"
        "2. **冲突覆盖**：若原提示词描写了与参考图实体冲突的具体造型（例如原词写“帐篷/老卡车”，而 `<Picture 1>` 实景是黄色多层现代营房建筑），"
        "必须用 `<Picture 1>` 等参考图中的真实实体替换冲突的旧主体描写，同时忠实保留原提示词的景别焦段、天气浓雾、光源方向、色温冷暖与胶片颗粒质感；\n"
        "3. 若有多张参考图，请写清 `<Picture 1>`、`<Picture 2>`…… 在同一镜头画面里的空间布局、尺度关系与统一受光；\n"
        "4. 明确要求去除/忽略网络参考图自带的边角文字水印或网站 Logo；\n"
        f"5. {mode_rule}\n"
        '仅输出严格合法的 JSON 对象：{"image_prompt": "融合后的完整中文提示词...", "negative_prompt": "", "prompt_notes": ""}'
    )
    fuse_user = "\n\n".join(
        [
            _format_ref_picture_hint(ref_meta),
            f"### 关键帧画面描述\n{keyframe_desc or '（无）'}",
            f"### 当前生图提示词\n{current_prompt}",
            "请查看上述附带图片，输出改写后用 <Picture N> 绑定所需参考图的 image_prompt JSON；无关项目共享资产不要引用。",
        ]
    )

    try:
        output = await llm.complete_json(
            system_prompt=fuse_system,
            user_prompt=fuse_user,
            schema=GeneratedImagePromptOutput,
            images=ref_abs_paths,
            temperature=0.2,
            enable_thinking=False,
            max_tokens=1024,
        )
    except Exception as exc:
        logger.warning(
            "reference prompt auto-fusion failed, falling back to deterministic prefix: %s: %s",
            type(exc).__name__,
            exc,
        )
        return None

    fused = (output.image_prompt or "").strip()
    if fused and re.search(r"<Picture\s+\d+>", fused, flags=re.IGNORECASE):
        return fused
    return None


async def generate_keyframe_image(
    workspace: WorkspaceManager,
    image_provider: ImageGenProvider,
    slug: str,
    shot_id: str,
    kf_id: str,
    prompt_override: str | None = None,
    seed: int | None = None,
    use_reference: bool = True,
    llm: LLMProvider | None = None,
) -> tuple[StoryboardDocument, KeyframeItem, str, dict[str, Any]]:
    """Generate a keyframe image using the configured ImageGenProvider (with ordered multi-references)."""
    cfg = workspace.get_project(slug)
    brief = workspace.load_brief(slug)
    doc = workspace.load_active_storyboard(slug)
    if doc is None:
        raise ValueError("当前项目尚无生效分镜脚本。")

    shot_idx, shot, _prev_shot, _next_shot = _find_shot_with_neighbors(doc, shot_id)
    kf_idx, kf = _find_keyframe(shot, kf_id)

    effective_prompt = (
        prompt_override if prompt_override is not None else (kf.image_prompt or kf.desc)
    ).strip()
    if not effective_prompt:
        raise ValueError("请先定稿或填写生图提示词后再生成图片。")

    if prompt_override is not None and prompt_override.strip():
        kf.image_prompt = prompt_override.strip()

    aspect_ratio = brief.aspect_ratio or cfg.aspect_ratio
    use_character_anchor = False if brief.no_protagonist else kf.use_character_anchor
    face_priority = _is_face_detail_shot(shot, kf, effective_prompt, use_character_anchor)
    if face_priority:
        # H3 accepts 32-aligned dimensions up to 4096. This is real generation
        # resolution, not a post-generation stretch; all other shots stay unchanged.
        width, height = (864, 1536) if aspect_ratio == "9:16" else (1536, 864)
    else:
        width, height = (576, 1024) if aspect_ratio == "9:16" else (1024, 576)
    used_seed = seed if seed is not None and seed >= 0 else secrets.randbelow(2**31)

    pdir = workspace.project_dir(slug)
    ref_entries, inherited_refs = (
        _collect_effective_ref_entries(pdir, shot, kf, workspace.load_project_assets(slug))
        if use_reference
        else ([], False)
    )

    h3_prompt = _enhance_face_detail_prompt(effective_prompt) if face_priority else effective_prompt
    if face_priority and ref_entries:
        # Reduce reference competition before Qwen4-VL fusion as well as before H3.
        ref_entries, h3_prompt = _filter_generation_references(
            ref_entries,
            h3_prompt,
            shot,
            kf,
            use_character_anchor=use_character_anchor,
            face_priority=True,
        )

    auto_fused = False
    if (
        ref_entries
        and not _PICTURE_TAG_RE.search(h3_prompt)
        and llm is not None
    ):
        fused = await _fuse_prompt_with_references(
            llm=llm,
            current_prompt=h3_prompt,
            keyframe_desc=kf.desc,
            ref_entries=ref_entries,
            no_protagonist=brief.no_protagonist,
        )
        if fused:
            h3_prompt = fused
            auto_fused = True

    ref_entries, h3_prompt = _filter_generation_references(
        ref_entries,
        h3_prompt,
        shot,
        kf,
        use_character_anchor=use_character_anchor,
        face_priority=face_priority,
    )
    references: list[ReferenceSlot] = [
        ReferenceSlot(
            path=str(abs_path),
            role=item.role,
            label=item.label,
            weight=1.0,
        )
        for item, abs_path in ref_entries
    ]

    clean_kf_id = workspace._validate_slug(kf.id)
    existing_history = _discover_keyframe_history(pdir, kf)
    version_num = max(len(kf.generated_candidates), len(existing_history)) + 1
    filename = f"{clean_kf_id}_v{version_num}_{used_seed}.png"
    rel_path = f"keyframes/{filename}"
    abs_path = pdir / rel_path

    await image_provider.generate(
        ImageGenRequest(
            prompt=h3_prompt,
            width=width,
            height=height,
            seed=used_seed,
            references=references,
            output_path=str(abs_path),
        )
    )

    kf.generated_candidates = _discover_keyframe_history(pdir, kf)
    if rel_path not in kf.generated_candidates:
        kf.generated_candidates.append(rel_path)
    kf.selected_keyframe = rel_path
    kf.status = "ready"
    kf.desc_confirmed = True
    kf.prompt_confirmed = True
    # New renders start unconfirmed so the director picks or locks the final keyframe explicitly
    kf.image_confirmed = False

    shot.keyframes[kf_idx] = kf
    doc.shots[shot_idx] = shot
    # Preserve Step 2 approved status
    saved = workspace.save_variant(slug, doc, activate=True)
    meta = {
        "used_reference_count": len(references),
        "used_project_asset_count": sum(1 for item, _path in ref_entries if item.source == "project_asset"),
        "used_prompt": h3_prompt,
        "auto_fused_references": auto_fused,
        "inherited_shot_references": inherited_refs,
        "face_detail_optimized": face_priority,
        "generation_width": width,
        "generation_height": height,
    }
    return saved, kf, rel_path, meta


def select_and_confirm_keyframe_image(
    workspace: WorkspaceManager,
    slug: str,
    shot_id: str,
    kf_id: str,
    selected_keyframe: str | None = None,
    confirm: bool = True,
) -> tuple[StoryboardDocument, KeyframeItem]:
    """Select an existing historical image inside `keyframes/` and optionally lock `image_confirmed`."""
    doc = workspace.load_active_storyboard(slug)
    if doc is None:
        raise ValueError("当前项目尚无生效分镜脚本。")

    shot_idx, shot, _p, _n = _find_shot_with_neighbors(doc, shot_id)
    kf_idx, kf = _find_keyframe(shot, kf_id)
    pdir = workspace.project_dir(slug)
    kf_root = (pdir / "keyframes").resolve()

    target_rel = (
        selected_keyframe.strip().lstrip("/")
        if selected_keyframe is not None and selected_keyframe.strip()
        else (kf.selected_keyframe or "").strip().lstrip("/")
    )
    if not target_rel:
        raise ValueError("当前关键帧还没有可确认的图片，请先生成或选择一张历史图片。")

    candidate = (pdir / target_rel).resolve()
    try:
        candidate.relative_to(kf_root)
    except ValueError as exc:
        raise ValueError("关键帧图片路径非法：仅允许选择项目 keyframes/ 目录下的图片。") from exc
    if not candidate.is_file():
        raise FileNotFoundError(f"关键帧图片文件不存在：{target_rel}")

    merged_candidates = _discover_keyframe_history(pdir, kf)
    if target_rel not in merged_candidates:
        merged_candidates.append(target_rel)

    kf.generated_candidates = merged_candidates
    kf.selected_keyframe = target_rel
    kf.status = "ready"
    kf.image_confirmed = bool(confirm)

    shot.keyframes[kf_idx] = kf
    doc.shots[shot_idx] = shot
    saved = workspace.save_variant(slug, doc, activate=True)
    return saved, kf


def _append_or_replace_reference(
    workspace: WorkspaceManager,
    slug: str,
    shot_id: str,
    kf_id: str,
    ref_item: KeyframeReferenceItem,
    replace: bool = False,
) -> tuple[StoryboardDocument, KeyframeItem]:
    doc = workspace.load_active_storyboard(slug)
    if doc is None:
        raise ValueError("当前项目尚无生效分镜脚本。")
    shot_idx, shot, _p, _n = _find_shot_with_neighbors(doc, shot_id)
    kf_idx, kf = _find_keyframe(shot, kf_id)

    if not replace and len(kf.reference_images) >= MAX_KEYFRAME_REFERENCES:
        raise ValueError(f"单帧最多挂载 {MAX_KEYFRAME_REFERENCES} 张参考图，请先移除部分旧图。")

    if replace:
        kf.reference_images = [ref_item]
    else:
        kf.reference_images.append(ref_item)
    _sync_legacy_ref_fields(kf)

    shot.keyframes[kf_idx] = kf
    doc.shots[shot_idx] = shot
    saved = workspace.save_variant(slug, doc, activate=True)
    return saved, kf


async def attach_uploaded_reference(
    workspace: WorkspaceManager,
    upscaler: LocalImageUpscaler,
    slug: str,
    shot_id: str,
    kf_id: str,
    raw_bytes: bytes,
    filename: str = "ref.png",
    auto_upscale: bool = True,
    label: str = "",
    role: RefRole | str = "subject",
    replace: bool = False,
) -> tuple[StoryboardDocument, KeyframeItem, UpscaleResult]:
    """Validate uploaded reference bytes, upscale if low-res, and append/replace into project refs/."""
    if not raw_bytes:
        raise ValueError("上传的参考图文件为空。")
    if len(raw_bytes) > 25 * 1024 * 1024:
        raise ValueError("参考图体积不能超过 25MB。")

    doc = workspace.load_active_storyboard(slug)
    if doc is None:
        raise ValueError("当前项目尚无生效分镜脚本。")
    _shot_idx, shot, _p, _n = _find_shot_with_neighbors(doc, shot_id)
    _kf_idx, kf = _find_keyframe(shot, kf_id)

    if not replace and len(kf.reference_images) >= MAX_KEYFRAME_REFERENCES:
        raise ValueError(f"单帧最多挂载 {MAX_KEYFRAME_REFERENCES} 张参考图，请先移除部分旧图。")

    clean_kf = workspace._validate_slug(kf.id)
    ext = Path(filename or "ref.png").suffix.lower()
    if ext not in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
        ext = ".png"

    stamp = secrets.token_hex(4)
    rel_path = f"refs/{clean_kf}_ref_{stamp}.png"
    dst_path = workspace.project_dir(slug) / rel_path
    dst_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="mv-ref-up-") as tmpdir:
        src_tmp = Path(tmpdir) / f"upload{ext}"
        src_tmp.write_bytes(raw_bytes)
        min_short = 768 if auto_upscale else 1
        min_long = 1280 if auto_upscale else 1
        upscale_res = await upscaler.ensure_hd(
            src_tmp,
            dst_path,
            min_short_edge=min_short,
            min_long_edge=min_long,
            force_upscale=False,
        )

    clean_label = (label or "").strip()[:32] or _infer_default_ref_label(filename)
    ref_item = KeyframeReferenceItem(
        id=f"ref_{stamp}",
        path=rel_path,
        label=clean_label,
        role=role,
        source="upload",
        orig_width=upscale_res.orig_width,
        orig_height=upscale_res.orig_height,
        width=upscale_res.width,
        height=upscale_res.height,
        upscaled=upscale_res.upscaled,
        upscale_method=upscale_res.method,
    )
    saved, updated_kf = _append_or_replace_reference(
        workspace,
        slug,
        shot_id,
        kf_id,
        ref_item,
        replace=replace,
    )
    return saved, updated_kf, upscale_res


async def search_keyframe_references(
    workspace: WorkspaceManager,
    ref_search: WebRefSearchProvider,
    slug: str,
    shot_id: str,
    kf_id: str,
    query: str | None = None,
    limit: int = 12,
) -> tuple[str, list[RefCandidate], StoryboardDocument, KeyframeItem]:
    """Search web reference images for a keyframe and store candidates on disk."""
    doc = workspace.load_active_storyboard(slug)
    if doc is None:
        raise ValueError("当前项目尚无生效分镜脚本。")
    shot_idx, shot, _p, _n = _find_shot_with_neighbors(doc, shot_id)
    kf_idx, kf = _find_keyframe(shot, kf_id)

    search_query = (query or "").strip()
    if not search_query:
        if kf.search_queries and kf.search_queries[0].strip():
            search_query = kf.search_queries[0].strip()
        elif kf.desc.strip():
            search_query = kf.desc.strip()[:24]
        else:
            search_query = shot.visual_desc.strip()[:24]

    if not search_query:
        raise ValueError("请输入用于搜索参考图的关键词。")

    candidates = await ref_search.search(search_query, limit=limit)
    kf.ref_candidates = [c.model_dump() for c in candidates]
    if search_query not in kf.search_queries:
        kf.search_queries = [search_query, *kf.search_queries][:4]

    shot.keyframes[kf_idx] = kf
    doc.shots[shot_idx] = shot
    saved = workspace.save_variant(slug, doc, activate=True)
    return search_query, candidates, saved, kf


async def select_web_reference(
    workspace: WorkspaceManager,
    ref_search: WebRefSearchProvider,
    upscaler: LocalImageUpscaler,
    slug: str,
    shot_id: str,
    kf_id: str,
    url: str,
    thumb_url: str | None = None,
    source: str = "web_search",
    auto_upscale: bool = True,
    label: str = "",
    role: RefRole | str = "subject",
    replace: bool = False,
) -> tuple[StoryboardDocument, KeyframeItem, UpscaleResult]:
    """Download selected web candidate, auto-upscale if low-res, and append/replace into project refs/."""
    doc = workspace.load_active_storyboard(slug)
    if doc is None:
        raise ValueError("当前项目尚无生效分镜脚本。")
    _shot_idx, shot, _p, _n = _find_shot_with_neighbors(doc, shot_id)
    _kf_idx, kf = _find_keyframe(shot, kf_id)

    if not replace and len(kf.reference_images) >= MAX_KEYFRAME_REFERENCES:
        raise ValueError(f"单帧最多挂载 {MAX_KEYFRAME_REFERENCES} 张参考图，请先移除部分旧图。")

    clean_kf = workspace._validate_slug(kf.id)
    stamp = secrets.token_hex(4)
    rel_path = f"refs/{clean_kf}_ref_{stamp}.png"
    dst_path = workspace.project_dir(slug) / rel_path
    dst_path.parent.mkdir(parents=True, exist_ok=True)

    if hasattr(ref_search, "candidate_download_urls"):
        candidates = ref_search.candidate_download_urls(url, thumb_url)
    else:
        candidates = list(dict.fromkeys(u.strip() for u in (url, thumb_url or "") if u and u.strip()))
    if not candidates:
        raise ValueError("缺少可下载的参考图链接。")

    min_short = 768 if auto_upscale else 1
    min_long = 1280 if auto_upscale else 1
    upscale_res: UpscaleResult | None = None
    errors: list[str] = []

    with tempfile.TemporaryDirectory(prefix="mv-ref-web-") as tmpdir:
        for idx, cand_url in enumerate(candidates):
            raw_tmp = Path(tmpdir) / f"downloaded_{idx}"
            try:
                await ref_search.download_image(cand_url, raw_tmp, fallback_url=None)
                upscale_res = await upscaler.ensure_hd(
                    raw_tmp,
                    dst_path,
                    min_short_edge=min_short,
                    min_long_edge=min_long,
                    force_upscale=False,
                )
                break
            except PermissionError:
                raise
            except Exception as exc:
                msg = str(exc).strip()
                errors.append(f"{type(exc).__name__}: {msg}" if msg else type(exc).__name__)
                continue

    if upscale_res is None:
        detail = "; ".join(errors[-2:]) if errors else "未知错误"
        raise RuntimeError(f"参考图下载或解码失败：{detail}")

    fallback_query = kf.search_queries[0] if kf.search_queries else ""
    clean_label = (label or "").strip()[:32] or _infer_default_ref_label(fallback_query)
    ref_item = KeyframeReferenceItem(
        id=f"ref_{stamp}",
        path=rel_path,
        label=clean_label,
        role=role,
        source=source or "web_search",
        orig_width=upscale_res.orig_width,
        orig_height=upscale_res.orig_height,
        width=upscale_res.width,
        height=upscale_res.height,
        upscaled=upscale_res.upscaled,
        upscale_method=upscale_res.method,
    )
    saved, updated_kf = _append_or_replace_reference(
        workspace,
        slug,
        shot_id,
        kf_id,
        ref_item,
        replace=replace,
    )
    return saved, updated_kf, upscale_res


def update_keyframe_reference(
    workspace: WorkspaceManager,
    slug: str,
    shot_id: str,
    kf_id: str,
    ref_id: str,
    label: str | None = None,
    role: RefRole | str | None = None,
    move: str | None = None,
) -> tuple[StoryboardDocument, KeyframeItem]:
    """Update object label, role, or display/binding order for a mounted reference image."""
    doc = workspace.load_active_storyboard(slug)
    if doc is None:
        raise ValueError("当前项目尚无生效分镜脚本。")
    shot_idx, shot, _p, _n = _find_shot_with_neighbors(doc, shot_id)
    kf_idx, kf = _find_keyframe(shot, kf_id)

    target_idx = next((i for i, item in enumerate(kf.reference_images) if item.id == ref_id), None)
    if target_idx is None:
        raise FileNotFoundError(f"未找到参考图：{ref_id}")

    item = kf.reference_images[target_idx]
    if label is not None:
        item.label = label.strip()[:32]
    if role is not None:
        normalized = KeyframeReferenceItem(path=item.path, role=role).role
        item.role = normalized
    kf.reference_images[target_idx] = item

    if move == "up" and target_idx > 0:
        kf.reference_images[target_idx - 1], kf.reference_images[target_idx] = (
            kf.reference_images[target_idx],
            kf.reference_images[target_idx - 1],
        )
    elif move == "down" and target_idx + 1 < len(kf.reference_images):
        kf.reference_images[target_idx + 1], kf.reference_images[target_idx] = (
            kf.reference_images[target_idx],
            kf.reference_images[target_idx + 1],
        )

    _sync_legacy_ref_fields(kf)
    shot.keyframes[kf_idx] = kf
    doc.shots[shot_idx] = shot
    saved = workspace.save_variant(slug, doc, activate=True)
    return saved, kf


async def upscale_existing_reference(
    workspace: WorkspaceManager,
    upscaler: LocalImageUpscaler,
    slug: str,
    shot_id: str,
    kf_id: str,
    ref_id: str | None = None,
) -> tuple[StoryboardDocument, KeyframeItem, UpscaleResult]:
    """Force 2x interpolation upscaling on a mounted reference image (default: first)."""
    doc = workspace.load_active_storyboard(slug)
    if doc is None:
        raise ValueError("当前项目尚无生效分镜脚本。")
    shot_idx, shot, _p, _n = _find_shot_with_neighbors(doc, shot_id)
    kf_idx, kf = _find_keyframe(shot, kf_id)

    if not kf.reference_images:
        raise ValueError("当前关键帧尚未选择参考图。")

    if ref_id:
        target_idx = next((i for i, item in enumerate(kf.reference_images) if item.id == ref_id), None)
        if target_idx is None:
            raise FileNotFoundError(f"未找到参考图：{ref_id}")
    else:
        target_idx = 0

    target_item = kf.reference_images[target_idx]
    pdir = workspace.project_dir(slug)
    src_path = (pdir / target_item.path.lstrip("/")).resolve()
    try:
        src_path.relative_to(pdir.resolve())
    except ValueError as exc:
        raise PermissionError("参考图路径越界。") from exc
    if not src_path.is_file():
        raise FileNotFoundError("参考图文件不存在，请重新上传或选择。")

    clean_kf = workspace._validate_slug(kf.id)
    stamp = secrets.token_hex(4)
    rel_path = f"refs/{clean_kf}_ref_hd_{stamp}.png"
    dst_path = pdir / rel_path

    upscale_res = await upscaler.ensure_hd(
        src_path,
        dst_path,
        max_edge=2048,
        force_upscale=True,
    )
    if target_item.orig_width > 0 and target_item.orig_height > 0:
        upscale_res.orig_width = target_item.orig_width
        upscale_res.orig_height = target_item.orig_height
    if upscale_res.width > upscale_res.orig_width or upscale_res.height > upscale_res.orig_height:
        upscale_res.upscaled = True

    target_item.path = rel_path
    target_item.orig_width = upscale_res.orig_width
    target_item.orig_height = upscale_res.orig_height
    target_item.width = upscale_res.width
    target_item.height = upscale_res.height
    target_item.upscaled = upscale_res.upscaled
    target_item.upscale_method = upscale_res.method
    kf.reference_images[target_idx] = target_item
    _sync_legacy_ref_fields(kf)

    shot.keyframes[kf_idx] = kf
    doc.shots[shot_idx] = shot
    saved = workspace.save_variant(slug, doc, activate=True)
    return saved, kf, upscale_res


def clear_keyframe_reference(
    workspace: WorkspaceManager,
    slug: str,
    shot_id: str,
    kf_id: str,
    ref_id: str | None = None,
) -> StoryboardDocument:
    """Unbind one or all reference images from a keyframe without altering prompts or approval."""
    doc = workspace.load_active_storyboard(slug)
    if doc is None:
        raise ValueError("当前项目尚无生效分镜脚本。")
    shot_idx, shot, _p, _n = _find_shot_with_neighbors(doc, shot_id)
    kf_idx, kf = _find_keyframe(shot, kf_id)

    if ref_id:
        next_refs = [item for item in kf.reference_images if item.id != ref_id]
        if len(next_refs) == len(kf.reference_images):
            raise FileNotFoundError(f"未找到参考图：{ref_id}")
        kf.reference_images = next_refs
    else:
        kf.reference_images = []

    _sync_legacy_ref_fields(kf)
    shot.keyframes[kf_idx] = kf
    doc.shots[shot_idx] = shot
    return workspace.save_variant(slug, doc, activate=True)


def auto_confirm_existing_keyframes(
    workspace: WorkspaceManager,
    slug: str,
) -> tuple[StoryboardDocument | None, int]:
    """Confirm all keyframes across the active storyboard that already have a valid image file on disk."""
    doc = workspace.load_active_storyboard(slug)
    if doc is None:
        return None, 0

    resolved_dir = workspace.project_dir(slug).resolve()
    confirmed_count = 0
    for shot in doc.shots:
        for kf in shot.keyframes:
            if kf.image_confirmed:
                continue
            rel = (kf.selected_keyframe or "").strip().lstrip("/")
            if not rel:
                continue
            candidate = (resolved_dir / rel).resolve()
            try:
                candidate.relative_to(resolved_dir)
            except ValueError:
                continue
            if candidate.is_file():
                kf.image_confirmed = True
                confirmed_count += 1

    if confirmed_count > 0:
        doc = workspace.save_variant(slug, doc, activate=True)
    return doc, confirmed_count
