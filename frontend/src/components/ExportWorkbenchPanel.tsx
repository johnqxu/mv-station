import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  AlertTriangle,
  ArrowLeft,
  Check,
  CheckCircle2,
  Copy,
  Download,
  FileText,
  Film,
  FolderOpen,
  Loader2,
  Play,
  RefreshCw,
  Square,
  Trash2,
} from 'lucide-react'
import { studioApi } from '../api/client'
import type {
  ExportJobState,
  ExportRecord,
  ExportResolutionPreset,
  ResolvedShot,
  StageLocks,
} from '../types/studio'

interface ExportWorkbenchPanelProps {
  projectSlug: string
  aspectRatio: string
  hasAudio: boolean
  hasLyrics: boolean
  shots: ResolvedShot[]
  stageLocks: StageLocks
  externalRefreshTrigger?: string | number | null
  onGoToStep: (step: 1 | 2 | 3 | 4 | 5) => void
}

function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 B'
  const units = ['B', 'KB', 'MB', 'GB']
  let val = bytes
  let idx = 0
  while (val >= 1024 && idx < units.length - 1) {
    val /= 1024
    idx += 1
  }
  return `${val >= 10 || idx === 0 ? val.toFixed(idx === 0 ? 0 : 1) : val.toFixed(2)} ${units[idx]}`
}

function formatDuration(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds < 0) return '0:00'
  const total = Math.round(seconds)
  const mins = Math.floor(total / 60)
  const secs = total % 60
  return `${mins}:${secs.toString().padStart(2, '0')}`
}

function formatTimestamp(iso: string): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  })
}

const RESOLUTION_OPTIONS: Array<{
  value: ExportResolutionPreset
  title: string
  hint: string
}> = [
  { value: '1080p', title: '1080P 高清', hint: '标准交付成片' },
  { value: '720p', title: '720P 快速', hint: '轻量快速合成' },
  { value: 'source', title: '原片分辨率', hint: '保持分镜原始像素' },
]

export function ExportWorkbenchPanel({
  projectSlug,
  aspectRatio,
  hasAudio,
  hasLyrics,
  shots,
  stageLocks,
  externalRefreshTrigger,
  onGoToStep,
}: ExportWorkbenchPanelProps) {
  const [exportsList, setExportsList] = useState<ExportRecord[]>([])
  const [job, setJob] = useState<ExportJobState | null>(null)
  const [loading, setLoading] = useState(true)
  const [starting, setStarting] = useState(false)
  const [cancelling, setCancelling] = useState(false)
  const [deletingFilename, setDeletingFilename] = useState<string | null>(null)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)

  const [resolution, setResolution] = useState<ExportResolutionPreset>('1080p')
  const [applyTransitions, setApplyTransitions] = useState(true)
  const [exportSrt, setExportSrt] = useState(true)
  const [allowRoughCut, setAllowRoughCut] = useState(false)

  const [selectedFilename, setSelectedFilename] = useState<string | null>(null)
  const [copiedPath, setCopiedPath] = useState<string | null>(null)

  const l3Count = useMemo(
    () => shots.filter((s) => s.media_level === 'L3').length,
    [shots],
  )
  const fallbackCount = useMemo(
    () => shots.filter((s) => s.media_level === 'L1' || s.media_level === 'L2').length,
    [shots],
  )
  const l0Count = useMemo(
    () => shots.filter((s) => s.media_level === 'L0').length,
    [shots],
  )
  const missingL3Count = shots.length - l3Count
  const isRunning = job?.status === 'running'

  const refreshExports = useCallback(
    async (preferFilename?: string | null) => {
      try {
        const res = await studioApi.listExports(projectSlug)
        setExportsList(res.exports)
        setJob(res.job)
        setSelectedFilename((prev) => {
          if (preferFilename && res.exports.some((e) => e.filename === preferFilename)) {
            return preferFilename
          }
          if (prev && res.exports.some((e) => e.filename === prev)) {
            return prev
          }
          return res.exports[0]?.filename ?? null
        })
      } catch (err) {
        setErrorMsg(err instanceof Error ? err.message : '加载成片导出列表失败')
      } finally {
        setLoading(false)
      }
    },
    [projectSlug],
  )

  useEffect(() => {
    setLoading(true)
    setErrorMsg(null)
    setSelectedFilename(null)
    void refreshExports()
  }, [projectSlug, refreshExports])

  useEffect(() => {
    if (externalRefreshTrigger == null) return
    void refreshExports()
  }, [externalRefreshTrigger, refreshExports])

  useEffect(() => {
    if (!isRunning) return
    let active = true
    const timer = window.setInterval(() => {
      void (async () => {
        try {
          const res = await studioApi.getExportStatus(projectSlug)
          if (!active) return
          setJob(res.job)
          setExportsList(res.exports)
          if (res.job?.status === 'completed' && res.job.record) {
            setSelectedFilename(res.job.record.filename)
          } else if (res.job?.status === 'failed' && res.job.error) {
            setErrorMsg(res.job.error)
          }
        } catch {
          // Transient polling error; next tick retries cleanly.
        }
      })()
    }, 1200)
    return () => {
      active = false
      window.clearInterval(timer)
    }
  }, [isRunning, projectSlug])

  const selectedRecord = useMemo(
    () => exportsList.find((item) => item.filename === selectedFilename) ?? exportsList[0] ?? null,
    [exportsList, selectedFilename],
  )

  const handleStartRender = async () => {
    setErrorMsg(null)
    setStarting(true)
    try {
      const res = await studioApi.startExport(projectSlug, {
        resolution,
        apply_transitions: applyTransitions,
        allow_rough_cut: allowRoughCut,
        export_srt: exportSrt,
      })
      setJob(res.job)
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : '启动成片导出失败')
    } finally {
      setStarting(false)
    }
  }

  const handleCancelRender = async () => {
    setCancelling(true)
    try {
      const res = await studioApi.cancelExport(projectSlug)
      if (res.job) setJob(res.job)
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : '取消导出失败')
    } finally {
      setCancelling(false)
    }
  }

  const handleDeleteRecord = async (filename: string) => {
    setDeletingFilename(filename)
    setErrorMsg(null)
    try {
      const res = await studioApi.deleteExport(projectSlug, filename)
      setExportsList(res.exports)
      setSelectedFilename((prev) => {
        if (prev && prev !== filename && res.exports.some((e) => e.filename === prev)) {
          return prev
        }
        return res.exports[0]?.filename ?? null
      })
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : '删除成片失败')
    } finally {
      setDeletingFilename(null)
    }
  }

  const handleCopyPath = async (absPath: string) => {
    try {
      await navigator.clipboard.writeText(absPath)
      setCopiedPath(absPath)
      window.setTimeout(() => {
        setCopiedPath((prev) => (prev === absPath ? null : prev))
      }, 2000)
    } catch {
      // Clipboard API may be unavailable on non-HTTPS localhost aliases.
    }
  }

  const previewUrl = selectedRecord
    ? `/api/projects/${encodeURIComponent(projectSlug)}/media/${selectedRecord.rel_path}`
    : null
  const srtFilename = selectedRecord?.srt_rel_path
    ? selectedRecord.srt_rel_path.split('/').pop() ?? null
    : null

  const needsRoughCutToggle = missingL3Count > 0 && !allowRoughCut
  const renderDisabled =
    starting || isRunning || shots.length === 0 || !hasAudio || needsRoughCutToggle

  return (
    <div className="flex h-full flex-col gap-3 overflow-y-auto pr-1 text-xs text-ink">
      {/* Header summary */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-hairline pb-2.5">
        <div className="flex items-center gap-2">
          <Film className="h-4 w-4 text-amber-cinema" />
          <h2 className="text-sm font-semibold text-ink">成片合成与交付工作台</h2>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => void refreshExports(selectedFilename)}
            disabled={loading}
            className="inline-flex items-center gap-1 rounded border border-hairline bg-console px-2 py-1 text-[11px] text-muted transition hover:border-ink/40 hover:text-ink disabled:opacity-50"
          >
            <RefreshCw className={`h-3 w-3 ${loading ? 'animate-spin' : ''}`} />
            刷新列表
          </button>
          <button
            type="button"
            onClick={() => onGoToStep(4)}
            className="inline-flex items-center gap-1 rounded border border-hairline bg-console px-2 py-1 text-[11px] text-muted transition hover:border-ink/40 hover:text-ink"
          >
            <ArrowLeft className="h-3 w-3" />
            返回第 4 步
          </button>
        </div>
      </div>

      {/* Readiness strip */}
      <div className="grid grid-cols-4 gap-2 rounded-lg border border-hairline bg-console p-2.5">
        <div>
          <div className="text-[11px] text-muted">全片分镜</div>
          <div className="mono-num mt-0.5 text-sm font-semibold text-ink">{shots.length} 镜</div>
        </div>
        <div>
          <div className="text-[11px] text-muted">L3 视频就绪</div>
          <div
            className={`mono-num mt-0.5 text-sm font-semibold ${
              missingL3Count === 0 && shots.length > 0 ? 'text-tier-l3' : 'text-amber-cinema'
            }`}
          >
            {l3Count}/{shots.length}
          </div>
        </div>
        <div>
          <div className="text-[11px] text-muted">画面比例</div>
          <div className="mono-num mt-0.5 text-sm font-semibold text-ink">{aspectRatio}</div>
        </div>
        <div>
          <div className="text-[11px] text-muted">母带音轨</div>
          <div
            className={`mt-0.5 text-xs font-medium ${
              hasAudio ? 'text-tier-l3' : 'text-rose-400'
            }`}
          >
            {hasAudio ? '已挂载' : '缺失音频'}
          </div>
        </div>
      </div>

      {/* Stage gates / readiness hints */}
      {!stageLocks.step4.locked && (
        <div className="flex items-start gap-2 rounded border border-amber-cinema/40 bg-amber-cinema/10 px-3 py-2 text-[11px] text-ink">
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-cinema" />
          <span>第 4 步尚未确认锁定，建议先锁定分镜视频再合成最终交付版本。</span>
        </div>
      )}

      {missingL3Count > 0 && (
        <div className="flex items-start justify-between gap-2 rounded border border-amber-cinema/40 bg-amber-cinema/10 px-3 py-2 text-[11px] text-ink">
          <div className="flex items-start gap-2">
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-cinema" />
            <span>
              尚有 <span className="mono-num font-semibold">{missingL3Count}</span> 镜未生成 L3 视频（
              <span className="mono-num">{fallbackCount}</span> 镜含 L2/L1，
              <span className="mono-num">{l0Count}</span> 镜为 L0 黑场）。
              {allowRoughCut
                ? '已启用兜底粗剪模式，缺失镜头将以静帧或黑场过渡填充。'
                : '请勾选下方“允许缺镜兜底粗剪”，或回到第 4 步补齐全部 L3 视频。'}
            </span>
          </div>
          <button
            type="button"
            onClick={() => onGoToStep(4)}
            className="shrink-0 rounded border border-amber-cinema/40 px-2 py-0.5 text-[11px] text-amber-cinema hover:bg-amber-cinema/10"
          >
            去补齐
          </button>
        </div>
      )}

      {errorMsg && (
        <div className="flex items-start justify-between gap-2 rounded border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-[11px] text-rose-200">
          <div className="flex items-start gap-2">
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-rose-400" />
            <span className="break-all">{errorMsg}</span>
          </div>
          <button
            type="button"
            onClick={() => setErrorMsg(null)}
            className="shrink-0 text-[11px] text-rose-300 hover:text-ink"
          >
            关闭
          </button>
        </div>
      )}

      {/* Render Controls Card */}
      <div className="space-y-3 rounded-lg border border-hairline bg-console p-3">
        <div className="space-y-1.5">
          <div className="text-[11px] font-medium text-muted">输出画质档位</div>
          <div className="grid grid-cols-3 gap-2">
            {RESOLUTION_OPTIONS.map((opt) => {
              const active = resolution === opt.value
              return (
                <button
                  key={opt.value}
                  type="button"
                  disabled={isRunning}
                  onClick={() => setResolution(opt.value)}
                  className={`rounded border px-2.5 py-2 text-left transition disabled:cursor-not-allowed disabled:opacity-60 ${
                    active
                      ? 'border-amber-cinema bg-amber-cinema/10 text-ink'
                      : 'border-hairline bg-canvas text-muted hover:border-ink/30 hover:text-ink'
                  }`}
                >
                  <div className="text-xs font-medium text-ink">{opt.title}</div>
                  <div className="mt-0.5 text-[10px] text-muted">{opt.hint}</div>
                </button>
              )
            })}
          </div>
        </div>

        <div className="space-y-2 border-t border-hairline/70 pt-2.5">
          <label className="flex cursor-pointer items-center justify-between gap-2">
            <div>
              <div className="text-xs text-ink">应用分镜转场合成</div>
              <div className="text-[10px] text-muted">
                保留淡入黑场、闪白、甩镜模糊、叠化并同步时间轴零漂移
              </div>
            </div>
            <input
              type="checkbox"
              checked={applyTransitions}
              disabled={isRunning}
              onChange={(e) => setApplyTransitions(e.target.checked)}
              className="h-4 w-4 accent-[#E5A03A]"
            />
          </label>

          <label className="flex cursor-pointer items-center justify-between gap-2">
            <div>
              <div className="text-xs text-ink">封装与导出 SRT 歌词字幕</div>
              <div className="text-[10px] text-muted">
                {hasLyrics
                  ? '同时生成独立 .srt 文件与 MP4 内嵌 mov_text 软字幕轨'
                  : '当前项目暂无歌词时间轴，勾选后仅当检测到歌词时写入字幕'}
              </div>
            </div>
            <input
              type="checkbox"
              checked={exportSrt}
              disabled={isRunning}
              onChange={(e) => setExportSrt(e.target.checked)}
              className="h-4 w-4 accent-[#E5A03A]"
            />
          </label>

          <label className="flex cursor-pointer items-center justify-between gap-2">
            <div>
              <div className="text-xs text-ink">允许缺镜以 L2/L1/黑场粗剪兜底</div>
              <div className="text-[10px] text-muted">
                未全部完成 L3 视频渲染时仍强制合成为完整时长样片
              </div>
            </div>
            <input
              type="checkbox"
              checked={allowRoughCut}
              disabled={isRunning}
              onChange={(e) => setAllowRoughCut(e.target.checked)}
              className="h-4 w-4 accent-[#E5A03A]"
            />
          </label>
        </div>

        {/* Render CTA / Cancel */}
        <div className="flex items-center gap-2 pt-1">
          <button
            type="button"
            disabled={renderDisabled}
            onClick={() => void handleStartRender()}
            className="flex flex-1 items-center justify-center gap-2 rounded bg-amber-cinema px-3 py-2 text-xs font-semibold text-canvas transition hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-45"
          >
            {starting || isRunning ? (
              <>
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                <span>{isRunning ? 'FFmpeg 正在合成完整 MV…' : '正在提交合成任务…'}</span>
              </>
            ) : (
              <>
                <Film className="h-3.5 w-3.5" />
                <span>一键合成完整成片 (MP4)</span>
              </>
            )}
          </button>

          {isRunning && (
            <button
              type="button"
              disabled={cancelling}
              onClick={() => void handleCancelRender()}
              className="inline-flex items-center gap-1 rounded border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs font-medium text-rose-200 transition hover:bg-rose-500/20 disabled:opacity-50"
            >
              <Square className="h-3 w-3" />
              取消
            </button>
          )}
        </div>

        {/* Live job progress */}
        {job && (isRunning || job.status === 'cancelled' || job.status === 'completed') && (
          <div className="space-y-1.5 rounded border border-hairline bg-canvas p-2.5">
            <div className="flex items-center justify-between gap-2 text-[11px]">
              <span className="flex items-center gap-1.5 text-ink">
                {job.status === 'running' && (
                  <Loader2 className="h-3 w-3 animate-spin text-amber-cinema" />
                )}
                {job.status === 'completed' && (
                  <CheckCircle2 className="h-3 w-3 text-tier-l3" />
                )}
                {job.status === 'cancelled' && (
                  <AlertTriangle className="h-3 w-3 text-muted" />
                )}
                <span>{job.stage}</span>
              </span>
              <span className="mono-num text-muted">
                {job.done_steps}/{job.total_steps} ({Math.round(job.progress_pct)}%)
              </span>
            </div>
            <div className="h-1.5 w-full overflow-hidden rounded-full bg-hairline">
              <div
                className={`h-full transition-all duration-300 ${
                  job.status === 'completed'
                    ? 'bg-tier-l3'
                    : job.status === 'cancelled'
                      ? 'bg-muted'
                      : 'bg-amber-cinema'
                }`}
                style={{ width: `${Math.min(100, Math.max(0, job.progress_pct))}%` }}
              />
            </div>
          </div>
        )}
      </div>

      {/* Preview & Download Card */}
      {selectedRecord ? (
        <div className="space-y-2.5 rounded-lg border border-hairline bg-console p-3">
          <div className="flex items-center justify-between gap-2">
            <div className="truncate font-medium text-ink" title={selectedRecord.filename}>
              成片预览 · <span className="mono-num">{selectedRecord.filename}</span>
            </div>
            {selectedRecord.fallback_count > 0 && (
              <span className="mono-num shrink-0 rounded border border-amber-cinema/40 bg-amber-cinema/10 px-1.5 py-0.5 text-[10px] text-amber-cinema">
                含 {selectedRecord.fallback_count} 镜粗剪兜底
              </span>
            )}
          </div>

          {previewUrl && (
            <div className="overflow-hidden rounded border border-hairline bg-black">
              <video
                key={previewUrl}
                src={previewUrl}
                controls
                preload="metadata"
                className="max-h-[300px] w-full object-contain"
              />
            </div>
          )}

          {/* Tech specs */}
          <div className="mono-num grid grid-cols-3 gap-2 rounded border border-hairline/80 bg-canvas px-2.5 py-2 text-[11px] text-muted">
            <div>
              分辨率: <span className="text-ink">{selectedRecord.width}×{selectedRecord.height}</span>
            </div>
            <div>
              时长 / 帧率:{' '}
              <span className="text-ink">
                {formatDuration(selectedRecord.duration_s)} · {selectedRecord.fps}fps
              </span>
            </div>
            <div>
              体积:{' '}
              <span className="text-ink">{formatBytes(selectedRecord.file_size_bytes)}</span>
            </div>
            <div>
              清晰度:{' '}
              <span className="text-ink">{selectedRecord.resolution}</span>
            </div>
            <div>
              L3 占比:{' '}
              <span className="text-ink">
                {selectedRecord.l3_count}/{selectedRecord.shot_count}
              </span>
            </div>
            <div>
              转场:{' '}
              <span className="text-ink">
                {selectedRecord.apply_transitions ? '转场同步' : '硬切直连'}
              </span>
            </div>
          </div>

          {/* Local filesystem path */}
          <div className="flex items-center justify-between gap-2 rounded border border-hairline bg-canvas px-2.5 py-1.5 text-[11px]">
            <div className="flex min-w-0 items-center gap-1.5 text-muted">
              <FolderOpen className="h-3.5 w-3.5 shrink-0 text-amber-cinema" />
              <span className="mono-num truncate text-ink" title={selectedRecord.abs_path}>
                {selectedRecord.abs_path}
              </span>
            </div>
            <button
              type="button"
              onClick={() => void handleCopyPath(selectedRecord.abs_path)}
              className="inline-flex shrink-0 items-center gap-1 rounded border border-hairline px-2 py-0.5 text-[10px] text-muted hover:border-ink/40 hover:text-ink"
            >
              {copiedPath === selectedRecord.abs_path ? (
                <>
                  <Check className="h-3 w-3 text-tier-l3" />
                  <span className="text-tier-l3">已复制</span>
                </>
              ) : (
                <>
                  <Copy className="h-3 w-3" />
                  <span>复制路径</span>
                </>
              )}
            </button>
          </div>

          {/* Download actions */}
          <div className="flex flex-wrap items-center gap-2">
            <a
              href={studioApi.getExportDownloadUrl(projectSlug, selectedRecord.filename)}
              download={selectedRecord.filename}
              className="inline-flex flex-1 items-center justify-center gap-1.5 rounded bg-tier-l3/90 px-3 py-2 text-xs font-semibold text-canvas transition hover:bg-tier-l3"
            >
              <Download className="h-3.5 w-3.5" />
              下载完整 MP4 成片
            </a>
            {srtFilename && (
              <a
                href={studioApi.getExportDownloadUrl(projectSlug, srtFilename)}
                download={srtFilename}
                className="inline-flex items-center justify-center gap-1.5 rounded border border-hairline bg-canvas px-3 py-2 text-xs font-medium text-ink transition hover:border-ink/40"
              >
                <FileText className="h-3.5 w-3.5 text-amber-cinema" />
                下载 SRT 字幕
              </a>
            )}
          </div>
        </div>
      ) : (
        <div className="rounded-lg border border-dashed border-hairline bg-console/60 p-4 text-center text-[11px] text-muted">
          {loading ? (
            <div className="flex items-center justify-center gap-2">
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
              <span>正在读取项目成片导出目录…</span>
            </div>
          ) : (
            <div className="space-y-1">
              <div className="font-medium text-ink">尚未生成完整 MV 成片</div>
              <div>
                点击上方“一键合成完整成片 (MP4)”，成品将保存在项目目录下的{' '}
                <code className="mono-num text-amber-cinema">
                  projects/{projectSlug}/exports/
                </code>{' '}
                目录，并支持在此直接播放与下载。
              </div>
            </div>
          )}
        </div>
      )}

      {/* History List */}
      <div className="space-y-2 rounded-lg border border-hairline bg-console p-3">
        <div className="flex items-center justify-between">
          <span className="text-xs font-medium text-ink">导出历史记录</span>
          <span className="mono-num text-[11px] text-muted">{exportsList.length} 个版本</span>
        </div>

        {exportsList.length === 0 ? (
          <div className="py-2 text-center text-[11px] text-muted">暂无历史导出文件</div>
        ) : (
          <div className="space-y-1.5">
            {exportsList.map((item) => {
              const isSelected = selectedRecord?.filename === item.filename
              const isDeleting = deletingFilename === item.filename
              return (
                <div
                  key={item.export_id || item.filename}
                  className={`flex items-center justify-between gap-2 rounded border px-2.5 py-2 transition ${
                    isSelected
                      ? 'border-amber-cinema/70 bg-amber-cinema/5'
                      : 'border-hairline bg-canvas hover:border-ink/30'
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => setSelectedFilename(item.filename)}
                    className="min-w-0 flex-1 text-left"
                  >
                    <div className="flex items-center gap-1.5">
                      <Play
                        className={`h-3 w-3 shrink-0 ${
                          isSelected ? 'text-amber-cinema' : 'text-muted'
                        }`}
                      />
                      <span className="mono-num truncate text-[11px] font-medium text-ink">
                        {item.filename}
                      </span>
                    </div>
                    <div className="mono-num mt-0.5 flex flex-wrap items-center gap-x-2 text-[10px] text-muted">
                      <span>{item.resolution}</span>
                      <span>{formatDuration(item.duration_s)}</span>
                      <span>{formatBytes(item.file_size_bytes)}</span>
                      <span>{formatTimestamp(item.created_at)}</span>
                    </div>
                  </button>

                  <div className="flex shrink-0 items-center gap-1">
                    <a
                      href={studioApi.getExportDownloadUrl(projectSlug, item.filename)}
                      download={item.filename}
                      title="下载 MP4"
                      className="rounded border border-hairline p-1.5 text-muted hover:border-ink/40 hover:text-ink"
                    >
                      <Download className="h-3 w-3" />
                    </a>
                    <button
                      type="button"
                      disabled={isDeleting}
                      onClick={() => void handleDeleteRecord(item.filename)}
                      title="删除导出文件"
                      className="rounded border border-hairline p-1.5 text-muted hover:border-rose-500/50 hover:text-rose-300 disabled:opacity-50"
                    >
                      {isDeleting ? (
                        <Loader2 className="h-3 w-3 animate-spin" />
                      ) : (
                        <Trash2 className="h-3 w-3" />
                      )}
                    </button>
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </div>
    </div>
  )
}
