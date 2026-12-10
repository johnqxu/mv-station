import { useEffect, useState } from 'react'
import { AlertTriangle, FileText, Loader2, Music2, Upload, X } from 'lucide-react'
import type { ProjectConfig } from '../types/studio'

type LyricsAction = 'keep' | 'replace' | 'clear'

interface ReplaceMediaModalProps {
  open: boolean
  project: ProjectConfig
  currentLyricsText: string
  submitting: boolean
  error: string | null
  onClose: () => void
  onReplace: (form: FormData) => Promise<void>
}

export function ReplaceMediaModal({
  open,
  project,
  currentLyricsText,
  submitting,
  error,
  onClose,
  onReplace,
}: ReplaceMediaModalProps) {
  const [audioFile, setAudioFile] = useState<File | null>(null)
  const [lyricsAction, setLyricsAction] = useState<LyricsAction>('keep')
  const [lyricsFile, setLyricsFile] = useState<File | null>(null)
  const [lyricsText, setLyricsText] = useState(currentLyricsText)
  const [localError, setLocalError] = useState<string | null>(null)

  useEffect(() => {
    if (!open) return
    setAudioFile(null)
    setLyricsAction('keep')
    setLyricsFile(null)
    setLyricsText(currentLyricsText)
    setLocalError(null)
  }, [open, project.slug, currentLyricsText])

  useEffect(() => {
    if (!open) return
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !submitting) onClose()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [open, submitting, onClose])

  if (!open) return null

  const currentAudioName = project.audio_file?.split('/').pop() || '未上传'
  const currentLyricsName = project.lyrics_file?.split('/').pop() || '未上传'
  const hasReplacementLyrics = Boolean(lyricsFile || lyricsText.trim())

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault()
    setLocalError(null)
    if (!audioFile && lyricsAction === 'keep') {
      setLocalError('请选择新歌曲，或选择替换 / 清除歌词。')
      return
    }
    if (lyricsAction === 'replace' && !hasReplacementLyrics) {
      setLocalError('请上传歌词文件或粘贴歌词；若要移除旧歌词，请选择“清除歌词”。')
      return
    }

    const form = new FormData()
    if (audioFile) form.append('audio', audioFile)
    if (lyricsAction === 'keep') {
      form.append('keep_lyrics', 'true')
    } else if (lyricsAction === 'clear') {
      form.append('clear_lyrics', 'true')
      form.append('lyrics_text', '')
    } else if (lyricsFile) {
      form.append('lyrics_file', lyricsFile)
    } else {
      form.append('lyrics_text', lyricsText)
    }
    await onReplace(form)
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <form
        onSubmit={handleSubmit}
        className="flex max-h-[90vh] w-full max-w-2xl flex-col overflow-hidden rounded-lg border border-hairline bg-console shadow-2xl"
      >
        <div className="flex items-start justify-between border-b border-hairline px-5 py-4">
          <div>
            <h2 className="text-base font-semibold text-ink">更换当前项目的歌曲 / 歌词</h2>
            <p className="mt-1 text-xs text-muted">{project.title} · 更换后自动重新解析音乐</p>
          </div>
          <button
            type="button"
            disabled={submitting}
            onClick={onClose}
            className="text-muted hover:text-ink disabled:opacity-40"
            aria-label="关闭更换歌曲窗口"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="min-h-0 flex-1 space-y-5 overflow-y-auto p-5 text-xs">
          <section className="space-y-2.5">
            <div className="flex items-center justify-between">
              <h3 className="font-medium text-ink">歌曲文件</h3>
              <span className="mono-num text-[11px] text-muted">当前：{currentAudioName}</span>
            </div>
            <label className="flex cursor-pointer items-center gap-3 rounded-md border border-dashed border-hairline bg-canvas px-4 py-4 transition hover:border-amber-cinema/60">
              <Music2 className="h-5 w-5 shrink-0 text-amber-cinema" />
              <div className="min-w-0">
                <div className="truncate font-medium text-ink">
                  {audioFile ? audioFile.name : '点击选择新歌曲（不换歌可留空）'}
                </div>
                <div className="mt-0.5 text-[11px] text-muted">MP3 / WAV / FLAC / M4A / AAC / OGG</div>
              </div>
              <input
                type="file"
                accept="audio/*,.mp3,.wav,.flac,.m4a,.aac,.ogg"
                className="hidden"
                disabled={submitting}
                onChange={(event) => {
                  const next = event.target.files?.[0] ?? null
                  setAudioFile(next)
                  if (next && lyricsAction === 'keep') setLyricsAction('clear')
                }}
              />
            </label>
          </section>

          <section className="space-y-2.5">
            <div className="flex items-center justify-between">
              <h3 className="font-medium text-ink">歌词处理</h3>
              <span className="mono-num text-[11px] text-muted">当前：{currentLyricsName}</span>
            </div>
            <div className="grid grid-cols-3 gap-1 rounded border border-hairline bg-canvas p-1">
              {([
                ['keep', '保留现有歌词'],
                ['replace', '替换 / 编辑歌词'],
                ['clear', '清除歌词'],
              ] as const).map(([value, label]) => (
                <button
                  key={value}
                  type="button"
                  disabled={submitting}
                  onClick={() => setLyricsAction(value)}
                  className={`rounded px-2 py-1.5 transition ${
                    lyricsAction === value
                      ? 'bg-amber-cinema font-medium text-canvas'
                      : 'text-muted hover:bg-elevated hover:text-ink'
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>

            {lyricsAction === 'replace' && (
              <div className="space-y-2 rounded-md border border-hairline bg-canvas p-3">
                <div className="flex items-center justify-between gap-2">
                  <label className="cursor-pointer text-amber-cinema hover:underline">
                    <span className="flex items-center gap-1.5">
                      <FileText className="h-3.5 w-3.5" />
                      {lyricsFile ? lyricsFile.name : '上传 LRC / SRT / TXT'}
                    </span>
                    <input
                      type="file"
                      accept=".lrc,.srt,.txt"
                      className="hidden"
                      disabled={submitting}
                      onChange={(event) => setLyricsFile(event.target.files?.[0] ?? null)}
                    />
                  </label>
                  {lyricsFile && (
                    <button
                      type="button"
                      onClick={() => setLyricsFile(null)}
                      className="text-muted hover:text-ink"
                    >
                      移除文件，改用下方文本
                    </button>
                  )}
                </div>
                <textarea
                  rows={7}
                  value={lyricsText}
                  disabled={submitting || Boolean(lyricsFile)}
                  onChange={(event) => setLyricsText(event.target.value)}
                  placeholder="粘贴带时间戳的 LRC / SRT，或纯文本歌词..."
                  className="w-full resize-y rounded border border-hairline bg-console px-3 py-2 leading-relaxed text-ink placeholder:text-muted/60 focus:border-amber-cinema focus:outline-none disabled:opacity-45"
                />
                {lyricsFile && <p className="text-[11px] text-muted">本次将使用上传的歌词文件，下方文本不会提交。</p>}
              </div>
            )}
            {lyricsAction === 'clear' && (
              <p className="rounded border border-hairline bg-canvas px-3 py-2 text-muted">
                更换后项目将不再关联歌词；重新解析时仅生成音乐结构与节拍。
              </p>
            )}
          </section>

          <div className="flex gap-2.5 rounded-md border border-amber-cinema/35 bg-amber-cinema/10 px-3 py-3 text-amber-100">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-cinema" />
            <div className="space-y-1 leading-relaxed">
              <p>旧歌曲、乐段、分镜、关键帧、视频与导出记录会移入项目内的更换记录目录，不会直接删除。</p>
              <p>当前制作流程将重置到第 1 步，导演简报保留。新歌曲若选择“保留现有歌词”，请确认歌词仍与新歌匹配。</p>
            </div>
          </div>

          {(localError || error) && (
            <div className="rounded border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-rose-300">
              {localError || error}
            </div>
          )}
        </div>

        <div className="flex items-center justify-end gap-2 border-t border-hairline px-5 py-3">
          <button
            type="button"
            disabled={submitting}
            onClick={onClose}
            className="rounded border border-hairline px-3 py-1.5 text-muted hover:text-ink disabled:opacity-45"
          >
            取消
          </button>
          <button
            type="submit"
            disabled={submitting}
            className="flex items-center gap-1.5 rounded bg-amber-cinema px-4 py-2 font-semibold text-canvas transition hover:brightness-110 disabled:opacity-45"
          >
            {submitting ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Upload className="h-3.5 w-3.5" />}
            {submitting ? '正在更换并重新解析...' : '确认更换并重新解析'}
          </button>
        </div>
      </form>
    </div>
  )
}
