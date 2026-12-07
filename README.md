# MV 导演台 (`mv-studio`)

面向个人与局域网小团队的 Local-First MV 音乐视频导演工作台。把视频生成放在流水线最后，通过 **乐理分析 → 文字分镜预览 → 参考图超分 → 关键帧定妆 → 视频与转场合成** 的渐进式工作流，结合外部强模型（Antigravity / Codex）与本机 Qwen4 35B + MiniMax H3 逐步打磨、沉淀 Skill 并实现批量生产。

详情请先阅读架构文档：[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

## 快速启动

1. **后端初始化与运行**（使用 Python 3.12）：
   ```bash
   cd backend
   /opt/homebrew/bin/python3.12 -m venv .venv
   .venv/bin/pip install -e ".[dev]"
   .venv/bin/mvstudio init
   .venv/bin/mvstudio status
   ```
2. **前端安装与开发**：
   ```bash
   cd frontend
   pnpm install
   pnpm dev
   ```
3. **一键启动前后端**：
   ```bash
   ./scripts/dev.sh
   ```
   打开浏览器访问 `http://127.0.0.1:5173`（或局域网同端口）。

## CLI 常用命令（供 Antigravity / Codex 与批量脚本调用）

```bash
mvstudio init                         # 初始化工作区 library/ 与 skills/
mvstudio status                       # 探测本机 Qwen4 (8003) / H3 Image (8004) / H3 Video (11234) / FFmpeg
mvstudio create --title "夜雨" --audio song.mp3 --lyrics song.lrc --mode story_character
mvstudio analyze <slug>               # 分析节拍、响度、乐段并导出 music_structure.json
mvstudio refine-sections <slug>       # 调用本机 Qwen4 对声学初版乐段做语义校验与校正
mvstudio gen-script <slug>            # 调用本机 Qwen4 生成分镜快照并验证
mvstudio validate <slug>              # 校验分镜与节拍、mode 时长约束、视觉词典
mvstudio switch <slug> <variant_id>   # 切换生效分镜版本（如 frontier_v1 / qwen4_v1）
mvstudio diff <slug> <var_a> <var_b>  # 对比两个版本的节奏指标与逐镜差异
mvstudio hash-password                # 生成 MV_STUDIO_AUTH_PASSWORD_HASH (PBKDF2-SHA256)
mvstudio serve                        # 启动 API 服务（默认 127.0.0.1:8765）
```
