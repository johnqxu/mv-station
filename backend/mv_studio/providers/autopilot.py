"""One-click supervised AI Autopilot orchestrating Stages 1 -> 4 cleanly."""

import asyncio
import json
import logging
import secrets
from typing import Any, Literal

from pydantic import BaseModel, Field

from mv_studio.core.audio_analyzer import analyze_audio
from mv_studio.core.validator import validate_storyboard
from mv_studio.core.workspace import WorkspaceManager, atomic_write_text, utc_now_iso
from mv_studio.providers.base import (
    ImageGenProvider,
    LLMProvider,
    VideoQualityPreset,
)
from mv_studio.providers.keyframe_planner import (
    auto_confirm_existing_keyframes,
    generate_keyframe_image,
    generate_keyframe_image_prompt,
    recommend_shot_keyframes,
    select_and_confirm_keyframe_image,
)
from mv_studio.providers.ref_gallery import LocalGalleryProvider
from mv_studio.providers.ref_recommender import (
    adopt_gallery_reference,
    build_missing_reference_wishlist,
    recommend_project_references,
    render_wishlist_markdown,
)
from mv_studio.providers.section_refiner import refine_sections_with_llm
from mv_studio.providers.storyboard_generator import generate_storyboard_with_llm
from mv_studio.providers.upscaler import LocalImageUpscaler
from mv_studio.providers.video_exporter import ExportConfig, ExportResolutionPreset, render_project_export
from mv_studio.providers.video_generator import VideoJobManager, resolve_shot_video_inputs
from mv_studio.schemas import KeyframeItem, Shot
from mv_studio.schemas.storyboard import resolve_shot_media_level

logger = logging.getLogger(__name__)

AutopilotStageKey = Literal[
    "step1_music",
    "step2_storyboard",
    "step2_5_refs",
    "step3_keyframes",
    "step4_videos",
    "step5_export",
]


class AutopilotConfig(BaseModel):
    """Execution parameters for a supervised full-auto MV pipeline run."""

    stop_after_step: Literal[2, 3, 4, 5] = 4
    refine_sections: bool = True
    use_ref_gallery: bool = True
    ref_match_threshold: float = 0.46
    auto_export_missing_wishlist: bool = True
    video_quality_preset: VideoQualityPreset = "turbo_preview"
    export_resolution: ExportResolutionPreset = "1080p"
    overwrite_existing: bool = False
    model: str | None = None


class AutopilotStageItem(BaseModel):
    """Progress card for one pipeline phase inside an Autopilot job."""

    key: AutopilotStageKey
    label: str
    status: Literal["pending", "running", "completed", "skipped", "failed", "cancelled"] = "pending"
    detail: str = ""
    done_count: int = 0
    total_count: int = 0


class AutopilotLogEntry(BaseModel):
    """Structured timestamped log line displayed in the Autopilot console."""

    at: str
    level: Literal["info", "success", "warn", "error"] = "info"
    message: str


class AutopilotJobState(BaseModel):
    """Serializable Autopilot run snapshot polled by frontend."""

    job_id: str
    slug: str
    status: Literal["running", "completed", "failed", "cancelled"] = "running"
    current_stage: AutopilotStageKey | None = None
    progress_pct: int = 0
    config: AutopilotConfig = Field(default_factory=AutopilotConfig)
    stages: list[AutopilotStageItem] = Field(default_factory=list)
    logs: list[AutopilotLogEntry] = Field(default_factory=list)
    created_at: str
    finished_at: str | None = None
    error: str | None = None
    wishlist_path: str | None = None
    export_rel_path: str | None = None
    summary: dict[str, int] = Field(default_factory=dict)


class _AutopilotCancelled(Exception):
    """Internal control-flow signal when user cancels an active Autopilot run."""


def _default_stages() -> list[AutopilotStageItem]:
    return [
        AutopilotStageItem(key="step1_music", label="第 1 步 · 音频解析与乐段锁定"),
        AutopilotStageItem(key="step2_storyboard", label="第 2 步 · 千问文字分镜与校验锁定"),
        AutopilotStageItem(key="step2_5_refs", label="第 2.5 步 · 千问参考图检索与清单导出"),
        AutopilotStageItem(key="step3_keyframes", label="第 3 步 · 关键帧规划、生图与确认锁定"),
        AutopilotStageItem(key="step4_videos", label="第 4 步 · 分镜视频批量渲染与锁定"),
        AutopilotStageItem(key="step5_export", label="第 5 步 · FFmpeg 整片合成导出"),
    ]


def _stage_by_key(job: AutopilotJobState, key: AutopilotStageKey) -> AutopilotStageItem:
    for item in job.stages:
        if item.key == key:
            return item
    raise KeyError(key)


def _recompute_progress(job: AutopilotJobState) -> None:
    if job.status == "completed":
        job.progress_pct = 100
        return
    if not job.stages:
        job.progress_pct = 0
        return
    total_units = 0.0
    for st in job.stages:
        if st.status in {"completed", "skipped"}:
            total_units += 1.0
        elif st.status == "running":
            if st.total_count > 0:
                total_units += min(0.95, st.done_count / float(st.total_count))
            else:
                total_units += 0.25
    job.progress_pct = min(99, max(0, int(round((total_units / float(len(job.stages))) * 100))))


def _ensure_shot_keyframes(shot: Shot) -> list[KeyframeItem]:
    """Build fallback first/last keyframes when LLM shot-level recommendation fails."""
    mode = shot.keyframe_strategy.video_mode
    count = shot.keyframe_strategy.count or (2 if mode == "fl2v" else 0 if mode == "t2v" else 1)
    if mode == "t2v" or count <= 0:
        return []
    out: list[KeyframeItem] = list(shot.keyframes)
    if len(out) >= count:
        return out
    base_desc = (shot.visual_desc or f"镜头 #{shot.index:02d} 画面").strip()
    if len(out) == 0:
        out.append(
            KeyframeItem(
                id=f"{shot.id}_kf1",
                role="first_frame",
                desc=f"{base_desc}（首帧定场构图）",
                desc_confirmed=True,
            )
        )
    if count >= 2 and len(out) < 2:
        out.append(
            KeyframeItem(
                id=f"{shot.id}_kf2",
                role="last_frame",
                desc=f"{base_desc}（尾帧情绪延续收束）",
                desc_confirmed=True,
            )
        )
    return out


class AutopilotJobManager:
    """Manages one background AI Autopilot run per project slug."""

    def __init__(self, workspace: WorkspaceManager) -> None:
        self.workspace = workspace
        self._jobs_by_slug: dict[str, AutopilotJobState] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._cancel_events: dict[str, asyncio.Event] = {}
        self._active_video_job_id: dict[str, str | None] = {}

    def get_job(self, slug: str) -> AutopilotJobState | None:
        return self._jobs_by_slug.get(slug)

    def discard_project(self, slug: str) -> None:
        """Drop finished job state after the project's media has been replaced."""
        self._jobs_by_slug.pop(slug, None)
        self._tasks.pop(slug, None)
        self._cancel_events.pop(slug, None)
        self._active_video_job_id.pop(slug, None)

    def _log(
        self,
        job: AutopilotJobState,
        message: str,
        level: Literal["info", "success", "warn", "error"] = "info",
    ) -> None:
        job.logs.append(AutopilotLogEntry(at=utc_now_iso(), level=level, message=message))
        if len(job.logs) > 200:
            job.logs = job.logs[-200:]

    def _check_cancel(self, slug: str) -> None:
        ev = self._cancel_events.get(slug)
        if ev is not None and ev.is_set():
            raise _AutopilotCancelled("已收到导演停止指令")

    async def start_job(
        self,
        slug: str,
        config: AutopilotConfig | None = None,
        *,
        llm: LLMProvider,
        image: ImageGenProvider,
        gallery: LocalGalleryProvider | None,
        upscaler: LocalImageUpscaler,
        video_jobs: VideoJobManager,
    ) -> tuple[AutopilotJobState, bool]:
        self.workspace.get_project(slug)
        existing = self._jobs_by_slug.get(slug)
        existing_task = self._tasks.get(slug)
        if existing is not None and existing.status == "running" and existing_task and not existing_task.done():
            return existing, False

        cfg = config or AutopilotConfig()
        job = AutopilotJobState(
            job_id=f"auto_{secrets.token_hex(6)}",
            slug=slug,
            status="running",
            current_stage="step1_music",
            progress_pct=0,
            config=cfg,
            stages=_default_stages(),
            created_at=utc_now_iso(),
            summary={
                "refs_adopted": 0,
                "refs_missing": 0,
                "keyframes_generated": 0,
                "videos_generated": 0,
                "failed_items": 0,
            },
        )
        self._log(job, f"启动一键 AI 全自动委托（目标截至第 {cfg.stop_after_step} 步）")
        self._jobs_by_slug[slug] = job
        ev = asyncio.Event()
        self._cancel_events[slug] = ev
        self._active_video_job_id[slug] = None

        task = asyncio.create_task(
            self._run_pipeline(
                slug=slug,
                job=job,
                llm=llm,
                image=image,
                gallery=gallery,
                upscaler=upscaler,
                video_jobs=video_jobs,
            ),
            name=f"mv_autopilot_{slug}",
        )
        self._tasks[slug] = task
        return job, True

    async def cancel_job(
        self,
        slug: str,
        video_jobs: VideoJobManager | None = None,
    ) -> AutopilotJobState | None:
        job = self._jobs_by_slug.get(slug)
        if job is None:
            return None
        ev = self._cancel_events.get(slug)
        already_cancelling = ev is not None and ev.is_set()
        if ev is not None:
            ev.set()

        active_vid = self._active_video_job_id.get(slug)
        if active_vid and video_jobs is not None:
            try:
                await video_jobs.cancel_job(slug, active_vid)
            except Exception:
                pass

        task = self._tasks.get(slug)
        if task is not None and not task.done():
            task.cancel()

        if job.status == "running" and not already_cancelling:
            self._log(job, "正在停止 AI 全自动委托任务...", "warn")
        return job

    async def shutdown(self) -> None:
        for ev in self._cancel_events.values():
            ev.set()
        for task in list(self._tasks.values()):
            if not task.done():
                task.cancel()
        for task in list(self._tasks.values()):
            try:
                await task
            except BaseException:
                pass
        self._tasks.clear()

    async def _run_pipeline(
        self,
        *,
        slug: str,
        job: AutopilotJobState,
        llm: LLMProvider,
        image: ImageGenProvider,
        gallery: LocalGalleryProvider | None,
        upscaler: LocalImageUpscaler,
        video_jobs: VideoJobManager,
    ) -> None:
        cfg = job.config
        try:
            await self._run_step1(slug, job, cfg, llm)
            await self._run_step2(slug, job, cfg, llm)

            if cfg.stop_after_step <= 2:
                for k in ("step2_5_refs", "step3_keyframes", "step4_videos", "step5_export"):
                    st = _stage_by_key(job, k)
                    st.status = "skipped"
                    st.detail = f"已按设定在第 {cfg.stop_after_step} 步完成后结束"
                job.status = "completed"
                job.current_stage = None
                job.finished_at = utc_now_iso()
                _recompute_progress(job)
                self._log(job, f"AI 全自动委托已完成至第 {cfg.stop_after_step} 步。", "success")
                return

            await self._run_step2_5(slug, job, cfg, llm, gallery, upscaler)
            await self._run_step3(slug, job, cfg, llm, image)

            if cfg.stop_after_step <= 3:
                for k in ("step4_videos", "step5_export"):
                    st_skip = _stage_by_key(job, k)
                    st_skip.status = "skipped"
                    st_skip.detail = "已按设定在第 3 步完成后结束"
                job.status = "completed"
                job.current_stage = None
                job.finished_at = utc_now_iso()
                _recompute_progress(job)
                self._log(job, "AI 全自动委托已完成至第 3 步关键帧。", "success")
                return

            await self._run_step4(slug, job, cfg, video_jobs)

            if cfg.stop_after_step <= 4:
                st5 = _stage_by_key(job, "step5_export")
                st5.status = "skipped"
                st5.detail = "已按设定在第 4 步完成后结束（可随时进入第 5 步一键导出整片）"
                job.status = "completed"
                job.current_stage = None
                job.finished_at = utc_now_iso()
                _recompute_progress(job)
                self._log(
                    job,
                    (
                        f"已完成至第 4 步：出图 {job.summary.get('keyframes_generated', 0)} 张，"
                        f"出片 {job.summary.get('videos_generated', 0)} 镜，"
                        f"采纳参考图 {job.summary.get('refs_adopted', 0)} 张。"
                    ),
                    "success",
                )
                return

            await self._run_step5(slug, job, cfg)

            job.status = "completed"
            job.current_stage = None
            job.finished_at = utc_now_iso()
            _recompute_progress(job)
            self._log(
                job,
                (
                    f"全部流水线执行完成：出图 {job.summary.get('keyframes_generated', 0)} 张，"
                    f"出片 {job.summary.get('videos_generated', 0)} 镜，"
                    f"整片导出：{job.export_rel_path or '已就绪'}。"
                ),
                "success",
            )
        except (_AutopilotCancelled, asyncio.CancelledError):
            job.status = "cancelled"
            job.current_stage = None
            job.finished_at = utc_now_iso()
            for st in job.stages:
                if st.status == "running":
                    st.status = "cancelled"
                    st.detail = "已取消"
            _recompute_progress(job)
            self._log(job, "AI 全自动委托已取消，已完成与已锁定的进度已保留。", "warn")
        except Exception as exc:
            logger.exception("Autopilot pipeline failed for slug=%s", slug)
            job.status = "failed"
            job.error = str(exc)
            job.finished_at = utc_now_iso()
            for st in job.stages:
                if st.status == "running":
                    st.status = "failed"
                    st.detail = str(exc)
            _recompute_progress(job)
            self._log(job, f"AI 全自动委托中断：{exc}", "error")
        finally:
            self._active_video_job_id[slug] = None

    async def _run_step1(
        self,
        slug: str,
        job: AutopilotJobState,
        cfg: AutopilotConfig,
        llm: LLMProvider,
    ) -> None:
        self._check_cancel(slug)
        st = _stage_by_key(job, "step1_music")
        job.current_stage = "step1_music"
        proj = self.workspace.sync_project_stage_locks(slug)
        music = self.workspace.load_music_structure(slug)

        if proj.stage_locks.step1.locked and music is not None and music.sections and not cfg.overwrite_existing:
            st.status = "skipped"
            st.detail = f"已锁定（{len(music.sections)} 乐段），跳过重析"
            _recompute_progress(job)
            self._log(job, st.detail)
            return

        st.status = "running"
        st.total_count = 2 if cfg.refine_sections else 1
        _recompute_progress(job)

        if music is None or cfg.overwrite_existing:
            if not proj.audio_file:
                raise ValueError("该项目缺少音频文件，无法执行音频解析。")
            audio_path = self.workspace.project_dir(slug) / proj.audio_file
            if not audio_path.is_file():
                raise FileNotFoundError(f"音频文件不存在：{proj.audio_file}")
            st.detail = "正在解析音频节拍、BPM 与乐段..."
            self._log(job, st.detail)
            lyrics = self.workspace.load_lyrics_text(slug)
            music = await asyncio.to_thread(analyze_audio, audio_path, proj.audio_file, lyrics_text=lyrics)
            self.workspace.record_section_snapshot(
                slug,
                music.sections,
                source="auto_analyze",
                note=f"AI 自动解析 ({len(music.sections)} 段)",
            )
            self.workspace.save_music_structure(slug, music)
        st.done_count = 1
        _recompute_progress(job)
        self._check_cancel(slug)

        if cfg.refine_sections:
            st.detail = "千问校正乐段边界..."
            self._log(job, st.detail)
            try:
                music, _hist, summary, _reasons, _model = await refine_sections_with_llm(
                    workspace=self.workspace,
                    llm=llm,
                    slug=slug,
                    model=cfg.model,
                )
                self._log(job, f"千问乐段校正完成：{summary}")
            except Exception as exc:
                self._log(job, f"千问乐段校正跳过（保留 DSP 基准）：{exc}", "warn")
            st.done_count = 2

        self.workspace.set_stage_lock(slug, 1, True, locked_by="autopilot", unlock_downstream=False)
        st.status = "completed"
        st.detail = f"已完成并锁定（{len(music.sections)} 乐段 · BPM {music.bpm:.0f}）"
        _recompute_progress(job)
        self._log(job, st.detail, "success")

    async def _run_step2(
        self,
        slug: str,
        job: AutopilotJobState,
        cfg: AutopilotConfig,
        llm: LLMProvider,
    ) -> None:
        self._check_cancel(slug)
        st = _stage_by_key(job, "step2_storyboard")
        job.current_stage = "step2_storyboard"
        proj = self.workspace.sync_project_stage_locks(slug)
        doc = self.workspace.load_active_storyboard(slug)

        if proj.stage_locks.step2.locked and doc is not None and doc.shots and not cfg.overwrite_existing:
            st.status = "skipped"
            st.detail = f"已锁定（{len(doc.shots)} 镜），跳过重生成"
            _recompute_progress(job)
            self._log(job, st.detail)
            return

        st.status = "running"
        st.total_count = 2
        _recompute_progress(job)

        if doc is None or not doc.shots or cfg.overwrite_existing:
            st.detail = "千问生成全曲文字分镜脚本..."
            self._log(job, st.detail)
            doc = await generate_storyboard_with_llm(
                workspace=self.workspace,
                llm=llm,
                slug=slug,
                model=cfg.model,
                snap_beats=True,
                reference_current_storyboard=False,
            )
            doc = self.workspace.save_variant(slug, doc, activate=True)

        st.done_count = 1
        _recompute_progress(job)
        self._check_cancel(slug)

        music = self.workspace.load_music_structure(slug)
        mode = self.workspace.get_mode(proj.mode)
        lexicon = self.workspace.get_lexicon()
        report = validate_storyboard(doc, music=music, mode=mode, lexicon=lexicon)
        errors = [iss for iss in report.issues if iss.severity == "error"]
        if errors:
            raise ValueError(f"第 2 步分镜校验仍有 {len(errors)} 处阻断错误（{errors[0].message}），已停止。")

        self.workspace.set_stage_lock(slug, 2, True, locked_by="autopilot", unlock_downstream=False)
        st.done_count = 2
        st.status = "completed"
        st.detail = f"已定稿并锁定（{len(doc.shots)} 镜 · 0 阻断错误）"
        _recompute_progress(job)
        self._log(job, st.detail, "success")

    async def _run_step2_5(
        self,
        slug: str,
        job: AutopilotJobState,
        cfg: AutopilotConfig,
        llm: LLMProvider,
        gallery: LocalGalleryProvider | None,
        upscaler: LocalImageUpscaler,
    ) -> None:
        self._check_cancel(slug)
        st = _stage_by_key(job, "step2_5_refs")
        job.current_stage = "step2_5_refs"

        if not cfg.use_ref_gallery:
            st.status = "skipped"
            st.detail = "已关闭参考图库自动匹配"
            _recompute_progress(job)
            return

        if gallery is None or not gallery.is_available():
            st.status = "skipped"
            st.detail = "本地向量参考图库未就绪，跳过"
            _recompute_progress(job)
            self._log(job, st.detail, "warn")
            return

        st.status = "running"
        st.detail = "千问推荐全曲参考图需求并检索向量图库..."
        self._log(job, st.detail)
        _recompute_progress(job)

        try:
            plan = await recommend_project_references(
                workspace=self.workspace,
                llm=llm,
                gallery=gallery,
                slug=slug,
                match_threshold=cfg.ref_match_threshold,
                overwrite=cfg.overwrite_existing,
                model=cfg.model,
            )
            self._check_cancel(slug)

            adopt_candidates = [
                it
                for it in plan.items
                if it.status == "pending"
                and it.candidates
                and float(it.candidates[0].score) >= cfg.ref_match_threshold
            ]
            st.total_count = max(1, len(adopt_candidates))
            adopted_count = 0
            for idx, it in enumerate(adopt_candidates, start=1):
                self._check_cancel(slug)
                best = it.candidates[0]
                try:
                    await adopt_gallery_reference(
                        workspace=self.workspace,
                        gallery=gallery,
                        upscaler=upscaler,
                        slug=slug,
                        item_id=it.id,
                        gallery_path=best.path,
                        auto_upscale=True,
                        apply_to_same_label=False,
                    )
                    adopted_count += 1
                except Exception as exc:
                    self._log(job, f"自动采纳参考图「{it.label}」失败：{exc}", "warn")
                st.done_count = idx
                _recompute_progress(job)

            job.summary["refs_adopted"] = adopted_count

            if cfg.auto_export_missing_wishlist:
                wishlist = build_missing_reference_wishlist(
                    self.workspace,
                    slug,
                    dedupe=True,
                    include_pending=True,
                )
                task_count = int((wishlist.get("summary") or {}).get("task_count") or 0)
                job.summary["refs_missing"] = task_count
                if task_count > 0:
                    pdir = self.workspace.project_dir(slug)
                    exports_dir = pdir / "exports"
                    exports_dir.mkdir(parents=True, exist_ok=True)
                    atomic_write_text(
                        exports_dir / "ref_wishlist_autopilot.json",
                        json.dumps(wishlist, ensure_ascii=False, indent=2),
                    )
                    atomic_write_text(
                        exports_dir / "ref_wishlist_autopilot.md",
                        render_wishlist_markdown(wishlist),
                    )
                    job.wishlist_path = "exports/ref_wishlist_autopilot.json"

            st.status = "completed"
            st.detail = f"自动采纳 {adopted_count} 项 · 待补缺 {job.summary.get('refs_missing', 0)} 项"
            _recompute_progress(job)
            self._log(job, st.detail, "success")
        except _AutopilotCancelled:
            raise
        except Exception as exc:
            st.status = "completed"
            st.detail = f"参考图推荐部分跳过：{exc}"
            _recompute_progress(job)
            self._log(job, f"参考图自动推荐降级跳过（继续关键帧生图）：{exc}", "warn")

    async def _run_step3(
        self,
        slug: str,
        job: AutopilotJobState,
        cfg: AutopilotConfig,
        llm: LLMProvider,
        image: ImageGenProvider,
    ) -> None:
        self._check_cancel(slug)
        st = _stage_by_key(job, "step3_keyframes")
        job.current_stage = "step3_keyframes"
        proj = self.workspace.sync_project_stage_locks(slug)
        doc = self.workspace.load_active_storyboard(slug)
        if doc is None or not doc.shots:
            raise ValueError("当前无生效分镜脚本，无法执行第 3 步。")

        if proj.stage_locks.step3.locked and not cfg.overwrite_existing:
            st.status = "skipped"
            st.detail = "关键帧已全部确认锁定，跳过"
            _recompute_progress(job)
            self._log(job, st.detail)
            return

        st.status = "running"
        shot_ids = [s.id for s in doc.shots]
        st.total_count = max(1, len(shot_ids) * 2)
        st.done_count = 0
        _recompute_progress(job)

        pdir = self.workspace.project_dir(slug)

        # Phase 3A: batch Qwen4 planning & prompt generation first so Qwen4 & H3 do not ping-pong in memory
        for idx, shot_id in enumerate(shot_ids, start=1):
            self._check_cancel(slug)
            live_doc = self.workspace.load_active_storyboard(slug)
            if live_doc is None:
                raise ValueError("分镜脚本在执行期间丢失。")
            shot = next((s for s in live_doc.shots if s.id == shot_id), None)
            if shot is None or shot.keyframe_strategy.video_mode == "t2v":
                st.done_count = idx
                _recompute_progress(job)
                continue

            st.detail = f"第 3 步 (1/2) · 千问规划与提示词 #{shot.index:02d}/{len(shot_ids)}..."
            _recompute_progress(job)

            try:
                need_count = shot.keyframe_strategy.count or (
                    2 if shot.keyframe_strategy.video_mode == "fl2v" else 1
                )
                if len(shot.keyframes) < need_count:
                    try:
                        live_doc, _summary, _model = await recommend_shot_keyframes(
                            workspace=self.workspace,
                            llm=llm,
                            slug=slug,
                            shot_id=shot.id,
                            model=cfg.model,
                        )
                    except (_AutopilotCancelled, asyncio.CancelledError):
                        raise
                    except Exception as exc:
                        self._log(job, f"镜头 #{shot.index:02d} 关键帧规划改用兜底模板：{exc}", "warn")
                        shot.keyframes = _ensure_shot_keyframes(shot)
                        s_idx = next(i for i, item in enumerate(live_doc.shots) if item.id == shot.id)
                        live_doc.shots[s_idx] = shot
                        live_doc = self.workspace.save_variant(slug, live_doc, activate=True)

                shot = next(s for s in live_doc.shots if s.id == shot_id)
                kf_ids = [kf.id for kf in shot.keyframes]
                for kf_id in kf_ids:
                    self._check_cancel(slug)
                    cur_doc = self.workspace.load_active_storyboard(slug)
                    cur_shot = next(s for s in cur_doc.shots if s.id == shot_id)
                    cur_kf = next(k for k in cur_shot.keyframes if k.id == kf_id)
                    if cfg.overwrite_existing or not cur_kf.image_prompt.strip():
                        await generate_keyframe_image_prompt(
                            workspace=self.workspace,
                            llm=llm,
                            slug=slug,
                            shot_id=shot_id,
                            kf_id=kf_id,
                            confirm_desc=True,
                            model=cfg.model,
                        )
                        self._check_cancel(slug)
            except (_AutopilotCancelled, asyncio.CancelledError):
                raise
            except Exception as exc:
                job.summary["failed_items"] = job.summary.get("failed_items", 0) + 1
                self._log(job, f"镜头 #{shot.index:02d} 提示词规划失败（已跳过）：{exc}", "error")

            st.done_count = idx
            _recompute_progress(job)

        # Phase 3B: batch MiniMax H3 image generation & confirmation
        for idx, shot_id in enumerate(shot_ids, start=1):
            self._check_cancel(slug)
            live_doc = self.workspace.load_active_storyboard(slug)
            if live_doc is None:
                raise ValueError("分镜脚本在执行期间丢失。")
            shot = next((s for s in live_doc.shots if s.id == shot_id), None)
            if shot is None or shot.keyframe_strategy.video_mode == "t2v":
                st.done_count = len(shot_ids) + idx
                _recompute_progress(job)
                continue

            st.detail = f"第 3 步 (2/2) · H3 生成关键帧图 #{shot.index:02d}/{len(shot_ids)}..."
            _recompute_progress(job)

            try:
                kf_ids = [kf.id for kf in shot.keyframes]
                for kf_id in kf_ids:
                    self._check_cancel(slug)
                    cur_doc = self.workspace.load_active_storyboard(slug)
                    cur_shot = next(s for s in cur_doc.shots if s.id == shot_id)
                    cur_kf = next(k for k in cur_shot.keyframes if k.id == kf_id)
                    has_file = bool(
                        cur_kf.selected_keyframe
                        and (pdir / cur_kf.selected_keyframe.lstrip("/")).is_file()
                    )

                    if cfg.overwrite_existing or not has_file:
                        await generate_keyframe_image(
                            workspace=self.workspace,
                            image_provider=image,
                            slug=slug,
                            shot_id=shot_id,
                            kf_id=kf_id,
                            use_reference=True,
                            llm=None,
                        )
                        job.summary["keyframes_generated"] = job.summary.get("keyframes_generated", 0) + 1
                        self._check_cancel(slug)

                    cur_doc = self.workspace.load_active_storyboard(slug)
                    cur_shot = next(s for s in cur_doc.shots if s.id == shot_id)
                    cur_kf = next(k for k in cur_shot.keyframes if k.id == kf_id)
                    if not cur_kf.image_confirmed:
                        select_and_confirm_keyframe_image(
                            workspace=self.workspace,
                            slug=slug,
                            shot_id=shot_id,
                            kf_id=kf_id,
                            selected_keyframe=None,
                            confirm=True,
                        )
            except (_AutopilotCancelled, asyncio.CancelledError):
                raise
            except Exception as exc:
                job.summary["failed_items"] = job.summary.get("failed_items", 0) + 1
                self._log(job, f"镜头 #{shot.index:02d} 关键帧出图失败（已跳过）：{exc}", "error")

            st.done_count = len(shot_ids) + idx
            _recompute_progress(job)

        final_doc, _extra = auto_confirm_existing_keyframes(self.workspace, slug)
        all_ready = True
        if final_doc is None or not final_doc.shots:
            all_ready = False
        else:
            for s in final_doc.shots:
                try:
                    resolve_shot_video_inputs(pdir, s, require_confirmed=True)
                except ValueError:
                    all_ready = False
                    break

        if all_ready:
            self.workspace.set_stage_lock(slug, 3, True, locked_by="autopilot", unlock_downstream=False)
            st.status = "completed"
            st.detail = f"已全员出图并锁定第 3 步（本轮生图 {job.summary.get('keyframes_generated', 0)} 张）"
            self._log(job, st.detail, "success")
        else:
            st.status = "completed"
            st.detail = "关键帧已尽力处理，但部分镜头未就绪，暂未自动锁定第 3 步"
            self._log(job, st.detail, "warn")
        _recompute_progress(job)

    async def _run_step4(
        self,
        slug: str,
        job: AutopilotJobState,
        cfg: AutopilotConfig,
        video_jobs: VideoJobManager,
    ) -> None:
        self._check_cancel(slug)
        st = _stage_by_key(job, "step4_videos")
        job.current_stage = "step4_videos"
        proj = self.workspace.sync_project_stage_locks(slug)
        doc = self.workspace.load_active_storyboard(slug)
        if doc is None or not doc.shots:
            raise ValueError("当前无生效分镜脚本。")

        if proj.stage_locks.step4.locked and not cfg.overwrite_existing:
            st.status = "skipped"
            st.detail = "视频生成步骤已锁定，跳过"
            _recompute_progress(job)
            return

        st.status = "running"
        st.total_count = len(doc.shots)
        _recompute_progress(job)

        pdir = self.workspace.project_dir(slug)
        shot_ids = [s.id for s in doc.shots]
        shot_failures = 0

        for idx, shot_id in enumerate(shot_ids, start=1):
            self._check_cancel(slug)
            cur_doc = self.workspace.load_active_storyboard(slug)
            if cur_doc is None:
                break
            shot = next((s for s in cur_doc.shots if s.id == shot_id), None)
            if shot is None:
                st.done_count = idx
                _recompute_progress(job)
                continue

            is_l3 = resolve_shot_media_level(shot, pdir, slug).media_level == "L3"
            if is_l3 and not cfg.overwrite_existing:
                st.done_count = idx
                st.detail = f"镜头 #{shot.index:02d} 已有成片，跳过"
                _recompute_progress(job)
                continue

            try:
                resolve_shot_video_inputs(pdir, shot, require_confirmed=True)
            except ValueError as exc:
                self._log(job, f"镜头 #{shot.index:02d} 关键帧未就绪，跳过生视频：{exc}", "warn")
                st.done_count = idx
                _recompute_progress(job)
                continue

            st.detail = f"正在渲染镜头 #{shot.index:02d}/{len(shot_ids)}..."
            _recompute_progress(job)

            try:
                vjob, _created = await video_jobs.submit_shot_job(
                    slug=slug,
                    shot_id=shot.id,
                    quality_preset=cfg.video_quality_preset,
                    require_confirmed_keyframes=True,
                )
                self._active_video_job_id[slug] = vjob.job_id

                while True:
                    ev = self._cancel_events.get(slug)
                    if ev is not None and ev.is_set():
                        await video_jobs.cancel_job(slug, vjob.job_id)
                        raise _AutopilotCancelled("已取消当前视频渲染")
                    live_vjob = video_jobs.get_job(slug, vjob.job_id)
                    if live_vjob.status == "completed":
                        job.summary["videos_generated"] = job.summary.get("videos_generated", 0) + 1
                        break
                    if live_vjob.status == "failed":
                        raise RuntimeError(live_vjob.error or "视频渲染失败")
                    if live_vjob.status == "cancelled":
                        raise _AutopilotCancelled("视频渲染任务被取消")
                    st.detail = f"镜头 #{shot.index:02d} · {live_vjob.stage} ({live_vjob.progress_pct}%)"
                    await asyncio.sleep(0.2)
            except _AutopilotCancelled:
                raise
            except Exception as exc:
                shot_failures += 1
                job.summary["failed_items"] = job.summary.get("failed_items", 0) + 1
                self._log(job, f"镜头 #{shot.index:02d} 视频渲染失败（已跳过）：{exc}", "error")
            finally:
                self._active_video_job_id[slug] = None

            st.done_count = idx
            _recompute_progress(job)

        final_doc = self.workspace.load_active_storyboard(slug)
        l3_count = (
            sum(1 for s in final_doc.shots if resolve_shot_media_level(s, pdir, slug).media_level == "L3")
            if final_doc
            else 0
        )
        proj_after = self.workspace.sync_project_stage_locks(slug)
        if proj_after.stage_locks.step3.locked and l3_count > 0 and shot_failures == 0:
            self.workspace.set_stage_lock(slug, 4, True, locked_by="autopilot", unlock_downstream=False)
            st.status = "completed"
            st.detail = f"已完成 {l3_count}/{len(shot_ids)} 镜并锁定第 4 步"
            self._log(job, st.detail, "success")
        else:
            st.status = "completed"
            st.detail = f"已完成 {l3_count}/{len(shot_ids)} 镜（待人工核对后锁定第 4 步）"
            self._log(job, st.detail, "warn")
        _recompute_progress(job)

    async def _run_step5(
        self,
        slug: str,
        job: AutopilotJobState,
        cfg: AutopilotConfig,
    ) -> None:
        self._check_cancel(slug)
        st = _stage_by_key(job, "step5_export")
        job.current_stage = "step5_export"
        st.status = "running"
        st.detail = "正在使用 FFmpeg 合成整片成片与原曲音轨..."
        st.done_count = 0
        st.total_count = 1
        _recompute_progress(job)
        self._log(job, st.detail)

        async def _on_export_prog(stage_text: str, done: int, total: int) -> None:
            self._check_cancel(slug)
            st.detail = stage_text
            st.done_count = done
            st.total_count = max(1, total)
            _recompute_progress(job)

        record = await render_project_export(
            workspace=self.workspace,
            slug=slug,
            config=ExportConfig(
                resolution=cfg.export_resolution,
                apply_transitions=True,
                allow_rough_cut=True,
                export_srt=True,
            ),
            on_progress=_on_export_prog,
        )
        job.export_rel_path = record.rel_path
        st.status = "completed"
        st.done_count = st.total_count
        st.detail = f"已合成：{record.filename}（{record.width}×{record.height} · {record.duration_s:.1f}s）"
        _recompute_progress(job)
        self._log(job, st.detail, "success")
