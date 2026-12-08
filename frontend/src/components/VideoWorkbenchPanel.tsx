import { useEffect, useMemo, useState } from 'react'
import {
  AlertTriangle,
  ArrowRight,
  Check,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Film,
  Layers,
  Loader2,
  MessageSquareMore,
  Play,
  RefreshCw,
  Save,
  Sparkles,
  Square,
  Trash2,
  Video,
} from 'lucide-react'
import type {
  KeyframeItem,
  PipelineStep,
  ResolvedShot,
  StoryboardDocument,
  TransitionType,
  VideoJobState,
  VideoQualityPreset,
} from '../types/studio'
import {
  CAMERA_MOVE_LABELS,
  SHOT_SIZE_LABELS,
  TRANSITION_LABELS,
  formatSectionLabel,
  formatTimecode,
  formatVideoStrategyBadge,
} from '../utils/labels'

interface VideoWorkbenchPanelProps {
  projectSlug: string
  aspectRatio: '16:9' | '9:16'
  storyboard: StoryboardDocument | null
  shots: ResolvedShot[]
  selectedShot: ResolvedShot | null
  videoJobs: VideoJobState[]
  busyAction: string | null
  onSeek: (time: number) => void
  onSelectShotId: (shotId: string) => void
  onGoToStep: (step: PipelineStep) => void
  onPreviewShotInPlayer: (shot: ResolvedShot) => void
  onGenerateShotVideo: (
    shotId: string,
    payload: {
      prompt?: string
      quality_preset?: VideoQualityPreset
      require_confirmed_keyframes?: boolean
    },
  ) => Promise<void>
  onBatchGenerateVideos: (payload: {
    shot_ids?: string[]
    quality_preset?: VideoQualityPreset
    overwrite?: boolean
    require_confirmed_keyframes?: boolean
  }) => Promise<void>
  onCancelVideoJob: (jobId: string) => Promise<void>
  onUpdateShotVideo: (
    shotId: string,
    payload: {
      prompt?: string
      quality_preset?: VideoQualityPreset
      selected_aligned_mp4?: string
      transition_in?: TransitionType
      transition_out?: TransitionType
      transition_duration_s?: number
    },
  ) => Promise<void>
  onDeleteShotVideo: (shotId: string) => Promise<void>
  onSelectKeyframeImage: (
    shotId: string,
    kfId: string,
    selectedKeyframe: string | null,
    confirm: boolean,
  ) => Promise<void>
  onOpenVideoPromptCoCreate: (shotId: string) => void
}

const QUALITY_OPTIONS: {
  id: VideoQualityPreset
  label: string
  hint: string
}[] = [
  { id: 'turbo_preview', label: '快速预览', hint: 'Turbo 4步 · 约1-2分钟' },
  { id: 'standard', label: '标准成片', hint: 'Turbo 6步 · 较高画质' },
  { id: 'cinema', label: '电影精修', hint: '18步全精 · 最慢/高清' },
]

function toMediaUrl(slug: string, relPath: string | null | undefined): string | null {
  if (!relPath) return null
  return `/api/projects/${slug}/media/${relPath.replace(/^\/+/, '')}`
}

const KF_ROLE_ORDER: Record<KeyframeItem['role'], number> = {
  first_frame: 0,
  mid_frame: 1,
  last_frame: 2,
}

function getOrderedShotKeyframes(shot: ResolvedShot): KeyframeItem[] {
  return [...(shot.keyframes || [])]
    .map((kf, idx) => ({ kf, idx }))
    .sort((a, b) => (KF_ROLE_ORDER[a.kf.role] ?? 1) - (KF_ROLE_ORDER[b.kf.role] ?? 1) || a.idx - b.idx)
    .map((x) => x.kf)
}

function mergeKeyframeHistoryOptions(shot: ResolvedShot, kf: KeyframeItem | null): string[] {
  const seen = new Set<string>()
  const out: string[] = []
  const add = (rel: string | null | undefined) => {
    const clean = (rel || '').trim().replace(/^\/+/, '')
    if (clean && !seen.has(clean)) {
      seen.add(clean)
      out.push(clean)
    }
  }
  if (kf) {
    for (const r of kf.generated_candidates ?? []) add(r)
    add(kf.selected_keyframe)
  }
  for (const r of shot.history_keyframe_images ?? []) add(r)
  return out
}

function shotVideoReadiness(shot: ResolvedShot): {
  mode: 't2v' | 'i2v' | 'fl2v'
  hasImages: boolean
  allConfirmed: boolean
  ready: boolean
  missingReason: string | null
  unconfirmedFrames: KeyframeItem[]
} {
  const videoMode = shot.keyframe_strategy.video_mode
  const ordered = getOrderedShotKeyframes(shot)
  if (videoMode === 't2v') {
    return {
      mode: 't2v',
      hasImages: true,
      allConfirmed: true,
      ready: true,
      missingReason: null,
      unconfirmedFrames: [],
    }
  }

  // Fallback for convention drop-in files when keyframes array is empty
  if (ordered.length === 0) {
    const readyKfCount = shot.preview_keyframe_urls.length
    if (videoMode === 'fl2v') {
      const ok = readyKfCount >= 2
      return {
        mode: 'fl2v',
        hasImages: ok,
        allConfirmed: ok,
        ready: ok,
        missingReason: ok
          ? null
          : `当前为首尾双帧（FL2V）模式，需在第 3 步先生成 2 张关键帧图片（当前已就绪 ${readyKfCount} 张）。`,
        unconfirmedFrames: [],
      }
    }
    const ok = readyKfCount >= 1
    return {
      mode: 'i2v',
      hasImages: ok,
      allConfirmed: ok,
      ready: ok,
      missingReason: ok ? null : '当前为单图驱动（I2V）模式，需在第 3 步先生成至少 1 张关键帧图片。',
      unconfirmedFrames: [],
    }
  }

  const required =
    videoMode === 'fl2v'
      ? ordered.length >= 2
        ? [ordered[0], ordered[ordered.length - 1]]
        : []
      : ordered.slice(0, 1)

  const withImages = required.filter((k) => Boolean(k.selected_keyframe))
  if ((videoMode === 'fl2v' && withImages.length < 2) || (videoMode === 'i2v' && withImages.length < 1)) {
    return {
      mode: videoMode,
      hasImages: false,
      allConfirmed: false,
      ready: false,
      missingReason:
        videoMode === 'fl2v'
          ? `当前为首尾双帧（FL2V）模式，需在第 3 步先生成并确认首帧与尾帧图片（当前已生成 ${withImages.length}/2 张）。`
          : '当前为单图驱动（I2V）模式，需在第 3 步先生成并确认至少 1 张关键帧图片。',
      unconfirmedFrames: [],
    }
  }

  const unconfirmed = required.filter((k) => !Boolean(k.image_confirmed))
  return {
    mode: videoMode,
    hasImages: true,
    allConfirmed: unconfirmed.length === 0,
    ready: true,
    missingReason: null,
    unconfirmedFrames: unconfirmed,
  }
}

function buildPreviewPromptHint(shot: ResolvedShot): string {
  const cam = CAMERA_MOVE_LABELS[shot.camera_move] || shot.camera_move
  const size = SHOT_SIZE_LABELS[shot.shot_size] || shot.shot_size
  const dur = Math.max(0.5, shot.end_s - shot.start_s).toFixed(1)
  return `${shot.visual_desc}；${size}，${cam}，${dur}秒自然电影动效（留空提交将按首尾帧描述自动组装提示词）`
}

export function VideoWorkbenchPanel({
  projectSlug,
  aspectRatio,
  storyboard,
  shots,
  selectedShot,
  videoJobs,
  busyAction,
  onSeek,
  onSelectShotId,
  onGoToStep,
  onPreviewShotInPlayer,
  onGenerateShotVideo,
  onBatchGenerateVideos,
  onCancelVideoJob,
  onUpdateShotVideo,
  onDeleteShotVideo,
  onSelectKeyframeImage,
  onOpenVideoPromptCoCreate,
}: VideoWorkbenchPanelProps) {
  const [batchPreset, setBatchPreset] = useState<VideoQualityPreset>('turbo_preview')
  const [batchOverwrite, setBatchOverwrite] = useState(false)
  const [draftPrompt, setDraftPrompt] = useState('')
  const [draftPreset, setDraftPreset] = useState<VideoQualityPreset>('turbo_preview')
  const [draftTransIn, setDraftTransIn] = useState<TransitionType>('cut')
  const [draftTransOut, setDraftTransOut] = useState<TransitionType>('cut')
  const [draftTransDur, setDraftTransDur] = useState(0.4)
  const [promptDirty, setPromptDirty] = useState(false)
  const [pickerOpenForKf, setPickerOpenForKf] = useState<'first' | 'last' | null>(null)

  useEffect(() => {
    if (!selectedShot) return
    setDraftPrompt(selectedShot.video.prompt || '')
    const p = selectedShot.video.quality_preset
    setDraftPreset(p === 'standard' || p === 'cinema' ? p : 'turbo_preview')
    setDraftTransIn(selectedShot.transition_in.type)
    setDraftTransOut(selectedShot.transition_out.type)
    setDraftTransDur(selectedShot.transition_in.duration_s || selectedShot.transition_out.duration_s || 0.4)
    setPromptDirty(false)
    setPickerOpenForKf(null)
  }, [selectedShot?.id, selectedShot?.video.prompt, selectedShot?.video.quality_preset, selectedShot?.transition_in.type, selectedShot?.transition_out.type])

  const stats = useMemo(() => {
    let l3Count = 0
    let readyKeyframes = 0
    let pendingReady = 0
    for (const s of shots) {
      if (s.media_level === 'L3') l3Count += 1
      const r = shotVideoReadiness(s)
      if (r.ready && r.allConfirmed) {
        readyKeyframes += 1
        if (s.media_level !== 'L3') pendingReady += 1
      }
    }
    const activeJobs = videoJobs.filter((j) => j.status === 'queued' || j.status === 'running')
    return { l3Count, readyKeyframes, pendingReady, activeJobs }
  }, [shots, videoJobs])

  const selectedIndex = useMemo(
    () => (selectedShot ? shots.findIndex((s) => s.id === selectedShot.id) : -1),
    [shots, selectedShot],
  )

  const selectedJob = useMemo(() => {
    if (!selectedShot) return null
    return (
      videoJobs.find(
        (j) => j.shot_id === selectedShot.id && (j.status === 'running' || j.status === 'queued'),
      ) ||
      videoJobs.find((j) => j.shot_id === selectedShot.id) ||
      null
    )
  }, [videoJobs, selectedShot])

  if (!storyboard || shots.length === 0) {
    return (
      <div className="flex h-full flex-col items-center justify-center border-l border-hairline bg-console p-6 text-center text-xs text-muted">
        <Film className="mb-3 h-8 w-8 text-amber-cinema/70" />
        <p className="font-medium text-ink">尚未生成分镜</p>
        <p className="mt-1">请先完成第 2 步文字分镜与第 3 步关键帧生图，再回来生成本片视频。</p>
      </div>
    )
  }

  const jumpShot = (delta: number) => {
    if (shots.length === 0) return
    const nextIdx = Math.max(0, Math.min(shots.length - 1, selectedIndex + delta))
    const target = shots[nextIdx]
    if (target) {
      onSelectShotId(target.id)
      onSeek(target.start_s)
    }
  }

  const readiness = selectedShot ? shotVideoReadiness(selectedShot) : null
  const shotDuration = selectedShot ? Math.max(0.1, selectedShot.end_s - selectedShot.start_s) : 0
  const isSelectedJobActive = Boolean(
    selectedJob && (selectedJob.status === 'queued' || selectedJob.status === 'running'),
  )
  const batchTargetCount = batchOverwrite ? stats.readyKeyframes : stats.pendingReady

  const modeTitle =
    readiness?.mode === 'fl2v'
      ? '首尾双帧过渡 (FL2V)'
      : readiness?.mode === 't2v'
        ? '纯文生视频 (T2V)'
        : '单图驱动动态 (I2V)'

  const orderedShotKfs = selectedShot ? getOrderedShotKeyframes(selectedShot) : []
  const firstKfItem = orderedShotKfs.length >= 1 ? orderedShotKfs[0] : null
  const lastKfItem =
    readiness?.mode === 'fl2v' && orderedShotKfs.length >= 2
      ? orderedShotKfs[orderedShotKfs.length - 1]
      : null

  const firstFrameUrl =
    (firstKfItem ? toMediaUrl(projectSlug, firstKfItem.selected_keyframe) : null) ||
    (selectedShot && selectedShot.preview_keyframe_urls.length >= 1
      ? selectedShot.preview_keyframe_urls[0]
      : null)
  const lastFrameUrl =
    readiness?.mode === 'fl2v'
      ? (lastKfItem ? toMediaUrl(projectSlug, lastKfItem.selected_keyframe) : null) ||
        (selectedShot && selectedShot.preview_keyframe_urls.length >= 2
          ? selectedShot.preview_keyframe_urls[selectedShot.preview_keyframe_urls.length - 1]
          : null)
      : null

  const firstHistoryOptions = selectedShot ? mergeKeyframeHistoryOptions(selectedShot, firstKfItem) : []
  const lastHistoryOptions = selectedShot ? mergeKeyframeHistoryOptions(selectedShot, lastKfItem) : []

  return (
    <div className="flex h-full flex-col overflow-y-auto border-l border-hairline bg-console p-3.5 text-xs">
      {/* Header & Readiness Stats */}
      <div className="space-y-2 border-b border-hairline pb-3">
        <div className="flex items-start justify-between gap-2">
          <div>
            <h2 className="flex items-center gap-1.5 text-sm font-semibold text-ink">
              <Video className="h-4 w-4 text-amber-cinema" />
              4. 分镜视频生成与转场台
            </h2>
            <p className="mt-0.5 text-[11px] leading-relaxed text-muted">
              用第 3 步已定稿关键帧驱动 MiniMax H3 生成分镜视频，自动对齐节拍时长并推送至左侧导演台同步预览。
            </p>
          </div>
          {stats.l3Count > 0 && (
            <button
              type="button"
              onClick={() => onGoToStep(5)}
              className="flex shrink-0 items-center gap-1 rounded border border-emerald-500/40 bg-emerald-500/15 px-2 py-1 text-[11px] font-medium text-emerald-300 hover:bg-emerald-500/25"
            >
              下一步导出
              <ArrowRight className="h-3 w-3" />
            </button>
          )}
        </div>

        <div className="grid grid-cols-3 gap-1.5 text-center">
          <div className="rounded border border-emerald-500/30 bg-emerald-500/10 px-2 py-1.5">
            <div className="text-[10px] text-emerald-300">已生成视频 (L3)</div>
            <div className="mono-num text-sm font-semibold text-ink">
              {stats.l3Count}/{shots.length}
            </div>
          </div>
          <div className="rounded border border-violet-500/30 bg-violet-500/10 px-2 py-1.5">
            <div className="text-[10px] text-violet-300">关键帧已就绪</div>
            <div className="mono-num text-sm font-semibold text-ink">
              {stats.readyKeyframes}/{shots.length}
            </div>
          </div>
          <div className="rounded border border-amber-cinema/30 bg-amber-cinema/10 px-2 py-1.5">
            <div className="text-[10px] text-amber-cinema">队列渲染中</div>
            <div className="mono-num text-sm font-semibold text-ink">{stats.activeJobs.length}</div>
          </div>
        </div>

        {/* Batch Trigger Box */}
        <div className="space-y-2 rounded border border-hairline bg-canvas p-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-[11px] font-medium text-ink">批量串行排队渲染（单卡稳定调度）</span>
            <label className="flex cursor-pointer items-center gap-1 text-[11px] text-muted">
              <input
                type="checkbox"
                checked={batchOverwrite}
                onChange={(e) => setBatchOverwrite(e.target.checked)}
                className="accent-amber-cinema"
              />
              覆盖已有视频
            </label>
          </div>
          <div className="flex items-center gap-2">
            <select
              value={batchPreset}
              onChange={(e) => setBatchPreset(e.target.value as VideoQualityPreset)}
              className="h-8 rounded border border-hairline bg-console px-2 text-[11px] text-ink focus:border-amber-cinema focus:outline-none"
            >
              {QUALITY_OPTIONS.map((q) => (
                <option key={q.id} value={q.id}>
                  {q.label}
                </option>
              ))}
            </select>
            <button
              type="button"
              disabled={busyAction !== null || batchTargetCount === 0}
              onClick={() =>
                onBatchGenerateVideos({
                  quality_preset: batchPreset,
                  overwrite: batchOverwrite,
                  require_confirmed_keyframes: true,
                })
              }
              className="flex h-8 flex-1 items-center justify-center gap-1.5 rounded bg-amber-cinema px-2.5 text-[11px] font-semibold text-canvas transition hover:brightness-110 disabled:opacity-45"
            >
              {busyAction === 'video_batch' ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Sparkles className="h-3.5 w-3.5" />
              )}
              {batchTargetCount > 0
                ? `批量生成就绪镜头 (${batchTargetCount} 镜)`
                : '暂无可排队的新镜头'}
            </button>
          </div>
        </div>
      </div>

      {/* Shot Navigator */}
      <div className="mt-3 flex items-center gap-1.5">
        <button
          type="button"
          onClick={() => jumpShot(-1)}
          disabled={selectedIndex <= 0}
          className="flex h-8 w-8 shrink-0 items-center justify-center rounded border border-hairline bg-canvas text-ink hover:border-amber-cinema disabled:opacity-35"
          title="上一镜头"
        >
          <ChevronLeft className="h-4 w-4" />
        </button>

        <select
          aria-label="选择视频镜头"
          value={selectedShot?.id ?? ''}
          onChange={(e) => {
            const target = shots.find((s) => s.id === e.target.value)
            if (target) {
              onSelectShotId(target.id)
              onSeek(target.start_s)
            }
          }}
          className="h-8 min-w-0 flex-1 rounded border border-hairline bg-canvas px-2 text-xs text-ink focus:border-amber-cinema focus:outline-none"
        >
          {shots.map((s) => {
            const r = shotVideoReadiness(s)
            const activeJob = videoJobs.find(
              (j) => j.shot_id === s.id && (j.status === 'running' || j.status === 'queued'),
            )
            const statusTag =
              activeJob?.status === 'running'
                ? '⏳渲染中'
                : activeJob?.status === 'queued'
                  ? '⌛排队中'
                  : s.media_level === 'L3'
                    ? '✓已出片'
                    : r.ready && r.allConfirmed
                      ? '可生成'
                      : r.hasImages
                        ? '待确认关键帧'
                        : '缺关键帧'
            return (
              <option key={s.id} value={s.id}>
                #{String(s.index).padStart(2, '0')} · {formatSectionLabel(s.section_id)} ·{' '}
                {(s.end_s - s.start_s).toFixed(1)}s · {statusTag}
              </option>
            )
          })}
        </select>

        <button
          type="button"
          onClick={() => jumpShot(1)}
          disabled={selectedIndex < 0 || selectedIndex >= shots.length - 1}
          className="flex h-8 w-8 shrink-0 items-center justify-center rounded border border-hairline bg-canvas text-ink hover:border-amber-cinema disabled:opacity-35"
          title="下一镜头"
        >
          <ChevronRight className="h-4 w-4" />
        </button>
      </div>

      {/* Selected Shot Workspace */}
      {selectedShot && readiness && (
        <div className="mt-3 space-y-3">
          {/* Shot Summary & Bound Keyframe Anchor */}
          <div className="space-y-2 rounded border border-hairline bg-canvas p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="mono-num font-semibold text-amber-cinema">
                  #{String(selectedShot.index).padStart(2, '0')}
                </span>
                <span className="rounded bg-elevated px-1.5 py-0.5 text-[10px] text-ink">
                  {formatSectionLabel(selectedShot.section_id)}
                </span>
                <span className="mono-num text-[11px] text-muted">
                  {formatTimecode(selectedShot.start_s)} – {formatTimecode(selectedShot.end_s)} ({shotDuration.toFixed(1)}s)
                </span>
              </div>
              <span className="rounded border border-violet-500/35 bg-violet-500/15 px-1.5 py-0.5 text-[10px] font-medium text-violet-200">
                {formatVideoStrategyBadge(
                  selectedShot.keyframe_strategy.count,
                  selectedShot.keyframe_strategy.video_mode,
                )}
              </span>
            </div>

            {selectedShot.lyric && (
              <p className="text-[11px] italic text-amber-cinema/90">「{selectedShot.lyric}」</p>
            )}
            <p className="leading-relaxed text-ink/90">{selectedShot.visual_desc}</p>

            {/* Keyframe Binding Preview */}
            <div className="space-y-1.5 border-t border-hairline/70 pt-2">
              <div className="flex items-center justify-between text-[11px]">
                <span className="font-medium text-muted">驱动方式：{modeTitle}</span>
                <button
                  type="button"
                  onClick={() => onGoToStep(3)}
                  className="text-amber-cinema hover:underline"
                >
                  去第 3 步修改关键帧 →
                </button>
              </div>

              {readiness.ready ? (
                readiness.mode === 't2v' ? (
                  <div className="rounded border border-dashed border-hairline bg-console/60 px-2.5 py-2 text-[11px] text-muted">
                    空镜/纯动态段落（T2V）：无需图片输入，直接由 MiniMax H3 文本生成动态镜头。
                  </div>
                ) : (
                  <div className="space-y-2.5">
                    {!readiness.allConfirmed && readiness.unconfirmedFrames.length > 0 && (
                      <div className="space-y-1.5 rounded border border-amber-cinema/50 bg-amber-cinema/10 p-2.5 text-[11px] text-amber-200">
                        <div className="flex items-start gap-1.5">
                          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-cinema" />
                          <span>
                            还有 {readiness.unconfirmedFrames.length} 张关键帧尚未确认锁定。请先核对下方首/尾帧或更换历史图后确认，避免误用旧图生视频。
                          </span>
                        </div>
                        <button
                          type="button"
                          disabled={busyAction !== null}
                          onClick={async () => {
                            for (const kf of readiness.unconfirmedFrames) {
                              await onSelectKeyframeImage(
                                selectedShot.id,
                                kf.id,
                                kf.selected_keyframe,
                                true,
                              )
                            }
                          }}
                          className="flex w-full items-center justify-center gap-1 rounded bg-amber-cinema py-1 text-[11px] font-semibold text-canvas hover:brightness-110 disabled:opacity-45"
                        >
                          <Check className="h-3.5 w-3.5" />
                          确认锁定当前展示的{readiness.unconfirmedFrames.length === 2 ? '首/尾帧' : '关键帧'}图片
                        </button>
                      </div>
                    )}

                    <div className={`grid gap-2 ${readiness.mode === 'fl2v' ? 'grid-cols-2' : 'grid-cols-1'}`}>
                      {firstFrameUrl && (
                        <div className="space-y-1">
                          <div className="flex items-center justify-between gap-1 text-[10px]">
                            <span className="text-muted">
                              {readiness.mode === 'fl2v' ? '首帧（起始）' : '首帧参考'}
                            </span>
                            {firstKfItem && (
                              <span
                                className={`rounded px-1 py-0.5 ${
                                  firstKfItem.image_confirmed
                                    ? 'bg-emerald-500/20 text-emerald-300'
                                    : 'bg-amber-cinema/20 text-amber-cinema'
                                }`}
                              >
                                {firstKfItem.image_confirmed ? '✓ 已确认' : '⚠ 未确认'}
                              </span>
                            )}
                          </div>
                          <div
                            className={`aspect-video overflow-hidden rounded border bg-black/50 ${
                              !firstKfItem || firstKfItem.image_confirmed
                                ? 'border-emerald-500/45'
                                : 'border-amber-cinema/60'
                            }`}
                          >
                            <img src={firstFrameUrl} alt="首帧" className="h-full w-full object-cover" />
                          </div>
                          {firstKfItem && (
                            <div className="flex items-center justify-between gap-1">
                              <span className="mono-num truncate text-[9px] text-muted" title={firstKfItem.selected_keyframe || ''}>
                                {firstKfItem.selected_keyframe?.split('/').pop()}
                              </span>
                              <div className="flex shrink-0 items-center gap-1">
                                {!firstKfItem.image_confirmed && (
                                  <button
                                    type="button"
                                    disabled={busyAction !== null}
                                    onClick={() =>
                                      onSelectKeyframeImage(
                                        selectedShot.id,
                                        firstKfItem.id,
                                        firstKfItem.selected_keyframe,
                                        true,
                                      )
                                    }
                                    className="rounded bg-emerald-500/20 px-1.5 py-0.5 text-[10px] font-medium text-emerald-300 hover:bg-emerald-500/30"
                                  >
                                    确认
                                  </button>
                                )}
                                {firstHistoryOptions.length > 0 && (
                                  <button
                                    type="button"
                                    onClick={() =>
                                      setPickerOpenForKf((prev) => (prev === 'first' ? null : 'first'))
                                    }
                                    className="rounded border border-hairline bg-console px-1.5 py-0.5 text-[10px] text-amber-cinema hover:border-amber-cinema"
                                  >
                                    换历史图({firstHistoryOptions.length})
                                  </button>
                                )}
                              </div>
                            </div>
                          )}
                        </div>
                      )}
                      {lastFrameUrl && (
                        <div className="space-y-1">
                          <div className="flex items-center justify-between gap-1 text-[10px]">
                            <span className="text-muted">尾帧（终点）</span>
                            {lastKfItem && (
                              <span
                                className={`rounded px-1 py-0.5 ${
                                  lastKfItem.image_confirmed
                                    ? 'bg-emerald-500/20 text-emerald-300'
                                    : 'bg-amber-cinema/20 text-amber-cinema'
                                }`}
                              >
                                {lastKfItem.image_confirmed ? '✓ 已确认' : '⚠ 未确认'}
                              </span>
                            )}
                          </div>
                          <div
                            className={`aspect-video overflow-hidden rounded border bg-black/50 ${
                              !lastKfItem || lastKfItem.image_confirmed
                                ? 'border-emerald-500/45'
                                : 'border-amber-cinema/60'
                            }`}
                          >
                            <img src={lastFrameUrl} alt="尾帧" className="h-full w-full object-cover" />
                          </div>
                          {lastKfItem && (
                            <div className="flex items-center justify-between gap-1">
                              <span className="mono-num truncate text-[9px] text-muted" title={lastKfItem.selected_keyframe || ''}>
                                {lastKfItem.selected_keyframe?.split('/').pop()}
                              </span>
                              <div className="flex shrink-0 items-center gap-1">
                                {!lastKfItem.image_confirmed && (
                                  <button
                                    type="button"
                                    disabled={busyAction !== null}
                                    onClick={() =>
                                      onSelectKeyframeImage(
                                        selectedShot.id,
                                        lastKfItem.id,
                                        lastKfItem.selected_keyframe,
                                        true,
                                      )
                                    }
                                    className="rounded bg-emerald-500/20 px-1.5 py-0.5 text-[10px] font-medium text-emerald-300 hover:bg-emerald-500/30"
                                  >
                                    确认
                                  </button>
                                )}
                                {lastHistoryOptions.length > 0 && (
                                  <button
                                    type="button"
                                    onClick={() =>
                                      setPickerOpenForKf((prev) => (prev === 'last' ? null : 'last'))
                                    }
                                    className="rounded border border-hairline bg-console px-1.5 py-0.5 text-[10px] text-amber-cinema hover:border-amber-cinema"
                                  >
                                    换历史图({lastHistoryOptions.length})
                                  </button>
                                )}
                              </div>
                            </div>
                          )}
                        </div>
                      )}
                    </div>

                    {pickerOpenForKf && (() => {
                      const targetKf = pickerOpenForKf === 'first' ? firstKfItem : lastKfItem
                      const options = pickerOpenForKf === 'first' ? firstHistoryOptions : lastHistoryOptions
                      if (!targetKf || !options.length) return null
                      return (
                        <div className="space-y-1.5 rounded border border-amber-cinema/45 bg-console p-2">
                          <div className="flex items-center justify-between text-[10px]">
                            <span className="font-medium text-amber-cinema">
                              挑选并锁定「{pickerOpenForKf === 'first' ? '首帧' : '尾帧'}」历史图片（共 {options.length} 张）
                            </span>
                            <button
                              type="button"
                              onClick={() => setPickerOpenForKf(null)}
                              className="text-muted hover:text-ink"
                            >
                              收起
                            </button>
                          </div>
                          <div className="flex flex-wrap gap-1.5">
                            {options.map((relPath, idx) => {
                              const url = toMediaUrl(projectSlug, relPath)
                              if (!url) return null
                              const isCurrent =
                                relPath === targetKf.selected_keyframe && Boolean(targetKf.image_confirmed)
                              const fname = relPath.split('/').pop() || relPath
                              return (
                                <button
                                  key={`pick-${pickerOpenForKf}-${relPath}`}
                                  type="button"
                                  disabled={busyAction !== null}
                                  onClick={async () => {
                                    await onSelectKeyframeImage(selectedShot.id, targetKf.id, relPath, true)
                                    setPickerOpenForKf(null)
                                  }}
                                  title={`选择并锁定：${fname}`}
                                  className={`relative h-12 w-20 overflow-hidden rounded border transition ${
                                    isCurrent
                                      ? 'border-emerald-400 ring-1 ring-emerald-400/60'
                                      : 'border-hairline opacity-80 hover:border-amber-cinema hover:opacity-100'
                                  }`}
                                >
                                  <img src={url} alt={fname} className="h-full w-full object-cover" />
                                  <span className="mono-num absolute left-0.5 top-0.5 rounded bg-black/75 px-1 text-[9px] text-ink">
                                    #{idx + 1}
                                  </span>
                                  {isCurrent && (
                                    <span className="absolute bottom-0.5 right-0.5 rounded bg-emerald-500 px-1 text-[9px] font-semibold text-canvas">
                                      已锁
                                    </span>
                                  )}
                                </button>
                              )
                            })}
                          </div>
                        </div>
                      )
                    })()}
                  </div>
                )
              ) : (
                <div className="space-y-2 rounded border border-amber-500/40 bg-amber-500/10 p-2.5 text-[11px] text-amber-200">
                  <div className="flex items-start gap-1.5">
                    <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-400" />
                    <span>{readiness.missingReason}</span>
                  </div>
                  <button
                    type="button"
                    onClick={() => onGoToStep(3)}
                    className="rounded bg-amber-cinema px-2.5 py-1 text-[11px] font-semibold text-canvas hover:brightness-110"
                  >
                    返回第 3 步生成关键帧图片
                  </button>
                </div>
              )}
            </div>
          </div>

          {/* Prompt, Quality Preset & Transitions */}
          <div className="space-y-2.5 rounded border border-hairline bg-canvas p-3">
            <div>
              <div className="mb-1 flex flex-wrap items-center justify-between gap-1.5">
                <label className="font-medium text-ink">动态运镜提示词</label>
                <div className="flex items-center gap-1.5">
                  {promptDirty && (
                    <button
                      type="button"
                      disabled={busyAction !== null}
                      onClick={async () => {
                        await onUpdateShotVideo(selectedShot.id, {
                          prompt: draftPrompt,
                          quality_preset: draftPreset,
                        })
                        setPromptDirty(false)
                      }}
                      className="flex items-center gap-1 rounded bg-elevated px-2 py-0.5 text-[10px] text-amber-cinema hover:bg-amber-cinema/20"
                    >
                      <Save className="h-3 w-3" />
                      保存提示词
                    </button>
                  )}
                  <button
                    type="button"
                    disabled={busyAction !== null}
                    onClick={async () => {
                      if (promptDirty) {
                        await onUpdateShotVideo(selectedShot.id, {
                          prompt: draftPrompt,
                          quality_preset: draftPreset,
                        })
                        setPromptDirty(false)
                      }
                      onOpenVideoPromptCoCreate(selectedShot.id)
                    }}
                    className="flex items-center gap-1 rounded border border-amber-cinema/50 bg-amber-cinema/15 px-2 py-0.5 text-[10px] font-medium text-amber-cinema hover:bg-amber-cinema/25 disabled:opacity-45"
                  >
                    <MessageSquareMore className="h-3 w-3" />
                    与千问优化运镜提示词
                  </button>
                </div>
              </div>
              <textarea
                rows={3}
                value={draftPrompt}
                onChange={(e) => {
                  setDraftPrompt(e.target.value)
                  setPromptDirty(true)
                }}
                placeholder={buildPreviewPromptHint(selectedShot)}
                className="w-full resize-y rounded border border-hairline bg-console px-2.5 py-1.5 text-xs leading-relaxed text-ink focus:border-amber-cinema focus:outline-none"
              />
            </div>

            <div>
              <span className="mb-1 block text-[11px] font-medium text-muted">生成画质与步数档位</span>
              <div className="grid grid-cols-3 gap-1.5">
                {QUALITY_OPTIONS.map((q) => {
                  const active = draftPreset === q.id
                  return (
                    <button
                      key={q.id}
                      type="button"
                      onClick={() => setDraftPreset(q.id)}
                      className={`rounded border p-1.5 text-left transition ${
                        active
                          ? 'border-amber-cinema bg-amber-cinema/15 text-ink'
                          : 'border-hairline bg-console text-muted hover:text-ink'
                      }`}
                    >
                      <div className="text-[11px] font-semibold">{q.label}</div>
                      <div className="text-[10px] opacity-80">{q.hint}</div>
                    </button>
                  )
                })}
              </div>
            </div>

            {/* Transitions Editor */}
            <div className="grid grid-cols-3 gap-2 border-t border-hairline/70 pt-2">
              <div>
                <label className="mb-1 block text-[10px] text-muted">入镜转场</label>
                <select
                  value={draftTransIn}
                  onChange={async (e) => {
                    const next = e.target.value as TransitionType
                    setDraftTransIn(next)
                    await onUpdateShotVideo(selectedShot.id, {
                      transition_in: next,
                      transition_duration_s: draftTransDur,
                    })
                  }}
                  className="h-7 w-full rounded border border-hairline bg-console px-1.5 text-[11px] text-ink focus:border-amber-cinema focus:outline-none"
                >
                  {Object.entries(TRANSITION_LABELS).map(([val, label]) => (
                    <option key={val} value={val}>
                      {label}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="mb-1 block text-[10px] text-muted">出镜转场</label>
                <select
                  value={draftTransOut}
                  onChange={async (e) => {
                    const next = e.target.value as TransitionType
                    setDraftTransOut(next)
                    await onUpdateShotVideo(selectedShot.id, {
                      transition_out: next,
                      transition_duration_s: draftTransDur,
                    })
                  }}
                  className="h-7 w-full rounded border border-hairline bg-console px-1.5 text-[11px] text-ink focus:border-amber-cinema focus:outline-none"
                >
                  {Object.entries(TRANSITION_LABELS).map(([val, label]) => (
                    <option key={val} value={val}>
                      {label}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="mb-1 block text-[10px] text-muted">转场时长 (s)</label>
                <input
                  type="number"
                  min={0.1}
                  max={1.5}
                  step={0.1}
                  value={draftTransDur}
                  onChange={(e) => setDraftTransDur(Number(e.target.value) || 0.4)}
                  onBlur={() =>
                    onUpdateShotVideo(selectedShot.id, {
                      transition_in: draftTransIn,
                      transition_out: draftTransOut,
                      transition_duration_s: draftTransDur,
                    })
                  }
                  className="mono-num h-7 w-full rounded border border-hairline bg-console px-2 text-[11px] text-ink focus:border-amber-cinema focus:outline-none"
                />
              </div>
            </div>

            {/* Active Job Progress / Error / Generate CTA */}
            {isSelectedJobActive && selectedJob ? (
              <div className="space-y-2 rounded border border-amber-cinema/50 bg-amber-cinema/10 p-2.5">
                <div className="flex items-center justify-between gap-2 text-[11px]">
                  <span className="flex items-center gap-1.5 font-medium text-amber-cinema">
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    {selectedJob.status === 'queued' ? '正在排队等待 GPU...' : selectedJob.stage}
                  </span>
                  <span className="mono-num text-ink">
                    {selectedJob.step}/{selectedJob.total_steps} · {selectedJob.progress_pct}%
                  </span>
                </div>
                <div className="h-1.5 w-full overflow-hidden rounded-full bg-console">
                  <div
                    className="h-full bg-amber-cinema transition-all duration-300"
                    style={{ width: `${Math.max(4, selectedJob.progress_pct)}%` }}
                  />
                </div>
                <div className="flex justify-end">
                  <button
                    type="button"
                    onClick={() => onCancelVideoJob(selectedJob.job_id)}
                    className="flex items-center gap-1 rounded border border-rose-500/40 bg-rose-500/15 px-2 py-0.5 text-[11px] text-rose-200 hover:bg-rose-500/25"
                  >
                    <Square className="h-3 w-3" />
                    取消本次任务
                  </button>
                </div>
              </div>
            ) : (
              <>
                {(selectedJob?.status === 'failed' || selectedShot.video.status === 'error') && (
                  <div className="rounded border border-rose-500/40 bg-rose-500/10 p-2 text-[11px] text-rose-200">
                    最近生成失败：{selectedJob?.error || selectedShot.video.error || '未知错误'}
                  </div>
                )}

                <button
                  type="button"
                  disabled={!readiness.ready || !readiness.allConfirmed || busyAction !== null}
                  onClick={async () => {
                    setPromptDirty(false)
                    await onGenerateShotVideo(selectedShot.id, {
                      prompt: draftPrompt.trim() || undefined,
                      quality_preset: draftPreset,
                      require_confirmed_keyframes: true,
                    })
                  }}
                  className={`flex w-full items-center justify-center gap-1.5 rounded py-2 text-xs font-semibold transition disabled:opacity-45 ${
                    selectedShot.media_level === 'L3'
                      ? 'border border-amber-cinema/50 bg-amber-cinema/15 text-amber-cinema hover:bg-amber-cinema/25'
                      : 'bg-emerald-500 text-canvas hover:brightness-110'
                  }`}
                >
                  {selectedShot.media_level === 'L3' ? (
                    <RefreshCw className="h-3.5 w-3.5" />
                  ) : (
                    <Film className="h-3.5 w-3.5" />
                  )}
                  {!readiness.allConfirmed
                    ? '请先确认锁定首/尾帧关键帧图片'
                    : selectedShot.media_level === 'L3'
                      ? '重新生成一版新镜头（保留历史版本）'
                      : '生成本镜视频（MiniMax H3 Video）'}
                </button>
              </>
            )}
          </div>

          {/* Generated Result Inline Preview + Candidate Switcher + Director Stage Preview */}
          {selectedShot.media_level === 'L3' && selectedShot.preview_video_url && (
            <div className="space-y-2.5 rounded border border-emerald-500/40 bg-emerald-500/5 p-3">
              <div className="flex items-center justify-between gap-2">
                <span className="flex items-center gap-1.5 font-medium text-emerald-300">
                  <CheckCircle2 className="h-4 w-4" />
                  本镜视频已入导演台 (L3)
                </span>
                <button
                  type="button"
                  disabled={busyAction !== null}
                  onClick={() => onDeleteShotVideo(selectedShot.id)}
                  className="flex items-center gap-1 text-[11px] text-muted hover:text-rose-300"
                >
                  <Trash2 className="h-3 w-3" />
                  移除当前成片
                </button>
              </div>

              <div
                className={`overflow-hidden rounded border border-emerald-500/35 bg-black ${
                  aspectRatio === '9:16'
                    ? 'mx-auto aspect-[9/16] max-h-64'
                    : 'aspect-video w-full'
                }`}
              >
                <video
                  key={selectedShot.preview_video_url}
                  src={selectedShot.preview_video_url}
                  controls
                  loop
                  muted
                  playsInline
                  className="h-full w-full object-cover"
                />
              </div>

              <div className="mono-num flex flex-wrap items-center gap-x-3 gap-y-1 text-[10px] text-muted">
                {selectedShot.video.width > 0 && (
                  <span>
                    {selectedShot.video.width}×{selectedShot.video.height}
                  </span>
                )}
                {selectedShot.video.frames > 0 && (
                  <span>
                    {selectedShot.video.frames} 帧 @ {selectedShot.video.fps}fps
                  </span>
                )}
                <span>对齐时长 {shotDuration.toFixed(2)}s</span>
                <span>重定时 {selectedShot.video.speed_factor.toFixed(2)}x</span>
                {selectedShot.video.seed !== null && <span>Seed {selectedShot.video.seed}</span>}
              </div>

              <button
                type="button"
                onClick={() => onPreviewShotInPlayer(selectedShot)}
                className="flex w-full items-center justify-center gap-1.5 rounded bg-emerald-500 py-2 text-xs font-semibold text-canvas transition hover:brightness-110"
              >
                <Play className="h-3.5 w-3.5 fill-current" />
                在导演台同步音乐预览本镜
              </button>

              {selectedShot.video.generated_candidates.length > 1 && (
                <div className="space-y-1 border-t border-emerald-500/20 pt-2">
                  <span className="flex items-center gap-1 text-[10px] text-muted">
                    <Layers className="h-3 w-3" />
                    历史生成版本（点击切换导演台播放版本）
                  </span>
                  <div className="flex flex-wrap gap-1.5">
                    {selectedShot.video.generated_candidates.map((candRel, idx) => {
                      const active = candRel === selectedShot.video.aligned_mp4
                      const candUrl = toMediaUrl(projectSlug, candRel)
                      return (
                        <button
                          key={candRel}
                          type="button"
                          disabled={busyAction !== null || !candUrl}
                          onClick={() =>
                            onUpdateShotVideo(selectedShot.id, { selected_aligned_mp4: candRel })
                          }
                          className={`rounded border px-2 py-1 text-[11px] font-medium transition ${
                            active
                              ? 'border-emerald-400 bg-emerald-500/20 text-emerald-200'
                              : 'border-hairline bg-console text-muted hover:text-ink'
                          }`}
                        >
                          Take #{idx + 1}
                        </button>
                      )
                    })}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* Project Render Queue Activity Log */}
      {videoJobs.length > 0 && (
        <div className="mt-4 space-y-1.5 rounded border border-hairline bg-canvas p-2.5">
          <div className="flex items-center justify-between text-[11px] font-medium text-ink">
            <span>渲染任务队列记录 ({videoJobs.length})</span>
            {stats.activeJobs.length > 0 && (
              <span className="text-[10px] text-amber-cinema">
                进行中 {stats.activeJobs.length} 项
              </span>
            )}
          </div>
          <div className="max-h-44 space-y-1 overflow-y-auto pr-0.5">
            {videoJobs.slice(0, 12).map((job) => {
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
                    onSelectShotId(job.shot_id)
                    const s = shots.find((item) => item.id === job.shot_id)
                    if (s) onSeek(s.start_s)
                  }}
                  className="flex cursor-pointer items-center justify-between gap-2 rounded border border-hairline/70 bg-console px-2 py-1 text-[11px] hover:border-amber-cinema/45"
                >
                  <div className="flex min-w-0 items-center gap-1.5">
                    <span className="mono-num shrink-0 font-semibold text-amber-cinema">
                      #{String(job.shot_index).padStart(2, '0')}
                    </span>
                    <span className="truncate text-muted">{job.error || job.stage}</span>
                  </div>
                  <div className="flex shrink-0 items-center gap-1.5">
                    <span className={`rounded px-1.5 py-0.5 text-[10px] ${badgeCls}`}>
                      {statusText}
                    </span>
                    {isActive && (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation()
                          onCancelVideoJob(job.job_id)
                        }}
                        className="text-[10px] text-rose-300 hover:underline"
                      >
                        取消
                      </button>
                    )}
                  </div>
                </div>
              )
            })}
          </div>
        </div>
      )}
    </div>
  )
}
