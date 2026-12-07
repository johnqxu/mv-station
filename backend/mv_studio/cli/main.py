"""mvstudio CLI: File-First interface for Antigravity, Codex, and batch workflows."""

import asyncio
import json
from pathlib import Path
from typing import Optional

import typer
import uvicorn
from rich.console import Console
from rich.table import Table

from mv_studio.api.deps import probe_local_services
from mv_studio.config import get_settings
from mv_studio.core.audio_analyzer import analyze_audio
from mv_studio.core.auth import hash_password
from mv_studio.core.diff_engine import compare_variants
from mv_studio.core.validator import validate_storyboard
from mv_studio.core.workspace import WorkspaceManager
from mv_studio.providers.llm_openai import OpenAICompatibleLLMProvider
from mv_studio.providers.section_refiner import refine_sections_with_llm
from mv_studio.providers.storyboard_generator import generate_storyboard_with_llm
from mv_studio.schemas import BriefConfig

app = typer.Typer(name="mvstudio", help="MV 导演台命令行工具（供 Agent 与批处理工作流调用）", no_args_is_help=True)
console = Console()


def _ws() -> tuple[WorkspaceManager, object]:
    settings = get_settings()
    ws = WorkspaceManager(settings)
    return ws, settings


@app.command()
def init() -> None:
    """初始化工作区目录并同步默认模式与词典种子。"""
    ws, _ = _ws()
    ws.ensure_initialized()
    console.print(f"[green]工作区已就绪：[/green]{ws.root}")
    console.print(f"  - 项目目录：{ws.projects_dir}")
    console.print(f"  - 全局资产：{ws.library_dir}")
    console.print(f"  - Skill 目录：{ws.skills_dir}")


@app.command()
def status(
    as_json: bool = typer.Option(False, "--json", help="以 JSON 格式输出状态"),
) -> None:
    """探测本机 Qwen4 (8003)、MiniMax H3 Image (8004)、MiniMax H3 Video (11234) 与 FFmpeg。"""
    ws, settings = _ws()
    ws.ensure_initialized()
    services = asyncio.run(probe_local_services(settings))
    if as_json:
        typer.echo(json.dumps([s.model_dump() for s in services], ensure_ascii=False, indent=2))
        return

    table = Table(title=f"MV 导演台本机服务状态 (工作区: {ws.root})")
    table.add_column("服务", style="bold")
    table.add_column("地址")
    table.add_column("状态")
    table.add_column("模型 / 详情")
    for s in services:
        badge = "[green]在线[/green]" if s.online else "[red]离线[/red]"
        models_txt = ", ".join(s.models) if s.models else s.detail
        table.add_row(s.name, s.endpoint, badge, models_txt)
    console.print(table)


@app.command()
def create(
    title: str = typer.Option(..., "--title", help="MV 项目名称"),
    audio: Path = typer.Option(..., "--audio", exists=True, readable=True, help="音频文件路径"),
    lyrics: Optional[Path] = typer.Option(None, "--lyrics", exists=True, readable=True, help="歌词文件路径 (LRC/SRT/TXT)"),
    mode: str = typer.Option("story_character", "--mode", help="MV 模式：story_character 或 visual_impact"),
    slug: Optional[str] = typer.Option(None, "--slug", help="自定义项目目录名"),
    theme: str = typer.Option("", "--theme", help="导演简报主题"),
    style: str = typer.Option("", "--style", help="视觉风格"),
    aspect: str = typer.Option("16:9", "--aspect", help="画面比例：16:9 或 9:16"),
    analyze_now: bool = typer.Option(True, "--analyze/--no-analyze", help="创建后立即执行乐理分析"),
) -> None:
    """创建新 MV 项目并导入音频与歌词。"""
    ws, _ = _ws()
    lyrics_text = lyrics.read_text(encoding="utf-8", errors="replace") if lyrics else None
    brief = BriefConfig(
        theme=theme,
        visual_style=style,
        aspect_ratio="9:16" if aspect == "9:16" else "16:9",
    )
    cfg = ws.create_project(
        title=title,
        slug=slug,
        mode=mode,
        audio_src_path=audio,
        lyrics_filename=lyrics.name if lyrics else None,
        lyrics_text=lyrics_text,
        brief=brief,
    )
    console.print(f"[green]已创建项目：[/green]{cfg.slug} ({ws.project_dir(cfg.slug)})")
    if analyze_now and cfg.audio_file:
        structure = analyze_audio(ws.project_dir(cfg.slug) / cfg.audio_file, cfg.audio_file, lyrics_text=lyrics_text)
        ws.record_section_snapshot(
            cfg.slug,
            structure.sections,
            source="auto_analyze",
            note=f"自动识别 ({len(structure.sections)} 段)",
        )
        ws.save_music_structure(cfg.slug, structure)
        console.print(
            f"[cyan]乐理分析完成：[/cyan]时长 {structure.duration_s:.1f}s · BPM {structure.bpm} · "
            f"{len(structure.sections)} 个乐段 · {len(structure.lyrics)} 行歌词 ({structure.lyrics_alignment_source})"
        )


@app.command()
def analyze(
    slug: str = typer.Argument(..., help="项目标识 slug"),
    as_json: bool = typer.Option(False, "--json", help="输出 JSON"),
) -> None:
    """分析或重新分析指定项目的音乐节奏、能量曲线与乐段结构。"""
    ws, _ = _ws()
    cfg = ws.get_project(slug)
    if not cfg.audio_file:
        console.print("[red]项目缺少音频文件[/red]")
        raise typer.Exit(1)
    audio_path = ws.project_dir(slug) / cfg.audio_file
    lyrics_text = ws.load_lyrics_text(slug)
    structure = analyze_audio(audio_path, cfg.audio_file, lyrics_text=lyrics_text)
    ws.record_section_snapshot(
        slug,
        structure.sections,
        source="auto_analyze",
        note=f"自动识别 ({len(structure.sections)} 段)",
    )
    ws.save_music_structure(slug, structure)
    if as_json:
        typer.echo(structure.model_dump_json(indent=2))
        return
    console.print(
        f"[green]分析完成：[/green]{slug} · BPM {structure.bpm} · 时长 {structure.duration_s:.2f}s · "
        f"{len(structure.beats)} 拍 · {len(structure.sections)} 个乐段"
    )


@app.command("refine-sections")
def refine_sections(
    slug: str = typer.Argument(..., help="项目标识 slug"),
    model: Optional[str] = typer.Option(None, "--model", help="覆盖默认本地 LLM 模型名"),
    as_json: bool = typer.Option(False, "--json", help="输出 JSON"),
) -> None:
    """调用本机千问 4 对声学分析出的乐段做语义校验与边界校正。"""
    ws, settings = _ws()
    llm = OpenAICompatibleLLMProvider(
        base_url=settings.llm_base_url,
        default_model=model or settings.llm_model,
        api_key=settings.llm_api_key,
    )
    music, history, summary, reasons, used_model = asyncio.run(
        refine_sections_with_llm(workspace=ws, llm=llm, slug=slug, model=model)
    )
    if as_json:
        typer.echo(
            json.dumps(
                {
                    "music": music.model_dump(),
                    "section_history": history.model_dump(),
                    "summary": summary,
                    "reasons": [r.model_dump() for r in reasons],
                    "model": used_model,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return

    reason_map = {r.id: r.reason for r in reasons}
    table = Table(title=f"千问语义校正完成：{slug} ({history.active_version_id}, 模型 {used_model})")
    table.add_column("ID")
    table.add_column("乐段")
    table.add_column("区间", justify="right")
    table.add_column("均能量", justify="right")
    table.add_column("校正依据")
    for sec in music.sections:
        table.add_row(
            sec.id,
            sec.label,
            f"{sec.start_s:.2f}s - {sec.end_s:.2f}s",
            f"{sec.avg_energy * 100:.0f}%",
            reason_map.get(sec.id, ""),
        )
    console.print(table)
    if summary:
        console.print(f"[cyan]总体说明：[/cyan]{summary}")


@app.command("gen-script")
def gen_script(
    slug: str = typer.Argument(..., help="项目标识 slug"),
    variant_id: Optional[str] = typer.Option(None, "--variant", help="保存的版本名（默认自动递增 qwen4_vN）"),
    model: Optional[str] = typer.Option(None, "--model", help="覆盖默认本地 LLM 模型名"),
    activate: bool = typer.Option(True, "--activate/--no-activate", help="是否同时设为当前生效版本"),
) -> None:
    """调用本机 Qwen4 生成结构化分镜脚本并落盘。"""
    ws, settings = _ws()
    llm = OpenAICompatibleLLMProvider(
        base_url=settings.llm_base_url,
        default_model=model or settings.llm_model,
        api_key=settings.llm_api_key,
    )
    doc = asyncio.run(
        generate_storyboard_with_llm(
            workspace=ws,
            llm=llm,
            slug=slug,
            variant_id=variant_id,
            model=model,
        )
    )
    saved = ws.save_variant(slug, doc, activate=activate)
    cfg = ws.get_project(slug)
    report = validate_storyboard(
        saved,
        music=ws.load_music_structure(slug),
        mode=ws.get_mode(cfg.mode),
        lexicon=ws.get_lexicon(),
    )
    console.print(
        f"[green]已生成分镜版本：[/green]{saved.variant_id} · 共 {len(saved.shots)} 镜 · "
        f"节拍对齐率 {report.beat_alignment_ratio * 100:.0f}% · "
        f"错误 {report.error_count} / 提醒 {report.warning_count}"
    )


@app.command()
def validate(
    slug: str = typer.Argument(..., help="项目标识 slug"),
    variant_id: Optional[str] = typer.Option(None, "--variant", help="指定校验的版本（默认校验 active）"),
    as_json: bool = typer.Option(False, "--json", help="输出 JSON 校验报告"),
) -> None:
    """校验分镜脚本的时间连续性、节拍贴合度、模式约束与视觉词典。"""
    ws, _ = _ws()
    cfg = ws.get_project(slug)
    doc = ws.load_variant(slug, variant_id) if variant_id else ws.load_active_storyboard(slug)
    if doc is None:
        console.print("[red]未找到可校验的分镜脚本[/red]")
        raise typer.Exit(1)

    report = validate_storyboard(
        doc,
        music=ws.load_music_structure(slug),
        mode=ws.get_mode(cfg.mode),
        lexicon=ws.get_lexicon(),
    )
    if as_json:
        typer.echo(report.model_dump_json(indent=2))
        raise typer.Exit(0 if report.valid else 2)

    status_txt = "[green]通过[/green]" if report.valid else "[red]存在错误[/red]"
    console.print(
        f"版本 [bold]{doc.variant_id}[/bold] 校验：{status_txt} · "
        f"节拍对齐率 {report.beat_alignment_ratio * 100:.0f}% · "
        f"错误 {report.error_count} · 提醒 {report.warning_count}"
    )
    for issue in report.issues:
        color = "red" if issue.severity == "error" else "yellow"
        console.print(f"  [{color}][{issue.code}][/{color}] {issue.message}")
    if not report.valid:
        raise typer.Exit(2)


@app.command()
def switch(
    slug: str = typer.Argument(..., help="项目标识 slug"),
    variant_id: str = typer.Argument(..., help="目标版本名"),
) -> None:
    """切换项目当前生效的分镜版本（更新 script/active.json 并触发前端热刷新）。"""
    ws, _ = _ws()
    doc = ws.switch_active_variant(slug, variant_id)
    console.print(f"[green]已切换 {slug} 生效版本为：[/green]{doc.variant_id} ({len(doc.shots)} 镜)")


@app.command()
def diff(
    slug: str = typer.Argument(..., help="项目标识 slug"),
    variant_a: str = typer.Argument(..., help="基准版本（如 frontier_v1）"),
    variant_b: str = typer.Argument(..., help="对比版本（如 qwen4_v1）"),
    as_json: bool = typer.Option(False, "--json", help="输出 JSON 对比报告"),
) -> None:
    """对比两个分镜版本的节奏指标与逐镜差异。"""
    ws, _ = _ws()
    doc_a = ws.load_variant(slug, variant_a)
    doc_b = ws.load_variant(slug, variant_b)
    music = ws.load_music_structure(slug)
    report = compare_variants(doc_a, doc_b, music=music)
    if as_json:
        typer.echo(report.model_dump_json(indent=2))
        return

    table = Table(title=f"版本对比：{variant_a} vs {variant_b}")
    table.add_column("指标")
    table.add_column(variant_a, justify="right")
    table.add_column(variant_b, justify="right")
    ma, mb = report.metrics_a, report.metrics_b
    table.add_row("镜头总数", str(ma.shot_count), str(mb.shot_count))
    table.add_row("平均镜长", f"{ma.avg_shot_duration_s}s", f"{mb.avg_shot_duration_s}s")
    table.add_row(
        "副歌平均镜长",
        f"{ma.chorus_avg_duration_s}s" if ma.chorus_avg_duration_s is not None else "-",
        f"{mb.chorus_avg_duration_s}s" if mb.chorus_avg_duration_s is not None else "-",
    )
    table.add_row("节拍对齐率", f"{ma.beat_alignment_ratio * 100:.0f}%", f"{mb.beat_alignment_ratio * 100:.0f}%")
    table.add_row("FL2V 双帧比例", f"{ma.fl2v_ratio * 100:.0f}%", f"{mb.fl2v_ratio * 100:.0f}%")
    console.print(table)


@app.command("hash-password")
def hash_password_cmd(
    password: Optional[str] = typer.Option(None, "--password", help="待哈希的明文密码（不传则交互输入）"),
) -> None:
    """生成用于 MV_STUDIO_AUTH_PASSWORD_HASH 的 PBKDF2-SHA256 密码哈希。"""
    raw = password if password is not None else typer.prompt("请输入新密码", hide_input=True, confirmation_prompt=True)
    typer.echo(hash_password(raw))


@app.command()
def serve(
    host: str = typer.Option("127.0.0.1", "--host", help="监听地址"),
    port: int = typer.Option(8765, "--port", help="监听端口"),
    reload: bool = typer.Option(False, "--reload", help="开发热重载"),
) -> None:
    """启动 MV 导演台 FastAPI 后端服务。"""
    uvicorn.run("mv_studio.api.app:app", host=host, port=port, reload=reload)


if __name__ == "__main__":
    app()
