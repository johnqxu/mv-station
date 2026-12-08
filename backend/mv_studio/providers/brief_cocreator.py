"""Interactive Qwen4 brief co-creation service with song/lyrics/knowledge context & File-First history."""

import json
from typing import Any

from mv_studio.core.workspace import WorkspaceManager, utc_now_iso
from mv_studio.providers.base import LLMProvider
from mv_studio.schemas import (
    BriefCoCreateLLMOutput,
    BriefCoCreateMessage,
    BriefCoCreateSession,
    BriefConfig,
    BriefPatch,
)

BRIEF_FIELD_ORDER = (
    "no_protagonist",
    "theme",
    "visual_style",
    "color_palette",
    "protagonist",
    "pacing_preference",
    "aspect_ratio",
    "custom_notes",
)


def _prompt_brief_view(brief: BriefConfig) -> dict[str, Any]:
    data = brief.model_dump()
    if brief.no_protagonist:
        data.pop("protagonist", None)
        data["character_mode"] = (
            "无主角模式（免主角设定，不锁定单一人物一致性；不要填写 protagonist 字段，不要追问主角外貌）"
        )
    else:
        data["character_mode"] = "固定主角模式（需要围绕 protagonist 保持人物外观一致性）"
    return data


def _build_song_context_block(
    workspace: WorkspaceManager,
    slug: str,
) -> str:
    cfg = workspace.get_project(slug)
    mode = workspace.get_mode(cfg.mode)
    music = workspace.load_music_structure(slug)
    lexicon = workspace.get_lexicon()

    ctx: dict[str, Any] = {
        "title": cfg.title,
        "mode": mode.model_dump() if mode else {"id": cfg.mode},
        "aspect_ratio": cfg.aspect_ratio,
        "lighting_styles": lexicon.get("lighting_styles", []),
        "banned_abstract_words": lexicon.get("banned_abstract_words", []),
    }

    if music is not None:
        ctx["music"] = {
            "duration_s": round(music.duration_s, 2),
            "bpm": music.bpm,
            "sections": [
                {
                    "label": sec.label,
                    "start_s": sec.start_s,
                    "end_s": sec.end_s,
                    "avg_energy": sec.avg_energy,
                    "mood": sec.mood,
                }
                for sec in music.sections
            ],
            "lyrics": [
                {"t": f"{ln.start_s:.1f}s", "text": ln.text}
                for ln in music.lyrics[:80]
            ],
        }
    else:
        raw_lyrics = workspace.load_lyrics_text(slug)
        ctx["music"] = {
            "note": "音频尚未完成节拍/乐段分析，以下为原始歌词文本参考（如有）",
            "raw_lyrics": raw_lyrics[:2500] if raw_lyrics else "",
        }

    return f"\n\n### 当前歌曲与视觉规范上下文\n{json.dumps(ctx, ensure_ascii=False)}"


def _apply_brief_patch(
    base: BriefConfig,
    patch: BriefPatch,
) -> tuple[BriefConfig, list[str]]:
    merged_data = base.model_dump()
    updated_fields: list[str] = []

    for field in BRIEF_FIELD_ORDER:
        if field == "protagonist" and merged_data.get("no_protagonist"):
            continue
        val = getattr(patch, field)
        if val is None:
            continue
        if isinstance(val, str):
            val = val.strip()
            if not val:
                continue
        if merged_data.get(field) != val:
            merged_data[field] = val
            updated_fields.append(field)

    if merged_data.get("no_protagonist"):
        merged_data["protagonist"] = ""

    return BriefConfig(**merged_data), updated_fields


_REPLY_CHANGE_HINTS = (
    "已更新",
    "已调整",
    "已补充",
    "已改成",
    "已改为",
    "已换成",
    "已加入",
    "已同步",
    "改为",
    "换成",
    "方案",
    "建议",
    "色板",
    "主角",
    "视觉",
    "风格",
    "镜头",
    "副歌",
    "主题",
)

_USER_EDIT_HINTS = (
    "改",
    "换",
    "加",
    "补",
    "用",
    "选",
    "调",
    "细化",
    "同步",
    "写入",
    "润色",
    "方案",
)


def _should_rescue_empty_patch(user_message: str, reply_text: str) -> bool:
    if len(reply_text.strip()) >= 40 and any(tok in reply_text for tok in _REPLY_CHANGE_HINTS):
        return True
    if any(tok in user_message for tok in _USER_EDIT_HINTS):
        return True
    return False


async def _extract_patch_from_reply(
    llm: LLMProvider,
    base_brief: BriefConfig,
    user_message: str,
    reply_text: str,
    model: str | None,
) -> BriefPatch | None:
    """Fallback pass when LLM discusses concrete changes in prose but leaves brief_patch empty."""
    extract_system = (
        "你是表单同步助手。你的唯一任务是把「导演与AI最新这一轮达成或提出的创意内容」整理提取为合法的 BriefPatch JSON，"
        "供右侧导演简报草稿实时刷新。\n"
        "规则：只更新这一轮明确新增、选定或修改的字段（输出完整多行文本）；未涉及的字段填 null；不要解释，直接输出 JSON。"
    )
    brief_view = _prompt_brief_view(base_brief)
    allowed_fields = (
        "theme, visual_style, color_palette, pacing_preference, aspect_ratio, custom_notes（当前为无主角模式，禁止填写 protagonist）"
        if base_brief.no_protagonist
        else "theme, visual_style, color_palette, protagonist, pacing_preference, aspect_ratio, custom_notes"
    )
    extract_user = "\n".join(
        [
            f"### 原简报草稿\n{json.dumps(brief_view, ensure_ascii=False, indent=2)}",
            f"\n### 导演本轮发言\n{user_message}",
            f"\n### 千问本轮回复内容\n{reply_text}",
            f"\n### 请输出同步补丁 BriefPatch JSON（字段限 {allowed_fields}）",
        ]
    )
    try:
        patch = await llm.complete_json(
            system_prompt=extract_system,
            user_prompt=extract_user,
            schema=BriefPatch,
            model=model,
            temperature=0.1,
            enable_thinking=False,
        )
        return patch
    except Exception:
        return None


async def cocreate_brief_turn(
    workspace: WorkspaceManager,
    llm: LLMProvider,
    slug: str,
    user_message: str,
    current_brief: BriefConfig | None = None,
    model: str | None = None,
) -> tuple[BriefCoCreateSession, BriefCoCreateMessage, BriefConfig, str]:
    """Run one multi-turn brief co-creation turn with Qwen4 and persist session history."""
    cleaned_msg = (user_message or "").strip()
    if not cleaned_msg:
        raise ValueError("请输入你想与千问讨论的创意想法。")

    session = workspace.load_brief_cocreate(slug)
    base_brief = current_brief or session.draft_brief or workspace.load_brief(slug)

    base_system = workspace.get_brief_cocreate_system_prompt()
    full_system = f"{base_system}{_build_song_context_block(workspace, slug)}"

    history: list[dict[str, str]] = []
    for msg in session.messages[-10:]:
        content = msg.content
        if msg.role == "assistant" and msg.updated_fields:
            content = f"{content}\n[已同步右侧字段: {', '.join(msg.updated_fields)}]"
        history.append({"role": msg.role, "content": content})

    brief_view = _prompt_brief_view(base_brief)
    extra_rule = (
        "当前为【无主角模式】：无需设定固定人物，brief_patch 不要填 protagonist。"
        if base_brief.no_protagonist
        else "只要本轮 reply 里提出或调整了任何主题/风格/色板/主角/节奏/比例/补充要求，就必须同步把更新后的完整内容写进 brief_patch。"
    )
    user_prompt = "\n".join(
        [
            f"### 当前简报草稿（修改字段时请保留合理内容并融入本轮新共识；未讨论字段可省略）\n{json.dumps(brief_view, ensure_ascii=False, indent=2)}",
            f"\n### 导演本轮需求\n{cleaned_msg}",
            f'\n### 请仅输出合法 JSON 对象\n说明：{extra_rule}\n示例结构：{{"reply": "...", "brief_patch": {{"theme": "仅修改涉及到时填写"}}, "quick_replies": ["...", "..."]}}',
        ]
    )

    used_model = model or getattr(llm, "default_model", "local-llm")
    output = await llm.complete_json(
        system_prompt=full_system,
        user_prompt=user_prompt,
        schema=BriefCoCreateLLMOutput,
        model=model,
        history=history,
        temperature=0.6,
        enable_thinking=True,
        reasoning_effort="low",
    )

    merged_brief, updated_fields = _apply_brief_patch(base_brief, output.brief_patch)
    if not updated_fields and _should_rescue_empty_patch(cleaned_msg, output.reply):
        rescued_patch = await _extract_patch_from_reply(
            llm=llm,
            base_brief=base_brief,
            user_message=cleaned_msg,
            reply_text=output.reply,
            model=model,
        )
        if rescued_patch is not None:
            merged_brief, updated_fields = _apply_brief_patch(base_brief, rescued_patch)

    clean_quick = [q.strip() for q in output.quick_replies if q and q.strip()][:3]

    now = utc_now_iso()
    user_entry = BriefCoCreateMessage(
        role="user",
        content=cleaned_msg,
        created_at=now,
    )
    assistant_entry = BriefCoCreateMessage(
        role="assistant",
        content=output.reply.strip() or "已为你整理好新的简报创意建议。",
        created_at=now,
        updated_fields=updated_fields,
        quick_replies=clean_quick,
    )

    session.messages.extend([user_entry, assistant_entry])
    if len(session.messages) > 40:
        session.messages = session.messages[-40:]
    session.draft_brief = merged_brief
    session.updated_at = now
    workspace.save_brief_cocreate(slug, session)

    return session, assistant_entry, merged_brief, used_model
