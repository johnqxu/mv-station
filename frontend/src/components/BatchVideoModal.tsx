import { useEffect, useState } from 'react'
import { Loader2, Sparkles, Square, Video, X } from 'lucide-react'
import type { ResolvedShot, VideoJobState, VideoQualityPreset } from '../types/studio'

const QUALITY_OPTIONS: {
  id: VideoQualityPreset
  label: string
  hint: string
}[] = [
  { id: 'turbo_preview', label: '快速预览', hint: 'Turbo 4步 · 约1-2分钟' },
  { id: 'standard', label: '标准成片', hint: 'Turbo 6步 · 较高画质' },
  { id: 'cinema', label: '电影精修', hint: '18步全精 · 最慢/高清' },
]

interface BatchVideoModalProps {
  open: boolean
  shots: ResolvedShot[]
  readyKeyframesCount: number
  pendingReadyCount: number
  videoJobs: VideoJobState[]
  locked?: boolean
  busyAction: string | null
  onClose: () => void
  onSelectShot: (shot: ResolvedShot) => void
  onBatchGenerate: (payload: {
    quality_preset: VideoQualityPreset
    overwrite: boolean
    require_confirmed_keyframes: boolean
  }) => Promise<void>
  onCancelVideoJob: (jobId: string) => Promise<void>
}

export function BatchVideoModal({
  open,
  shots,
  readyKeyframesCount,
  pendingReadyCount,
  videoJobs,
  locked = false,
  busyAction,
  onClose,
  onSelectShot,
  onBatchGenerate,
  onCancelVideoJob,
}: BatchVideoModalProps) {
  const [preset, setPreset] = useState<VideoQualityPreset>('turbo_preview')
  const [overwrite, setOverwrite] = useState(false)

  useEffect(() => {
    if (!open) return
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [open, onClose])

  if (!open) return null

  const targetCount = overwrite ? readyKeyframesCount : pendingReadyCount
  const activeJobs = videoJobs.filter((j) => j.status === 'queued' || j.status === 'running')

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div className="flex max-h-[85vh] w-full max-w-2xl flex-col overflow-hidden rounded-xl border border-hairline bg-console text-xs shadow-2xl">
        <div className="flex items-center justify-between border-b border-hairline px-5 py-3.5">
          <div className="flex items-center gap-2">
            <Video className="h-4 w-4 text-amber-cinema" />
            <h2 className="text-sm font-semibold text-ink">批量视频渲染调度与队列日志</h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded p-1 text-muted hover:bg-elevated hover:text-ink"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-5">
          {locked && (
            <div className="rounded border border-emerald-500/35 bg-emerald-500/10 px-3 py-2 text-[11px] text-emerald-200">
              当前第 4 步已确认锁定；如需重新批量出片，请先在主面板点击「解锁修改」。
            </div>
          )}

          {/* Batch settings */}
          <div className="space-y-3 rounded-lg border border-hairline bg-canvas p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-medium text-ink">单卡串行排队生成（基于已确认锁定的关键帧）</span>
              <label className="flex cursor-pointer items-center gap-1.5 text-[11px] text-muted">
                <input
                  type="checkbox"
                  disabled={locked}
                  checked={overwrite}
                  onChange={(e) => setOverwrite(e.target.checked)}
                  className="accent-amber-cinema"
                />
                覆盖已有视频（{readyKeyframesCount} 镜已就绪）
              </label>
            </div>

            <div className="grid grid-cols-3 gap-2">
              {QUALITY_OPTIONS.map((q) => {
                const active = preset === q.id
                return (
                  <button
                    key={q.id}
                    type="button"
                    disabled={locked}
                    onClick={() => setPreset(q.id)}
                    className={`rounded-lg border p-2 text-left transition disabled:opacity-50 ${
                      active
                        ? 'border-amber-cinema bg-amber-cinema/15 text-ink'
                        : 'border-hairline bg-console text-muted hover:text-ink'
                    }`}
                  >
                    <div className="text-xs font-semibold">{q.label}</div>
                    <div className="text-[10px] opacity-80">{q.hint}</div>
                  </button>
                )
              })}
            </div>

            <button
              type="button"
              disabled={locked || busyAction !== null || targetCount === 0}
              onClick={async () => {
                await onBatchGenerate({
                  quality_preset: preset,
                  overwrite,
                  require_confirmed_keyframes: true,
                })
              }}
              className="flex h-9 w-full items-center justify-center gap-1.5 rounded bg-amber-cinema font-semibold text-canvas transition hover:brightness-110 disabled:opacity-45"
            >
              {busyAction === 'video_batch' ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Sparkles className="h-3.5 w-3.5" />
              )}
              {targetCount > 0 ? `加入队列渲染 (${targetCount} 镜)` : '暂无待排队的新镜头'}
            </button>
          </div>

          {/* Render queue records */}
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="font-medium text-ink">渲染队列记录 ({videoJobs.length})</span>
              {activeJobs.length > 0 && (
                <span className="text-[11px] text-amber-cinema">进行中 {activeJobs.length} 项</span>
              )}
            </div>

            {videoJobs.length === 0 ? (
              <div className="rounded-lg border border-dashed border-hairline bg-canvas p-6 text-center text-muted">
                尚未创建任何视频渲染任务。
              </div>
            ) : (
              <div className="space-y-1.5">
                {videoJobs.slice(0, 30).map((job) => {
                  const isActive = job.status === 'running' || job.status === 'queued'
                  const badgeCls =
                    job.status === 'completed'
                      ? 'bg-emerald-500/15 text-emerald-300'
                      : job.status === 'running'
                        ? 'bg-amber-cinema/20 text-amber-cinema'
                        : job.status === 'queued'
                          ? 'bg-blue-500/15 text-blue-300'
                          : job.status === 'cancelled'
                            ? 'bg-slate-600/25 text-slate-300'
                            : 'bg-rose-500/15 text-rose-300'
                  const statusText =
                    job.status === 'completed'
                      ? '完成'
                      : job.status === 'running'
                        ? `${job.progress_pct}%`
                        : job.status === 'queued'
                          ? '排队'
                          : job.status === 'cancelled'
                            ? '已取消'
                            : '失败'
                  return (
                    <div
                      key={job.job_id}
                      onClick={() => {
                        const target = shots.find((s) => s.id === job.shot_id)
                        if (target) {
                          onSelectShot(target)
                          onClose()
                        }
                      }}
                      className="flex cursor-pointer items-center justify-between gap-2 rounded border border-hairline bg-canvas px-3 py-2 hover:border-amber-cinema/50"
                    >
                      <div className="flex min-w-0 items-center gap-2">
                        <span className="mono-num shrink-0 font-semibold text-amber-cinema">
                          #{String(job.shot_index).padStart(2, '0')}
                        </span>
                        <span className="truncate text-muted">{job.error || job.stage}</span>
                      </div>
                      <div className="flex shrink-0 items-center gap-2">
                        <span className={`rounded px-1.5 py-0.5 text-[10px] ${badgeCls}`}>
                          {statusText}
                        </span>
                        {isActive && (
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation()
                              void onCancelVideoJob(job.job_id)
                            }}
                            className="flex items-center gap-1 text-[10px] text-rose-300 hover:underline"
                          >
                            <Square className="h-2.5 w-2.5" />
                            取消
                          </button>
                        )}
                      </div>
                    </div>
                  )
                })}
              </div>
            )}
          </div>
        </div>

        <div className="flex justify-end border-t border-hairline px-5 py-3">
          <button
            type="button"
            onClick={onClose}
            className="rounded border border-hairline bg-canvas px-4 py-1.5 text-xs text-ink hover:border-amber-cinema"
          >
            关闭
          </button>
        </div>
      </div>
    </div>
  )
}
