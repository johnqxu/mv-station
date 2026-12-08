import { useState, type FormEvent } from 'react'
import { Film, Music2, Sparkles, Upload, X } from 'lucide-react'
import type { ModeConfig } from '../types/studio'

interface ProjectLauncherProps {
  open: boolean
  isEmptyState: boolean
  modes: ModeConfig[]
  submitting: boolean
  error: string | null
  onClose: () => void
  onCreate: (form: FormData) => Promise<void>
}

export function ProjectLauncher({
  open,
  isEmptyState,
  modes,
  submitting,
  error,
  onClose,
  onCreate,
}: ProjectLauncherProps) {
  const [title, setTitle] = useState('')
  const [mode, setMode] = useState('story_character')
  const [noProtagonist, setNoProtagonist] = useState(false)
  const [aspectRatio, setAspectRatio] = useState<'16:9' | '9:16'>('16:9')
  const [theme, setTheme] = useState('')
  const [visualStyle, setVisualStyle] = useState('')
  const [protagonist, setProtagonist] = useState('')
  const [audioFile, setAudioFile] = useState<File | null>(null)
  const [lyricsFile, setLyricsFile] = useState<File | null>(null)
  const [lyricsText, setLyricsText] = useState('')

  if (!open && !isEmptyState) return null

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    if (!audioFile || !title.trim()) return

    const form = new FormData()
    form.append('title', title.trim())
    form.append('mode', mode)
    form.append('audio', audioFile)
    if (lyricsFile) {
      form.append('lyrics_file', lyricsFile)
    } else if (lyricsText.trim()) {
      form.append('lyrics_text', lyricsText.trim())
    }
    form.append(
      'brief_json',
      JSON.stringify({
        no_protagonist: noProtagonist,
        theme,
        visual_style: visualStyle,
        protagonist: noProtagonist ? '' : protagonist,
        aspect_ratio: aspectRatio,
        pacing_preference: mode === 'visual_impact' ? 'beat_driven' : 'narrative',
      }),
    )
    await onCreate(form)
  }

  const formContent = (
    <form onSubmit={handleSubmit} className="space-y-4">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <div className="sm:col-span-2">
          <label className="mb-1.5 block text-xs text-muted">MV 项目标题</label>
          <input
            type="text"
            required
            placeholder="例如：霓虹雨夜 / Summer Cyberpunk"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            className="w-full rounded border border-hairline bg-canvas px-3 py-2 text-sm text-ink placeholder:text-slate-600 focus:border-amber-cinema focus:outline-none"
          />
        </div>
        <div>
          <label className="mb-1.5 block text-xs text-muted">画面比例</label>
          <select
            value={aspectRatio}
            onChange={(e) => setAspectRatio(e.target.value as '16:9' | '9:16')}
            className="w-full rounded border border-hairline bg-canvas px-3 py-2 text-sm text-ink focus:border-amber-cinema focus:outline-none"
          >
            <option value="16:9">16:9 横屏电影</option>
            <option value="9:16">9:16 竖屏短片</option>
          </select>
        </div>
      </div>

      {/* Mode Selection */}
      <div>
        <label className="mb-1.5 block text-xs text-muted">选择 MV 创作模式</label>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {modes.map((m) => {
            const selected = mode === m.id
            return (
                <button
                key={m.id}
                type="button"
                onClick={() => {
                  setMode(m.id)
                  setNoProtagonist(!m.require_character_anchor)
                }}
                className={`flex flex-col items-start rounded-md border p-3 text-left transition ${
                  selected
                    ? 'border-amber-cinema bg-amber-cinema/10'
                    : 'border-hairline bg-canvas hover:border-slate-600'
                }`}
              >
                <div className="flex w-full items-center justify-between">
                  <span className="flex items-center gap-1.5 text-sm font-medium text-ink">
                    {m.require_character_anchor ? (
                      <Film className="h-4 w-4 text-amber-cinema" />
                    ) : (
                      <Sparkles className="h-4 w-4 text-amber-cinema" />
                    )}
                    {m.name}
                  </span>
                  <span className="rounded bg-elevated px-1.5 py-0.5 text-[10px] text-muted">
                    {m.require_character_anchor ? '锁主角一致性' : '无人物约束'}
                  </span>
                </div>
                <p className="mt-1.5 text-xs leading-relaxed text-muted">{m.description}</p>
              </button>
            )
          })}
        </div>

        {/* Character Mode Toggle */}
        <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 rounded border border-hairline bg-canvas px-3 py-2 text-xs">
          <span className="text-muted">角色设定模式</span>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => setNoProtagonist(false)}
              className={`rounded px-2.5 py-1 transition ${
                !noProtagonist
                  ? 'bg-amber-cinema font-semibold text-canvas'
                  : 'border border-hairline text-muted hover:text-ink'
              }`}
            >
              固定主角 · 锁一致性
            </button>
            <button
              type="button"
              onClick={() => setNoProtagonist(true)}
              className={`rounded px-2.5 py-1 transition ${
                noProtagonist
                  ? 'bg-amber-cinema font-semibold text-canvas'
                  : 'border border-hairline text-muted hover:text-ink'
              }`}
            >
              无主角模式 · 免主角设定
            </button>
          </div>
        </div>
      </div>

      {/* Audio & Lyrics */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div>
          <label className="mb-1.5 block text-xs text-muted">导入音乐文件 (MP3 / WAV / FLAC / M4A)</label>
          <label className="flex cursor-pointer flex-col items-center justify-center rounded-md border border-dashed border-hairline bg-canvas px-3 py-5 text-center transition hover:border-amber-cinema/60">
            <Music2 className="mb-1.5 h-5 w-5 text-amber-cinema" />
            <span className="text-xs font-medium text-ink">
              {audioFile ? audioFile.name : '点击选择本地音频文件'}
            </span>
            <span className="mt-0.5 text-[11px] text-muted">导入后自动分析 BPM、响度与乐段</span>
            <input
              type="file"
              accept="audio/*,.mp3,.wav,.flac,.m4a,.aac,.ogg"
              className="hidden"
              onChange={(e) => setAudioFile(e.target.files?.[0] ?? null)}
            />
          </label>
        </div>

        <div>
          <div className="mb-1.5 flex items-center justify-between text-xs text-muted">
            <span>歌词（可选 LRC / SRT / 纯文本）</span>
            <label className="cursor-pointer text-amber-cinema hover:underline">
              {lyricsFile ? lyricsFile.name : '上传歌词文件'}
              <input
                type="file"
                accept=".lrc,.srt,.txt"
                className="hidden"
                onChange={(e) => setLyricsFile(e.target.files?.[0] ?? null)}
              />
            </label>
          </div>
          <textarea
            rows={4}
            placeholder="可直接粘贴 [00:15.20] 带时间戳的 LRC 或纯文本歌词..."
            value={lyricsText}
            onChange={(e) => setLyricsText(e.target.value)}
            className="w-full rounded border border-hairline bg-canvas px-3 py-2 text-xs text-ink placeholder:text-slate-600 focus:border-amber-cinema focus:outline-none"
          />
        </div>
      </div>

      {/* Quick Brief */}
      <div className={`grid grid-cols-1 gap-3 ${noProtagonist ? 'sm:grid-cols-2' : 'sm:grid-cols-3'}`}>
        <div>
          <label className="mb-1 block text-xs text-muted">核心主题 / 故事</label>
          <input
            type="text"
            placeholder="例如：雨夜追忆与自我和解"
            value={theme}
            onChange={(e) => setTheme(e.target.value)}
            className="w-full rounded border border-hairline bg-canvas px-2.5 py-1.5 text-xs text-ink focus:border-amber-cinema focus:outline-none"
          />
        </div>
        <div>
          <label className="mb-1 block text-xs text-muted">视觉风格 / 色板</label>
          <input
            type="text"
            placeholder="例如：湿润赛博冷蓝与琥珀暖光"
            value={visualStyle}
            onChange={(e) => setVisualStyle(e.target.value)}
            className="w-full rounded border border-hairline bg-canvas px-2.5 py-1.5 text-xs text-ink focus:border-amber-cinema focus:outline-none"
          />
        </div>
        {!noProtagonist && (
          <div>
            <label className="mb-1 block text-xs text-muted">主角设定（选填）</label>
            <input
              type="text"
              placeholder="例如：穿黑色长风衣的短发女孩"
              value={protagonist}
              onChange={(e) => setProtagonist(e.target.value)}
              className="w-full rounded border border-hairline bg-canvas px-2.5 py-1.5 text-xs text-ink focus:border-amber-cinema focus:outline-none"
            />
          </div>
        )}
      </div>

      {error && (
        <div className="rounded border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
          {error}
        </div>
      )}

      <div className="flex items-center justify-end gap-2 pt-2">
        {!isEmptyState && (
          <button
            type="button"
            onClick={onClose}
            className="rounded border border-hairline px-3 py-1.5 text-xs text-muted hover:text-ink"
          >
            取消
          </button>
        )}
        <button
          type="submit"
          disabled={submitting || !audioFile || !title.trim()}
          className="flex items-center gap-1.5 rounded bg-amber-cinema px-4 py-2 text-xs font-semibold text-canvas transition hover:brightness-110 disabled:opacity-45"
        >
          <Upload className="h-3.5 w-3.5" />
          {submitting ? '正在导入并解析节奏...' : '创建并解析音乐'}
        </button>
      </div>
    </form>
  )

  if (isEmptyState && !open) {
    return (
      <div className="flex flex-1 items-center justify-center p-6">
        <div className="w-full max-w-2xl rounded-lg border border-hairline bg-console p-6 shadow-2xl">
          <div className="mb-5">
            <h1 className="text-lg font-semibold text-ink">创建第一部 MV 项目</h1>
            <p className="mt-1 text-xs text-muted">
              导入歌曲后自动提取 BPM、节拍与响度段落；先听歌打磨文字分镜与对标快照，再逐步升档至关键帧和 MiniMax H3 视频预览。
            </p>
          </div>
          {formContent}
        </div>
      </div>
    )
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div className="w-full max-w-2xl rounded-lg border border-hairline bg-console p-6 shadow-2xl">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-base font-semibold text-ink">新建 MV 项目</h2>
          <button type="button" onClick={onClose} className="text-muted hover:text-ink">
            <X className="h-4 w-4" />
          </button>
        </div>
        {formContent}
      </div>
    </div>
  )
}
