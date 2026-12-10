"""File-First workspace and project storage manager."""

import json
import os
import re
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal
import yaml

from mv_studio.config import Settings
from mv_studio.schemas import (
    BriefCoCreateSession,
    BriefConfig,
    EvalLogEntry,
    ModeConfig,
    MusicSection,
    MusicStructure,
    ProjectAssetDocument,
    ProjectAssetItem,
    ProjectConfig,
    ProjectSummary,
    PromptCoCreateSession,
    ReferencePlanDocument,
    SectionHistory,
    SectionSnapshot,
    StageLockInfo,
    StageLocks,
    StoryboardCoCreateSession,
    StoryboardDocument,
    VideoPromptCoCreateSession,
)

VALID_SLUG_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _file_mtime_utc_iso(path: Path) -> str:
    if not path.is_file():
        return ""
    return datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).replace(microsecond=0).isoformat()


def _parse_iso_utc(value: str | None) -> datetime | None:
    if not value or not value.strip():
        return None
    try:
        dt = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def slugify(text: str) -> str:
    ascii_part = re.sub(r"[^a-zA-Z0-9_-]+", "-", text.strip().lower()).strip("-_")
    if ascii_part and VALID_SLUG_RE.match(ascii_part):
        return ascii_part[:64]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return f"mv-{stamp}"


def atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


class WorkspaceManager:
    """Manages workspace initialization, projects, variants, modes, and knowledge assets."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.root = settings.resolved_workspace_dir
        self.projects_dir = self.root / "projects"
        self.library_dir = self.root / "library"
        self.modes_dir = self.library_dir / "modes"
        self.knowledge_dir = self.library_dir / "knowledge"
        self.examples_dir = self.library_dir / "examples"
        self.inspirations_dir = self.library_dir / "inspirations"
        self.characters_dir = self.library_dir / "characters"
        self.skills_dir = self.root / "skills"

    def ensure_initialized(self) -> None:
        """Create workspace directory tree and seed default templates if missing."""
        for d in (
            self.projects_dir,
            self.library_dir,
            self.modes_dir,
            self.knowledge_dir,
            self.examples_dir,
            self.inspirations_dir,
            self.characters_dir,
            self.skills_dir,
        ):
            d.mkdir(parents=True, exist_ok=True)

        tpl_dir = self.settings.templates_dir
        if not tpl_dir.is_dir():
            return

        tpl_modes = tpl_dir / "modes"
        if tpl_modes.is_dir():
            for src in tpl_modes.glob("*.yaml"):
                dst = self.modes_dir / src.name
                if not dst.exists():
                    shutil.copy2(src, dst)

        tpl_knowledge = tpl_dir / "knowledge"
        if tpl_knowledge.is_dir():
            for src in tpl_knowledge.glob("*.yaml"):
                dst = self.knowledge_dir / src.name
                if not dst.exists():
                    shutil.copy2(src, dst)

        tpl_lex = tpl_dir / "lexicon.yaml"
        dst_lex = self.library_dir / "lexicon.yaml"
        if tpl_lex.is_file() and not dst_lex.exists():
            shutil.copy2(tpl_lex, dst_lex)

    def _validate_slug(self, slug: str) -> str:
        if not VALID_SLUG_RE.match(slug):
            raise ValueError(f"非法项目标识 '{slug}'：仅允许字母、数字、下划线与连字符。")
        return slug

    def project_dir(self, slug: str) -> Path:
        clean = self._validate_slug(slug)
        resolved = (self.projects_dir / clean).resolve()
        if resolved.parent != self.projects_dir.resolve():
            raise ValueError(f"非法项目路径：{slug}")
        return resolved

    def safe_resolve_media(self, slug: str, rel_path: str) -> Path:
        pdir = self.project_dir(slug)
        if not pdir.is_dir():
            raise FileNotFoundError(f"项目不存在：{slug}")
        cleaned = rel_path.lstrip("/")
        target = (pdir / cleaned).resolve()
        try:
            target.relative_to(pdir)
        except ValueError as exc:
            raise PermissionError(f"禁止访问项目目录外路径：{rel_path}") from exc
        if not target.is_file():
            raise FileNotFoundError(f"媒体文件不存在：{rel_path}")
        return target

    # --- Modes, lexicon, prompts & examples ---

    def list_modes(self) -> list[ModeConfig]:
        self.ensure_initialized()
        modes: list[ModeConfig] = []
        for path in sorted(self.modes_dir.glob("*.yaml")):
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            modes.append(ModeConfig(**data))
        return modes

    def get_mode(self, mode_id: str) -> ModeConfig | None:
        self.ensure_initialized()
        path = self.modes_dir / f"{mode_id}.yaml"
        if not path.is_file():
            return None
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        return ModeConfig(**data)

    def get_lexicon(self) -> dict[str, Any]:
        self.ensure_initialized()
        lex_path = self.library_dir / "lexicon.yaml"
        if not lex_path.is_file():
            return {}
        return yaml.safe_load(lex_path.read_text(encoding="utf-8")) or {}

    def get_song_structure_guide(self) -> dict[str, Any]:
        self.ensure_initialized()
        guide_path = self.knowledge_dir / "song_structure_mv_guide.yaml"
        if not guide_path.is_file():
            return {}
        return yaml.safe_load(guide_path.read_text(encoding="utf-8")) or {}

    def get_storyboard_system_prompt(self, mode_id: str | None = None) -> str:
        """Assemble system prompt from skills override (if present) or template seed."""
        if mode_id:
            skill_rules = self.skills_dir / mode_id / "rules.md"
            if skill_rules.is_file():
                return skill_rules.read_text(encoding="utf-8")
        tpl_prompt = self.settings.templates_dir / "prompts" / "storyboard_system.md"
        if tpl_prompt.is_file():
            return tpl_prompt.read_text(encoding="utf-8")
        return "你是专业 MV 分镜师，请输出严格合法的 StoryboardDocument JSON。"

    def get_section_refine_system_prompt(self) -> str:
        """Load system prompt for Qwen4 semantic section verification from skill override or template."""
        skill_rules = self.skills_dir / "section_refine" / "rules.md"
        if skill_rules.is_file():
            return skill_rules.read_text(encoding="utf-8")
        tpl_prompt = self.settings.templates_dir / "prompts" / "section_refine_system.md"
        if tpl_prompt.is_file():
            return tpl_prompt.read_text(encoding="utf-8")
        return "你是专业音乐曲式分析师与 MV 导演，请输出严格合法的 RefinedSectionsPlan JSON。"

    def get_brief_cocreate_system_prompt(self) -> str:
        """Load system prompt for interactive brief co-creation from skill override or template."""
        skill_rules = self.skills_dir / "brief_cocreate" / "rules.md"
        if skill_rules.is_file():
            return skill_rules.read_text(encoding="utf-8")
        tpl_prompt = self.settings.templates_dir / "prompts" / "brief_cocreate_system.md"
        if tpl_prompt.is_file():
            return tpl_prompt.read_text(encoding="utf-8")
        return "你是资深 MV 创意导演，请与用户协作输出合法的 BriefCoCreateLLMOutput JSON。"

    def get_keyframe_recommend_system_prompt(self) -> str:
        """Load system prompt for per-shot keyframe recommendation."""
        skill_rules = self.skills_dir / "keyframe_recommend" / "rules.md"
        if skill_rules.is_file():
            return skill_rules.read_text(encoding="utf-8")
        tpl_prompt = self.settings.templates_dir / "prompts" / "keyframe_recommend_system.md"
        if tpl_prompt.is_file():
            return tpl_prompt.read_text(encoding="utf-8")
        return "你是专业 MV 摄影指导与关键帧规划师，请输出严格合法的 KeyframeRecommendationOutput JSON。"

    def get_keyframe_prompt_system_prompt(self) -> str:
        """Load system prompt for generating text-to-image prompts from keyframe descriptions."""
        skill_rules = self.skills_dir / "keyframe_prompt" / "rules.md"
        if skill_rules.is_file():
            return skill_rules.read_text(encoding="utf-8")
        tpl_prompt = self.settings.templates_dir / "prompts" / "keyframe_prompt_system.md"
        if tpl_prompt.is_file():
            return tpl_prompt.read_text(encoding="utf-8")
        return "你是 AI 电影摄影指导与生图提示词专家，请输出严格合法的 GeneratedImagePromptOutput JSON。"

    def get_keyframe_prompt_cocreate_system_prompt(self) -> str:
        """Load system prompt for interactive keyframe image-prompt co-creation."""
        skill_rules = self.skills_dir / "keyframe_prompt_cocreate" / "rules.md"
        if skill_rules.is_file():
            return skill_rules.read_text(encoding="utf-8")
        tpl_prompt = self.settings.templates_dir / "prompts" / "keyframe_prompt_cocreate_system.md"
        if tpl_prompt.is_file():
            return tpl_prompt.read_text(encoding="utf-8")
        return "你是电影视觉提示词专家，请与导演协作优化生图提示词并输出 PromptCoCreateLLMOutput JSON。"

    def get_video_prompt_cocreate_system_prompt(self) -> str:
        """Load system prompt for Step 4 interactive video motion-prompt co-creation."""
        skill_rules = self.skills_dir / "video_prompt_cocreate" / "rules.md"
        if skill_rules.is_file():
            return skill_rules.read_text(encoding="utf-8")
        tpl_prompt = self.settings.templates_dir / "prompts" / "video_prompt_cocreate_system.md"
        if tpl_prompt.is_file():
            return tpl_prompt.read_text(encoding="utf-8")
        return "你是 AI 动态电影摄影指导，请与导演协作优化运镜提示词并输出 VideoPromptCoCreateLLMOutput JSON。"

    def get_storyboard_cocreate_system_prompt(self) -> str:
        """Load system prompt for Step 2 interactive storyboard re-run planning."""
        skill_rules = self.skills_dir / "storyboard_cocreate" / "rules.md"
        if skill_rules.is_file():
            return skill_rules.read_text(encoding="utf-8")
        tpl_prompt = self.settings.templates_dir / "prompts" / "storyboard_cocreate_system.md"
        if tpl_prompt.is_file():
            return tpl_prompt.read_text(encoding="utf-8")
        return "你是资深 MV 导演与分镜策划搭档，请与导演共创分镜重跑方案并输出 StoryboardCoCreateLLMOutput JSON。"

    def get_ref_recommend_system_prompt(self) -> str:
        """Load system prompt for Qwen4 project reference recommendation."""
        skill_rules = self.skills_dir / "ref_recommend" / "rules.md"
        if skill_rules.is_file():
            return skill_rules.read_text(encoding="utf-8")
        tpl_prompt = self.settings.templates_dir / "prompts" / "ref_recommend_system.md"
        if tpl_prompt.is_file():
            return tpl_prompt.read_text(encoding="utf-8")
        return "你是 MV 参考图需求策划师，请输出严格合法的 ShotRefPlanChunkOutput JSON。"

    def list_examples(self, mode_id: str | None = None, limit: int = 3) -> list[dict[str, Any]]:
        self.ensure_initialized()
        examples: list[dict[str, Any]] = []
        for path in sorted(self.examples_dir.glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if mode_id and data.get("mode") and data.get("mode") != mode_id:
                    continue
                examples.append(data)
                if len(examples) >= limit:
                    break
            except (OSError, json.JSONDecodeError):
                continue
        return examples

    # --- Projects CRUD ---

    def list_projects(self, include_archived: bool = False) -> list[ProjectSummary]:
        self.ensure_initialized()
        summaries: list[ProjectSummary] = []
        for pdir in sorted(self.projects_dir.iterdir()):
            cfg_path = pdir / "project.json"
            if not pdir.is_dir() or not cfg_path.is_file():
                continue
            cfg = ProjectConfig.model_validate_json(cfg_path.read_text(encoding="utf-8"))
            if cfg.archived and not include_archived:
                continue
            music = self.load_music_structure(cfg.slug)
            active = self.load_active_storyboard(cfg.slug)
            summaries.append(
                ProjectSummary(
                    slug=cfg.slug,
                    title=cfg.title,
                    mode=cfg.mode,
                    created_at=cfg.created_at,
                    updated_at=cfg.updated_at,
                    has_analysis=music is not None,
                    active_variant=cfg.active_variant,
                    shot_count=len(active.shots) if active else 0,
                    duration_s=music.duration_s if music else 0.0,
                    bpm=music.bpm if music else None,
                    archived=cfg.archived,
                )
            )
        summaries.sort(key=lambda item: item.updated_at, reverse=True)
        return summaries

    def create_project(
        self,
        title: str,
        slug: str | None = None,
        mode: str = "story_character",
        audio_filename: str | None = None,
        audio_bytes: bytes | None = None,
        audio_src_path: Path | None = None,
        lyrics_filename: str | None = None,
        lyrics_text: str | None = None,
        brief: BriefConfig | None = None,
    ) -> ProjectConfig:
        self.ensure_initialized()
        base_slug = self._validate_slug(slug) if slug else slugify(title)
        candidate = base_slug
        counter = 2
        while (self.projects_dir / candidate).exists():
            candidate = f"{base_slug[:58]}-{counter}"
            counter += 1

        pdir = self.project_dir(candidate)
        for sub in ("audio", "analysis", "script/variants", "refs", "assets", "keyframes", "videos", "exports", "eval"):
            (pdir / sub).mkdir(parents=True, exist_ok=True)

        audio_rel: str | None = None
        if audio_bytes is not None and audio_filename:
            safe_name = Path(audio_filename).name
            dst = pdir / "audio" / safe_name
            dst.write_bytes(audio_bytes)
            audio_rel = f"audio/{safe_name}"
        elif audio_src_path is not None:
            safe_name = audio_src_path.name
            dst = pdir / "audio" / safe_name
            shutil.copy2(audio_src_path, dst)
            audio_rel = f"audio/{safe_name}"

        lyrics_rel: str | None = None
        if lyrics_text is not None and lyrics_text.strip():
            lrc_name = Path(lyrics_filename).name if lyrics_filename else "lyrics.txt"
            dst_lrc = pdir / "audio" / lrc_name
            atomic_write_text(dst_lrc, lyrics_text)
            lyrics_rel = f"audio/{lrc_name}"

        now = utc_now_iso()
        mode_cfg = self.get_mode(mode)
        default_no_protagonist = bool(mode_cfg and not mode_cfg.require_character_anchor)
        brief_obj = brief or BriefConfig(no_protagonist=default_no_protagonist)
        cfg = ProjectConfig(
            slug=candidate,
            title=title.strip() or candidate,
            mode=mode,
            created_at=now,
            updated_at=now,
            audio_file=audio_rel,
            lyrics_file=lyrics_rel,
            aspect_ratio=brief_obj.aspect_ratio,
        )
        self.save_project_config(cfg)
        self.save_brief(candidate, brief_obj)
        return cfg

    def replace_project_media(
        self,
        slug: str,
        *,
        audio_filename: str | None = None,
        audio_bytes: bytes | None = None,
        lyrics_filename: str | None = None,
        lyrics_text: str | None = None,
        keep_lyrics: bool = False,
    ) -> tuple[ProjectConfig, str]:
        """Replace song and/or lyrics, archiving every song-dependent production artifact."""
        cfg = self.get_project(slug)
        if audio_bytes is not None and (not audio_filename or not audio_bytes):
            raise ValueError("上传的音频文件为空。")
        if audio_bytes is None and lyrics_text is None:
            raise ValueError("请至少选择新歌曲、上传或粘贴新歌词，或选择清除歌词。")

        pdir = self.project_dir(slug)
        previous_audio_rel = cfg.audio_file
        previous_lyrics_rel = cfg.lyrics_file
        preserve_lyrics = keep_lyrics or audio_bytes is None

        if audio_bytes is None:
            if not previous_audio_rel:
                raise ValueError("当前项目没有可保留的歌曲，请同时上传新歌曲。")
            if not (pdir / previous_audio_rel).is_file():
                raise FileNotFoundError("当前项目的歌曲文件缺失，请同时上传新歌曲。")
        if preserve_lyrics and previous_lyrics_rel and not (pdir / previous_lyrics_rel).is_file():
            raise FileNotFoundError("当前项目的歌词文件缺失，请上传新歌词或选择清除歌词。")

        archive_parent = pdir / "song_replacements"
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        archive_dir = archive_parent / stamp
        suffix = 2
        while archive_dir.exists():
            archive_dir = archive_parent / f"{stamp}-{suffix}"
            suffix += 1
        archive_dir.mkdir(parents=True)

        for name in ("project.json", "brief.yaml"):
            src = pdir / name
            if src.is_file():
                shutil.copy2(src, archive_dir / name)

        dependent_dirs = ("audio", "analysis", "script", "refs", "keyframes", "videos", "exports", "eval")
        for name in dependent_dirs:
            src = pdir / name
            if src.exists():
                shutil.move(str(src), str(archive_dir / name))
        for name in ("brief_cocreate_history.json",):
            src = pdir / name
            if src.is_file():
                shutil.move(str(src), str(archive_dir / name))

        for sub in ("audio", "analysis", "script/variants", "refs", "assets", "keyframes", "videos", "exports", "eval"):
            (pdir / sub).mkdir(parents=True, exist_ok=True)

        if audio_bytes is not None and audio_filename:
            audio_rel = f"audio/{Path(audio_filename).name}"
            (pdir / audio_rel).write_bytes(audio_bytes)
        else:
            assert previous_audio_rel is not None
            audio_rel = previous_audio_rel
            shutil.copy2(archive_dir / previous_audio_rel, pdir / previous_audio_rel)

        lyrics_rel: str | None = None
        if lyrics_text is not None:
            if lyrics_text.strip():
                fallback_name = Path(previous_lyrics_rel).name if previous_lyrics_rel else "lyrics.txt"
                lyrics_name = Path(lyrics_filename).name if lyrics_filename else fallback_name
                lyrics_rel = f"audio/{lyrics_name}"
                atomic_write_text(pdir / lyrics_rel, lyrics_text)
        elif preserve_lyrics and previous_lyrics_rel:
            lyrics_rel = previous_lyrics_rel
            shutil.copy2(archive_dir / previous_lyrics_rel, pdir / previous_lyrics_rel)

        cfg.audio_file = audio_rel
        cfg.lyrics_file = lyrics_rel
        cfg.active_variant = None
        cfg.stage_locks = StageLocks()
        self.save_project_config(cfg)

        atomic_write_text(
            archive_dir / "replacement.json",
            json.dumps(
                {
                    "replaced_at": utc_now_iso(),
                    "previous_audio_file": previous_audio_rel,
                    "previous_lyrics_file": previous_lyrics_rel,
                    "new_audio_file": cfg.audio_file,
                    "new_lyrics_file": cfg.lyrics_file,
                    "audio_replaced": audio_bytes is not None,
                    "lyrics_preserved": bool(lyrics_rel and lyrics_text is None),
                },
                ensure_ascii=False,
                indent=2,
            ),
        )
        return cfg, str(archive_dir.relative_to(pdir))

    def get_project(self, slug: str) -> ProjectConfig:
        pdir = self.project_dir(slug)
        cfg_path = pdir / "project.json"
        if not cfg_path.is_file():
            raise FileNotFoundError(f"项目不存在：{slug}")
        return ProjectConfig.model_validate_json(cfg_path.read_text(encoding="utf-8"))

    def save_project_config(self, cfg: ProjectConfig) -> None:
        pdir = self.project_dir(cfg.slug)
        cfg.updated_at = utc_now_iso()
        atomic_write_text(pdir / "project.json", cfg.model_dump_json(indent=2))

    def update_project(
        self,
        slug: str,
        archived: bool | None = None,
        title: str | None = None,
    ) -> ProjectConfig:
        cfg = self.get_project(slug)
        if archived is not None:
            cfg.archived = archived
        if title is not None and title.strip():
            cfg.title = title.strip()
        self.save_project_config(cfg)
        return cfg

    def sync_project_stage_locks(
        self,
        slug: str,
        cfg: ProjectConfig | None = None,
        persist: bool = False,
    ) -> ProjectConfig:
        """Keep stage_locks.step2 synchronized with legacy storyboard.approved."""
        target_cfg = cfg or self.get_project(slug)
        doc = self.load_active_storyboard(slug)
        changed = False
        if doc is not None and doc.approved and not target_cfg.stage_locks.step2.locked:
            target_cfg.stage_locks.step2 = StageLockInfo(
                locked=True,
                locked_at=doc.approved_at or utc_now_iso(),
                locked_by="director",
            )
            if not target_cfg.stage_locks.step1.locked and self.load_music_structure(slug) is not None:
                target_cfg.stage_locks.step1 = StageLockInfo(
                    locked=True,
                    locked_at=doc.approved_at or utc_now_iso(),
                    locked_by="director",
                )
            changed = True
        elif (doc is None or not doc.approved) and target_cfg.stage_locks.step2.locked:
            target_cfg.stage_locks.step2 = StageLockInfo()
            target_cfg.stage_locks.step3 = StageLockInfo()
            target_cfg.stage_locks.step4 = StageLockInfo()
            changed = True
        if changed and persist:
            self.save_project_config(target_cfg)
        return target_cfg

    def set_stage_lock(
        self,
        slug: str,
        step: Literal[1, 2, 3, 4],
        locked: bool,
        locked_by: Literal["director", "autopilot"] = "director",
        unlock_downstream: bool = True,
    ) -> tuple[ProjectConfig, StoryboardDocument | None]:
        """Set stage lock state and keep downstream gates & storyboard.approved in sync."""
        cfg = self.sync_project_stage_locks(slug)
        doc = self.load_active_storyboard(slug)
        now = utc_now_iso()
        locks = cfg.stage_locks

        def _set(step_num: int, is_locked: bool) -> None:
            attr = f"step{step_num}"
            if is_locked:
                setattr(
                    locks,
                    attr,
                    StageLockInfo(locked=True, locked_at=now, locked_by=locked_by),
                )
            else:
                setattr(locks, attr, StageLockInfo())

        if locked:
            _set(step, True)
            if step == 2 and doc is not None:
                doc.approved = True
                doc.approved_at = now
                self.save_variant(slug, doc, activate=True)
                cfg = self.get_project(slug)
                cfg.stage_locks.step2 = StageLockInfo(locked=True, locked_at=now, locked_by=locked_by)
        else:
            _set(step, False)
            if unlock_downstream:
                for later in range(step + 1, 5):
                    _set(later, False)
            if step <= 2 and doc is not None and (step == 2 or unlock_downstream):
                if doc.approved or doc.approved_at is not None:
                    doc.approved = False
                    doc.approved_at = None
                    self.save_variant(slug, doc, activate=True)
                    cfg = self.get_project(slug)
                    cfg.stage_locks = locks

        self.save_project_config(cfg)
        return cfg, doc

    def delete_project(self, slug: str) -> None:
        pdir = self.project_dir(slug)
        if not pdir.exists():
            raise FileNotFoundError(f"项目不存在：{slug}")
        shutil.rmtree(pdir)

    def load_brief(self, slug: str) -> BriefConfig:
        pdir = self.project_dir(slug)
        brief_path = pdir / "brief.yaml"
        data = yaml.safe_load(brief_path.read_text(encoding="utf-8")) if brief_path.is_file() else {}
        data = data or {}
        if "no_protagonist" not in data:
            cfg_path = pdir / "project.json"
            if cfg_path.is_file():
                cfg = ProjectConfig.model_validate_json(cfg_path.read_text(encoding="utf-8"))
                mode_cfg = self.get_mode(cfg.mode)
                if mode_cfg and not mode_cfg.require_character_anchor:
                    data["no_protagonist"] = True
        return BriefConfig(**data)

    def save_brief(self, slug: str, brief: BriefConfig) -> BriefConfig:
        pdir = self.project_dir(slug)
        atomic_write_text(pdir / "brief.yaml", yaml.safe_dump(brief.model_dump(), allow_unicode=True, sort_keys=False))
        cfg_path = pdir / "project.json"
        if cfg_path.is_file():
            cfg = self.get_project(slug)
            if cfg.aspect_ratio != brief.aspect_ratio:
                cfg.aspect_ratio = brief.aspect_ratio
                self.save_project_config(cfg)
        return brief

    def load_brief_cocreate(self, slug: str) -> BriefCoCreateSession:
        pdir = self.project_dir(slug)
        path = pdir / "brief_cocreate_history.json"
        if not path.is_file():
            return BriefCoCreateSession()
        return BriefCoCreateSession.model_validate_json(path.read_text(encoding="utf-8"))

    def save_brief_cocreate(self, slug: str, session: BriefCoCreateSession) -> BriefCoCreateSession:
        pdir = self.project_dir(slug)
        atomic_write_text(pdir / "brief_cocreate_history.json", session.model_dump_json(indent=2))
        return session

    def clear_brief_cocreate(self, slug: str) -> BriefCoCreateSession:
        pdir = self.project_dir(slug)
        path = pdir / "brief_cocreate_history.json"
        if path.is_file():
            path.unlink()
        return BriefCoCreateSession()

    def load_keyframe_prompt_chat(self, slug: str, kf_id: str) -> PromptCoCreateSession:
        clean_id = self._validate_slug(kf_id)
        pdir = self.project_dir(slug)
        path = pdir / "keyframes" / "prompt_chats" / f"{clean_id}.json"
        if not path.is_file():
            return PromptCoCreateSession(keyframe_id=clean_id)
        return PromptCoCreateSession.model_validate_json(path.read_text(encoding="utf-8"))

    def save_keyframe_prompt_chat(
        self,
        slug: str,
        kf_id: str,
        session: PromptCoCreateSession,
    ) -> PromptCoCreateSession:
        clean_id = self._validate_slug(kf_id)
        pdir = self.project_dir(slug)
        path = pdir / "keyframes" / "prompt_chats" / f"{clean_id}.json"
        atomic_write_text(path, session.model_dump_json(indent=2))
        return session

    def clear_keyframe_prompt_chat(self, slug: str, kf_id: str) -> PromptCoCreateSession:
        clean_id = self._validate_slug(kf_id)
        pdir = self.project_dir(slug)
        path = pdir / "keyframes" / "prompt_chats" / f"{clean_id}.json"
        if path.is_file():
            path.unlink()
        return PromptCoCreateSession(keyframe_id=clean_id)

    def load_video_prompt_chat(self, slug: str, shot_id: str) -> VideoPromptCoCreateSession:
        clean_id = self._validate_slug(shot_id)
        pdir = self.project_dir(slug)
        path = pdir / "videos" / "prompt_chats" / f"{clean_id}.json"
        if not path.is_file():
            return VideoPromptCoCreateSession(shot_id=clean_id)
        return VideoPromptCoCreateSession.model_validate_json(path.read_text(encoding="utf-8"))

    def save_video_prompt_chat(
        self,
        slug: str,
        shot_id: str,
        session: VideoPromptCoCreateSession,
    ) -> VideoPromptCoCreateSession:
        clean_id = self._validate_slug(shot_id)
        pdir = self.project_dir(slug)
        path = pdir / "videos" / "prompt_chats" / f"{clean_id}.json"
        atomic_write_text(path, session.model_dump_json(indent=2))
        return session

    def clear_video_prompt_chat(self, slug: str, shot_id: str) -> VideoPromptCoCreateSession:
        clean_id = self._validate_slug(shot_id)
        pdir = self.project_dir(slug)
        path = pdir / "videos" / "prompt_chats" / f"{clean_id}.json"
        if path.is_file():
            path.unlink()
        return VideoPromptCoCreateSession(shot_id=clean_id)

    def load_storyboard_cocreate(self, slug: str) -> StoryboardCoCreateSession:
        pdir = self.project_dir(slug)
        path = pdir / "script" / "storyboard_cocreate_history.json"
        if path.is_file():
            session = StoryboardCoCreateSession.model_validate_json(path.read_text(encoding="utf-8"))
        else:
            session = StoryboardCoCreateSession()

        brief_ts = _file_mtime_utc_iso(pdir / "brief.yaml")
        sb_ts = _file_mtime_utc_iso(pdir / "script" / "active.json")
        brief_dt = _parse_iso_utc(brief_ts)
        sb_dt = _parse_iso_utc(sb_ts)
        sess_dt = _parse_iso_utc(session.updated_at)

        session.brief_updated_at = brief_ts
        session.storyboard_updated_at = sb_ts
        session.brief_newer_than_session = bool(
            brief_dt and sess_dt and (brief_dt - sess_dt).total_seconds() > 1.0
        )
        session.brief_newer_than_storyboard = bool(
            brief_dt and sb_dt and (brief_dt - sb_dt).total_seconds() > 1.0
        )
        return session

    def save_storyboard_cocreate(
        self,
        slug: str,
        session: StoryboardCoCreateSession,
    ) -> StoryboardCoCreateSession:
        pdir = self.project_dir(slug)
        path = pdir / "script" / "storyboard_cocreate_history.json"
        payload = session.model_dump_json(
            indent=2,
            exclude={
                "brief_updated_at",
                "storyboard_updated_at",
                "brief_newer_than_session",
                "brief_newer_than_storyboard",
            },
        )
        atomic_write_text(path, payload)
        return session

    def clear_storyboard_cocreate(self, slug: str) -> StoryboardCoCreateSession:
        pdir = self.project_dir(slug)
        path = pdir / "script" / "storyboard_cocreate_history.json"
        if path.is_file():
            path.unlink()
        return StoryboardCoCreateSession()

    def load_project_assets(self, slug: str) -> list[ProjectAssetItem]:
        """Load reusable project-level visual assets in their explicit binding order."""
        pdir = self.project_dir(slug)
        path = pdir / "assets" / "project_assets.json"
        if not path.is_file():
            return []
        doc = ProjectAssetDocument.model_validate_json(path.read_text(encoding="utf-8"))
        return doc.assets

    def save_project_assets(self, slug: str, assets: list[ProjectAssetItem]) -> list[ProjectAssetItem]:
        pdir = self.project_dir(slug)
        path = pdir / "assets" / "project_assets.json"
        doc = ProjectAssetDocument(assets=assets)
        atomic_write_text(path, doc.model_dump_json(indent=2))
        return doc.assets

    def load_reference_plan(self, slug: str) -> ReferencePlanDocument | None:
        pdir = self.project_dir(slug)
        path = pdir / "refs" / "ref_plan.json"
        if not path.is_file():
            return None
        return ReferencePlanDocument.model_validate_json(path.read_text(encoding="utf-8"))

    def save_reference_plan(self, slug: str, plan: ReferencePlanDocument) -> ReferencePlanDocument:
        pdir = self.project_dir(slug)
        path = pdir / "refs" / "ref_plan.json"
        atomic_write_text(path, plan.model_dump_json(indent=2))
        return plan

    def load_lyrics_text(self, slug: str) -> str | None:
        cfg = self.get_project(slug)
        if cfg.lyrics_file:
            p = self.project_dir(slug) / cfg.lyrics_file
            if p.is_file():
                return p.read_text(encoding="utf-8")
        return None

    def save_lyrics_text(self, slug: str, text: str, filename: str = "lyrics.txt") -> str:
        pdir = self.project_dir(slug)
        safe_name = Path(filename).name
        dst = pdir / "audio" / safe_name
        atomic_write_text(dst, text)
        rel = f"audio/{safe_name}"
        cfg = self.get_project(slug)
        cfg.lyrics_file = rel
        self.save_project_config(cfg)
        return rel

    def load_music_structure(self, slug: str) -> MusicStructure | None:
        pdir = self.project_dir(slug)
        path = pdir / "analysis" / "music_structure.json"
        if not path.is_file():
            return None
        return MusicStructure.model_validate_json(path.read_text(encoding="utf-8"))

    def save_music_structure(self, slug: str, structure: MusicStructure) -> MusicStructure:
        pdir = self.project_dir(slug)
        atomic_write_text(pdir / "analysis" / "music_structure.json", structure.model_dump_json(indent=2))
        return structure

    def load_section_history(self, slug: str) -> SectionHistory:
        pdir = self.project_dir(slug)
        path = pdir / "analysis" / "section_history.json"
        if not path.is_file():
            return SectionHistory()
        return SectionHistory.model_validate_json(path.read_text(encoding="utf-8"))

    def save_section_history(self, slug: str, history: SectionHistory) -> SectionHistory:
        pdir = self.project_dir(slug)
        atomic_write_text(pdir / "analysis" / "section_history.json", history.model_dump_json(indent=2))
        return history

    def record_section_snapshot(
        self,
        slug: str,
        sections: list[MusicSection],
        source: str = "auto_analyze",
        note: str = "",
    ) -> SectionHistory:
        history = self.load_section_history(slug)
        existing_music = self.load_music_structure(slug)

        # If this is the first tracked change on an existing project, preserve prior state as v1
        if not history.snapshots and existing_music and existing_music.sections:
            if [s.model_dump() for s in existing_music.sections] != [s.model_dump() for s in sections]:
                history.snapshots.append(
                    SectionSnapshot(
                        version_id="v1",
                        created_at=utc_now_iso(),
                        source="auto_analyze",
                        note=f"历史基准 ({len(existing_music.sections)} 段)",
                        sections=existing_music.sections,
                    )
                )

        max_num = max(
            (
                int(s.version_id[1:])
                for s in history.snapshots
                if s.version_id.startswith("v") and s.version_id[1:].isdigit()
            ),
            default=0,
        )
        version_id = f"v{max_num + 1}"
        valid_source = source if source in ("auto_analyze", "llm_refine", "manual_edit") else "auto_analyze"
        history.snapshots.append(
            SectionSnapshot(
                version_id=version_id,
                created_at=utc_now_iso(),
                source=valid_source,
                note=note or f"共 {len(sections)} 段",
                sections=sections,
            )
        )
        if len(history.snapshots) > 20:
            history.snapshots = history.snapshots[-20:]
        history.active_version_id = version_id
        return self.save_section_history(slug, history)

    def rollback_sections(
        self,
        slug: str,
        version_id: str | None = None,
    ) -> tuple[MusicStructure, SectionHistory]:
        music = self.load_music_structure(slug)
        if music is None:
            raise FileNotFoundError("该项目尚未完成音频解析。")
        history = self.load_section_history(slug)
        if not history.snapshots:
            raise ValueError("暂无可回退的乐段历史版本。")

        target: SectionSnapshot | None = None
        if version_id:
            for snap in history.snapshots:
                if snap.version_id == version_id:
                    target = snap
                    break
            if target is None:
                raise FileNotFoundError(f"未找到乐段版本：{version_id}")
        else:
            active_idx = next(
                (i for i, s in enumerate(history.snapshots) if s.version_id == history.active_version_id),
                len(history.snapshots) - 1,
            )
            if active_idx <= 0:
                raise ValueError("已经是最初的乐段版本，无法继续回退。")
            target = history.snapshots[active_idx - 1]

        music.sections = target.sections
        self.save_music_structure(slug, music)
        history.active_version_id = target.version_id
        self.save_section_history(slug, history)
        return music, history

    def delete_section_snapshot(
        self,
        slug: str,
        version_id: str,
    ) -> tuple[MusicStructure | None, SectionHistory]:
        """Delete a section history snapshot; safely fall back if deleting active version."""
        history = self.load_section_history(slug)
        music = self.load_music_structure(slug)

        removed_idx = next(
            (i for i, snap in enumerate(history.snapshots) if snap.version_id == version_id),
            None,
        )
        if removed_idx is None:
            raise FileNotFoundError(f"未找到乐段历史版本：{version_id}")

        history.snapshots.pop(removed_idx)

        if history.active_version_id == version_id:
            if history.snapshots:
                fallback_idx = max(0, removed_idx - 1)
                fallback = history.snapshots[fallback_idx]
                history.active_version_id = fallback.version_id
                if music is not None:
                    music.sections = fallback.sections
                    self.save_music_structure(slug, music)
            else:
                history.active_version_id = None

        self.save_section_history(slug, history)
        return music, history

    def prune_section_history(
        self,
        slug: str,
        keep_active: bool = True,
    ) -> SectionHistory:
        """Prune old section history snapshots, keeping only the active one or clearing all."""
        history = self.load_section_history(slug)
        if keep_active:
            active_snap = next(
                (snap for snap in history.snapshots if snap.version_id == history.active_version_id),
                None,
            )
            if active_snap is None and history.snapshots:
                active_snap = history.snapshots[-1]
            if active_snap is not None:
                history.snapshots = [active_snap]
                history.active_version_id = active_snap.version_id
            else:
                history.snapshots = []
                history.active_version_id = None
        else:
            history.snapshots = []
            history.active_version_id = None

        return self.save_section_history(slug, history)

    # --- Storyboard variants ---

    def list_variants(self, slug: str) -> list[str]:
        pdir = self.project_dir(slug)
        vdir = pdir / "script" / "variants"
        if not vdir.is_dir():
            return []
        return sorted(p.stem for p in vdir.glob("*.json"))

    def load_variant(self, slug: str, variant_id: str) -> StoryboardDocument:
        clean_id = self._validate_slug(variant_id)
        pdir = self.project_dir(slug)
        path = pdir / "script" / "variants" / f"{clean_id}.json"
        if not path.is_file():
            raise FileNotFoundError(f"分镜版本不存在：{variant_id}")
        return StoryboardDocument.model_validate_json(path.read_text(encoding="utf-8"))

    def next_variant_id(self, slug: str, prefix: str) -> str:
        existing = set(self.list_variants(slug))
        idx = 1
        while f"{prefix}_v{idx}" in existing:
            idx += 1
        return f"{prefix}_v{idx}"

    def save_variant(self, slug: str, doc: StoryboardDocument, activate: bool = False) -> StoryboardDocument:
        clean_id = self._validate_slug(doc.variant_id)
        doc.variant_id = clean_id
        pdir = self.project_dir(slug)
        vpath = pdir / "script" / "variants" / f"{clean_id}.json"
        payload = doc.model_dump_json(indent=2)
        atomic_write_text(vpath, payload)
        if activate:
            atomic_write_text(pdir / "script" / "active.json", payload)
            cfg = self.get_project(slug)
            cfg.active_variant = clean_id
            if doc.approved and not cfg.stage_locks.step2.locked:
                cfg.stage_locks.step2 = StageLockInfo(
                    locked=True,
                    locked_at=doc.approved_at or utc_now_iso(),
                    locked_by="director",
                )
            elif not doc.approved and cfg.stage_locks.step2.locked:
                cfg.stage_locks.step2 = StageLockInfo()
                cfg.stage_locks.step3 = StageLockInfo()
                cfg.stage_locks.step4 = StageLockInfo()
            self.save_project_config(cfg)
        return doc

    def switch_active_variant(self, slug: str, variant_id: str) -> StoryboardDocument:
        doc = self.load_variant(slug, variant_id)
        pdir = self.project_dir(slug)
        atomic_write_text(pdir / "script" / "active.json", doc.model_dump_json(indent=2))
        cfg = self.get_project(slug)
        cfg.active_variant = doc.variant_id
        if doc.approved and not cfg.stage_locks.step2.locked:
            cfg.stage_locks.step2 = StageLockInfo(
                locked=True,
                locked_at=doc.approved_at or utc_now_iso(),
                locked_by="director",
            )
        elif not doc.approved and cfg.stage_locks.step2.locked:
            cfg.stage_locks.step2 = StageLockInfo()
            cfg.stage_locks.step3 = StageLockInfo()
            cfg.stage_locks.step4 = StageLockInfo()
        self.save_project_config(cfg)
        return doc

    def load_active_storyboard(self, slug: str) -> StoryboardDocument | None:
        pdir = self.project_dir(slug)
        active_path = pdir / "script" / "active.json"
        if active_path.is_file():
            return StoryboardDocument.model_validate_json(active_path.read_text(encoding="utf-8"))
        variants = self.list_variants(slug)
        if variants:
            return self.switch_active_variant(slug, variants[0])
        return None

    # --- Evaluation logs ---

    def append_eval_log(self, slug: str, entry: EvalLogEntry) -> EvalLogEntry:
        pdir = self.project_dir(slug)
        log_path = pdir / "eval" / "diff_log.jsonl"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as handle:
            handle.write(entry.model_dump_json() + "\n")
        return entry

    def list_eval_logs(self, slug: str) -> list[EvalLogEntry]:
        pdir = self.project_dir(slug)
        log_path = pdir / "eval" / "diff_log.jsonl"
        if not log_path.is_file():
            return []
        entries: list[EvalLogEntry] = []
        for line in log_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                entries.append(EvalLogEntry.model_validate_json(line))
        entries.reverse()
        return entries
