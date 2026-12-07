# MV 导演台（MV Director Studio）系统架构设计文档 v1

> **定位**：面向个人与局域网小团队的 Local-First MV 批量生产工作台。  
> **核心理念**：把昂贵的视频生成放到流水线最后，通过 **「音乐结构解析 → 文字分镜预览 → 参考图与超分 → 关键帧定妆 → 视频生成与转场合成」** 的门控渐进流，在低成本阶段把节奏、结构与画面锁定；同时以 **File-First 协议** 打通外部强模型（Antigravity / Codex）与本机模型（Qwen4 / MiniMax H3），实现“单首打磨到极致 → 双引擎对标逼近天花板 → 沉淀 Skill 批量生产多首 MV”的演进闭环。

---

## 1. 产品定位与演进战略

### 1.1 目标用户与部署形态
- **使用范围**：本机单人导演与局域网小团队协作（Web UI 局域网访问，无需复杂云端账号体系）。
- **算力依托**：Mac Studio（Apple Silicon 统一内存架构）全本地主力推理，同时通过标准 Adapter 预留云端模型/外部工具应急插槽。

### 1.2 三阶段演进闭环
1. **阶段 1（单首打磨跑通）**：围绕 1 首歌走完 M1–M3 全流程，验证文字分镜听歌审片、参考图超分与灵感库积累、MiniMax H3 生图/生视频与实时转场预览。
2. **阶段 2（双引擎对标逼近天花板）**：同一首歌的音乐结构理解、分镜脚本、关键帧规划环节，由 **Antigravity / Codex（Frontier 标杆）** 与 **本机 Qwen4 35B 4-bit** 同步产出变体快照（Variants），在导演台内一键切换对比、记录人工精修 Diff，持续优化本地 Prompt 与 4 层知识资产。
3. **阶段 3（沉淀 Skill 与多曲批处理）**：将验证稳定的模式配置、分镜法则、提示词模板、转场配方打包导出为 `skills/` 资产与工作流；后续导入多首歌曲时，由工作台批处理或 Agent 调用 CLI/Skill 自动跑完解析与初稿，人类仅需集中把关文字分镜与勾选参考图，夜间挂机完成生图与生视频。

---

## 2. 四大核心架构原则

### 2.1 File-First & Schema-Driven（文件即真相，Agent 零阻力协同）
- 每个 MV 工程都是磁盘上结构透明的独立目录。项目元数据、音乐解析结果、导演简报、分镜脚本、关键帧规划与转场配置全部以 **Pydantic 强校验的 JSON / YAML** 落盘。
- **双入口平权**：Antigravity / Codex 可以直接在文件系统或通过 CLI 读写工程文件；导演台 Web UI 不独占数据，通过 `watchfiles` + WebSocket 实时监听文件变更并热刷新界面。
- **SQLite 的边界**：SQLite 仅用于保存后台异步任务队列状态、重试记录与全局灵感库检索索引，不锁死创作主数据。

### 2.2 Dual-Track Benchmark（双引擎对标与版本快照）
- 脚本与关键帧规划目录原生设计 `active.json` 指针与 `variants/` 快照目录（如 `frontier_v1.json`、`qwen4_v1.json`）。
- 导演台支持一键切换生效版本进行听歌预览，自动保存人工精修产生的变更摘要至 `eval/`，为后续提炼 Skill 提供可追溯的调优依据。

### 2.3 Progressive Preview First（L0–L3 渐进式预览一等公民）
- 预览播放器永远绑定完整音乐时间轴与实时转场引擎，绝不要求“全部渲染完才能看”。
- 每个分镜按当前最高就绪层级自动渲染、随时可播：
  - **L0 文字分镜态**：背景卡 + 居中画面文案 + 景别/运镜/节拍标签 + 同步歌词（听歌审节奏）。
  - **L1 参考图态**：选中的高清参考图（半透明或全幅）+ 文案叠加（确认构图、色调与氛围）。
  - **L2 关键帧动态态（Animatic）**：已生成的关键帧 + 模拟推拉摇移（Ken Burns）+ 实时转场（验证画面连贯性与切镜时机）。
  - **L3 成片视频态**：MiniMax H3 生成的视频切片（按节拍裁切/微调速对齐）+ 实时转场（接近最终导出成片）。

### 2.4 Phase-Based Local GPU Scheduling（本地算力分阶段串行调度）
- 本机大语言模型、生图模型、生视频模型共享统一内存与 Metal GPU 算力。工作台严禁按镜头号交替频繁冷启模型（如“做第 1 镜脚本 → 生图 → 生视频 → 再切回脚本做第 2 镜”）。
- 任务调度器遵循 **按阶段批处理 + 全局 GPU 互斥锁**：
  1. **文本规划批**：常驻 Qwen4，一口气生成全曲分镜、关键帧规划与搜图关键词。
  2. **批量生图批**：串行排队调用 H3 Image，一次性产出一批关键帧候选。
  3. **批量生视频批**：串行排队调用 H3 Video，独占推理通道完成全片出片（支持夜间挂机、单镜失败重跑、断点续传）。

---

## 3. 总体系统分层架构

```text
+------------------------------------------------------------------------------+
|                                双入口交互层                                   |
|  [ 导演台 Web UI (React + Vite + Tailwind) ]   [ CLI (Typer) + 文件直读写 ]   |
|   渐进预览播放器 (L0-L3 + 转场) / 波形分镜轨 /    供 Antigravity / Codex     |
|   双版本对比切换 / 参考图点选 / 队列状态监控      深度精修与后续 Skill 调用   |
+--------------------------------------+---------------------------------------+
                                       | REST API + WebSocket + watchfiles
+--------------------------------------v---------------------------------------+
|                       核心应用服务层 (Python 3.11+ / FastAPI)                  |
|                                                                              |
|  1. Project & Variant Store    工程目录读写 / Pydantic Schema / 多版本快照    |
|  2. Audio Intelligence Engine  BPM / 节拍网格 / 响度曲线 / 乐段 / 歌词对齐    |
|  3. Mode & Pipeline Engine     MV 模式配置(人物叙事/视觉奇观) / 门控状态机    |
|  4. Reference & Library Engine 网图检索 → 分辨率检测/超分 → 灵感库自动沉淀    |
|  5. Local Job Scheduler        SQLite 队列 / 阶段互斥 GPU 锁 / 断点重试       |
|  6. Render & Export Engine     视频节拍对齐 / 实时转场与字幕 FFmpeg 合成导出  |
+--------------------------------------+---------------------------------------+
                                       | 统一 Provider Adapter 接口 (Protocol)
+--------------------------------------v---------------------------------------+
|                         可插拔底层模型与工具层                                 |
|  [LLM/VLM]    本机 omlx Qwen4-35B (8003/v1) | MTPLX (8002) | 外部 Agent 写入  |
|  [搜图+超分]  多源网络图检索 Adapter + 本地超分 (Real-ESRGAN / MPS) + 灵感库  |
|  [生图]       本机 MiniMax H3 Image (h3-image-mlx / 8004) | 预留外部生图槽位  |
|  [生视频]     本机 MiniMax H3 Video (mlx-serve 11234) | 预留外部视频槽位     |
+------------------------------------------------------------------------------+
```

---

## 4. 本机模型生态实测基线与统一 Adapter 层设计

在架构设计前，已完成对当前工作机本地模型服务的实际探测（以下端口、路径、日志与能力均来自实机探针结果）。

### 4.1 本机服务探测清单

| 能力域 | 运行服务 / 位置 | 实测地址与模型 | 已验证能力与关键限制 |
| :--- | :--- | :--- | :--- |
| **本地 LLM / VLM** | `omlx-server`（主用）<br>目录：`~/Works/maintain/omlx-qwen4` | `http://127.0.0.1:8003/v1`<br>模型：`Qwen4-35B-A3B-Uncensored-oQ4e-mtp` | OpenAI 兼容接口；实测 `model_type: "vlm"`、`max_model_len: 147456`。**不仅能做长文本分镜规划，还原生具备视觉理解能力**，可用于参考图自动打标与关键帧质检。 |
| **备用 LLM 路由** | MTPLX Router (`local-model`)<br>脚本：`~/Works/maintain/local-model` | `http://127.0.0.1:8002/<key>/v1`<br>已登记：`qwen` / `inkling` / `qwen4-uncensored` | 单实例切换型控制器（默认未启动，按需 `local-model start/switch`），可作为备选本地文本槽位。 |
| **本地生图** | `h3-image-mlx==0.1.0a10`<br>目录：`~/Works/maintain/h3-image`<br>HTTP 服务：`serve.py` (`com.john.h3-image`) | HTTP：`http://127.0.0.1:8004`<br>权重：`~/models/MiniMax-H3-Image/diffusion_models/`（`int8_convrot` / `w4a8` / `bf16`） | 1. 底层 `h3-image-mlx` 原生支持文生图与 **最多 16 张参考图编辑**（CLI `--reference` / Python `references=[...]`，Prompt 中用 `<Picture 1>`, `<Picture 2>` 引用）；宽高为 32 的倍数（256–4096），开启 `--dit-mode stream` + `H3_ASYNC=1 H3_PREFETCH=1` 峰值进程内存约 3.23 GB。<br>2. **当前 `serve.py` (`8004`) 仅暴露无参考图的 `POST /v1/images/generations`**（字段：`model="minimax-h3-image"`, `prompt`, `size`, `seed`, `n=1`, `response_format="b64_json"`，内置单锁并发返回 503），尚未透传 `--reference`。 |
| **本地生视频** | `mlx-serve` (`com.john.h3-video`)<br>目录：`~/Works/maintain/h3-video` | `http://127.0.0.1:11234`<br>模型：`MiniMax-H3-FL2VA-MLX-Serve-8bit-Heretic` | 1. 端点：`GET /health`、`GET /v1/models`、`POST /v1/video/generations`、`POST /v1/load-model`、`POST /v1/unload-model`、`GET /v1/load-progress`。<br>2. 实机日志已验证：`tasks: ["t2va", "fl2va"]`，`fps: 24`，支持 **文生视频**、**首帧生视频**（`first_frame_image` base64）、**首尾帧插值生视频**（`first_frame_image` + `last_frame_image`）、**可变帧数 `num_frames`**（默认 56，实测跑通 141 帧 ≈ 5.88s 与 226 帧 ≈ 9.42s）、**4 步 Turbo**（`turbo: true`，`1024x576` 141 帧约 4 分钟，226 帧约 8 分钟；text_encoder 峰值 ~26.6 GB、DiT 峰值 ~20.6 GB，阶段结束后自动释放）。<br>3. **关键协议坑位**：`POST /v1/video/generations` 返回的 `data` 是 Base64 编码的 **RAW RGB24 字节流**（`frames × height × width × 3`），**并非 MP4**，并可能附带 `audio_data`（PCM s16le）。<br>4. 扩展预留：日志出现 `0 reference(s)` 计数，后续可实测多参考图条件字段。 |

### 4.2 统一 Provider Adapter 抽象层

为了确保未来可以随时替换成 Flux / Qwen-Image / ComfyUI / 可灵 / Veo 或其他云端 API，所有底层能力必须通过统一接口接入，**上层流水线与 UI 不允许直接写死特定模型 HTTP 格式**。

```python
from typing import Literal, Protocol
from pydantic import BaseModel

class ReferenceSlot(BaseModel):
    path: str                               # 本地高清图片路径（超分后）
    role: Literal["character", "style", "scene", "composition", "first_frame", "last_frame"]
    weight: float = 1.0

# 1. 大模型规划与视觉打标接口
class LLMProvider(Protocol):
    async def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        schema: type[BaseModel],
        images: list[str] | None = None,    # 透传给 Qwen4 VLM 用于看图打标/质检
        model: str | None = None,
    ) -> BaseModel: ...

# 2. 生图适配器接口
class ImageGenRequest(BaseModel):
    prompt: str
    width: int = 1280
    height: int = 720                       # 自动规整为 32 的倍数
    seed: int | None = None
    references: list[ReferenceSlot] = []
    output_path: str

class ImageGenProvider(Protocol):
    supports_multi_reference: bool
    max_references: int
    async def generate(self, req: ImageGenRequest) -> str: ...

# 3. 生视频适配器接口
class VideoGenRequest(BaseModel):
    mode: Literal["t2v", "i2v", "fl2v"]     # 文生 / 首帧图生 / 首尾帧插值
    prompt: str
    duration_s: float                       # 分镜目标时长（秒）
    width: int = 1024
    height: int = 576
    first_frame_path: str | None = None
    last_frame_path: str | None = None
    references: list[ReferenceSlot] = []    # 预留扩展槽位
    quality_preset: Literal["turbo_preview", "standard"] = "turbo_preview"
    seed: int | None = None
    output_mp4_path: str

class VideoGenResult(BaseModel):
    mp4_path: str
    actual_duration_s: float
    fps: int
    frames: int

class VideoGenProvider(Protocol):
    supported_modes: set[str]
    fps: int
    async def generate(self, req: VideoGenRequest) -> VideoGenResult: ...

# 4. 网络检索 & 本地超分接口
class RefCandidate(BaseModel):
    source: str                             # web / local_library
    url_or_path: str
    thumb_url: str
    width: int
    height: int
    title: str = ""
    tags: list[str] = []

class RefSearchProvider(Protocol):
    async def search(self, query: str, limit: int = 8) -> list[RefCandidate]: ...

class UpscaleProvider(Protocol):
    async def ensure_hd(self, src_path: str, dst_path: str, min_short_edge: int = 1024) -> str: ...
```

### 4.3 三个关键 Adapter 的落地策略

1. **`H3ImageAdapter`（双路径平滑兼容）**：
   - **无参考图模式（文生图）**：优先调用 `http://127.0.0.1:8004/v1/images/generations`（宽高自动对齐到 32 的倍数）。
   - **有参考图模式（人物定妆 / 风格锚点 + 构图参考）**：在 `serve.py` 未支持 `--reference` 前，Adapter 通过受控子进程调用 `<h3-image-dir>/generate.sh`（底层走 `h3-image-mlx` 原生 `--reference` 参数，并自动将 `references` 按顺序注入 Prompt 的 `<Picture 1>`, `<Picture 2>` 占位符），统一加锁串行执行，避免与 `8004` 服务并发抢 GPU。未来若更新了支持多图的 HTTP 端点，只需改 Adapter 内部一行路由，上层零改动。
2. **`H3VideoAdapter`（协议封装 + 帧数节拍换算）**：
   - 根据目标分镜时长 `duration_s` 与 `fps=24` 计算请求帧数 `num_frames`（向上略留余量，如 `round(duration_s * 24) + margin`，控制在模型稳定区间内），生成后返回真实时长与裁切/变速对齐建议。
   - 接收 `POST /v1/video/generations` 的 JSON 响应后，在流式/低内存缓冲中解码 `data`（RAW RGB24），**直接通过管道送入 `ffmpeg -f rawvideo -pix_fmt rgb24 -s {w}x{h} -r 24`** 转码为 H.264 MP4（YUV420p），并丢弃 `audio_data`（MV 音轨始终以导入的主音乐为准）。
   - 若请求前检测到 `8003` 或 `8004` 刚进行过高内存任务且系统空闲内存偏低，调度器按策略排队等待并在必要时调用 `/v1/unload-model` 协调资源。
3. **`RefSearch + LocalUpscaler + VLM Auto-Tagger`（网图清晰化与灵感库冷启动）**：
   - **先筛后超分**：候选阶段仅拉取缩略图并标注原始分辨率；**只有被用户点选采用的网图**，若短边 `< 1024px` 或长宽比需裁切，才调用本地超分引擎（如 Real-ESRGAN / MPS 推理）生成 2x/4x 高清参考图存入 `refs/`。
   - **自动沉淀本地灵感库**：每次采纳参考图（优先保存超分高清版），后台静默同步一份到 `library/inspirations/`，并调用本机 `8003` 的 **Qwen4 VLM** 自动生成构图、景别、光影、色彩、情绪标签写入 SQLite 索引。后续项目搜索参考图时，同时召回 **「本地灵感库历史高分图 + 网络实时检索」**。

---

## 5. MV 创作模式系统（Pipeline Modes）

通过 `library/modes/*.yaml` 声明式定义不同 MV 创作范式，新建项目时选择模式即可自动配置提示词风格、一致性开关、分镜节奏密度和转场策略，后期也可把调优好的参数存为新模式。

| 配置维度 | `story_character`（人物主题 / 剧情叙事） | `visual_impact`（视觉奇观 / 纯效果震撼） |
| :--- | :--- | :--- |
| **全局一致性锚点** | **强开启**：要求先确认主角定妆照 / 服装 / 核心场景参考（`library/characters/`），生图时默认作为 `<Picture 1>` 注入 | **关闭人物锁**：仅锁定全局色板、材质质感与视觉美学关键词（无主角连续性束缚） |
| **分镜节奏与密度** | 遵循乐段起承转合（Intro/主歌/预副歌/副歌/桥段），单镜偏舒展（3–6s） | 强响应 RMS 能量曲线与重拍（Downbeat/Drop），支持高频踩点快切（1.5–4s） |
| **参考图搜索偏向** | 人物景别、视线关系、动作姿态、叙事光影 | 视觉奇观、空间结构、光线特效、色彩碰撞、超现实构图 |
| **关键帧策略偏向** | 强调连贯性与表情/动作演变（1 帧首帧 I2V 为主，大转折处用 2 帧 FL2V） | 鼓励大胆形态演化与画面变形衔接（高频使用 2 帧首尾帧 FL2V） |
| **默认转场库** | 叙事硬切、叠化（Crossfade）、淡入淡出 | 踩点硬切、闪白/闪黑（Flash）、动态模糊（Whip/Blur）、AI 首尾帧变形衔接 |

---

## 6. 工程目录规范与核心数据 Schema

### 6.1 软件仓库与运行时工作区分离

为了保证软件源码与大体积媒体项目工程互不干扰、便于独立 Git 版本管理，目录划分为 **「软件代码仓库 `mv-studio/`」** 与 **「运行时工作区 `MV_STUDIO_WORKSPACE`（默认其父目录 `MV导演台/`）」**：

```text
MV导演台/                          # 运行时工作区根目录 (MV_STUDIO_WORKSPACE)
├── mv-studio/                     # ★ Git 管理的独立软件仓库（源码、文档与模板种子）
│   ├── docs/
│   │   └── ARCHITECTURE.md        # 本文档
│   ├── templates/                 # 默认模式、知识库、词典、Prompt、范例种子（初始化时同步至 library/）
│   │   ├── modes/
│   │   ├── knowledge/
│   │   ├── lexicon.yaml
│   │   ├── prompts/
│   │   └── examples/
│   ├── backend/                   # Python FastAPI 后端与 mvstudio CLI
│   ├── frontend/                  # React + Vite + Tailwind 导演台前端
│   ├── scripts/                   # 本地启动与开发脚本 (dev.sh)
│   ├── .gitignore
│   └── README.md
│
├── library/                       # 跨项目复用的全局视觉、模式与知识库资产
│   ├── inspirations/              # 本地灵感图库（选中网图超分沉淀 + VLM 自动标签）
│   ├── characters/                # 主角定妆照 / 场景参考图（人物叙事模式复用）
│   ├── modes/                     # 预设与迭代后的模式配置（story_character.yaml / visual_impact.yaml）
│   ├── knowledge/                 # 乐理结构与 MV 画面倾向领域知识（song_structure_mv_guide.yaml）
│   ├── examples/                  # 黄金范例 Few-Shot 知识库（供 Qwen4 按乐段检索注入）
│   └── lexicon.yaml               # H3 专属视觉词典与抽象词避坑库
├── skills/                        # 打磨成熟后导出的 Skill 与多曲批量工作流模板
├── studio.db                      # SQLite：任务队列、模型调度锁状态、灵感库 FTS 索引
└── projects/                      # 媒体项目工程区（不纳入软件仓库 Git）
    └── <mv-slug>/
        ├── project.json           # 项目元信息、选用模式、模型适配器配置、active 版本指针
        ├── brief.yaml             # 导演人工要求（故事主题、风格、色板、主角设定、节奏偏好）
        ├── audio/                 # 原始音频、歌词文件（LRC/SRT/TXT）、波形 peak 缓存
        ├── analysis/
        │   └── music_structure.json  # BPM、beats、downbeats、RMS 能量曲线、乐段切分、对齐歌词
        ├── script/
        │   ├── active.json           # 当前导演台生效的完整分镜与关键帧规划
        │   └── variants/             # 双引擎对标版本快照
        │       ├── frontier_v1.json  # Antigravity / Codex 精调版
        │       └── qwen4_v1.json     # 本机 Qwen4 35B 生成版
        ├── refs/                  # 按关键帧组织的候选缩略图 + 选中后超分高清参考图
        ├── keyframes/             # H3 Image 生成的关键帧候选与定稿（含全局锚点引用记录）
        ├── videos/                # H3 Video 原片 MP4 + 节拍对齐切片 + 轻量预览代理
        ├── exports/               # 最终合成 MP4（带/不带字幕）
        └── eval/                  # 双模型差异对比与人工调教日志（diff_log.jsonl）
```

### 6.2 核心 JSON 数据契约摘要

#### `analysis/music_structure.json`（乐理结构骨架）
```json
{
  "audio_path": "audio/song.wav",
  "duration_s": 214.5,
  "bpm": 124.0,
  "beats": [0.48, 0.96, 1.45, "..."],
  "downbeats": [0.48, 2.42, 4.35, "..."],
  "energy_curve": [{"t": 0.0, "rms": 0.12}, {"t": 0.5, "rms": 0.45}],
  "sections": [
    {"id": "sec_1", "label": "intro", "start_s": 0.0, "end_s": 15.4, "avg_energy": 0.22, "mood": "cold_mist"},
    {"id": "sec_2", "label": "verse_1", "start_s": 15.4, "end_s": 46.2, "avg_energy": 0.48, "mood": "building_tension"}
  ],
  "lyrics": [
    {"start_s": 15.8, "end_s": 19.6, "text": "霓虹在雨夜的尽头熄灭"}
  ]
}
```

#### `script/active.json`（单镜与关键帧规划最小闭环）
```json
{
  "schema_version": "1.0",
  "variant_id": "frontier_v1",
  "mode": "story_character",
  "shots": [
    {
      "id": "shot_001",
      "index": 1,
      "section_id": "sec_1",
      "start_s": 0.0,
      "end_s": 4.35,
      "lyric": "（前奏氛围建立）",
      "visual_desc": "雨夜高架桥下，主角独自站在路灯冷光中抬头望向霓虹天际线",
      "shot_size": "wide",
      "camera_move": "slow_push_in",
      "energy": 0.25,
      "transition_in": {"type": "fade_black", "duration_s": 0.5},
      "transition_out": {"type": "cut", "duration_s": 0.0, "beat_locked": true},
      "keyframe_strategy": {
        "count": 2,
        "video_mode": "fl2v",
        "rationale": "需要从全景背影慢推并过渡到角色微抬头光影变化，使用首尾两帧驱动 H3 FL2VA"
      },
      "keyframes": [
        {
          "id": "shot_001_kf_1",
          "role": "first_frame",
          "desc": "广角背影，蓝色冷雨霓虹倒影地面，穿黑色风衣的女孩背对镜头站在斑驳路灯下",
          "search_queries": ["cyberpunk rainy street lone silhouette wide shot neon reflection"],
          "ref_candidates": [],
          "selected_ref_hd": null,
          "use_character_anchor": true,
          "generated_candidates": [],
          "selected_keyframe": null,
          "status": "planned"
        }
      ],
      "video": {
        "provider": "minimax_h3_video",
        "status": "pending",
        "raw_mp4": null,
        "aligned_mp4": null,
        "speed_factor": 1.0,
        "seed": null
      }
    }
  ]
}
```

---

## 7. 渐进式预览引擎与工作台 UI 设计

为了做到“交互简单明了、拒绝多轨非线性剪辑器的复杂门槛”，导演台采用 **流程引导式三区固定布局**：

### 7.1 三区主界面布局
1. **顶部流水线进度导航条**
   - 5 个清晰阶段步骤：`1.导歌解析` → `2.文字分镜` → `3.关键帧（搜图+生图）` → `4.视频与转场` → `5.导出成片`
   - 每步实时展示进度角标（如 `已定稿 18/24 镜`），支持随时返回任意前序阶段修改并触发局部重跑。
   - 右上角固定展示 **当前生效版本标签（`frontier_v1` / `qwen4_v1` 一键切换）** 与 **本机算力队列徽标（空闲 / 正在运行生图或 H3 视频）**。
2. **上半区（左右分栏主视口）**
   - **左侧：渐进式 MV 预览播放器（16:9 / 9:16 自适应）**
     - 与底部音乐波形绝对时间同步，支持空格播放/暂停、`J/K/L` 或方向键跳镜。
     - **实时渲染管线**：依据当前播放头所在分镜的就绪层级，自动呈现在 L0（黑底/渐变文字分镜卡 + 景别运镜提示）、L1（高清参考图 + 文案）、L2（关键帧动态 Ken Burns 预览）、L3（视频成片）之间无缝过渡；并叠加 **实时转场效果**（硬切、叠化、闪白/闪黑、模糊推拉）与 **可选同步歌词条**。
   - **右侧：上下文精修面板（随顶部当前步骤切换）**
     - 步骤 2（文字分镜）：编辑当前镜头文案、景别、运镜、歌词、增删/合并/拆分镜头，或一键触发 Qwen4 重写单镜。
     - 步骤 3（关键帧）：查看关键帧策略、点选候选参考图（显示原图分辨率与超分状态）、上传自定义参考图、批量触发 H3 Image 生图并在结果网格中翻牌定稿。
     - 步骤 4（视频与转场）：调整进出转场类型/时长、选择 H3 Video 生成模式（`turbo_preview` / `standard`）、查看节拍对齐裁切/调速结果、单镜重试。
     - 支持切换 **「批量表格/画廊模式」**，让导演一次性快速扫完 30–50 个镜头的文字、选图或生图结果。
3. **下半区（音乐骨架与分镜时间轴）**
   - 基于 `wavesurfer.js` 渲染音乐波形与 RMS 响度包络线；
   - 上方叠加乐段色块（Intro / Verse / Chorus / Bridge）与节拍/重拍竖线刻度；
   - 下方为单层高可读性 **分镜卡片轨**：每张卡片用色彩边缘直观标出当前最高状态（灰=L0文字、蓝=L1已选参考图、紫=L2已出关键帧、绿=L3已出视频），支持拖拽边沿微调切点（自动吸附最近节拍点）。

---

## 8. 双模型对标（Frontier vs 千问 4）与 4 层知识沉淀机制

为支持“先用 Antigravity / Codex 把首部作品打磨到极致，同时用本机 Qwen4 35B 4-bit 逼近天花板，最后沉淀 Skill 批量生产”的核心打法，工作台建立了 **「三方协同（导演裁判 + Agent 教练 + CLI 重考）+ 4 层可版本化知识资产」** 闭环：

### 8.1 三方协同迭代飞轮
1. **冻结乐理事实基线**：导入歌曲后，`music_structure.json` 成为双方模型共享的客观坐标系（统一 BPM、beats、downbeats、能量曲线与乐段）。
2. **双路线出稿**：
   - **Frontier 黄金版**：导演与 Antigravity / Codex 在文件/UI 配合下精修出满意版本，定稿为 `script/variants/frontier_final.json`；
   - **本地考试版**：通过 `mvstudio gen-script` 调用本机 `8003` Qwen4（加载当前知识库与范例）生成 `script/variants/qwen4_vN.json`。
3. **对比诊断与评语**：运行 `mvstudio diff` 或在 Web UI 打开「版本对比」查看硬指标差异（副歌均镜长、节拍命中率、FL2V 占比、转场分布等），导演边听歌边给出自然语言评语（保存至 `eval/diff_log.jsonl`）。
4. **教练改写资产 → CLI 重考回归**：Antigravity / Codex 读取差异报告与导演评语，将修改精准落到以下 **4 层可版本化文本资产**，随后调 `mvstudio gen-script` 让千问重跑下一版并做老歌回归验证。

### 8.2 四层可沉淀知识资产体系

| 层级 | 文件位置 | 解决什么问题 | 对本地 35B 模型的作用 |
| :--- | :--- | :--- | :--- |
| **L1 硬约束与校验规则** | `library/modes/*.yaml` + `core/validator.py` | 镜长越界、未踩重拍、关键帧数与模式冲突 | **提下限最快**：程序化校验 + 自动吸附节拍，不靠模型自觉 |
| **L2 方法论与领域知识 Skill** | `skills/<mode>/rules.md` + `library/knowledge/song_structure_mv_guide.yaml` + `templates/prompts/` | 文案写虚词/心理描写、乐段与镜头语言错配 | 固化“景别 + 主体动作 + 光源 + 材质”规则及各乐段（前奏/主歌/预副歌/副歌/间奏/桥段/尾奏）MV 画面倾向 |
| **L3 黄金范例知识库 (Few-Shot)** | `library/examples/` | 审美手感与节奏起伏感不足 | **提上限最猛**：利用 Qwen4 147K 长上下文，按模式和乐段喂入 2–3 条黄金分镜示范 |
| **L4 H3 视觉词典与避坑库** | `library/lexicon.yaml` | 写出的词汇 MiniMax H3 生图/生视频表现不佳 | 收录实测稳定的景别/运镜/光影词表及 `banned_abstract_words` 黑名单 |

当某一曲风/模式经过 3–5 首歌曲迭代收敛后，通过「导出 Skill」打包为独立 `skills/<skill-name>/`（含 `SKILL.md`、模式参数、Prompt 与范例引用），直接用于多曲批量生产流水线。

---

## 9. 技术栈与 MVP 三阶段路线图

### 9.1 推荐技术栈

| 模块 | 选型 | 说明 |
| :--- | :--- | :--- |
| **后端与命令行** | Python 3.12 / FastAPI / Typer / Pydantic v2 | 与音频分析、本机模型调用、超分及 FFmpeg 同生态，Pydantic 保证 Agent 与 UI 文件协议零偏差 |
| **本地任务与监听** | SQLite + `watchfiles` + WebSocket | 轻量断点续传队列、全局 GPU 锁状态追踪、外部文件修改秒级推送前端刷新 |
| **音频智能分析** | `librosa` + `soundfile` + FFmpeg 解码兜底 | Apple Silicon 稳定运行，产出 BPM、Beat/Downbeat、RMS 能量曲线与结构段落；支持 LRC/SRT 或纯文本歌词对齐 |
| **前端工作台** | React + TypeScript + Vite + Tailwind CSS | 响应迅速、易扩展；局域网内浏览器直接访问 |
| **波形与播放器** | `wavesurfer.js` + 自研 HTML5 Canvas/Video 渐进预览引擎 | 实现波形/分镜联动及 L0–L3 实时转场无卡顿播放 |
| **视频处理与合成** | `ffmpeg` | Raw RGB24 编码 MP4、视频片段节拍裁切/变速对齐、转场与字幕烧录导出 |

---

### 9.2 三阶段开发路线图（M1 → M2 → M3）

#### Milestone 1：工程骨架 + 乐理解析 + 文字分镜动态预览台（当前优先交付）
- **目标**：最快开始用“音乐 + 文字分镜”打磨第一首 MV，并建立 Antigravity/Codex 与 Qwen4 的双模型对比基座。
- **核心交付**：
  1. `mv-studio` 独立代码库、`mvstudio` CLI 与 FastAPI 服务骨架、File-First 目录规范与 Pydantic Schema、`watchfiles` 文件热监听。
  2. 音乐导入与乐理分析引擎：自动提取 BPM、节拍/重拍、RMS 响度曲线、乐段切分与 LRC/SRT/文本歌词对齐。
  3. MV 模式系统基础版（`story_character` / `visual_impact`）、H3 视觉词典与导演简报表单（`brief.yaml`）。
  4. 本机 Qwen4（`127.0.0.1:8003/v1`）分镜脚本生成 + 多版本快照（`variants/`）一键切换、自动指标对比与 `eval/diff_log.jsonl` 评语留痕。
  5. **L0–L3 渐进式播放器**（含实时转场效果与歌词叠加）+ `wavesurfer.js` 波形/分镜时间轴：M1 阶段只要往工程对应目录放入图片或视频并关联路径，播放器即可直接呈现 L0 到 L3 完整预览效果。
- **M1 明确不做**：自动化网络搜图、自动超分、批量生图和批量生视频队列（留待 M2/M3，避免拖慢文字分镜打磨上线）。

#### Milestone 2：关键帧规划 + 网络搜图 + 本地超分 + 灵感库 + H3 生图
- **核心交付**：
  1. 关键帧规划引擎：LLM 结合镜头动态复杂度与 MiniMax H3 能力自动决策 1 帧（I2V）或 2 帧（FL2V）及逐帧描述/搜图词。
  2. 多源网络参考图检索面板 + 本地灵感库混合召回。
  3. 选中图片清晰度检测与本地超分流水线 + 静默入库（`library/inspirations/`）+ Qwen4 VLM 自动视觉打标。
  4. `H3ImageAdapter`（兼容 `8004` HTTP 文生图与原生 `--reference` 多参考图生图，支持人物模式全局定妆照注入 `<Picture 1>`）+ SQLite 后台批量生图队列与候选翻牌选图。

#### Milestone 3：MiniMax H3 批量生视频 + 成片导出 + Skill 沉淀
- **核心交付**：
  1. `H3VideoAdapter` 完整接入本机 `127.0.0.1:11234`（支持 `t2v` / `i2v` / `fl2v`、帧数换算、4 步 Turbo 预览与标准出片、RAW RGB24 到 MP4 流式转码）。
  2. 阶段互斥本地算力调度器（自动错峰调度避免内存过载，支持通宵挂机批跑与失败单镜重试）。
  3. 分镜目标时长与视频实出时长的节拍对齐（裁切 / 微调速）+ FFmpeg 一键合成最终 MV（含转场与可选字幕）。
  4. **Skill / Workflow 导出器**：把验证好的模式参数、Prompt 模板、黄金范例与双模型调优笔记沉淀进 `skills/`，开启多曲批量生产流程。
