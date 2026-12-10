"""Project lifecycle, brief editing, audio analysis, and safe media serving endpoints."""

import json
from typing import Any
from fastapi import APIRouter, Depends, File, Form, HTTPException, Path as FastAPIPath, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from mv_studio.api.deps import (
    get_autopilot_jobs,
    get_export_jobs,
    get_llm_provider,
    get_video_jobs,
    get_workspace,
)
from mv_studio.api.routes.storyboard import _enrich_storyboard
from mv_studio.core.audio_analyzer import MOOD_BY_ROLE, analyze_audio
from mv_studio.core.validator import validate_storyboard
from mv_studio.core.workspace import WorkspaceManager
from mv_studio.providers.autopilot import AutopilotJobManager
from mv_studio.providers.base import LLMProvider
from mv_studio.providers.brief_cocreator import cocreate_brief_turn
from mv_studio.providers.keyframe_planner import auto_confirm_existing_keyframes
from mv_studio.providers.section_refiner import refine_sections_with_llm
from mv_studio.providers.video_exporter import ExportJobManager
from mv_studio.providers.video_generator import VideoJobManager, resolve_shot_video_inputs
from mv_studio.schemas import BriefCoCreateSession, BriefConfig, MusicSection
from mv_studio.schemas.storyboard import resolve_shot_media_level

router = APIRouter(prefix="/api/projects", tags=["projects"])


class ProjectPatchPayload(BaseModel):
    archived: bool | None = None
    title: str | None = None


class UpdateSectionsPayload(BaseModel):
    sections: list[MusicSection]


class RollbackSectionsPayload(BaseModel):
    version_id: str | None = None


class RefineSectionsPayload(BaseModel):
    model: str | None = None


class BriefCoCreatePayload(BaseModel):
    message: str
    current_brief: BriefConfig | None = None
    model: str | None = None


class StageLockPayload(BaseModel):
    locked: bool = True
    auto_confirm_keyframes: bool = False
    unlock_downstream: bool = True


@router.get("")
async def list_projects(
    include_archived: bool = Query(default=False),
    workspace: WorkspaceManager = Depends(get_workspace),
):
    return workspace.list_projects(include_archived=include_archived)


@router.post("")
async def create_project(
    title: str = Form(...),
    slug: str | None = Form(None),
    mode: str = Form("story_character"),
    brief_json: str | None = Form(None),
    lyrics_text: str | None = Form(None),
    audio: UploadFile = File(...),
    lyrics_file: UploadFile | None = File(None),
    workspace: WorkspaceManager = Depends(get_workspace),
):
    audio_bytes = await audio.read()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="上传的音频文件为空。")

    final_lyrics_text = lyrics_text
    final_lyrics_name = None
    if lyrics_file is not None and lyrics_file.filename:
        raw_lrc = await lyrics_file.read()
        final_lyrics_text = raw_lrc.decode("utf-8", errors="replace")
        final_lyrics_name = lyrics_file.filename

    brief: BriefConfig | None = None
    if brief_json:
        try:
            brief_data = json.loads(brief_json)
            if isinstance(brief_data, dict) and "no_protagonist" not in brief_data:
                mode_cfg = workspace.get_mode(mode)
                if mode_cfg and not mode_cfg.require_character_anchor:
                    brief_data["no_protagonist"] = True
            brief = BriefConfig.model_validate(brief_data)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"brief_json 格式有误：{exc}") from exc

    try:
        cfg = workspace.create_project(
            title=title,
            slug=slug or None,
            mode=mode,
            audio_filename=audio.filename or "song.mp3",
            audio_bytes=audio_bytes,
            lyrics_filename=final_lyrics_name,
            lyrics_text=final_lyrics_text,
            brief=brief,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        "project": cfg,
        "brief": workspace.load_brief(cfg.slug),
    }


@router.post("/{slug}/replace-media")
async def replace_project_media(
    slug: str,
    audio: UploadFile | None = File(None),
    lyrics_file: UploadFile | None = File(None),
    lyrics_text: str | None = Form(None),
    keep_lyrics: bool = Form(False),
    clear_lyrics: bool = Form(False),
    workspace: WorkspaceManager = Depends(get_workspace),
    video_jobs: VideoJobManager = Depends(get_video_jobs),
    autopilot_jobs: AutopilotJobManager = Depends(get_autopilot_jobs),
    export_jobs: ExportJobManager = Depends(get_export_jobs),
):
    try:
        workspace.get_project(slug)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    active_videos = [j for j in video_jobs.list_jobs(slug) if j.status in {"queued", "running"}]
    autopilot = autopilot_jobs.get_job(slug)
    export = export_jobs.get_job(slug)
    if active_videos or (autopilot and autopilot.status == "running") or (export and export.status == "running"):
        raise HTTPException(
            status_code=409,
            detail="当前项目有视频、全自动制作或导出任务正在运行，请先等待完成或取消后再更换歌曲与歌词。",
        )

    audio_bytes: bytes | None = None
    audio_filename: str | None = None
    if audio is not None and audio.filename:
        audio_bytes = await audio.read()
        audio_filename = audio.filename
        if not audio_bytes:
            raise HTTPException(status_code=400, detail="上传的音频文件为空。")

    final_lyrics_text = lyrics_text
    final_lyrics_name: str | None = None
    if lyrics_file is not None and lyrics_file.filename:
        raw_lyrics = await lyrics_file.read()
        final_lyrics_text = raw_lyrics.decode("utf-8", errors="replace")
        final_lyrics_name = lyrics_file.filename
    if clear_lyrics:
        final_lyrics_text = ""
        final_lyrics_name = None

    try:
        cfg, archive = workspace.replace_project_media(
            slug,
            audio_filename=audio_filename,
            audio_bytes=audio_bytes,
            lyrics_filename=final_lyrics_name,
            lyrics_text=final_lyrics_text,
            keep_lyrics=keep_lyrics,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    video_jobs.discard_project(slug)
    autopilot_jobs.discard_project(slug)
    export_jobs.discard_project(slug)
    return {"project": cfg, "archive": archive, "requires_analysis": True}


@router.get("/{slug}")
async def get_project(slug: str, workspace: WorkspaceManager = Depends(get_workspace)) -> dict[str, Any]:
    try:
        cfg = workspace.get_project(slug)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    cfg = workspace.sync_project_stage_locks(slug, cfg)
    return {
        "project": cfg,
        "brief": workspace.load_brief(slug),
        "music": workspace.load_music_structure(slug),
        "section_history": workspace.load_section_history(slug),
        "variants": workspace.list_variants(slug),
        "lyrics_text": workspace.load_lyrics_text(slug) or "",
    }


@router.post("/{slug}/stages/{step}/lock")
async def set_project_stage_lock(
    slug: str,
    step: int = FastAPIPath(..., ge=1, le=4),
    payload: StageLockPayload | None = None,
    workspace: WorkspaceManager = Depends(get_workspace),
) -> dict[str, Any]:
    req = payload or StageLockPayload()
    try:
        cfg = workspace.get_project(slug)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    cfg = workspace.sync_project_stage_locks(slug, cfg)
    pdir = workspace.project_dir(slug)

    if req.locked:
        if step == 1:
            music = workspace.load_music_structure(slug)
            if music is None or not music.sections:
                raise HTTPException(status_code=400, detail="请先完成音频解析并生成至少 1 个乐段，再锁定第 1 步。")
        elif step == 2:
            if not cfg.stage_locks.step1.locked:
                raise HTTPException(status_code=400, detail="请先在第 1 步确认锁定导歌解析与简报。")
            doc = workspace.load_active_storyboard(slug)
            if doc is None or not doc.shots:
                raise HTTPException(status_code=400, detail="当前尚未生成文字分镜脚本，无法锁定第 2 步。")
            music = workspace.load_music_structure(slug)
            mode = workspace.get_mode(cfg.mode)
            lexicon = workspace.get_lexicon()
            report = validate_storyboard(doc, music=music, mode=mode, lexicon=lexicon)
            errors = [iss for iss in report.issues if iss.severity == "error"]
            if errors:
                raise HTTPException(
                    status_code=400,
                    detail=f"分镜校验存在 {len(errors)} 处阻断错误（{errors[0].message}），请修复后再锁定第 2 步。",
                )
        elif step == 3:
            if not cfg.stage_locks.step2.locked:
                raise HTTPException(status_code=400, detail="请先在第 2 步确认锁定文字分镜。")
            doc = workspace.load_active_storyboard(slug)
            if doc is None or not doc.shots:
                raise HTTPException(status_code=400, detail="当前尚未生成文字分镜脚本，无法锁定第 3 步。")
            if req.auto_confirm_keyframes:
                doc, _confirmed = auto_confirm_existing_keyframes(workspace, slug)
            unready_shots: list[str] = []
            for shot in doc.shots:
                try:
                    resolve_shot_video_inputs(pdir, shot, require_confirmed=True)
                except ValueError:
                    unready_shots.append(f"#{shot.index:02d}")
            if unready_shots:
                preview = "、".join(unready_shots[:6])
                suffix = f" 等共 {len(unready_shots)} 个镜头" if len(unready_shots) > 6 else f" 共 {len(unready_shots)} 个镜头"
                raise HTTPException(
                    status_code=400,
                    detail=f"仍有{suffix}的关键帧尚未出图或未确认锁定：{preview}。",
                )
        elif step == 4:
            if not cfg.stage_locks.step3.locked:
                raise HTTPException(status_code=400, detail="请先在第 3 步确认锁定关键帧。")
            doc = workspace.load_active_storyboard(slug)
            if doc is None or not doc.shots:
                raise HTTPException(status_code=400, detail="当前项目尚无生效分镜脚本。")
            l3_count = sum(1 for s in doc.shots if resolve_shot_media_level(s, pdir, slug).media_level == "L3")
            if l3_count == 0:
                raise HTTPException(status_code=400, detail="请至少生成 1 个分镜视频（L3）后再锁定第 4 步。")

    updated_cfg, updated_doc = workspace.set_stage_lock(
        slug=slug,
        step=step,
        locked=req.locked,
        locked_by="director",
        unlock_downstream=req.unlock_downstream,
    )
    return {
        "project": updated_cfg,
        "storyboard": _enrich_storyboard(workspace, slug, updated_doc),
    }


@router.patch("/{slug}")
async def patch_project(
    slug: str,
    payload: ProjectPatchPayload,
    workspace: WorkspaceManager = Depends(get_workspace),
):
    try:
        updated = workspace.update_project(slug, archived=payload.archived, title=payload.title)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"project": updated}


@router.delete("/{slug}")
async def delete_project(slug: str, workspace: WorkspaceManager = Depends(get_workspace)) -> dict[str, str]:
    try:
        workspace.delete_project(slug)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"status": "deleted", "slug": slug}


@router.put("/{slug}/brief")
async def update_brief(
    slug: str,
    brief: BriefConfig,
    workspace: WorkspaceManager = Depends(get_workspace),
):
    try:
        workspace.get_project(slug)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    saved = workspace.save_brief(slug, brief)
    return {"brief": saved, "project": workspace.get_project(slug)}


@router.get("/{slug}/brief/cocreate")
async def get_brief_cocreate_session(
    slug: str,
    workspace: WorkspaceManager = Depends(get_workspace),
) -> BriefCoCreateSession:
    try:
        workspace.get_project(slug)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return workspace.load_brief_cocreate(slug)


@router.post("/{slug}/brief/cocreate")
async def cocreate_project_brief(
    slug: str,
    payload: BriefCoCreatePayload,
    workspace: WorkspaceManager = Depends(get_workspace),
    llm: LLMProvider = Depends(get_llm_provider),
):
    try:
        workspace.get_project(slug)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    try:
        session, reply_msg, merged_brief, used_model = await cocreate_brief_turn(
            workspace=workspace,
            llm=llm,
            slug=slug,
            user_message=payload.message,
            current_brief=payload.current_brief,
            model=payload.model,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"调用本地千问共创简报失败：{exc}") from exc

    return {
        "session": session,
        "reply": reply_msg,
        "draft_brief": merged_brief,
        "updated_fields": reply_msg.updated_fields,
        "model": used_model,
    }


@router.delete("/{slug}/brief/cocreate")
async def clear_brief_cocreate_session(
    slug: str,
    workspace: WorkspaceManager = Depends(get_workspace),
) -> BriefCoCreateSession:
    try:
        workspace.get_project(slug)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return workspace.clear_brief_cocreate(slug)


@router.post("/{slug}/analyze")
async def analyze_project_audio(
    slug: str,
    lyrics_text: str | None = Form(None),
    workspace: WorkspaceManager = Depends(get_workspace),
):
    try:
        cfg = workspace.get_project(slug)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    if not cfg.audio_file:
        raise HTTPException(status_code=400, detail="该项目尚未上传音频文件。")

    audio_path = workspace.project_dir(slug) / cfg.audio_file
    if not audio_path.is_file():
        raise HTTPException(status_code=404, detail="音频文件缺失。")

    if lyrics_text is not None:
        workspace.save_lyrics_text(slug, lyrics_text)

    effective_lyrics = lyrics_text if lyrics_text is not None else workspace.load_lyrics_text(slug)
    structure = analyze_audio(audio_path, cfg.audio_file, lyrics_text=effective_lyrics)
    workspace.record_section_snapshot(
        slug,
        structure.sections,
        source="auto_analyze",
        note=f"自动识别 ({len(structure.sections)} 段)",
    )
    workspace.save_music_structure(slug, structure)
    return structure


@router.put("/{slug}/sections")
async def update_sections(
    slug: str,
    payload: UpdateSectionsPayload,
    workspace: WorkspaceManager = Depends(get_workspace),
):
    try:
        workspace.get_project(slug)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    structure = workspace.load_music_structure(slug)
    if structure is None:
        raise HTTPException(status_code=404, detail="该项目尚未完成音频解析。")
    if not payload.sections:
        raise HTTPException(status_code=400, detail="至少需要保留 1 个乐段。")

    ordered = sorted(payload.sections, key=lambda s: s.start_s)
    normalized: list[MusicSection] = []
    for idx, sec in enumerate(ordered):
        if sec.end_s <= sec.start_s:
            raise HTTPException(status_code=400, detail=f"乐段 {sec.label} 的结束时间必须大于开始时间。")
        pts = [pt.rms for pt in structure.energy_curve if sec.start_s <= pt.t <= sec.end_s]
        avg_e = round(sum(pts) / len(pts), 3) if pts else round(sec.avg_energy, 3)
        peak_e = round(max(pts), 3) if pts else round(sec.peak_energy, 3)

        base_role = "verse"
        for candidate in ("pre_chorus", "chorus", "verse", "interlude", "intro", "bridge", "outro"):
            if sec.label.startswith(candidate):
                base_role = candidate
                break

        normalized.append(
            MusicSection(
                id=f"sec_{idx + 1}",
                label=sec.label,
                start_s=round(sec.start_s, 3),
                end_s=round(sec.end_s, 3),
                avg_energy=avg_e,
                peak_energy=peak_e,
                mood=sec.mood or MOOD_BY_ROLE.get(base_role, "balanced"),
            )
        )

    structure.sections = normalized
    workspace.record_section_snapshot(
        slug,
        normalized,
        source="manual_edit",
        note=f"手动编辑 ({len(normalized)} 段)",
    )
    workspace.save_music_structure(slug, structure)
    return structure


@router.get("/{slug}/sections/history")
async def get_section_history(slug: str, workspace: WorkspaceManager = Depends(get_workspace)):
    try:
        workspace.get_project(slug)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return workspace.load_section_history(slug)


@router.post("/{slug}/sections/rollback")
async def rollback_project_sections(
    slug: str,
    payload: RollbackSectionsPayload | None = None,
    workspace: WorkspaceManager = Depends(get_workspace),
):
    req = payload or RollbackSectionsPayload()
    try:
        workspace.get_project(slug)
        structure, history = workspace.rollback_sections(slug, version_id=req.version_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"music": structure, "section_history": history}


@router.delete("/{slug}/sections/history/{version_id}")
async def delete_section_history_item(
    slug: str,
    version_id: str,
    workspace: WorkspaceManager = Depends(get_workspace),
):
    try:
        workspace.get_project(slug)
        structure, history = workspace.delete_section_snapshot(slug, version_id)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"music": structure, "section_history": history}


@router.delete("/{slug}/sections/history")
async def clear_section_history(
    slug: str,
    keep_active: bool = Query(default=True),
    workspace: WorkspaceManager = Depends(get_workspace),
):
    try:
        workspace.get_project(slug)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    history = workspace.prune_section_history(slug, keep_active=keep_active)
    return {"section_history": history}


@router.post("/{slug}/sections/refine")
async def refine_project_sections(
    slug: str,
    payload: RefineSectionsPayload | None = None,
    workspace: WorkspaceManager = Depends(get_workspace),
    llm: LLMProvider = Depends(get_llm_provider),
):
    req = payload or RefineSectionsPayload()
    try:
        workspace.get_project(slug)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    try:
        structure, history, summary, reasons, used_model = await refine_sections_with_llm(
            workspace=workspace,
            llm=llm,
            slug=slug,
            model=req.model,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"调用本地千问校正乐段失败：{exc}") from exc

    return {
        "music": structure,
        "section_history": history,
        "summary": summary,
        "reasons": reasons,
        "model": used_model,
    }


@router.get("/{slug}/media/{rel_path:path}")
async def serve_project_media(
    slug: str,
    rel_path: str,
    workspace: WorkspaceManager = Depends(get_workspace),
):
    try:
        target = workspace.safe_resolve_media(slug, rel_path)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return FileResponse(target)
