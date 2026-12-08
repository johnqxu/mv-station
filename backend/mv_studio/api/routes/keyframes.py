"""Step 3 keyframe planning, image prompt generation, Qwen4 prompt co-creation, and H3 image routes."""

import logging
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from mv_studio.api.deps import (
    get_image_provider,
    get_llm_provider,
    get_ref_search_provider,
    get_upscaler,
    get_workspace,
)
from mv_studio.api.routes.storyboard import _enrich_storyboard
from mv_studio.core.workspace import WorkspaceManager
from mv_studio.providers.base import ImageGenProvider, LLMProvider
from mv_studio.providers.keyframe_planner import (
    attach_uploaded_reference,
    clear_keyframe_reference,
    cocreate_keyframe_prompt_turn,
    generate_keyframe_image,
    generate_keyframe_image_prompt,
    recommend_shot_keyframes,
    search_keyframe_references,
    select_and_confirm_keyframe_image,
    select_web_reference,
    update_keyframe_reference,
    upscale_existing_reference,
)
from mv_studio.providers.ref_search import WebRefSearchProvider
from mv_studio.providers.upscaler import LocalImageUpscaler
from mv_studio.schemas import KeyframeItem, KeyframeStrategy, PromptCoCreateSession

router = APIRouter(prefix="/api/projects/{slug}/shots/{shot_id}", tags=["keyframes"])
logger = logging.getLogger(__name__)


class UpdateShotKeyframesPayload(BaseModel):
    keyframe_strategy: KeyframeStrategy | None = None
    keyframes: list[KeyframeItem]


class RecommendKeyframesPayload(BaseModel):
    model: str | None = None


class GenerateKeyframePromptPayload(BaseModel):
    desc: str | None = None
    confirm_desc: bool = True
    model: str | None = None


class GenerateAllShotPromptsPayload(BaseModel):
    overwrite: bool = False
    model: str | None = None


class PromptCoCreateTurnPayload(BaseModel):
    message: str
    current_image_prompt: str | None = None
    current_negative_prompt: str | None = None
    current_prompt_notes: str | None = None
    current_desc: str | None = None
    model: str | None = None


class GenerateKeyframeImagePayload(BaseModel):
    prompt: str | None = None
    seed: int | None = None
    use_reference: bool = True


class GenerateShotImagesPayload(BaseModel):
    only_confirmed: bool = True
    overwrite: bool = False
    use_reference: bool = True


class SelectKeyframeImagePayload(BaseModel):
    selected_keyframe: str | None = None
    confirm: bool = True


class SearchReferencesPayload(BaseModel):
    query: str | None = None
    limit: int = 12


class SelectWebReferencePayload(BaseModel):
    url: str
    thumb_url: str | None = None
    source: str = "web_search"
    auto_upscale: bool = True
    label: str = ""
    role: str = "subject"
    replace: bool = False


class UpdateReferencePayload(BaseModel):
    label: str | None = None
    role: str | None = None
    move: Literal["up", "down"] | None = None


@router.put("/keyframes")
async def update_shot_keyframes(
    slug: str,
    shot_id: str,
    payload: UpdateShotKeyframesPayload,
    workspace: WorkspaceManager = Depends(get_workspace),
):
    try:
        workspace.get_project(slug)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    brief = workspace.load_brief(slug)
    doc = workspace.load_active_storyboard(slug)
    if doc is None:
        raise HTTPException(status_code=404, detail="当前项目尚无生效分镜脚本。")

    target_idx = next((i for i, s in enumerate(doc.shots) if s.id == shot_id), None)
    if target_idx is None:
        raise HTTPException(status_code=404, detail=f"未找到分镜镜头：{shot_id}")

    shot = doc.shots[target_idx]
    cleaned_kfs: list[KeyframeItem] = []
    for idx, kf in enumerate(payload.keyframes):
        item = kf.model_copy()
        if not item.id.strip():
            item.id = f"{shot.id}_kf_{idx + 1}"
        if brief.no_protagonist:
            item.use_character_anchor = False
        cleaned_kfs.append(item)

    shot.keyframes = cleaned_kfs
    if payload.keyframe_strategy is not None:
        shot.keyframe_strategy = payload.keyframe_strategy

    doc.shots[target_idx] = shot
    # Preserve doc.approved & doc.approved_at from Step 2
    saved = workspace.save_variant(slug, doc, activate=True)
    return _enrich_storyboard(workspace, slug, saved)


@router.post("/keyframes/recommend")
async def recommend_keyframes_route(
    slug: str,
    shot_id: str,
    payload: RecommendKeyframesPayload | None = None,
    workspace: WorkspaceManager = Depends(get_workspace),
    llm: LLMProvider = Depends(get_llm_provider),
):
    req = payload or RecommendKeyframesPayload()
    try:
        workspace.get_project(slug)
        saved, summary, used_model = await recommend_shot_keyframes(
            workspace=workspace,
            llm=llm,
            slug=slug,
            shot_id=shot_id,
            model=req.model,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"千问推荐关键帧失败：{exc}") from exc

    enriched = _enrich_storyboard(workspace, slug, saved)
    return {
        **enriched,
        "summary": summary,
        "model": used_model,
    }


@router.post("/keyframes/{kf_id}/prompt")
async def generate_keyframe_prompt_route(
    slug: str,
    shot_id: str,
    kf_id: str,
    payload: GenerateKeyframePromptPayload | None = None,
    workspace: WorkspaceManager = Depends(get_workspace),
    llm: LLMProvider = Depends(get_llm_provider),
):
    req = payload or GenerateKeyframePromptPayload()
    try:
        workspace.get_project(slug)
        saved, kf, used_model = await generate_keyframe_image_prompt(
            workspace=workspace,
            llm=llm,
            slug=slug,
            shot_id=shot_id,
            kf_id=kf_id,
            desc_override=req.desc,
            confirm_desc=req.confirm_desc,
            model=req.model,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"生成图片提示词失败：{exc}") from exc

    enriched = _enrich_storyboard(workspace, slug, saved)
    return {
        **enriched,
        "keyframe": kf,
        "model": used_model,
    }


@router.post("/keyframes/prompts/generate-all")
async def generate_all_shot_prompts_route(
    slug: str,
    shot_id: str,
    payload: GenerateAllShotPromptsPayload | None = None,
    workspace: WorkspaceManager = Depends(get_workspace),
    llm: LLMProvider = Depends(get_llm_provider),
):
    req = payload or GenerateAllShotPromptsPayload()
    try:
        workspace.get_project(slug)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    doc = workspace.load_active_storyboard(slug)
    if doc is None:
        raise HTTPException(status_code=404, detail="当前项目尚无生效分镜脚本。")

    shot = next((s for s in doc.shots if s.id == shot_id), None)
    if shot is None:
        raise HTTPException(status_code=404, detail=f"未找到分镜镜头：{shot_id}")
    if not shot.keyframes:
        raise HTTPException(status_code=400, detail="当前镜头还没有关键帧，请先推荐或新增关键帧。")

    role_order = {"first_frame": 0, "mid_frame": 1, "last_frame": 2}
    ordered_keyframes = [
        kf
        for _idx, kf in sorted(
            enumerate(shot.keyframes),
            key=lambda item: (role_order.get(item[1].role, 1), item[0]),
        )
    ]
    target_ids = [
        kf.id
        for kf in ordered_keyframes
        if kf.desc.strip() and (req.overwrite or not kf.image_prompt.strip())
    ]
    if not target_ids:
        return {
            **_enrich_storyboard(workspace, slug, doc),
            "generated_count": 0,
        }

    saved = doc
    generated_count = 0
    for kf_id in target_ids:
        try:
            saved, _kf, _model = await generate_keyframe_image_prompt(
                workspace=workspace,
                llm=llm,
                slug=slug,
                shot_id=shot_id,
                kf_id=kf_id,
                confirm_desc=True,
                model=req.model,
            )
            generated_count += 1
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"批量生成图片提示词失败：{exc}") from exc

    return {
        **_enrich_storyboard(workspace, slug, saved),
        "generated_count": generated_count,
    }


@router.get("/keyframes/{kf_id}/prompt-cocreate")
async def get_keyframe_prompt_cocreate_session(
    slug: str,
    shot_id: str,
    kf_id: str,
    workspace: WorkspaceManager = Depends(get_workspace),
):
    try:
        workspace.get_project(slug)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    doc = workspace.load_active_storyboard(slug)
    if doc is None:
        raise HTTPException(status_code=404, detail="当前项目尚无生效分镜脚本。")
    shot = next((s for s in doc.shots if s.id == shot_id), None)
    if shot is None:
        raise HTTPException(status_code=404, detail=f"未找到分镜镜头：{shot_id}")
    kf = next((item for item in shot.keyframes if item.id == kf_id), None)
    if kf is None:
        raise HTTPException(status_code=404, detail=f"未找到关键帧：{kf_id}")

    try:
        session = workspace.load_keyframe_prompt_chat(slug, kf_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if not session.shot_id:
        session.shot_id = shot.id
    if not session.keyframe_id:
        session.keyframe_id = kf.id
    if not session.messages and not session.draft_image_prompt:
        session.draft_image_prompt = kf.image_prompt
        session.draft_negative_prompt = kf.negative_prompt
        session.draft_prompt_notes = kf.prompt_notes
        session.draft_desc = kf.desc
    return session


@router.post("/keyframes/{kf_id}/prompt-cocreate")
async def post_keyframe_prompt_cocreate_turn(
    slug: str,
    shot_id: str,
    kf_id: str,
    payload: PromptCoCreateTurnPayload,
    workspace: WorkspaceManager = Depends(get_workspace),
    llm: LLMProvider = Depends(get_llm_provider),
):
    try:
        workspace.get_project(slug)
        session, reply_msg, updated_fields, used_model = await cocreate_keyframe_prompt_turn(
            workspace=workspace,
            llm=llm,
            slug=slug,
            shot_id=shot_id,
            kf_id=kf_id,
            user_message=payload.message,
            current_image_prompt=payload.current_image_prompt,
            current_negative_prompt=payload.current_negative_prompt,
            current_prompt_notes=payload.current_prompt_notes,
            current_desc=payload.current_desc,
            model=payload.model,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"千问提示词优化对话失败：{exc}") from exc

    return {
        "session": session,
        "reply": reply_msg,
        "draft_image_prompt": session.draft_image_prompt,
        "draft_negative_prompt": session.draft_negative_prompt,
        "draft_prompt_notes": session.draft_prompt_notes,
        "draft_desc": session.draft_desc,
        "updated_fields": updated_fields,
        "model": used_model,
    }


@router.delete("/keyframes/{kf_id}/prompt-cocreate")
async def delete_keyframe_prompt_cocreate_session(
    slug: str,
    shot_id: str,
    kf_id: str,
    workspace: WorkspaceManager = Depends(get_workspace),
):
    try:
        workspace.get_project(slug)
        return workspace.clear_keyframe_prompt_chat(slug, kf_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/keyframes/{kf_id}/generate-image")
async def generate_keyframe_image_route(
    slug: str,
    shot_id: str,
    kf_id: str,
    payload: GenerateKeyframeImagePayload | None = None,
    workspace: WorkspaceManager = Depends(get_workspace),
    image_provider: ImageGenProvider = Depends(get_image_provider),
    llm: LLMProvider = Depends(get_llm_provider),
):
    req = payload or GenerateKeyframeImagePayload()
    try:
        workspace.get_project(slug)
        saved, kf, rel_path, gen_meta = await generate_keyframe_image(
            workspace=workspace,
            image_provider=image_provider,
            slug=slug,
            shot_id=shot_id,
            kf_id=kf_id,
            prompt_override=req.prompt,
            seed=req.seed,
            use_reference=req.use_reference,
            llm=llm,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.warning(
            "generate keyframe image failed slug=%s shot=%s kf=%s err=%s: %s",
            slug,
            shot_id,
            kf_id,
            type(exc).__name__,
            exc,
        )
        raise HTTPException(status_code=502, detail=f"生成关键帧图片失败：{exc}") from exc

    return {
        **_enrich_storyboard(workspace, slug, saved),
        "keyframe": kf,
        "image_rel_path": rel_path,
        "used_reference_count": gen_meta.get("used_reference_count", 0),
        "used_prompt": gen_meta.get("used_prompt", ""),
        "auto_fused_references": gen_meta.get("auto_fused_references", False),
    }


@router.post("/keyframes/{kf_id}/select-image")
async def select_keyframe_image_route(
    slug: str,
    shot_id: str,
    kf_id: str,
    payload: SelectKeyframeImagePayload | None = None,
    workspace: WorkspaceManager = Depends(get_workspace),
):
    req = payload or SelectKeyframeImagePayload()
    try:
        workspace.get_project(slug)
        saved, kf = select_and_confirm_keyframe_image(
            workspace=workspace,
            slug=slug,
            shot_id=shot_id,
            kf_id=kf_id,
            selected_keyframe=req.selected_keyframe,
            confirm=req.confirm,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        **_enrich_storyboard(workspace, slug, saved),
        "keyframe": kf,
    }


@router.post("/keyframes/generate-images")
async def generate_shot_keyframe_images_route(
    slug: str,
    shot_id: str,
    payload: GenerateShotImagesPayload | None = None,
    workspace: WorkspaceManager = Depends(get_workspace),
    image_provider: ImageGenProvider = Depends(get_image_provider),
    llm: LLMProvider = Depends(get_llm_provider),
):
    req = payload or GenerateShotImagesPayload()
    try:
        workspace.get_project(slug)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    doc = workspace.load_active_storyboard(slug)
    if doc is None:
        raise HTTPException(status_code=404, detail="当前项目尚无生效分镜脚本。")
    shot = next((s for s in doc.shots if s.id == shot_id), None)
    if shot is None:
        raise HTTPException(status_code=404, detail=f"未找到分镜镜头：{shot_id}")
    if not shot.keyframes:
        raise HTTPException(status_code=400, detail="当前镜头还没有关键帧。")

    pdir = workspace.project_dir(slug)
    target_ids: list[str] = []
    for kf in shot.keyframes:
        if req.only_confirmed and not kf.prompt_confirmed:
            continue
        if not (kf.image_prompt or kf.desc).strip():
            continue
        has_existing = bool(kf.selected_keyframe and (pdir / kf.selected_keyframe.lstrip("/")).is_file())
        if not req.overwrite and has_existing:
            continue
        target_ids.append(kf.id)

    if not target_ids:
        return {
            **_enrich_storyboard(workspace, slug, doc),
            "generated_count": 0,
        }

    saved = doc
    generated_count = 0
    for kf_id in target_ids:
        try:
            saved, _kf, _rel, _meta = await generate_keyframe_image(
                workspace=workspace,
                image_provider=image_provider,
                slug=slug,
                shot_id=shot_id,
                kf_id=kf_id,
                use_reference=req.use_reference,
                llm=llm,
            )
            generated_count += 1
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"批量生成关键帧图片失败：{exc}") from exc

    return {
        **_enrich_storyboard(workspace, slug, saved),
        "generated_count": generated_count,
    }


@router.post("/keyframes/{kf_id}/reference/upload")
async def upload_keyframe_reference_route(
    slug: str,
    shot_id: str,
    kf_id: str,
    file: UploadFile | None = File(default=None),
    files: list[UploadFile] | None = File(default=None),
    auto_upscale: bool = Form(default=True),
    label: str = Form(default=""),
    role: str = Form(default="subject"),
    replace: bool = Form(default=False),
    workspace: WorkspaceManager = Depends(get_workspace),
    upscaler: LocalImageUpscaler = Depends(get_upscaler),
):
    upload_items: list[UploadFile] = []
    if files:
        upload_items.extend(files)
    if file is not None:
        upload_items.append(file)
    if not upload_items:
        raise HTTPException(status_code=400, detail="请至少选择 1 张参考图。")

    saved = None
    kf = None
    last_upscale_res = None
    current_filename = ""
    try:
        workspace.get_project(slug)
        for idx, upload_item in enumerate(upload_items):
            current_filename = upload_item.filename or "ref.png"
            raw_bytes = await upload_item.read()
            saved, kf, last_upscale_res = await attach_uploaded_reference(
                workspace=workspace,
                upscaler=upscaler,
                slug=slug,
                shot_id=shot_id,
                kf_id=kf_id,
                raw_bytes=raw_bytes,
                filename=current_filename,
                auto_upscale=auto_upscale,
                label=label if len(upload_items) == 1 else "",
                role=role,
                replace=(replace and idx == 0),
            )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.warning(
            "upload reference failed slug=%s shot=%s kf=%s file=%s err=%s: %s",
            slug,
            shot_id,
            kf_id,
            current_filename or "ref.png",
            type(exc).__name__,
            exc,
        )
        raise HTTPException(status_code=500, detail=f"处理上传参考图失败：{exc}") from exc

    assert saved is not None and kf is not None and last_upscale_res is not None
    return {
        **_enrich_storyboard(workspace, slug, saved),
        "keyframe": kf,
        "upscale": last_upscale_res,
        "added_count": len(upload_items),
    }


@router.post("/keyframes/{kf_id}/reference/search")
async def search_keyframe_references_route(
    slug: str,
    shot_id: str,
    kf_id: str,
    payload: SearchReferencesPayload | None = None,
    workspace: WorkspaceManager = Depends(get_workspace),
    ref_search: WebRefSearchProvider = Depends(get_ref_search_provider),
):
    req = payload or SearchReferencesPayload()
    try:
        workspace.get_project(slug)
        used_query, candidates, saved, kf = await search_keyframe_references(
            workspace=workspace,
            ref_search=ref_search,
            slug=slug,
            shot_id=shot_id,
            kf_id=kf_id,
            query=req.query,
            limit=req.limit,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.warning(
            "search web reference failed slug=%s shot=%s kf=%s query=%s err=%s: %s",
            slug,
            shot_id,
            kf_id,
            req.query,
            type(exc).__name__,
            exc,
        )
        raise HTTPException(status_code=502, detail=f"联网搜索参考图失败：{exc}") from exc

    return {
        **_enrich_storyboard(workspace, slug, saved),
        "query": used_query,
        "candidates": candidates,
        "keyframe": kf,
    }


@router.post("/keyframes/{kf_id}/reference/select-web")
async def select_web_reference_route(
    slug: str,
    shot_id: str,
    kf_id: str,
    payload: SelectWebReferencePayload,
    workspace: WorkspaceManager = Depends(get_workspace),
    ref_search: WebRefSearchProvider = Depends(get_ref_search_provider),
    upscaler: LocalImageUpscaler = Depends(get_upscaler),
):
    try:
        workspace.get_project(slug)
        saved, kf, upscale_res = await select_web_reference(
            workspace=workspace,
            ref_search=ref_search,
            upscaler=upscaler,
            slug=slug,
            shot_id=shot_id,
            kf_id=kf_id,
            url=payload.url,
            thumb_url=payload.thumb_url,
            source=payload.source,
            auto_upscale=payload.auto_upscale,
            label=payload.label,
            role=payload.role,
            replace=payload.replace,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.warning(
            "select web reference failed slug=%s shot=%s kf=%s url=%s err=%s: %s",
            slug,
            shot_id,
            kf_id,
            payload.url,
            type(exc).__name__,
            exc,
        )
        raise HTTPException(status_code=502, detail=f"下载并处理网页参考图失败：{exc}") from exc

    return {
        **_enrich_storyboard(workspace, slug, saved),
        "keyframe": kf,
        "upscale": upscale_res,
    }


@router.patch("/keyframes/{kf_id}/references/{ref_id}")
async def update_keyframe_reference_route(
    slug: str,
    shot_id: str,
    kf_id: str,
    ref_id: str,
    payload: UpdateReferencePayload,
    workspace: WorkspaceManager = Depends(get_workspace),
):
    try:
        workspace.get_project(slug)
        saved, kf = update_keyframe_reference(
            workspace=workspace,
            slug=slug,
            shot_id=shot_id,
            kf_id=kf_id,
            ref_id=ref_id,
            label=payload.label,
            role=payload.role,
            move=payload.move,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        **_enrich_storyboard(workspace, slug, saved),
        "keyframe": kf,
    }


@router.post("/keyframes/{kf_id}/reference/upscale")
async def upscale_keyframe_reference_route(
    slug: str,
    shot_id: str,
    kf_id: str,
    ref_id: str | None = None,
    workspace: WorkspaceManager = Depends(get_workspace),
    upscaler: LocalImageUpscaler = Depends(get_upscaler),
):
    try:
        workspace.get_project(slug)
        saved, kf, upscale_res = await upscale_existing_reference(
            workspace=workspace,
            upscaler=upscaler,
            slug=slug,
            shot_id=shot_id,
            kf_id=kf_id,
            ref_id=ref_id,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.warning(
            "upscale reference failed slug=%s shot=%s kf=%s err=%s: %s",
            slug,
            shot_id,
            kf_id,
            type(exc).__name__,
            exc,
        )
        raise HTTPException(status_code=500, detail=f"参考图插值超分失败：{exc}") from exc

    return {
        **_enrich_storyboard(workspace, slug, saved),
        "keyframe": kf,
        "upscale": upscale_res,
    }


@router.delete("/keyframes/{kf_id}/reference")
async def delete_keyframe_reference_route(
    slug: str,
    shot_id: str,
    kf_id: str,
    ref_id: str | None = None,
    workspace: WorkspaceManager = Depends(get_workspace),
):
    try:
        workspace.get_project(slug)
        saved = clear_keyframe_reference(workspace, slug, shot_id, kf_id, ref_id=ref_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return _enrich_storyboard(workspace, slug, saved)
