import { useEffect, useState } from 'react'
import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  Loader2,
  Play,
  RotateCcw,
  Square,
  X,
} from 'lucide-react'
import type {
  AutopilotConfig,
  AutopilotJobState,
  StageLocks,
  ExportResolutionPreset,
  VideoQualityPreset,
} from '../types/studio'

interface AutopilotModalProps {
  open: boolean
  projectTitle: string
  hasAudio: boolean
  stageLocks?: StageLocks
  job: AutopilotJobState | null
  starting: boolean
  onClose: () => void
  onStart: (config: AutopilotConfig) => Promise<void>
  onCancel: () => Promise<void>
  onGoToStep?: (step: 1 | 2 | 3 | 4 | 5) => void
}

export function AutopilotModal({
  open,
  projectTitle,
  hasAudio,
  stageLocks,
  job,
  starting,
  onClose,
  onStart,
  onCancel,
  onGoToStep,
}: AutopilotModalProps) {
  const [stopAfterStep, setStopAfterStep] = useState<2 | 3 | 4 | 5>(4)
  const [exportResolution, setExportResolution] = useState<ExportResolutionPreset>('1080p')
  const [refineSections, setRefineSections] = useState(true)
  const [useRefGallery, setUseRefGallery] = useState(true)
  const [threshold, setThreshold] = useState(0.46)
  const [autoWishlist, setAutoWishlist] = useState(true)
  const [videoPreset, setVideoPreset] = useState<VideoQualityPreset>('turbo_preview')
  const [overwriteExisting, setOverwriteExisting] = useState(false)
  const [viewMode, setViewMode] = useState<'config' | 'monitor'>('config')
  const [cancelling, setCancelling] = useState(false)

  useEffect(() => {
    if (!open) {
      setCancelling(false)
      return
    }
    if (job) {
      setViewMode('monitor')
      if (job.status !== 'running') {
        setCancelling(false)
      }
    } else {
      setViewMode('config')
      setCancelling(false)
    }
  }, [open, job?.job_id, job?.status])

  useEffect(() => {
    if (!open) return
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [open, onClose])

  if (!open) return null

  const isRunning = job?.status === 'running'
  const showMonitor = viewMode === 'monitor' && job !== null

  const lockBadges = [
    { label: '1. 导歌', locked: Boolean(stageLocks?.step1.locked) },
    { label: '2. 分镜', locked: Boolean(stageLocks?.step2.locked) },
    { label: '3. 关键帧', locked: Boolean(stageLocks?.step3.locked) },
    { label: '4. 视频', locked: Boolean(stageLocks?.step4.locked) },
  ]

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div className="flex max-h-[88vh] w-full max-w-2xl flex-col overflow-hidden rounded-xl border border-hairline bg-console text-xs shadow-2xl">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-hairline px-5 py-3.5">
          <div className="flex items-center gap-2">
            <Bot className="h-4.5 w-4.5 text-amber-cinema" />
            <h2 className="text-sm font-semibold text-ink">
              一键全自动委托 AI 完成 · {projectTitle}
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded p-1 text-muted hover:bg-elevated hover:text-ink"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Body */}
        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-5">
          {!showMonitor ? (
            <>
              {/* Current Stage Lock Snapshot */}
              <div className="space-y-2 rounded-lg border border-hairline bg-canvas p-3.5">
                <div className="flex items-center justify-between text-[11px]">
                  <span className="font-medium text-ink">当前各步锁定状态</span>
                  <span className="text-muted">已确认锁定的步骤默认直接跳过，仅从断点续跑</span>
                </div>
                <div className="grid grid-cols-4 gap-2">
                  {lockBadges.map((b) => (
                    <div
                      key={b.label}
                      className={`flex items-center justify-center gap-1 rounded border py-1.5 text-[11px] font-medium ${
                        b.locked
                          ? 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300'
                          : 'border-hairline bg-console text-muted'
                      }`}
                    >
                      {b.locked && <CheckCircle2 className="h-3 w-3" />}
                      <span>{b.label}</span>
                    </div>
                  ))}
                </div>
              </div>

              {/* Stop After Step */}
              <div className="space-y-2">
                <label className="block font-medium text-ink">委托截止步骤</label>
                <div className="grid grid-cols-2 gap-2">
                  {[
                    { step: 2 as const, title: '到第 2 步定稿', sub: '导歌 + 文字分镜（快）' },
                    { step: 3 as const, title: '到第 3 步出图', sub: '分镜 + 配图 + 全关键帧确认' },
                    { step: 4 as const, title: '到第 4 步视频', sub: '直达第 4 步视频批量渲染' },
                    { step: 5 as const, title: '全流程直达导出', sub: '渲染全片并 FFmpeg 合成完整 MP4' },
                  ].map((opt) => (
                    <button
                      key={opt.step}
                      type="button"
                      onClick={() => setStopAfterStep(opt.step)}
                      className={`rounded-lg border p-2.5 text-left transition ${
                        stopAfterStep === opt.step
                          ? 'border-amber-cinema bg-amber-cinema/15 text-ink'
                          : 'border-hairline bg-canvas text-muted hover:text-ink'
                      }`}
                    >
                      <div className="font-semibold">{opt.title}</div>
                      <div className="mt-0.5 text-[10px] opacity-80">{opt.sub}</div>
                    </button>
                  ))}
                </div>
              </div>

              {/* Ref Gallery & Music Refine Options */}
              <div className="space-y-2.5 rounded-lg border border-hairline bg-canvas p-3.5">
                <label className="flex cursor-pointer items-center justify-between gap-2">
                  <span className="text-ink">第 1 步未锁时自动千问校正乐段边界</span>
                  <input
                    type="checkbox"
                    checked={refineSections}
                    onChange={(e) => setRefineSections(e.target.checked)}
                    className="accent-amber-cinema"
                  />
                </label>

                {stopAfterStep >= 3 && (
                  <>
                    <label className="flex cursor-pointer items-center justify-between gap-2 border-t border-hairline/60 pt-2">
                      <span className="text-ink">
                        千问推荐参考图并自动从本地向量图库高分采纳
                      </span>
                      <input
                        type="checkbox"
                        checked={useRefGallery}
                        onChange={(e) => setUseRefGallery(e.target.checked)}
                        className="accent-amber-cinema"
                      />
                    </label>

                    {useRefGallery && (
                      <div className="flex flex-wrap items-center justify-between gap-3 pl-2 text-[11px] text-muted">
                        <div className="flex items-center gap-2">
                          <span>自动采纳阈值</span>
                          <select
                            value={threshold}
                            onChange={(e) => setThreshold(Number(e.target.value))}
                            className="rounded border border-hairline bg-console px-2 py-1 text-ink"
                          >
                            <option value={0.5}>严格 (0.50)</option>
                            <option value={0.46}>均衡推荐 (0.46)</option>
                            <option value={0.42}>宽松 (0.42)</option>
                          </select>
                        </div>

                        <label className="flex cursor-pointer items-center gap-1.5">
                          <input
                            type="checkbox"
                            checked={autoWishlist}
                            onChange={(e) => setAutoWishlist(e.target.checked)}
                            className="accent-amber-cinema"
                          />
                          <span>自动导出缺失参考图清单到项目</span>
                        </label>
                      </div>
                    )}
                  </>
                )}

                {stopAfterStep >= 4 && (
                  <div className="flex items-center justify-between gap-2 border-t border-hairline/60 pt-2">
                    <span className="text-ink">第 4 步视频渲染画质档位</span>
                    <select
                      value={videoPreset}
                      onChange={(e) => setVideoPreset(e.target.value as VideoQualityPreset)}
                      className="rounded border border-hairline bg-console px-2.5 py-1 text-ink"
                    >
                      <option value="turbo_preview">快速预览（Turbo 4步）</option>
                      <option value="standard">标准成片（Turbo 6步）</option>
                      <option value="cinema">电影精修（18步）</option>
                    </select>
                  </div>
                )}

                <label className="flex cursor-pointer items-center justify-between gap-2 border-t border-hairline/60 pt-2 text-[11px] text-muted">
                  <span>覆盖已有成果与已锁定步骤（默认仅续跑未完成步骤）</span>
                  <input
                    type="checkbox"
                    checked={overwriteExisting}
                    onChange={(e) => setOverwriteExisting(e.target.checked)}
                    className="accent-amber-cinema"
                  />
                </label>

                {stopAfterStep >= 5 && (
                  <div className="flex items-center justify-between gap-2 border-t border-hairline/60 pt-2">
                    <span className="text-ink">第 5 步成片导出清晰度</span>
                    <select
                      value={exportResolution}
                      onChange={(e) =>
                        setExportResolution(e.target.value as ExportResolutionPreset)
                      }
                      className="rounded border border-hairline bg-console px-2 py-1 text-xs text-ink outline-none focus:border-amber-cinema"
                    >
                      <option value="1080p">1080P 高清（推荐）</option>
                      <option value="720p">720P 快速成片</option>
                      <option value="source">原片分辨率</option>
                    </select>
                  </div>
                )}
              </div>
            </>
          ) : (
            job && (
              <>
                {/* Progress Header */}
                <div className="space-y-2 rounded-lg border border-hairline bg-canvas p-3.5">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2 font-semibold">
                      {job.status === 'running' ? (
                        <>
                          <Loader2 className="h-4 w-4 animate-spin text-amber-cinema" />
                          <span className="text-amber-cinema">AI 正在自动执行...</span>
                        </>
                      ) : job.status === 'completed' ? (
                        <>
                          <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                          <span className="text-emerald-300">全自动委托已完成</span>
                        </>
                      ) : job.status === 'cancelled' ? (
                        <>
                          <Square className="h-4 w-4 text-muted" />
                          <span className="text-muted">已取消（已锁定成果已保存）</span>
                        </>
                      ) : (
                        <>
                          <AlertTriangle className="h-4 w-4 text-rose-400" />
                          <span className="text-rose-300">执行中断</span>
                        </>
                      )}
                    </div>
                    <span className="mono-num text-sm font-semibold text-ink">
                      {job.progress_pct}%
                    </span>
                  </div>

                  <div className="h-2 w-full overflow-hidden rounded-full bg-console">
                    <div
                      className={`h-full transition-all duration-300 ${
                        job.status === 'completed'
                          ? 'bg-emerald-500'
                          : job.status === 'failed'
                            ? 'bg-rose-500'
                            : 'bg-amber-cinema'
                      }`}
                      style={{ width: `${Math.max(3, job.progress_pct)}%` }}
                    />
                  </div>

                  {job.error && (
                    <div className="rounded border border-rose-500/35 bg-rose-500/10 px-2.5 py-1.5 text-[11px] text-rose-200">
                      {job.error}
                    </div>
                  )}
                </div>

                {/* Stages Checklist */}
                <div className="space-y-1.5">
                  {job.stages.map((st) => {
                    const pillCls =
                      st.status === 'completed'
                        ? 'bg-emerald-500/20 text-emerald-300'
                        : st.status === 'running'
                          ? 'bg-amber-cinema/20 text-amber-cinema'
                          : st.status === 'skipped'
                            ? 'bg-elevated text-muted'
                            : st.status === 'failed'
                              ? 'bg-rose-500/20 text-rose-300'
                              : 'bg-console text-muted'
                    const pillLabel =
                      st.status === 'completed'
                        ? '完成'
                        : st.status === 'running'
                          ? '执行中'
                          : st.status === 'skipped'
                            ? '跳过'
                            : st.status === 'failed'
                              ? '失败'
                              : st.status === 'cancelled'
                                ? '取消'
                                : '等待'
                    return (
                      <div
                        key={st.key}
                        className={`flex items-center justify-between gap-2 rounded-lg border px-3 py-2 ${
                          st.status === 'running'
                            ? 'border-amber-cinema/50 bg-amber-cinema/5'
                            : 'border-hairline bg-canvas'
                        }`}
                      >
                        <div className="min-w-0">
                          <div className="font-medium text-ink">{st.label}</div>
                          {st.detail && (
                            <div className="truncate text-[11px] text-muted">{st.detail}</div>
                          )}
                        </div>
                        <div className="flex shrink-0 items-center gap-2">
                          {st.total_count > 0 && (
                            <span className="mono-num text-[11px] text-muted">
                              {st.done_count}/{st.total_count}
                            </span>
                          )}
                          <span className={`rounded px-2 py-0.5 text-[10px] font-medium ${pillCls}`}>
                            {pillLabel}
                          </span>
                        </div>
                      </div>
                    )
                  })}
                </div>

                {/* Summary Stats */}
                <div className="grid grid-cols-4 gap-2 text-center">
                  <div className="rounded border border-hairline bg-canvas py-2">
                    <div className="text-[10px] text-muted">采纳参考图</div>
                    <div className="mono-num font-semibold text-ink">
                      {job.summary.refs_adopted ?? 0}
                    </div>
                  </div>
                  <div className="rounded border border-hairline bg-canvas py-2">
                    <div className="text-[10px] text-muted">缺失清单</div>
                    <div className="mono-num font-semibold text-ink">
                      {job.summary.refs_missing ?? 0}
                    </div>
                  </div>
                  <div className="rounded border border-hairline bg-canvas py-2">
                    <div className="text-[10px] text-muted">生成关键帧</div>
                    <div className="mono-num font-semibold text-ink">
                      {job.summary.keyframes_generated ?? 0}
                    </div>
                  </div>
                  <div className="rounded border border-hairline bg-canvas py-2">
                    <div className="text-[10px] text-muted">渲染视频</div>
                    <div className="mono-num font-semibold text-ink">
                      {job.summary.videos_generated ?? 0}
                    </div>
                  </div>
                </div>

                {job.wishlist_path && (
                  <div className="rounded border border-blue-500/35 bg-blue-500/10 px-3 py-2 text-[11px] text-blue-200">
                    已自动导出缺失参考图清单至项目目录：<span className="mono-num">{job.wishlist_path}</span>
                  </div>
                )}

                {job.export_rel_path && (
                  <div className="flex flex-wrap items-center justify-between gap-2 rounded border border-emerald-500/35 bg-emerald-500/10 px-3 py-2 text-[11px] text-emerald-200">
                    <div className="min-w-0">
                      已合成完整 MV 成片：<span className="mono-num break-all">{job.export_rel_path}</span>
                    </div>
                    {onGoToStep && (
                      <button
                        type="button"
                        onClick={() => onGoToStep(5)}
                        className="shrink-0 rounded bg-emerald-500 px-2.5 py-1 text-[11px] font-semibold text-canvas hover:brightness-110"
                      >
                        前往第 5 步播放与下载成片
                      </button>
                    )}
                  </div>
                )}

                {/* Rolling Logs */}
                <div className="space-y-1">
                  <div className="text-[11px] font-medium text-muted">执行日志</div>
                  <div className="max-h-36 space-y-1 overflow-y-auto rounded border border-hairline bg-canvas p-2.5 text-[11px]">
                    {job.logs
                      .slice()
                      .reverse()
                      .map((lg, idx) => (
                        <div
                          key={`${lg.at}-${idx}`}
                          className={
                            lg.level === 'error'
                              ? 'text-rose-300'
                              : lg.level === 'warn'
                                ? 'text-amber-cinema'
                                : lg.level === 'success'
                                  ? 'text-emerald-300'
                                  : 'text-ink/85'
                          }
                        >
                          <span className="mono-num mr-1.5 text-[10px] text-muted">
                            {lg.at.slice(11, 19)}
                          </span>
                          <span>{lg.message}</span>
                        </div>
                      ))}
                  </div>
                </div>
              </>
            )
          )}
        </div>

        {/* Footer */}
        <div className="flex items-center justify-between gap-2 border-t border-hairline px-5 py-3">
          {!showMonitor ? (
            <>
              <div>
                {job && (
                  <button
                    type="button"
                    onClick={() => setViewMode('monitor')}
                    className="text-xs text-amber-cinema hover:underline"
                  >
                    查看最近任务监控 →
                  </button>
                )}
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={onClose}
                  className="rounded border border-hairline bg-canvas px-4 py-1.5 text-xs text-muted hover:text-ink"
                >
                  取消
                </button>
                <button
                  type="button"
                  disabled={!hasAudio || starting}
                  onClick={async () => {
                    await onStart({
                      stop_after_step: stopAfterStep,
                      refine_sections: refineSections,
                      use_ref_gallery: useRefGallery,
                      ref_match_threshold: threshold,
                      auto_export_missing_wishlist: autoWishlist,
                      video_quality_preset: videoPreset,
                      export_resolution: exportResolution,
                      overwrite_existing: overwriteExisting,
                    })
                    setViewMode('monitor')
                  }}
                  className="flex items-center gap-1.5 rounded bg-amber-cinema px-4 py-1.5 text-xs font-semibold text-canvas hover:brightness-110 disabled:opacity-45"
                >
                  {starting ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Play className="h-3.5 w-3.5 fill-current" />
                  )}
                  开始 AI 全自动执行
                </button>
              </div>
            </>
          ) : (
            <>
              <div>
                {!isRunning && (
                  <button
                    type="button"
                    onClick={() => setViewMode('config')}
                    className="flex items-center gap-1 rounded border border-hairline bg-canvas px-3 py-1.5 text-xs text-ink hover:border-amber-cinema"
                  >
                    <RotateCcw className="h-3.5 w-3.5" />
                    重新配置并续跑
                  </button>
                )}
              </div>
              <div className="flex items-center gap-2">
                {isRunning && (
                  <button
                    type="button"
                    disabled={cancelling}
                    onClick={async () => {
                      setCancelling(true)
                      await onCancel()
                    }}
                    className="flex items-center gap-1.5 rounded border border-rose-500/45 bg-rose-500/15 px-3 py-1.5 text-xs font-medium text-rose-200 hover:bg-rose-500/25 disabled:opacity-45"
                  >
                    {cancelling ? (
                      <Loader2 className="h-3 w-3 animate-spin" />
                    ) : (
                      <Square className="h-3 w-3" />
                    )}
                    {cancelling ? '正在停止...' : '停止任务'}
                  </button>
                )}
                <button
                  type="button"
                  onClick={onClose}
                  className="rounded bg-amber-cinema px-4 py-1.5 text-xs font-semibold text-canvas hover:brightness-110"
                >
                  {isRunning ? '后台运行（收起弹框）' : '完成'}
                </button>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  )
}
