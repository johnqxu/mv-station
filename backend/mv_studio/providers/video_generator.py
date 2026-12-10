"""Step 4 video generation orchestration, duration alignment, and async background job queue."""

import asyncio
import json
import logging
import secrets
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel

from mv_studio.core.workspace import WorkspaceManager, utc_now_iso
from mv_studio.providers.base import (
    LLMProvider,
    VideoGenProvider,
    VideoGenRequest,
    VideoProgressCallback,
    VideoQualityPreset,
)
from mv_studio.providers.keyframe_planner import (
    _find_shot_with_neighbors,
    _section_map,
    _should_rescue_empty_patch,
)
from mv_studio.providers.video_h3 import (
    VIDEO_QUALITY_PRESETS,
    align_video_to_duration,
    resolve_video_dimensions,
)
from mv_studio.schemas import (
    PromptCoCreateMessage,
    Shot,
    StoryboardDocument,
    VideoPromptCoCreateLLMOutput,
    VideoPromptCoCreateSession,
    VideoPromptPatch,
)
from mv_studio.schemas.storyboard import _find_convention_media, resolve_shot_media_level

logger = logging.getLogger(__name__)

_CAMERA_MOVE_ZH: dict[str, str] = {
    "static": "固定机位稳定拍摄，画面内部保持自然动态",
    "slow_push_in": "镜头缓缓稳步向前推进聚焦主体",
    "fast_push_in": "镜头快速有力向前突进强化情绪张力",
    "push_in": "镜头缓缓稳步向前推进聚焦主体",
    "pull_out": "镜头平稳缓缓后拉展现空间纵深",
    "pan_left": "镜头流畅平稳向左平摇扫过场景",
    "pan_right": "镜头流畅平稳向右平摇扫过场景",
    "tilt_up": "镜头柔和向上仰摇展现天空与空间高度",
    "tilt_down": "镜头柔和向下俯摇落入前景细节",
    "tracking_follow": "摄影机稳定跟随主体平行移动",
    "orbit_around": "摄影机围绕主体缓缓弧线环绕推拍",
    "handheld_shake": "自然轻微的手持摄影机微动呼吸感",
    "track": "摄影机稳定横向跟随主体平滑运动",
    "handheld": "自然轻微的手持摄影机微动呼吸感",
    "crane": "摇臂缓缓升降起伏展现出宏大空间运动",
}


class VideoJobState(BaseModel):
    """Serializable async video generation job snapshot polled by frontend."""

    job_id: str
    slug: str
    shot_id: str
    shot_index: int = 0
    mode: str
    quality_preset: str
    prompt: str
    seed: int | None = None
    status: Literal["queued", "running", "completed", "failed", "cancelled"] = "queued"
    stage: str = "排队等待"
    step: int = 0
    total_steps: int = 0
    progress_pct: int = 0
    created_at: str
    started_at: str | None = None
    finished_at: str | None = None
    aligned_mp4: str | None = None
    raw_mp4: str | None = None
    error: str | None = None


def build_default_video_prompt(
    shot: Shot,
    section_mood: str = "",
    prev_shot: Shot | None = None,
    next_shot: Shot | None = None,
) -> str:
    """Build a crisp Chinese cinematic motion prompt tailored to the shot's mode & camera move."""
    cam = _CAMERA_MOVE_ZH.get(shot.camera_move, f"{shot.camera_move}运镜")
    duration = max(0.5, shot.end_s - shot.start_s)
    kfs = shot.keyframes
    video_mode = shot.keyframe_strategy.video_mode

    parts: list[str] = []
    if shot.visual_desc.strip():
        parts.append(shot.visual_desc.strip())
    parts.append(f"景别为{shot.shot_size}，{cam}，镜头节奏约{duration:.1f}秒")

    if video_mode == "fl2v" and len(kfs) >= 2:
        first_desc = (kfs[0].desc or "首帧构图").strip()
        last_desc = (kfs[-1].desc or "尾帧构图").strip()
        parts.append(f"画面从首帧「{first_desc}」流畅自然演进过渡至尾帧「{last_desc}」，人物与物体连贯变形不闪烁")
    elif video_mode == "i2v" and len(kfs) >= 1:
        first_desc = (kfs[0].desc or "首帧画面").strip()
        parts.append(f"严格延续首帧「{first_desc}」的主体外观、光影与色彩一致性，呈现真实物理风动、呼吸与光影流动")
    else:
        parts.append("光影质感真实连贯，人物与环境细节丰富流畅")

    if section_mood:
        parts.append(f"整体音乐氛围：{section_mood}")
    if next_shot is not None and shot.transition_out.type == "whip_blur":
        parts.append("镜头结尾略微加速甩出以衔接下一镜甩镜转场")
    elif prev_shot is not None and shot.transition_in.type == "crossfade":
        parts.append("镜头开头保持稳定柔和起势以适配叠化接入")

    return "；".join(parts) + "。高清电影摄影质感，动作丝滑自然。"


def _ordered_generated_keyframes(project_dir: Path, shot: Shot) -> list[tuple[str, Path, bool]]:
    """Return [(role, abs_path, is_confirmed)] for generated keyframe PNGs safely inside project_dir."""
    role_order = {"first_frame": 0, "mid_frame": 1, "last_frame": 2}
    ordered = sorted(
        enumerate(shot.keyframes),
        key=lambda item: (role_order.get(item[1].role, 1), item[0]),
    )
    resolved_dir = project_dir.resolve()
    out: list[tuple[str, Path, bool]] = []
    for _idx, kf in ordered:
        rel = (kf.selected_keyframe or "").strip().lstrip("/")
        if not rel:
            continue
        candidate = (resolved_dir / rel).resolve()
        try:
            candidate.relative_to(resolved_dir)
        except ValueError:
            continue
        if candidate.is_file():
            out.append((kf.role, candidate, bool(kf.image_confirmed)))

    # Fall back to convention drop-in keyframes/<shot_id>*.png to stay aligned with resolve_shot_media_level
    if not out:
        _conv_ref, conv_kfs, _conv_vid = _find_convention_media(resolved_dir, shot.id)
        for idx, rel in enumerate(conv_kfs):
            cand = (resolved_dir / rel).resolve()
            if cand.is_file():
                fallback_role = "first_frame" if idx == 0 else "last_frame"
                out.append((fallback_role, cand, True))
    return out


def resolve_shot_video_inputs(
    project_dir: Path,
    shot: Shot,
    require_confirmed: bool = False,
) -> tuple[Literal["t2v", "i2v", "fl2v"], str | None, str | None]:
    """Resolve H3 generation mode and validate required first/last keyframe PNG files on disk."""
    video_mode = shot.keyframe_strategy.video_mode
    kf_files = _ordered_generated_keyframes(project_dir, shot)

    if video_mode == "t2v":
        return "t2v", None, None

    if video_mode == "fl2v":
        if len(kf_files) < 2:
            raise ValueError(
                f"镜头 #{shot.index:02d}（首尾双帧 FL2V）需要先在第 3 步生成 2 张关键帧图片（当前已生成 {len(kf_files)} 张）。"
            )
        if require_confirmed:
            first_ok = kf_files[0][2]
            last_ok = kf_files[-1][2]
            if not first_ok and not last_ok:
                raise ValueError(
                    f"镜头 #{shot.index:02d} 的首帧与尾帧图片均尚未确认锁定，请先选定并确认最终关键帧图片。"
                )
            if not first_ok:
                raise ValueError(
                    f"镜头 #{shot.index:02d} 的首帧图片尚未确认锁定，请先选定并确认首帧图片。"
                )
            if not last_ok:
                raise ValueError(
                    f"镜头 #{shot.index:02d} 的尾帧图片尚未确认锁定，请先选定并确认尾帧图片。"
                )
        return "fl2v", str(kf_files[0][1]), str(kf_files[-1][1])

    # Default / i2v
    if len(kf_files) < 1:
        raise ValueError(
            f"镜头 #{shot.index:02d}（单图驱动 I2V）需要先在第 3 步生成至少 1 张关键帧图片。"
        )
    if require_confirmed and not kf_files[0][2]:
        raise ValueError(
            f"镜头 #{shot.index:02d} 的首帧关键帧图片尚未确认锁定，请先选定并确认后再生成视频。"
        )
    return "i2v", str(kf_files[0][1]), None


async def run_shot_video_generation(
    workspace: WorkspaceManager,
    provider: VideoGenProvider,
    slug: str,
    shot_id: str,
    prompt_override: str | None = None,
    quality_preset: VideoQualityPreset = "turbo_preview",
    seed: int | None = None,
    on_progress: VideoProgressCallback | None = None,
    project_lock: asyncio.Lock | None = None,
) -> tuple[StoryboardDocument, Shot, str, str]:
    """Generate raw video via provider, align to exact shot duration, and persist Shot.video."""
    lock = project_lock or asyncio.Lock()

    async with lock:
        cfg = workspace.get_project(slug)
        brief = workspace.load_brief(slug)
        music = workspace.load_music_structure(slug)
        doc = workspace.load_active_storyboard(slug)
        if doc is None:
            raise ValueError("当前项目尚无生效分镜脚本。")

        shot_idx, shot, prev_shot, next_shot = _find_shot_with_neighbors(doc, shot_id)
        pdir = workspace.project_dir(slug)
        mode, first_path, last_path = resolve_shot_video_inputs(pdir, shot)

        sections = _section_map(music)
        sec = sections.get(shot.section_id)
        effective_prompt = (
            prompt_override.strip()
            if prompt_override and prompt_override.strip()
            else (shot.video.prompt or "").strip()
        )
        if not effective_prompt:
            effective_prompt = build_default_video_prompt(
                shot=shot,
                section_mood=sec.mood if sec else "",
                prev_shot=prev_shot,
                next_shot=next_shot,
            )

        aspect_ratio = brief.aspect_ratio or cfg.aspect_ratio or "16:9"
        width, height = resolve_video_dimensions(aspect_ratio, quality_preset)
        target_duration = max(0.5, shot.end_s - shot.start_s)
        used_seed = seed if seed is not None and seed >= 0 else secrets.randbelow(2**31)

        clean_shot_id = workspace._validate_slug(shot.id)
        version_num = len(shot.video.generated_candidates) + 1
        raw_rel = f"videos/{clean_shot_id}_raw_v{version_num}_{used_seed}.mp4"
        aligned_rel = f"videos/{clean_shot_id}_v{version_num}_{used_seed}.mp4"

        # Record prompt / quality preset / generating state immediately without losing existing aligned_mp4
        shot.video.provider = "minimax_h3_video"
        shot.video.mode = mode
        shot.video.quality_preset = quality_preset
        shot.video.prompt = effective_prompt
        shot.video.status = "generating"
        shot.video.error = None
        doc.shots[shot_idx] = shot
        workspace.save_variant(slug, doc, activate=True)

    raw_abs = pdir / raw_rel
    aligned_abs = pdir / aligned_rel

    gen_result = await provider.generate(
        VideoGenRequest(
            mode=mode,
            prompt=effective_prompt,
            duration_s=target_duration,
            width=width,
            height=height,
            first_frame_path=first_path,
            last_frame_path=last_path,
            quality_preset=quality_preset,
            seed=used_seed,
            output_mp4_path=str(raw_abs),
        ),
        on_progress=on_progress,
    )

    if on_progress is not None:
        res = on_progress("对齐分镜精确时长", 1, 1)
        if asyncio.iscoroutine(res):
            await res

    _aligned_path, speed_factor = await align_video_to_duration(
        raw_mp4=raw_abs,
        aligned_mp4=aligned_abs,
        actual_duration_s=gen_result.actual_duration_s,
        target_duration_s=target_duration,
        mode=mode,
        fps=gen_result.fps,
    )

    # Reload latest active storyboard under lock so edits to other shots aren't clobbered
    async with lock:
        fresh_doc = workspace.load_active_storyboard(slug)
        if fresh_doc is None:
            raise ValueError("当前项目生效分镜在生成期间丢失。")
        fresh_idx, fresh_shot, _p, _n = _find_shot_with_neighbors(fresh_doc, shot_id)
        v = fresh_shot.video
        v.provider = "minimax_h3_video"
        v.mode = mode
        v.quality_preset = quality_preset
        if prompt_override and prompt_override.strip():
            v.prompt = prompt_override.strip()
        elif not v.prompt.strip():
            v.prompt = effective_prompt
        v.status = "ready"
        v.raw_mp4 = raw_rel
        v.aligned_mp4 = aligned_rel
        if aligned_rel not in v.generated_candidates:
            v.generated_candidates.append(aligned_rel)
        v.duration_s = round(target_duration, 3)
        v.width = width
        v.height = height
        v.fps = gen_result.fps
        v.frames = gen_result.frames
        v.speed_factor = speed_factor
        v.seed = used_seed
        v.error = None

        fresh_doc.shots[fresh_idx] = fresh_shot
        saved = workspace.save_variant(slug, fresh_doc, activate=True)

    return saved, fresh_shot, raw_rel, aligned_rel


def update_shot_video_settings(
    workspace: WorkspaceManager,
    slug: str,
    shot_id: str,
    prompt: str | None = None,
    quality_preset: VideoQualityPreset | None = None,
    selected_aligned_mp4: str | None = None,
    transition_in: str | None = None,
    transition_out: str | None = None,
    transition_duration_s: float | None = None,
) -> tuple[StoryboardDocument, Shot]:
    """Update motion prompt, active take switch, quality tier, or shot transitions."""
    doc = workspace.load_active_storyboard(slug)
    if doc is None:
        raise ValueError("当前项目尚无生效分镜脚本。")
    shot_idx, shot, _p, _n = _find_shot_with_neighbors(doc, shot_id)
    pdir = workspace.project_dir(slug).resolve()

    if prompt is not None:
        shot.video.prompt = prompt.strip()
    if quality_preset is not None:
        if quality_preset not in VIDEO_QUALITY_PRESETS:
            raise ValueError(f"不支持的视频画质预设：{quality_preset}")
        shot.video.quality_preset = quality_preset
    if selected_aligned_mp4 is not None:
        cleaned = selected_aligned_mp4.strip().lstrip("/")
        if cleaned:
            target = (pdir / cleaned).resolve()
            try:
                target.relative_to(pdir)
            except ValueError as exc:
                raise ValueError("非法视频路径。") from exc
            if not target.is_file():
                raise FileNotFoundError(f"候选视频文件不存在：{cleaned}")
            if cleaned not in shot.video.generated_candidates:
                shot.video.generated_candidates.append(cleaned)
            shot.video.aligned_mp4 = cleaned
            shot.video.status = "ready"
            shot.video.error = None
    if transition_in is not None:
        shot.transition_in.type = transition_in  # type: ignore[assignment]
    if transition_out is not None:
        shot.transition_out.type = transition_out  # type: ignore[assignment]
    if transition_duration_s is not None:
        clamped = round(max(0.1, min(1.5, float(transition_duration_s))), 2)
        if transition_in is not None or shot.transition_in.type != "cut":
            shot.transition_in.duration_s = clamped
        if transition_out is not None or shot.transition_out.type != "cut":
            shot.transition_out.duration_s = clamped

    doc.shots[shot_idx] = shot
    saved = workspace.save_variant(slug, doc, activate=True)
    return saved, shot


def clear_shot_video(
    workspace: WorkspaceManager,
    slug: str,
    shot_id: str,
    purge_candidates: bool = False,
) -> tuple[StoryboardDocument, Shot]:
    """Detach active video clip so shot drops back to L2 (keyframes)."""
    doc = workspace.load_active_storyboard(slug)
    if doc is None:
        raise ValueError("当前项目尚无生效分镜脚本。")
    shot_idx, shot, _p, _n = _find_shot_with_neighbors(doc, shot_id)
    pdir = workspace.project_dir(slug).resolve()

    if purge_candidates:
        for rel in [*shot.video.generated_candidates, shot.video.raw_mp4, shot.video.aligned_mp4]:
            if not rel:
                continue
            cand = (pdir / rel.lstrip("/")).resolve()
            try:
                cand.relative_to(pdir)
            except ValueError:
                continue
            if cand.is_file():
                cand.unlink(missing_ok=True)
        shot.video.generated_candidates = []

    shot.video.aligned_mp4 = None
    shot.video.raw_mp4 = None
    shot.video.status = "pending"
    shot.video.duration_s = 0.0
    shot.video.width = 0
    shot.video.height = 0
    shot.video.frames = 0
    shot.video.speed_factor = 1.0
    shot.video.error = None

    doc.shots[shot_idx] = shot
    saved = workspace.save_variant(slug, doc, activate=True)
    return saved, shot


class VideoJobManager:
    """Serialized async background worker queue for H3 Video rendering."""

    def __init__(self, workspace: WorkspaceManager, provider: VideoGenProvider) -> None:
        self.workspace = workspace
        self.provider = provider
        self._jobs: dict[str, VideoJobState] = {}
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._worker_task: asyncio.Task[None] | None = None
        self._current_job_task: asyncio.Task[tuple[StoryboardDocument, Shot, str, str]] | None = None
        self._current_job_id: str | None = None
        self._project_locks: dict[str, asyncio.Lock] = {}

    def _get_lock(self, slug: str) -> asyncio.Lock:
        lock = self._project_locks.get(slug)
        if lock is None:
            lock = asyncio.Lock()
            self._project_locks[slug] = lock
        return lock

    def ensure_worker(self) -> None:
        if self._worker_task is None or self._worker_task.done():
            self._worker_task = asyncio.create_task(self._worker_loop(), name="mv_video_worker")

    async def shutdown(self) -> None:
        if self._current_job_task and not self._current_job_task.done():
            self._current_job_task.cancel()
            try:
                await self._current_job_task
            except BaseException:
                pass
        if self._worker_task and not self._worker_task.done():
            self._worker_task.cancel()
            try:
                await self._worker_task
            except BaseException:
                pass
        self._worker_task = None

    def list_jobs(self, slug: str | None = None) -> list[VideoJobState]:
        items = list(self._jobs.values())
        if slug is not None:
            items = [j for j in items if j.slug == slug]
        items.sort(key=lambda j: j.created_at, reverse=True)
        return items

    def discard_project(self, slug: str) -> None:
        """Drop finished job history after the project's media has been replaced."""
        for job_id, job in list(self._jobs.items()):
            if job.slug == slug:
                del self._jobs[job_id]

    def get_job(self, slug: str, job_id: str) -> VideoJobState:
        job = self._jobs.get(job_id)
        if job is None or job.slug != slug:
            raise FileNotFoundError(f"未找到视频生成任务：{job_id}")
        return job

    def find_active_shot_job(self, slug: str, shot_id: str) -> VideoJobState | None:
        for job in self._jobs.values():
            if job.slug == slug and job.shot_id == shot_id and job.status in {"queued", "running"}:
                return job
        return None

    async def submit_shot_job(
        self,
        slug: str,
        shot_id: str,
        prompt: str | None = None,
        quality_preset: VideoQualityPreset = "turbo_preview",
        seed: int | None = None,
        require_confirmed_keyframes: bool = False,
    ) -> tuple[VideoJobState, bool]:
        """Validate shot readiness immediately and enqueue background render.

        Returns `(job, created_new)` where `created_new=False` means an active job for this shot
        is already queued or running.
        """
        self.workspace.get_project(slug)
        doc = self.workspace.load_active_storyboard(slug)
        if doc is None:
            raise ValueError("当前项目尚无生效分镜脚本。")
        music = self.workspace.load_music_structure(slug)
        sections = _section_map(music)
        _idx, shot, prev_shot, next_shot = _find_shot_with_neighbors(doc, shot_id)
        pdir = self.workspace.project_dir(slug)
        mode, _f, _l = resolve_shot_video_inputs(pdir, shot, require_confirmed=require_confirmed_keyframes)

        existing = self.find_active_shot_job(slug, shot_id)
        if existing is not None:
            return existing, False

        sec = sections.get(shot.section_id)
        effective_prompt = (
            prompt.strip()
            if prompt and prompt.strip()
            else (shot.video.prompt or "").strip()
        )
        if not effective_prompt:
            effective_prompt = build_default_video_prompt(
                shot=shot,
                section_mood=sec.mood if sec else "",
                prev_shot=prev_shot,
                next_shot=next_shot,
            )

        preset_cfg = VIDEO_QUALITY_PRESETS.get(quality_preset, VIDEO_QUALITY_PRESETS["turbo_preview"])
        used_seed = seed if seed is not None and seed >= 0 else secrets.randbelow(2**31)

        job = VideoJobState(
            job_id=f"vjob_{secrets.token_hex(6)}",
            slug=slug,
            shot_id=shot_id,
            shot_index=shot.index,
            mode=mode,
            quality_preset=quality_preset,
            prompt=effective_prompt,
            seed=used_seed,
            status="queued",
            stage="已加入渲染队列",
            step=0,
            total_steps=int(preset_cfg["steps"]),
            progress_pct=0,
            created_at=utc_now_iso(),
        )
        self._jobs[job.job_id] = job
        self.ensure_worker()
        await self._queue.put(job.job_id)
        return job, True

    async def submit_batch_jobs(
        self,
        slug: str,
        shot_ids: list[str] | None = None,
        quality_preset: VideoQualityPreset = "turbo_preview",
        overwrite: bool = False,
        only_ready_keyframes: bool = True,
        require_confirmed_keyframes: bool = False,
    ) -> tuple[list[VideoJobState], list[dict[str, str]]]:
        """Enqueue multiple ready shots in timeline order without blocking HTTP request."""
        self.workspace.get_project(slug)
        doc = self.workspace.load_active_storyboard(slug)
        if doc is None:
            raise ValueError("当前项目尚无生效分镜脚本。")

        pdir = self.workspace.project_dir(slug)
        target_set = set(shot_ids) if shot_ids else None
        jobs: list[VideoJobState] = []
        skipped: list[dict[str, str]] = []

        for shot in doc.shots:
            if target_set is not None and shot.id not in target_set:
                continue
            has_video = resolve_shot_media_level(shot, pdir, slug).media_level == "L3"
            if has_video and not overwrite:
                skipped.append({"shot_id": shot.id, "reason": "已有生成视频（未开启覆盖）"})
                continue
            try:
                resolve_shot_video_inputs(pdir, shot, require_confirmed=require_confirmed_keyframes)
            except ValueError as exc:
                if only_ready_keyframes:
                    skipped.append({"shot_id": shot.id, "reason": str(exc)})
                    continue
                raise
            job, _created = await self.submit_shot_job(
                slug=slug,
                shot_id=shot.id,
                quality_preset=quality_preset,
                require_confirmed_keyframes=require_confirmed_keyframes,
            )
            jobs.append(job)

        return jobs, skipped

    async def cancel_job(self, slug: str, job_id: str) -> VideoJobState:
        job = self.get_job(slug, job_id)
        if job.status in {"completed", "failed", "cancelled"}:
            return job

        job.status = "cancelled"
        job.stage = "已取消"
        job.finished_at = utc_now_iso()

        if (
            self._current_job_id == job_id
            and self._current_job_task is not None
            and not self._current_job_task.done()
        ):
            self._current_job_task.cancel()
        else:
            await self._restore_shot_status(slug, job.shot_id, error=None)
        return job

    async def _restore_shot_status(self, slug: str, shot_id: str, error: str | None) -> None:
        lock = self._get_lock(slug)
        async with lock:
            doc = self.workspace.load_active_storyboard(slug)
            if doc is None:
                return
            try:
                shot_idx, shot, _p, _n = _find_shot_with_neighbors(doc, shot_id)
            except FileNotFoundError:
                return
            pdir = self.workspace.project_dir(slug)
            has_existing = bool(shot.video.aligned_mp4 and (pdir / shot.video.aligned_mp4).is_file())
            if has_existing:
                shot.video.status = "ready"
            elif error:
                shot.video.status = "error"
            else:
                shot.video.status = "pending"
            shot.video.error = error
            doc.shots[shot_idx] = shot
            self.workspace.save_variant(slug, doc, activate=True)

    async def _worker_loop(self) -> None:
        while True:
            try:
                job_id = await self._queue.get()
            except asyncio.CancelledError:
                break

            try:
                job = self._jobs.get(job_id)
                if job is None or job.status == "cancelled":
                    continue

                job.status = "running"
                job.stage = "准备模型与关键帧"
                job.started_at = utc_now_iso()
                self._current_job_id = job_id

                def _on_progress(stage: str, step: int, total: int) -> None:
                    job.stage = stage
                    job.step = step
                    job.total_steps = max(job.total_steps, total)
                    if total > 0:
                        job.progress_pct = max(0, min(99, int(round((step / total) * 90))))

                coro = run_shot_video_generation(
                    workspace=self.workspace,
                    provider=self.provider,
                    slug=job.slug,
                    shot_id=job.shot_id,
                    prompt_override=job.prompt,
                    quality_preset=job.quality_preset,  # type: ignore[arg-type]
                    seed=job.seed,
                    on_progress=_on_progress,
                    project_lock=self._get_lock(job.slug),
                )
                self._current_job_task = asyncio.create_task(coro, name=f"mv_video_{job_id}")
                try:
                    _saved, _shot, raw_rel, aligned_rel = await self._current_job_task
                    job.status = "completed"
                    job.stage = "渲染并对齐完成"
                    job.progress_pct = 100
                    job.step = job.total_steps
                    job.raw_mp4 = raw_rel
                    job.aligned_mp4 = aligned_rel
                    job.error = None
                    job.finished_at = utc_now_iso()
                except asyncio.CancelledError:
                    job.status = "cancelled"
                    job.stage = "已取消"
                    job.finished_at = utc_now_iso()
                    await self._restore_shot_status(job.slug, job.shot_id, error=None)
                except Exception as exc:
                    logger.exception("Video job %s failed", job_id)
                    job.status = "failed"
                    job.stage = "生成失败"
                    job.error = str(exc)
                    job.finished_at = utc_now_iso()
                    await self._restore_shot_status(job.slug, job.shot_id, error=str(exc))
                finally:
                    self._current_job_task = None
                    self._current_job_id = None
            finally:
                self._queue.task_done()


async def _extract_video_prompt_patch_from_reply(
    llm: LLMProvider,
    base_drafts: dict[str, str],
    user_message: str,
    reply_text: str,
    images: list[str] | None = None,
    model: str | None = None,
) -> VideoPromptPatch:
    """Fallback pass when LLM describes motion edits in `reply` without filling `prompt_patch`."""
    extract_prompt = "\n".join(
        [
            "上一轮对话中你面向导演给出了视频运镜修改建议，但没有把调整后的文本填入 prompt_patch。",
            f"原运镜草稿：\n{json.dumps(base_drafts, ensure_ascii=False, indent=2)}",
            f"导演指令：{user_message}",
            f"你的口头回复：{reply_text}",
            "请把你回复中确立的调整融合进原有草稿，写出完整的修订后 `video_prompt`（仅返回 VideoPromptPatch JSON）。",
        ]
    )
    try:
        return await llm.complete_json(
            system_prompt="你是精准的视频运镜文本合并助手。将回复中的运镜、节奏或过渡改动整合进原提示词，只返回 JSON。",
            user_prompt=extract_prompt,
            schema=VideoPromptPatch,
            images=images,
            model=model,
            temperature=0.1,
            enable_thinking=False,
            max_tokens=1536,
        )
    except Exception:
        return VideoPromptPatch()


def _apply_video_prompt_patch(
    drafts: dict[str, str],
    patch: VideoPromptPatch,
) -> list[str]:
    updated: list[str] = []
    for field in ("video_prompt", "motion_notes"):
        val = getattr(patch, field)
        if val is None:
            continue
        cleaned = val.strip()
        if cleaned != drafts[field]:
            drafts[field] = cleaned
            updated.append(field)
    return updated


async def cocreate_video_prompt_turn(
    workspace: WorkspaceManager,
    llm: LLMProvider,
    slug: str,
    shot_id: str,
    user_message: str,
    current_video_prompt: str | None = None,
    current_motion_notes: str | None = None,
    model: str | None = None,
) -> tuple[VideoPromptCoCreateSession, PromptCoCreateMessage, list[str], str]:
    """Run one multimodal Qwen4-VL co-creation turn refining Step 4 motion prompt."""
    cleaned_msg = (user_message or "").strip()
    if not cleaned_msg:
        raise ValueError("请输入你希望优化视频运镜提示词的具体要求。")

    cfg = workspace.get_project(slug)
    brief = workspace.load_brief(slug)
    doc = workspace.load_active_storyboard(slug)
    if doc is None:
        raise ValueError("当前项目尚无生效分镜脚本。")

    music = workspace.load_music_structure(slug)
    lexicon = workspace.get_lexicon()
    sections_by_id = _section_map(music)

    _shot_idx, shot, prev_shot, next_shot = _find_shot_with_neighbors(doc, shot_id)
    pdir = workspace.project_dir(slug)
    sec = sections_by_id.get(shot.section_id)

    try:
        video_mode, first_path, last_path = resolve_shot_video_inputs(
            pdir, shot, require_confirmed=False
        )
    except ValueError:
        video_mode = shot.keyframe_strategy.video_mode
        kf_files = _ordered_generated_keyframes(pdir, shot)
        first_path = str(kf_files[0][1]) if len(kf_files) >= 1 else None
        last_path = str(kf_files[-1][1]) if video_mode == "fl2v" and len(kf_files) >= 2 else None

    frame_paths: list[str] = []
    frame_meta: list[dict[str, Any]] = []
    if first_path:
        frame_paths.append(first_path)
        frame_meta.append({"index": 1, "role": "首帧起始图", "filename": Path(first_path).name})
    if last_path and last_path != first_path:
        frame_paths.append(last_path)
        frame_meta.append(
            {"index": len(frame_paths), "role": "尾帧终点图", "filename": Path(last_path).name}
        )

    session = workspace.load_video_prompt_chat(slug, shot_id)
    seed_default = (shot.video.prompt or "").strip() or build_default_video_prompt(
        shot=shot,
        section_mood=sec.mood if sec else "",
        prev_shot=prev_shot,
        next_shot=next_shot,
    )
    base_drafts = {
        "video_prompt": (
            current_video_prompt
            if current_video_prompt is not None and current_video_prompt.strip()
            else (session.draft_video_prompt or seed_default)
        ),
        "motion_notes": (
            current_motion_notes
            if current_motion_notes is not None
            else session.draft_motion_notes
        ),
    }

    context_block = {
        "project_title": cfg.title,
        "aspect_ratio": brief.aspect_ratio or cfg.aspect_ratio,
        "no_protagonist": brief.no_protagonist,
        "visual_style": brief.visual_style,
        "color_palette": brief.color_palette,
        "video_mode": video_mode,
        "shot": {
            "id": shot.id,
            "index": shot.index,
            "duration_s": round(max(0.5, shot.end_s - shot.start_s), 2),
            "lyric": shot.lyric,
            "visual_desc": shot.visual_desc,
            "shot_size": shot.shot_size,
            "camera_move": shot.camera_move,
            "transition_in": shot.transition_in.model_dump(),
            "transition_out": shot.transition_out.model_dump(),
            "keyframes": [
                {"id": kf.id, "role": kf.role, "desc": kf.desc} for kf in shot.keyframes
            ],
        },
        "prev_shot_summary": prev_shot.visual_desc if prev_shot else None,
        "next_shot_summary": next_shot.visual_desc if next_shot else None,
        "attached_keyframe_images": frame_meta,
        "banned_abstract_words": lexicon.get("banned_abstract_words", []),
    }

    full_system = "\n\n".join(
        [
            workspace.get_video_prompt_cocreate_system_prompt(),
            f"### 当前分镜与首尾关键帧上下文\n{json.dumps(context_block, ensure_ascii=False)}",
        ]
    )

    history: list[dict[str, str]] = []
    for msg in session.messages[-10:]:
        content = msg.content
        if msg.role == "assistant" and msg.updated_fields:
            content = f"{content}\n[已同步运镜提示词字段: {', '.join(msg.updated_fields)}]"
        history.append({"role": msg.role, "content": content})

    user_sections = [
        f"### 当前视频运镜提示词草稿\n{json.dumps(base_drafts, ensure_ascii=False, indent=2)}",
        f"### 导演本轮优化要求\n{cleaned_msg}",
        (
            '### 请仅输出合法 JSON 对象\n'
            '提醒：只要在 reply 中给出运镜调整建议，就必须把修订后的完整内容同步写入 prompt_patch.video_prompt！\n'
            '示例：{"reply": "...", "prompt_patch": {"video_prompt": "修订后的完整运镜提示词", "motion_notes": null}, "quick_replies": ["...", "..."]}'
        ),
    ]
    user_prompt = "\n\n".join(user_sections)

    used_model = model or getattr(llm, "default_model", "local-llm")
    output = await llm.complete_json(
        system_prompt=full_system,
        user_prompt=user_prompt,
        schema=VideoPromptCoCreateLLMOutput,
        images=frame_paths or None,
        model=model,
        history=history,
        temperature=0.4,
        enable_thinking=False,
        max_tokens=2048,
    )

    reply_text = output.reply.strip() or "已结合首尾帧画面节奏更新动态运镜提示词。"
    updated_fields = _apply_video_prompt_patch(base_drafts, output.prompt_patch)
    if not updated_fields and _should_rescue_empty_patch(cleaned_msg, reply_text):
        rescued = await _extract_video_prompt_patch_from_reply(
            llm=llm,
            base_drafts=base_drafts,
            user_message=cleaned_msg,
            reply_text=reply_text,
            images=frame_paths or None,
            model=model,
        )
        updated_fields = _apply_video_prompt_patch(base_drafts, rescued)

    now = utc_now_iso()
    user_msg_obj = PromptCoCreateMessage(role="user", content=cleaned_msg, created_at=now)
    assistant_msg_obj = PromptCoCreateMessage(
        role="assistant",
        content=reply_text,
        created_at=now,
        updated_fields=updated_fields,
        quick_replies=[q for q in output.quick_replies if q][:4],
    )

    session.shot_id = shot.id
    session.messages.extend([user_msg_obj, assistant_msg_obj])
    session.draft_video_prompt = base_drafts["video_prompt"]
    session.draft_motion_notes = base_drafts["motion_notes"]
    session.updated_at = now
    workspace.save_video_prompt_chat(slug, shot_id, session)

    return session, assistant_msg_obj, updated_fields, used_model
