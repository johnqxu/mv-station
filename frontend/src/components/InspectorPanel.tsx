import { useEffect, useState } from 'react'
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Combine,
  Cpu,
  Crosshair,
  Edit3,
  History,
  Magnet,
  Plus,
  RefreshCw,
  RotateCcw,
  Save,
  Scissors,
  Sparkles,
  Trash2,
  Undo2,
  X,
} from 'lucide-react'
import type {
  BriefConfig,
  KeyframeItem,
  KeyframeStrategy,
  ModeConfig,
  MusicSection,
  MusicStructure,
  PipelineStep,
  ProjectConfig,
  RefCandidateItem,
  RefRole,
  ResolvedShot,
  SectionHistory,
  Shot,
  StoryboardDocument,
  TransitionType,
  ValidationReport,
  VideoJobState,
  VideoQualityPreset,
} from '../types/studio'
import { KeyframeWorkbenchPanel } from './KeyframeWorkbenchPanel'
import { VideoWorkbenchPanel } from './VideoWorkbenchPanel'
import {
  CAMERA_MOVE_LABELS,
  SHOT_SIZE_LABELS,
  TRANSITION_LABELS,
  VIDEO_MODE_META,
  formatSectionLabel,
  formatVideoStrategyBadge,
  formatVideoStrategyTooltip,
} from '../utils/labels'

interface InspectorPanelProps {
  step: PipelineStep
  project: ProjectConfig
  brief: BriefConfig
  mode: ModeConfig | undefined
  music: MusicStructure | null
  sectionHistory: SectionHistory | null
  storyboard: StoryboardDocument | null
  shots: ResolvedShot[]
  selectedShot: ResolvedShot | null
  validation: ValidationReport | null
  currentTime: number
  busyAction: string | null
  onSeek: (time: number) => void
  onSaveBrief: (brief: BriefConfig) => Promise<void>
  onOpenBriefCoCreate: (currentDraft: BriefConfig) => void
  onSaveSections: (sections: MusicSection[]) => Promise<void>
  onRollbackSections: (versionId?: string) => Promise<void>
  onDeleteSectionSnapshot: (versionId: string) => Promise<void>
  onClearSectionHistory: (keepActive: boolean) => Promise<void>
  onRefineSections: () => Promise<void>
  onAnalyzeAudio: () => Promise<void>
  sectionRefineInfo: {
    summary: string
    reasons: Record<string, string>
    model: string
  } | null
  onDismissRefineInfo: () => void
  onGenerateStoryboard: () => Promise<void>
  onSaveShots: (shots: Shot[], saveAsNew?: boolean) => Promise<void>
  onApproveStoryboard: (approved: boolean, advanceToStep3?: boolean) => Promise<void>
  keyframeRecommendInfo: {
    shotId: string
    summary: string
    model: string
  } | null
  onDismissKeyframeRecommendInfo: () => void
  onRecommendShotKeyframes: (shotId: string) => Promise<void>
  onUpdateShotKeyframes: (
    shotId: string,
    payload: { keyframe_strategy?: KeyframeStrategy; keyframes: KeyframeItem[] },
  ) => Promise<void>
  onGenerateKeyframePrompt: (shotId: string, kfId: string, desc: string) => Promise<void>
  onGenerateAllShotPrompts: (shotId: string, overwrite?: boolean) => Promise<void>
  onGenerateKeyframeImage: (
    shotId: string,
    kfId: string,
    prompt?: string,
    useReference?: boolean,
  ) => Promise<void>
  onGenerateShotKeyframeImages: (shotId: string, overwrite?: boolean) => Promise<void>
  onUploadKeyframeReference: (shotId: string, kfId: string, files: File[]) => Promise<void>
  onSearchKeyframeReferences: (
    shotId: string,
    kfId: string,
    query?: string,
  ) => Promise<RefCandidateItem[]>
  onSelectWebReference: (
    shotId: string,
    kfId: string,
    candidate: RefCandidateItem,
    label?: string,
  ) => Promise<void>
  onUpdateKeyframeReference: (
    shotId: string,
    kfId: string,
    refId: string,
    payload: { label?: string; role?: RefRole; move?: 'up' | 'down' },
  ) => Promise<void>
  onUpscaleKeyframeReference: (shotId: string, kfId: string, refId?: string) => Promise<void>
  onClearKeyframeReference: (shotId: string, kfId: string, refId?: string) => Promise<void>
  keyframeGenInfoById: Record<string, { usedReferenceCount: number; autoFusedReferences: boolean }>
  onOpenPromptCoCreate: (shotId: string, kfId: string) => void
  onSelectKeyframeImage: (
    shotId: string,
    kfId: string,
    selectedKeyframe: string | null,
    confirm: boolean,
  ) => Promise<void>
  onGoToStep: (step: PipelineStep) => void
  onSelectShotId: (shotId: string) => void
  videoJobs: VideoJobState[]
  onPreviewShotInPlayer: (shot: ResolvedShot) => void
  onGenerateShotVideo: (
    shotId: string,
    payload?: {
      prompt?: string
      quality_preset?: VideoQualityPreset
      require_confirmed_keyframes?: boolean
    },
  ) => Promise<void>
  onBatchGenerateVideos: (payload?: {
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
  onOpenVideoPromptCoCreate: (shotId: string) => void
}

function defaultVideoSpec() {
  return {
    provider: 'minimax_h3_video',
    mode: null,
    quality_preset: 'turbo_preview',
    prompt: '',
    status: 'pending',
    raw_mp4: null,
    aligned_mp4: null,
    generated_candidates: [],
    duration_s: 0,
    width: 0,
    height: 0,
    fps: 24,
    frames: 0,
    speed_factor: 1,
    seed: null,
    error: null,
  }
}

function stripResolvedFields(s: ResolvedShot): Shot {
  const {
    media_level: _ml,
    preview_ref_url: _ref,
    preview_keyframe_urls: _kfs,
    preview_video_url: _vid,
    ...clean
  } = s
  return clean
}

const SECTION_BASE_OPTIONS: { value: string; label: string }[] = [
  { value: 'intro', label: '前奏' },
  { value: 'verse', label: '主歌' },
  { value: 'pre_chorus', label: '预副歌' },
  { value: 'chorus', label: '副歌' },
  { value: 'interlude', label: '间奏' },
  { value: 'bridge', label: '桥段' },
  { value: 'outro', label: '尾奏' },
]

function extractBaseRole(label: string): string {
  for (const opt of SECTION_BASE_OPTIONS) {
    if (label === opt.value || label.startsWith(`${opt.value}_`)) return opt.value
  }
  return 'verse'
}

function renumberSections(list: MusicSection[]): MusicSection[] {
  const counts: Record<string, number> = {}
  return list.map((sec, idx) => {
    const role = extractBaseRole(sec.label)
    let finalLabel = role
    if (role !== 'intro' && role !== 'outro' && role !== 'bridge') {
      counts[role] = (counts[role] || 0) + 1
      finalLabel = `${role}_${counts[role]}`
    }
    return {
      ...sec,
      id: `sec_${idx + 1}`,
      label: finalLabel,
      mood: '',
    }
  })
}

const SECTION_SOURCE_META: Record<
  'auto_analyze' | 'llm_refine' | 'manual_edit',
  { label: string; className: string }
> = {
  auto_analyze: {
    label: '自动识别',
    className: 'border-slate-500/30 bg-slate-500/10 text-muted',
  },
  llm_refine: {
    label: '千问校正',
    className: 'border-amber-cinema/40 bg-amber-cinema/15 text-amber-cinema',
  },
  manual_edit: {
    label: '手动编辑',
    className: 'border-sky-400/40 bg-sky-400/15 text-sky-300',
  },
}

function formatShortTime(iso: string): string {
  const dt = new Date(iso)
  if (Number.isNaN(dt.getTime())) return ''
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${pad(dt.getMonth() + 1)}-${pad(dt.getDate())} ${pad(dt.getHours())}:${pad(dt.getMinutes())}`
}

export function InspectorPanel({
  step,
  project,
  brief,
  mode,
  music,
  sectionHistory,
  storyboard,
  shots,
  selectedShot,
  validation,
  currentTime,
  busyAction,
  onSeek,
  onSaveBrief,
  onOpenBriefCoCreate,
  onSaveSections,
  onRollbackSections,
  onDeleteSectionSnapshot,
  onClearSectionHistory,
  onRefineSections,
  onAnalyzeAudio,
  sectionRefineInfo,
  onDismissRefineInfo,
  onGenerateStoryboard,
  onSaveShots,
  onApproveStoryboard,
  keyframeRecommendInfo,
  onDismissKeyframeRecommendInfo,
  onRecommendShotKeyframes,
  onUpdateShotKeyframes,
  onGenerateKeyframePrompt,
  onGenerateAllShotPrompts,
  onGenerateKeyframeImage,
  onGenerateShotKeyframeImages,
  onUploadKeyframeReference,
  onSearchKeyframeReferences,
  onSelectWebReference,
  onUpdateKeyframeReference,
  onUpscaleKeyframeReference,
  onClearKeyframeReference,
  keyframeGenInfoById,
  onOpenPromptCoCreate,
  onSelectKeyframeImage,
  onGoToStep,
  onSelectShotId,
  videoJobs,
  onPreviewShotInPlayer,
  onGenerateShotVideo,
  onBatchGenerateVideos,
  onCancelVideoJob,
  onUpdateShotVideo,
  onDeleteShotVideo,
  onOpenVideoPromptCoCreate,
}: InspectorPanelProps) {
  const [draftBrief, setDraftBrief] = useState<BriefConfig>(brief)
  const [draftShot, setDraftShot] = useState<Shot | null>(
    selectedShot ? stripResolvedFields(selectedShot) : null,
  )
  const [editingSections, setEditingSections] = useState(false)
  const [draftSections, setDraftSections] = useState<MusicSection[]>(music?.sections ?? [])
  const [historyOpen, setHistoryOpen] = useState(false)
  const [confirmClearAll, setConfirmClearAll] = useState(false)

  useEffect(() => {
    setDraftBrief(brief)
  }, [brief])

  useEffect(() => {
    setDraftSections(music?.sections ?? [])
    setEditingSections(false)
  }, [music])

  useEffect(() => {
    setHistoryOpen(false)
    setConfirmClearAll(false)
  }, [project.slug])

  useEffect(() => {
    if (editingSections || !sectionHistory?.snapshots.length) {
      setHistoryOpen(false)
      setConfirmClearAll(false)
    }
  }, [editingSections, sectionHistory?.snapshots.length])

  useEffect(() => {
    setDraftShot(selectedShot ? stripResolvedFields(selectedShot) : null)
  }, [selectedShot])

  function snapNearestBeat(t: number): number {
    if (!music?.beats?.length) return Number(t.toFixed(2))
    let best = music.beats[0]
    let minDiff = Math.abs(best - t)
    for (const b of music.beats) {
      const diff = Math.abs(b - t)
      if (diff < minDiff) {
        best = b
        minDiff = diff
      }
    }
    return Number(best.toFixed(3))
  }

  async function handleSaveSingleShot() {
    if (!draftShot) return
    const updated = shots
      .map((s) => (s.id === draftShot.id ? draftShot : stripResolvedFields(s)))
      .sort((a, b) => a.start_s - b.start_s)
      .map((s, idx) => ({ ...s, index: idx + 1 }))
    await onSaveShots(updated, false)
  }

  async function handleConfirmStoryboard() {
    if (
      draftShot &&
      selectedShot &&
      JSON.stringify(draftShot) !== JSON.stringify(stripResolvedFields(selectedShot))
    ) {
      await handleSaveSingleShot()
    }
    await onApproveStoryboard(true, true)
  }

  async function handleSplitShot() {
    if (!draftShot) return
    const dur = draftShot.end_s - draftShot.start_s
    if (dur < 1.0) return
    const playheadInside = currentTime > draftShot.start_s + 0.4 && currentTime < draftShot.end_s - 0.4
    const splitRaw = playheadInside ? currentTime : (draftShot.start_s + draftShot.end_s) / 2
    const splitT = snapNearestBeat(splitRaw)
    if (splitT <= draftShot.start_s + 0.35 || splitT >= draftShot.end_s - 0.35) return

    const secondId = `${draftShot.id}_b`
    const first: Shot = { ...draftShot, end_s: splitT }
    const second: Shot = {
      ...draftShot,
      id: secondId,
      start_s: splitT,
      visual_desc: `${draftShot.visual_desc}（接续镜头）`,
      keyframes: [],
      video: defaultVideoSpec(),
    }
    const idx = shots.findIndex((s) => s.id === draftShot.id)
    const list = shots.map(stripResolvedFields)
    list.splice(idx, 1, first, second)
    const normalized = list.map((s, i) => ({ ...s, index: i + 1 }))
    await onSaveShots(normalized, false)
    onSelectShotId(secondId)
  }

  async function handleMergeWithNext() {
    if (!draftShot) return
    const idx = shots.findIndex((s) => s.id === draftShot.id)
    if (idx < 0 || idx >= shots.length - 1) return
    const next = shots[idx + 1]
    const merged: Shot = {
      ...draftShot,
      end_s: next.end_s,
      lyric: [draftShot.lyric, next.lyric].filter(Boolean).join(' / '),
      transition_out: next.transition_out,
    }
    const list = shots.map(stripResolvedFields)
    list.splice(idx, 2, merged)
    const normalized = list.map((s, i) => ({ ...s, index: i + 1 }))
    await onSaveShots(normalized, false)
  }

  async function handleDeleteShot() {
    if (!draftShot || shots.length <= 1) return
    const remaining = shots
      .filter((s) => s.id !== draftShot.id)
      .map(stripResolvedFields)
      .map((s, i) => ({ ...s, index: i + 1 }))
    await onSaveShots(remaining, false)
    onSelectShotId(remaining[0].id)
  }

  async function handleAddDefaultShot() {
    const start = shots.length ? shots[shots.length - 1].end_s : 0
    const end = Math.min(music?.duration_s || start + 4, start + 4)
    const newId = `shot_${String(shots.length + 1).padStart(3, '0')}`
    const added: Shot = {
      id: newId,
      index: shots.length + 1,
      section_id: music?.sections[0]?.id || 'sec_1',
      start_s: Number(start.toFixed(3)),
      end_s: Number((end > start ? end : start + 3).toFixed(3)),
      lyric: '',
      visual_desc: '中景，补充具体画面构图与光影动作描述',
      shot_size: 'medium',
      camera_move: 'slow_push_in',
      energy: 0.5,
      transition_in: { type: 'cut', duration_s: 0, beat_locked: true },
      transition_out: { type: 'cut', duration_s: 0, beat_locked: true },
      keyframe_strategy: { count: 1, video_mode: 'i2v', rationale: '单首帧平稳运镜' },
      keyframes: [],
      video: defaultVideoSpec(),
    }
    await onSaveShots([...shots.map(stripResolvedFields), added], false)
    onSelectShotId(newId)
  }

  // Step 1: Music Analysis + Creative Brief
  if (step === 1) {
    return (
      <div className="flex h-full flex-col overflow-y-auto border-l border-hairline bg-console p-4 text-xs">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold text-ink">1. 乐理解析与导演简报</h2>
            <p className="text-muted">模式：{mode?.name || project.mode}</p>
          </div>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              disabled={busyAction !== null}
              onClick={onAnalyzeAudio}
              title="仅用声学算法 + 歌词规则快速重算乐段"
              className="flex items-center gap-1 rounded border border-hairline bg-elevated px-2 py-1.5 font-medium text-ink hover:border-amber-cinema/60 disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${busyAction === 'analyze' ? 'animate-spin' : ''}`} />
              {busyAction === 'analyze' ? '识别中...' : '重新识别'}
            </button>
            <button
              type="button"
              disabled={busyAction !== null || !music}
              onClick={onRefineSections}
              title="结合本机千问 4 语义分析歌词与能量曲线，智能校正乐段类型与切分点"
              className="flex items-center gap-1 rounded border border-amber-cinema/50 bg-amber-cinema/15 px-2.5 py-1.5 font-medium text-amber-cinema hover:bg-amber-cinema/25 disabled:opacity-45"
            >
              <Sparkles className={`h-3.5 w-3.5 ${busyAction === 'refine_sections' ? 'animate-pulse' : ''}`} />
              {busyAction === 'refine_sections' ? '千问校正中...' : '千问校正'}
            </button>
          </div>
        </div>

        {/* Music Skeleton Summary */}
        {music ? (
          <div className="mb-4 space-y-2 rounded border border-hairline bg-canvas p-3">
            <div className="grid grid-cols-3 gap-2 text-center">
              <div className="rounded bg-console p-2">
                <div className="text-[11px] text-muted">BPM 节奏</div>
                <div className="mono-num mt-0.5 text-sm font-semibold text-amber-cinema">
                  {music.bpm.toFixed(1)}
                </div>
              </div>
              <div className="rounded bg-console p-2">
                <div className="text-[11px] text-muted">总时长</div>
                <div className="mono-num mt-0.5 text-sm font-semibold text-ink">
                  {music.duration_s.toFixed(1)}s
                </div>
              </div>
              <div className="rounded bg-console p-2">
                <div className="text-[11px] text-muted">歌词对齐</div>
                <div className="mt-0.5 text-sm font-semibold text-ink">
                  {music.lyrics.length} 行
                </div>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-1.5 pt-1">
              <span className="text-[11px] font-medium text-muted">
                {editingSections ? '调整乐段类型与切分秒数' : '乐段结构（点击可试听）'}
              </span>
              <div className="flex flex-wrap items-center gap-1.5">
                {sectionHistory && sectionHistory.snapshots.length >= 2 && !editingSections && (
                  <>
                    <select
                      aria-label="切换历史乐段版本"
                      value={sectionHistory.active_version_id ?? ''}
                      disabled={busyAction !== null}
                      onChange={(e) => {
                        if (e.target.value) onRollbackSections(e.target.value)
                      }}
                      className="rounded border border-hairline bg-console px-1.5 py-0.5 text-[11px] text-ink"
                    >
                      {sectionHistory.snapshots.map((snap) => (
                        <option key={snap.version_id} value={snap.version_id}>
                          {snap.version_id} · {snap.note}
                        </option>
                      ))}
                    </select>
                    <button
                      type="button"
                      disabled={
                        busyAction !== null ||
                        sectionHistory.active_version_id === sectionHistory.snapshots[0]?.version_id
                      }
                      onClick={() => onRollbackSections()}
                      title="回退到上一个乐段版本"
                      className="flex items-center gap-1 rounded border border-hairline bg-console px-2 py-0.5 text-[11px] text-amber-cinema hover:border-amber-cinema/60 disabled:opacity-40"
                    >
                      <Undo2 className="h-3 w-3" />
                      回退上一版
                    </button>
                  </>
                )}
                {sectionHistory && sectionHistory.snapshots.length >= 1 && !editingSections && (
                  <button
                    type="button"
                    disabled={busyAction !== null}
                    onClick={() => {
                      setHistoryOpen((prev) => !prev)
                      setConfirmClearAll(false)
                    }}
                    title="查看并删除自动或手工生成的乐段历史版本"
                    className={`flex items-center gap-1 rounded border px-2 py-0.5 text-[11px] disabled:opacity-40 ${
                      historyOpen
                        ? 'border-amber-cinema/60 bg-amber-cinema/10 text-amber-cinema'
                        : 'border-hairline bg-console text-muted hover:border-amber-cinema/60 hover:text-ink'
                    }`}
                  >
                    <History className="h-3 w-3" />
                    管理历史 ({sectionHistory.snapshots.length})
                  </button>
                )}
                {!editingSections ? (
                  <button
                    type="button"
                    onClick={() => {
                      setDraftSections(music.sections)
                      setEditingSections(true)
                    }}
                    className="flex items-center gap-1 rounded border border-hairline bg-console px-2 py-0.5 text-[11px] text-ink hover:border-amber-cinema/60"
                  >
                    <Edit3 className="h-3 w-3" />
                    编辑乐段
                  </button>
                ) : (
                  <>
                    <button
                      type="button"
                      onClick={() => {
                        setDraftSections(music.sections)
                        setEditingSections(false)
                      }}
                      className="rounded border border-hairline px-2 py-0.5 text-[11px] text-muted hover:text-ink"
                    >
                      取消
                    </button>
                    <button
                      type="button"
                      disabled={busyAction !== null}
                      onClick={async () => {
                        await onSaveSections(renumberSections(draftSections))
                        setEditingSections(false)
                      }}
                      className="flex items-center gap-1 rounded bg-amber-cinema px-2 py-0.5 text-[11px] font-semibold text-canvas hover:brightness-110 disabled:opacity-45"
                    >
                      <Save className="h-3 w-3" />
                      {busyAction === 'sections' ? '保存中...' : '保存乐段'}
                    </button>
                  </>
                )}
              </div>
            </div>

            {historyOpen && !editingSections && sectionHistory && sectionHistory.snapshots.length > 0 && (
              <div className="space-y-2 rounded border border-hairline bg-console/80 p-2">
                <div className="flex flex-wrap items-center justify-between gap-1.5">
                  <span className="text-[11px] font-medium text-ink">
                    乐段历史（共 {sectionHistory.snapshots.length} 版）
                  </span>
                  <div className="flex flex-wrap items-center gap-1">
                    {sectionHistory.snapshots.length >= 2 && (
                      <button
                        type="button"
                        disabled={busyAction !== null}
                        onClick={async () => {
                          setConfirmClearAll(false)
                          await onClearSectionHistory(true)
                        }}
                        className="rounded border border-hairline bg-canvas px-1.5 py-0.5 text-[11px] text-muted hover:border-amber-cinema/60 hover:text-ink disabled:opacity-40"
                      >
                        仅留当前
                      </button>
                    )}
                    {confirmClearAll ? (
                      <>
                        <button
                          type="button"
                          disabled={busyAction !== null}
                          onClick={async () => {
                            await onClearSectionHistory(false)
                            setConfirmClearAll(false)
                            setHistoryOpen(false)
                          }}
                          className="rounded border border-red-400/50 bg-red-500/20 px-1.5 py-0.5 text-[11px] font-medium text-red-200 hover:bg-red-500/30 disabled:opacity-40"
                        >
                          确认清空
                        </button>
                        <button
                          type="button"
                          disabled={busyAction !== null}
                          onClick={() => setConfirmClearAll(false)}
                          className="rounded border border-hairline px-1.5 py-0.5 text-[11px] text-muted hover:text-ink"
                        >
                          取消
                        </button>
                      </>
                    ) : (
                      <button
                        type="button"
                        disabled={busyAction !== null}
                        onClick={() => setConfirmClearAll(true)}
                        className="rounded border border-hairline bg-canvas px-1.5 py-0.5 text-[11px] text-red-300/85 hover:border-red-400/50 hover:text-red-200 disabled:opacity-40"
                      >
                        清空全部
                      </button>
                    )}
                  </div>
                </div>

                <div className="max-h-48 space-y-1 overflow-y-auto pr-0.5">
                  {[...sectionHistory.snapshots].reverse().map((snap) => {
                    const isActive = snap.version_id === sectionHistory.active_version_id
                    const sourceMeta = SECTION_SOURCE_META[snap.source] ?? SECTION_SOURCE_META.auto_analyze
                    const shortTime = formatShortTime(snap.created_at)
                    const deleteTitle = isActive
                      ? sectionHistory.snapshots.length > 1
                        ? '删除当前版本并自动切换至相邻版本'
                        : '删除该历史记录（保留当前乐段）'
                      : '删除该历史版本'
                    return (
                      <div
                        key={snap.version_id}
                        className={`flex items-center justify-between gap-2 rounded border px-2 py-1.5 text-[11px] ${
                          isActive
                            ? 'border-amber-cinema/45 bg-amber-cinema/10'
                            : 'border-hairline bg-canvas'
                        }`}
                      >
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="mono-num font-semibold text-ink">{snap.version_id}</span>
                            <span className={`rounded border px-1 py-0 text-[10px] ${sourceMeta.className}`}>
                              {sourceMeta.label}
                            </span>
                            {isActive && (
                              <span className="rounded border border-emerald-400/40 bg-emerald-400/15 px-1 py-0 text-[10px] text-emerald-300">
                                当前生效
                              </span>
                            )}
                            {shortTime && <span className="mono-num text-[10px] text-muted">{shortTime}</span>}
                          </div>
                          {snap.note && (
                            <div className="mt-0.5 truncate text-[11px] text-muted" title={snap.note}>
                              {snap.note}
                            </div>
                          )}
                        </div>

                        <div className="flex shrink-0 items-center gap-1">
                          {!isActive && (
                            <button
                              type="button"
                              disabled={busyAction !== null}
                              onClick={() => onRollbackSections(snap.version_id)}
                              className="rounded border border-hairline bg-console px-1.5 py-0.5 text-[11px] text-ink hover:border-amber-cinema/60 hover:text-amber-cinema disabled:opacity-40"
                            >
                              切换
                            </button>
                          )}
                          <button
                            type="button"
                            disabled={busyAction !== null}
                            onClick={() => onDeleteSectionSnapshot(snap.version_id)}
                            title={deleteTitle}
                            aria-label={`删除 ${snap.version_id}`}
                            className="rounded border border-hairline bg-console p-1 text-muted hover:border-red-400/50 hover:text-red-300 disabled:opacity-40"
                          >
                            <Trash2 className="h-3 w-3" />
                          </button>
                        </div>
                      </div>
                    )
                  })}
                </div>
              </div>
            )}

            {editingSections ? (
              <div className="max-h-56 space-y-1.5 overflow-y-auto pt-1">
                {draftSections.map((sec, idx) => {
                  const baseRole = extractBaseRole(sec.label)
                  const isLast = idx === draftSections.length - 1
                  return (
                    <div
                      key={`${sec.id}-${idx}`}
                      className="flex flex-wrap items-center gap-1.5 rounded border border-hairline bg-console p-1.5 text-[11px]"
                    >
                      <select
                        value={baseRole}
                        onChange={(e) => {
                          const next = [...draftSections]
                          next[idx] = { ...sec, label: e.target.value }
                          setDraftSections(next)
                        }}
                        className="rounded border border-hairline bg-canvas px-1.5 py-1 text-ink"
                      >
                        {SECTION_BASE_OPTIONS.map((opt) => (
                          <option key={opt.value} value={opt.value}>
                            {opt.label}
                          </option>
                        ))}
                      </select>

                      <input
                        type="number"
                        step="0.1"
                        value={Number(sec.start_s.toFixed(2))}
                        onChange={(e) => {
                          const v = Math.max(0, Number(e.target.value))
                          const next = [...draftSections]
                          next[idx] = { ...sec, start_s: v }
                          if (idx > 0 && v > next[idx - 1].start_s + 0.3) {
                            next[idx - 1] = { ...next[idx - 1], end_s: v }
                          }
                          setDraftSections(next)
                        }}
                        className="mono-num w-16 rounded border border-hairline bg-canvas px-1.5 py-1 text-ink"
                      />
                      <span className="text-muted">-</span>
                      <input
                        type="number"
                        step="0.1"
                        value={Number(sec.end_s.toFixed(2))}
                        onChange={(e) => {
                          const v = Math.min(music.duration_s, Number(e.target.value))
                          const next = [...draftSections]
                          next[idx] = { ...sec, end_s: v }
                          if (idx + 1 < next.length && v < next[idx + 1].end_s - 0.3) {
                            next[idx + 1] = { ...next[idx + 1], start_s: v }
                          }
                          setDraftSections(next)
                        }}
                        className="mono-num w-16 rounded border border-hairline bg-canvas px-1.5 py-1 text-ink"
                      />

                      {!isLast && (
                        <button
                          type="button"
                          title="将结束点设为当前播放头位置"
                          onClick={() => {
                            const t = Number(currentTime.toFixed(2))
                            const next = [...draftSections]
                            if (t > sec.start_s + 0.5 && t < next[idx + 1].end_s - 0.5) {
                              next[idx] = { ...sec, end_s: t }
                              next[idx + 1] = { ...next[idx + 1], start_s: t }
                              setDraftSections(next)
                            }
                          }}
                          className="rounded border border-hairline bg-canvas p-1 text-muted hover:text-amber-cinema"
                        >
                          <Crosshair className="h-3 w-3" />
                        </button>
                      )}

                      <button
                        type="button"
                        title="在播放头或中点拆分为两段"
                        onClick={() => {
                          const mid = (sec.start_s + sec.end_s) / 2
                          const splitT = Number(
                            (currentTime > sec.start_s + 1 && currentTime < sec.end_s - 1 ? currentTime : mid).toFixed(2),
                          )
                          if (splitT <= sec.start_s + 0.5 || splitT >= sec.end_s - 0.5) return
                          const next = [...draftSections]
                          next.splice(
                            idx,
                            1,
                            { ...sec, end_s: splitT },
                            { ...sec, id: `${sec.id}_b`, start_s: splitT },
                          )
                          setDraftSections(next)
                        }}
                        className="rounded border border-hairline bg-canvas p-1 text-muted hover:text-ink"
                      >
                        <Scissors className="h-3 w-3" />
                      </button>

                      {draftSections.length > 1 && idx > 0 && (
                        <button
                          type="button"
                          title="并入上一段"
                          onClick={() => {
                            const next = [...draftSections]
                            next[idx - 1] = { ...next[idx - 1], end_s: sec.end_s }
                            next.splice(idx, 1)
                            setDraftSections(next)
                          }}
                          className="rounded border border-hairline bg-canvas p-1 text-muted hover:text-rose-300"
                        >
                          <Trash2 className="h-3 w-3" />
                        </button>
                      )}
                    </div>
                  )
                })}
              </div>
            ) : (
              <div className="space-y-1.5 pt-1">
                {sectionRefineInfo && (
                  <div className="rounded border border-amber-cinema/40 bg-amber-cinema/10 p-2 text-[11px]">
                    <div className="flex items-center justify-between gap-2 font-medium text-amber-cinema">
                      <span className="flex items-center gap-1">
                        <Sparkles className="h-3 w-3" />
                        千问 4 语义校验完成
                      </span>
                      <button
                        type="button"
                        onClick={onDismissRefineInfo}
                        aria-label="关闭校验说明"
                        className="rounded p-0.5 text-amber-cinema/80 hover:bg-amber-cinema/20 hover:text-amber-cinema"
                      >
                        <X className="h-3 w-3" />
                      </button>
                    </div>
                    {sectionRefineInfo.summary && (
                      <p className="mt-1 leading-relaxed text-ink/90">{sectionRefineInfo.summary}</p>
                    )}
                  </div>
                )}
                <div className="max-h-48 overflow-y-auto">
                  <table className="w-full text-left text-[11px]">
                    <thead className="text-muted">
                      <tr>
                        <th className="py-1">乐段</th>
                        <th className="py-1">区间</th>
                        <th className="py-1 text-right">均能量</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-hairline">
                      {music.sections.map((sec) => {
                        const reason = sectionRefineInfo?.reasons[sec.id]
                        return (
                          <tr
                            key={sec.id}
                            onClick={() => onSeek(sec.start_s)}
                            title={reason || undefined}
                            className="cursor-pointer transition hover:bg-elevated/60"
                          >
                            <td className="py-1 pr-2">
                              <div className="font-medium text-ink">{formatSectionLabel(sec.label)}</div>
                              {reason && (
                                <div className="mt-0.5 text-[10px] leading-snug text-muted">{reason}</div>
                              )}
                            </td>
                            <td className="mono-num whitespace-nowrap py-1 align-top text-muted">
                              {sec.start_s.toFixed(2)}s – {sec.end_s.toFixed(2)}s
                            </td>
                            <td className="mono-num whitespace-nowrap py-1 text-right align-top text-amber-cinema">
                              {(sec.avg_energy * 100).toFixed(0)}%
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        ) : (
          <div className="mb-4 rounded border border-dashed border-hairline bg-canvas p-4 text-center text-muted">
            尚未生成乐理结构，点击上方「重新解析音频」提取节拍与乐段。
          </div>
        )}

        {/* Brief Form */}
        <div className="space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h3 className="font-medium text-ink">导演简报 (brief.yaml)</h3>
            <button
              type="button"
              disabled={busyAction !== null}
              onClick={() => onOpenBriefCoCreate(draftBrief)}
              title="打开多轮对话工作台，与千问 4 一起构思简报"
              className="flex items-center gap-1 rounded border border-amber-cinema/50 bg-amber-cinema/15 px-2.5 py-1 text-[11px] font-medium text-amber-cinema transition hover:bg-amber-cinema/25 disabled:opacity-45"
            >
              <Sparkles className="h-3.5 w-3.5" />
              与千问共创
            </button>
          </div>

          {/* Character Mode Segmented Toggle */}
          <div className="flex items-center justify-between gap-2 rounded border border-hairline bg-canvas px-2.5 py-1.5">
            <span className="text-muted">角色模式</span>
            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => setDraftBrief({ ...draftBrief, no_protagonist: true })}
                className={`rounded px-2 py-0.5 text-[11px] transition ${
                  draftBrief.no_protagonist
                    ? 'bg-amber-cinema font-semibold text-canvas'
                    : 'text-muted hover:bg-elevated hover:text-ink'
                }`}
              >
                无主角模式
              </button>
              <button
                type="button"
                onClick={() => setDraftBrief({ ...draftBrief, no_protagonist: false })}
                className={`rounded px-2 py-0.5 text-[11px] transition ${
                  !draftBrief.no_protagonist
                    ? 'bg-amber-cinema font-semibold text-canvas'
                    : 'text-muted hover:bg-elevated hover:text-ink'
                }`}
              >
                固定主角
              </button>
            </div>
          </div>

          <div>
            <label className="mb-1 block text-muted">主题 / 故事核心</label>
            <textarea
              rows={3}
              value={draftBrief.theme}
              onChange={(e) => setDraftBrief({ ...draftBrief, theme: e.target.value })}
              className="w-full resize-y rounded border border-hairline bg-canvas px-2.5 py-1.5 leading-relaxed text-ink focus:border-amber-cinema focus:outline-none"
            />
          </div>

          <div>
            <label className="mb-1 block text-muted">视觉风格</label>
            <textarea
              rows={3}
              value={draftBrief.visual_style}
              onChange={(e) => setDraftBrief({ ...draftBrief, visual_style: e.target.value })}
              className="w-full resize-y rounded border border-hairline bg-canvas px-2.5 py-1.5 leading-relaxed text-ink focus:border-amber-cinema focus:outline-none"
            />
          </div>

          <div>
            <label className="mb-1 block text-muted">色板基调</label>
            <textarea
              rows={2}
              value={draftBrief.color_palette}
              onChange={(e) => setDraftBrief({ ...draftBrief, color_palette: e.target.value })}
              className="w-full resize-y rounded border border-hairline bg-canvas px-2.5 py-1.5 leading-relaxed text-ink focus:border-amber-cinema focus:outline-none"
            />
          </div>

          {draftBrief.no_protagonist ? (
            <div className="rounded border border-dashed border-hairline bg-canvas px-2.5 py-2 text-[11px] leading-relaxed text-muted">
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium text-amber-cinema">
                  无主角模式 · 已免去主角外观设定
                </span>
                {draftBrief.protagonist && (
                  <button
                    type="button"
                    onClick={() => setDraftBrief({ ...draftBrief, protagonist: '' })}
                    className="text-[10px] underline hover:text-ink"
                  >
                    清空旧主角记录
                  </button>
                )}
              </div>
              <p className="mt-0.5">
                生成分镜与关键帧时自动关闭人物一致性锚定；核心视觉主体或群像调度可写在主题或补充要求中。
              </p>
            </div>
          ) : (
            <div>
              <label className="mb-1 block text-muted">主角外观设定</label>
              <textarea
                rows={3}
                value={draftBrief.protagonist}
                onChange={(e) => setDraftBrief({ ...draftBrief, protagonist: e.target.value })}
                className="w-full resize-y rounded border border-hairline bg-canvas px-2.5 py-1.5 leading-relaxed text-ink focus:border-amber-cinema focus:outline-none"
              />
            </div>
          )}

          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="mb-1 block text-muted">剪辑节奏偏好</label>
              <select
                value={draftBrief.pacing_preference}
                onChange={(e) =>
                  setDraftBrief({
                    ...draftBrief,
                    pacing_preference: e.target.value as BriefConfig['pacing_preference'],
                  })
                }
                className="w-full rounded border border-hairline bg-canvas px-2.5 py-1.5 text-ink focus:border-amber-cinema focus:outline-none"
              >
                <option value="narrative">舒展叙事</option>
                <option value="balanced">均衡节奏</option>
                <option value="beat_driven">踩点快剪</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-muted">画面比例</label>
              <select
                value={draftBrief.aspect_ratio}
                onChange={(e) =>
                  setDraftBrief({
                    ...draftBrief,
                    aspect_ratio: e.target.value as '16:9' | '9:16',
                  })
                }
                className="w-full rounded border border-hairline bg-canvas px-2.5 py-1.5 text-ink focus:border-amber-cinema focus:outline-none"
              >
                <option value="16:9">16:9 横屏</option>
                <option value="9:16">9:16 竖屏</option>
              </select>
            </div>
          </div>

          <div>
            <label className="mb-1 block text-muted">导演补充要求</label>
            <textarea
              rows={3}
              value={draftBrief.custom_notes}
              onChange={(e) => setDraftBrief({ ...draftBrief, custom_notes: e.target.value })}
              className="w-full resize-y rounded border border-hairline bg-canvas px-2.5 py-1.5 leading-relaxed text-ink focus:border-amber-cinema focus:outline-none"
            />
          </div>

          <div className="flex items-center gap-2 pt-1">
            <button
              type="button"
              disabled={busyAction !== null}
              onClick={() => onSaveBrief(draftBrief)}
              className="flex flex-1 items-center justify-center gap-1.5 rounded border border-hairline bg-elevated py-2 font-medium text-ink hover:border-amber-cinema/60"
            >
              <Save className="h-3.5 w-3.5" />
              保存简报
            </button>
            <button
              type="button"
              disabled={busyAction !== null || !music}
              onClick={onGenerateStoryboard}
              className="flex flex-1 items-center justify-center gap-1.5 rounded bg-amber-cinema py-2 font-semibold text-canvas hover:brightness-110 disabled:opacity-45"
            >
              <Cpu className="h-3.5 w-3.5" />
              {busyAction === 'generate' ? '千问生成中...' : '用千问生成分镜'}
            </button>
          </div>
        </div>
      </div>
    )
  }

  // Step 2: Text Storyboard Editor & Validation
  if (step === 2) {
    return (
      <div className="flex h-full flex-col overflow-y-auto border-l border-hairline bg-console p-4 text-xs">
        <div className="mb-3 flex items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold text-ink">2. 文字分镜精修</h2>
            <p className="text-muted">边听歌边改节奏、文案与转场</p>
          </div>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={handleAddDefaultShot}
              className="flex items-center gap-1 rounded border border-hairline bg-elevated px-2 py-1.5 text-ink hover:border-amber-cinema/60"
            >
              <Plus className="h-3.5 w-3.5" />
              加一镜
            </button>
            <button
              type="button"
              disabled={busyAction !== null || !music}
              onClick={onGenerateStoryboard}
              className="flex items-center gap-1 rounded bg-amber-cinema px-2.5 py-1.5 font-semibold text-canvas hover:brightness-110 disabled:opacity-45"
            >
              <Cpu className="h-3.5 w-3.5" />
              {busyAction === 'generate' ? '生成中...' : '千问重跑'}
            </button>
          </div>
        </div>

        {/* Validation Status Banner */}
        {validation && (
          <div
            className={`mb-3 rounded border p-2.5 ${
              validation.valid && validation.warning_count === 0
                ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
                : validation.valid
                  ? 'border-amber-cinema/40 bg-amber-cinema/10 text-amber-cinema'
                  : 'border-rose-500/40 bg-rose-500/10 text-rose-300'
            }`}
          >
            <div className="flex items-center justify-between font-medium">
              <span className="flex items-center gap-1.5">
                {validation.valid ? (
                  <CheckCircle2 className="h-3.5 w-3.5" />
                ) : (
                  <AlertTriangle className="h-3.5 w-3.5" />
                )}
                校验：{validation.error_count} 错误 · {validation.warning_count} 提醒
              </span>
              <span className="mono-num">
                踩拍率 {(validation.beat_alignment_ratio * 100).toFixed(0)}%
              </span>
            </div>
            {validation.issues.length > 0 && (
              <ul className="mt-1.5 max-h-20 space-y-0.5 overflow-y-auto text-[11px] text-ink/85">
                {validation.issues.slice(0, 6).map((iss, idx) => (
                  <li key={idx}>• {iss.message}</li>
                ))}
              </ul>
            )}
          </div>
        )}

        {/* Storyboard Approval Bar */}
        {shots.length > 0 &&
          (storyboard?.approved ? (
            <div className="mb-3 space-y-2 rounded border border-emerald-500/40 bg-emerald-500/10 p-2.5">
              <div className="flex items-center justify-between gap-2 text-emerald-300">
                <span className="flex items-center gap-1.5 font-medium">
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  文字分镜已确认定稿
                </span>
                {storyboard.approved_at && (
                  <span className="mono-num text-[10px] text-emerald-200/80">
                    {formatShortTime(storyboard.approved_at)}
                  </span>
                )}
              </div>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => onGoToStep(3)}
                  className="flex flex-1 items-center justify-center gap-1 rounded bg-emerald-500 py-1.5 text-xs font-semibold text-canvas hover:brightness-110"
                >
                  前往第 3 步：关键帧
                  <ArrowRight className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  disabled={busyAction !== null}
                  onClick={() => onApproveStoryboard(false, false)}
                  title="撤销定稿标记，继续修改分镜"
                  className="flex items-center gap-1 rounded border border-hairline bg-canvas px-2.5 py-1.5 text-[11px] text-muted hover:text-ink disabled:opacity-45"
                >
                  <RotateCcw className="h-3 w-3" />
                  撤回定稿
                </button>
              </div>
            </div>
          ) : (
            <div className="mb-3 space-y-1.5 rounded border border-hairline bg-canvas p-2.5">
              <button
                type="button"
                disabled={busyAction !== null}
                onClick={handleConfirmStoryboard}
                className="flex w-full items-center justify-center gap-1.5 rounded bg-emerald-500 py-2 text-xs font-semibold text-canvas hover:brightness-110 disabled:opacity-45"
              >
                <CheckCircle2 className="h-3.5 w-3.5" />
                {busyAction === 'approve_storyboard'
                  ? '正在确认定稿...'
                  : '确认文字分镜，进入下一步（关键帧）'}
                <ArrowRight className="h-3.5 w-3.5" />
              </button>
              {validation && validation.error_count > 0 && (
                <p className="text-[11px] text-amber-cinema">
                  当前有 {validation.error_count} 处时间轴错误，建议修正后再定稿。
                </p>
              )}
            </div>
          ))}

        {draftShot ? (
          <div className="space-y-3">
            <div className="flex items-center justify-between rounded border border-hairline bg-canvas px-3 py-2">
              <span className="mono-num font-semibold text-amber-cinema">
                镜头 #{String(draftShot.index).padStart(2, '0')} ({draftShot.id})
              </span>
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  onClick={handleSplitShot}
                  title="在播放头或中点拆分为两镜"
                  className="rounded p-1 text-muted hover:bg-elevated hover:text-ink"
                >
                  <Scissors className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  onClick={handleMergeWithNext}
                  title="与下一镜合并"
                  className="rounded p-1 text-muted hover:bg-elevated hover:text-ink"
                >
                  <Combine className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  onClick={handleDeleteShot}
                  disabled={shots.length <= 1}
                  title="删除该镜"
                  className="rounded p-1 text-muted hover:bg-rose-500/20 hover:text-rose-300 disabled:opacity-35"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>

            {/* Timing & Beat Snap */}
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="mb-1 block text-muted">开始时间 (秒)</label>
                <div className="flex gap-1">
                  <input
                    type="number"
                    step="0.05"
                    value={draftShot.start_s}
                    onChange={(e) =>
                      setDraftShot({ ...draftShot, start_s: Number(e.target.value) })
                    }
                    className="mono-num w-full rounded border border-hairline bg-canvas px-2 py-1.5 text-ink focus:border-amber-cinema focus:outline-none"
                  />
                  <button
                    type="button"
                    title="吸附最近节拍"
                    onClick={() =>
                      setDraftShot({ ...draftShot, start_s: snapNearestBeat(draftShot.start_s) })
                    }
                    className="rounded border border-hairline bg-elevated px-2 text-muted hover:text-amber-cinema"
                  >
                    <Magnet className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>

              <div>
                <label className="mb-1 block text-muted">结束时间 (秒)</label>
                <div className="flex gap-1">
                  <input
                    type="number"
                    step="0.05"
                    value={draftShot.end_s}
                    onChange={(e) =>
                      setDraftShot({ ...draftShot, end_s: Number(e.target.value) })
                    }
                    className="mono-num w-full rounded border border-hairline bg-canvas px-2 py-1.5 text-ink focus:border-amber-cinema focus:outline-none"
                  />
                  <button
                    type="button"
                    title="吸附最近节拍"
                    onClick={() =>
                      setDraftShot({ ...draftShot, end_s: snapNearestBeat(draftShot.end_s) })
                    }
                    className="rounded border border-hairline bg-elevated px-2 text-muted hover:text-amber-cinema"
                  >
                    <Magnet className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            </div>

            <div>
              <label className="mb-1 block text-muted">画面分镜描写</label>
              <textarea
                rows={4}
                value={draftShot.visual_desc}
                onChange={(e) => setDraftShot({ ...draftShot, visual_desc: e.target.value })}
                className="w-full rounded border border-hairline bg-canvas px-2.5 py-1.5 leading-relaxed text-ink focus:border-amber-cinema focus:outline-none"
              />
            </div>

            <div>
              <label className="mb-1 block text-muted">对应歌词 / 段落提示</label>
              <input
                type="text"
                value={draftShot.lyric}
                onChange={(e) => setDraftShot({ ...draftShot, lyric: e.target.value })}
                className="w-full rounded border border-hairline bg-canvas px-2.5 py-1.5 text-ink focus:border-amber-cinema focus:outline-none"
              />
            </div>

            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="mb-1 block text-muted">景别</label>
                <select
                  value={draftShot.shot_size}
                  onChange={(e) => setDraftShot({ ...draftShot, shot_size: e.target.value })}
                  className="w-full rounded border border-hairline bg-canvas px-2 py-1.5 text-ink focus:border-amber-cinema focus:outline-none"
                >
                  {Object.entries(SHOT_SIZE_LABELS).map(([k, lbl]) => (
                    <option key={k} value={k}>
                      {lbl}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="mb-1 block text-muted">运镜方式</label>
                <select
                  value={draftShot.camera_move}
                  onChange={(e) => setDraftShot({ ...draftShot, camera_move: e.target.value })}
                  className="w-full rounded border border-hairline bg-canvas px-2 py-1.5 text-ink focus:border-amber-cinema focus:outline-none"
                >
                  {Object.entries(CAMERA_MOVE_LABELS).map(([k, lbl]) => (
                    <option key={k} value={k}>
                      {lbl}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="mb-1 block text-muted">入镜转场</label>
                <select
                  value={draftShot.transition_in.type}
                  onChange={(e) =>
                    setDraftShot({
                      ...draftShot,
                      transition_in: {
                        ...draftShot.transition_in,
                        type: e.target.value as TransitionType,
                        duration_s: e.target.value === 'cut' ? 0 : 0.35,
                      },
                    })
                  }
                  className="w-full rounded border border-hairline bg-canvas px-2 py-1.5 text-ink focus:border-amber-cinema focus:outline-none"
                >
                  {Object.entries(TRANSITION_LABELS).map(([k, lbl]) => (
                    <option key={k} value={k}>
                      {lbl}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="mb-1 block text-muted">出镜转场</label>
                <select
                  value={draftShot.transition_out.type}
                  onChange={(e) =>
                    setDraftShot({
                      ...draftShot,
                      transition_out: {
                        ...draftShot.transition_out,
                        type: e.target.value as TransitionType,
                        duration_s: e.target.value === 'cut' ? 0 : 0.35,
                      },
                    })
                  }
                  className="w-full rounded border border-hairline bg-canvas px-2 py-1.5 text-ink focus:border-amber-cinema focus:outline-none"
                >
                  {Object.entries(TRANSITION_LABELS).map(([k, lbl]) => (
                    <option key={k} value={k}>
                      {lbl}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            {/* Keyframe strategy preview */}
            <div className="space-y-2 rounded border border-hairline bg-canvas p-2.5">
              <div className="flex items-center justify-between gap-2 font-medium text-ink">
                <span>生图与生视频方式</span>
                <span
                  title={formatVideoStrategyTooltip(
                    draftShot.keyframe_strategy.count,
                    draftShot.keyframe_strategy.video_mode,
                  )}
                  className="cursor-help text-amber-cinema"
                >
                  {formatVideoStrategyBadge(
                    draftShot.keyframe_strategy.count,
                    draftShot.keyframe_strategy.video_mode,
                  )}
                </span>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <select
                  value={draftShot.keyframe_strategy.count}
                  onChange={(e) =>
                    setDraftShot({
                      ...draftShot,
                      keyframe_strategy: {
                        ...draftShot.keyframe_strategy,
                        count: Number(e.target.value),
                      },
                    })
                  }
                  className="rounded border border-hairline bg-console px-2 py-1 text-ink"
                >
                  <option value={1}>1张关键帧（仅画开头图）</option>
                  <option value={2}>2张关键帧（画开头 + 结尾图）</option>
                  <option value={3}>3张关键帧（多段关键帧）</option>
                  <option value={4}>4张关键帧（多段精细关键帧）</option>
                </select>
                <select
                  value={draftShot.keyframe_strategy.video_mode}
                  onChange={(e) =>
                    setDraftShot({
                      ...draftShot,
                      keyframe_strategy: {
                        ...draftShot.keyframe_strategy,
                        video_mode: e.target.value as 't2v' | 'i2v' | 'fl2v',
                      },
                    })
                  }
                  className="rounded border border-hairline bg-console px-2 py-1 text-ink"
                >
                  <option value="i2v">{VIDEO_MODE_META.i2v.selectLabel}</option>
                  <option value="fl2v">{VIDEO_MODE_META.fl2v.selectLabel}</option>
                  <option value="t2v">{VIDEO_MODE_META.t2v.selectLabel}</option>
                </select>
              </div>
              <p className="text-[11px] leading-relaxed text-muted">
                {VIDEO_MODE_META[draftShot.keyframe_strategy.video_mode]?.description}
              </p>
              <input
                type="text"
                placeholder="关键帧数量决策依据..."
                value={draftShot.keyframe_strategy.rationale}
                onChange={(e) =>
                  setDraftShot({
                    ...draftShot,
                    keyframe_strategy: {
                      ...draftShot.keyframe_strategy,
                      rationale: e.target.value,
                    },
                  })
                }
                className="w-full rounded border border-hairline bg-console px-2 py-1 text-[11px] text-muted focus:text-ink focus:outline-none"
              />
            </div>

            <button
              type="button"
              disabled={busyAction !== null}
              onClick={handleSaveSingleShot}
              className="flex w-full items-center justify-center gap-1.5 rounded bg-amber-cinema py-2 font-semibold text-canvas hover:brightness-110 disabled:opacity-50"
            >
              <Save className="h-3.5 w-3.5" />
              {busyAction === 'save' ? '保存中...' : '保存镜头修改'}
            </button>
          </div>
        ) : (
          <div className="rounded border border-dashed border-hairline bg-canvas p-6 text-center text-muted">
            点击下方时间轴里的任意分镜卡片，或先点击上方「千问重跑」生成文字分镜。
          </div>
        )}
      </div>
    )
  }

  // Step 3: Dedicated Keyframe Planning & Prompt Workbench
  if (step === 3) {
    return (
      <KeyframeWorkbenchPanel
        projectSlug={project.slug}
        aspectRatio={brief.aspect_ratio || project.aspect_ratio}
        storyboard={storyboard}
        shots={shots}
        selectedShot={selectedShot}
        noProtagonist={brief.no_protagonist}
        busyAction={busyAction}
        recommendInfo={keyframeRecommendInfo}
        onDismissRecommendInfo={onDismissKeyframeRecommendInfo}
        onSeek={onSeek}
        onSelectShotId={onSelectShotId}
        onGoToStep={onGoToStep}
        onRecommendShotKeyframes={onRecommendShotKeyframes}
        onUpdateShotKeyframes={onUpdateShotKeyframes}
        onGenerateKeyframePrompt={onGenerateKeyframePrompt}
        onGenerateAllShotPrompts={onGenerateAllShotPrompts}
        onGenerateKeyframeImage={onGenerateKeyframeImage}
        onGenerateShotKeyframeImages={onGenerateShotKeyframeImages}
        onUploadKeyframeReference={onUploadKeyframeReference}
        onSearchKeyframeReferences={onSearchKeyframeReferences}
        onSelectWebReference={onSelectWebReference}
        onUpdateKeyframeReference={onUpdateKeyframeReference}
        onUpscaleKeyframeReference={onUpscaleKeyframeReference}
        onClearKeyframeReference={onClearKeyframeReference}
        genInfoByKf={keyframeGenInfoById}
        onOpenPromptCoCreate={onOpenPromptCoCreate}
        onSelectKeyframeImage={onSelectKeyframeImage}
        activeVideoJob={
          selectedShot
            ? videoJobs.find(
                (j) =>
                  j.shot_id === selectedShot.id && (j.status === 'running' || j.status === 'queued'),
              ) ?? null
            : null
        }
        onGenerateShotVideo={(shotId) =>
          onGenerateShotVideo(shotId, {
            quality_preset: 'turbo_preview',
            require_confirmed_keyframes: true,
          })
        }
        onPreviewShotInPlayer={onPreviewShotInPlayer}
      />
    )
  }

  if (step === 4) {
    return (
      <VideoWorkbenchPanel
        projectSlug={project.slug}
        aspectRatio={brief.aspect_ratio || project.aspect_ratio}
        storyboard={storyboard}
        shots={shots}
        selectedShot={selectedShot}
        videoJobs={videoJobs}
        busyAction={busyAction}
        onSeek={onSeek}
        onSelectShotId={onSelectShotId}
        onGoToStep={onGoToStep}
        onPreviewShotInPlayer={onPreviewShotInPlayer}
        onGenerateShotVideo={(shotId, payload) => onGenerateShotVideo(shotId, payload)}
        onBatchGenerateVideos={(payload) => onBatchGenerateVideos(payload)}
        onCancelVideoJob={onCancelVideoJob}
        onUpdateShotVideo={onUpdateShotVideo}
        onDeleteShotVideo={onDeleteShotVideo}
        onSelectKeyframeImage={onSelectKeyframeImage}
        onOpenVideoPromptCoCreate={onOpenVideoPromptCoCreate}
      />
    )
  }

  // Step 5: M1 Progressive File-First Readiness & Export Guide
  const l1Count = shots.filter((s) => s.media_level === 'L1').length
  const l2Count = shots.filter((s) => s.media_level === 'L2').length
  const l3Count = shots.filter((s) => s.media_level === 'L3').length
  const stepTitles: Record<number, string> = {
    5: '5. FFmpeg 成片合成导出（即将接入）',
  }

  return (
    <div className="flex h-full flex-col overflow-y-auto border-l border-hairline bg-console p-4 text-xs">
      <h2 className="text-sm font-semibold text-ink">{stepTitles[step]}</h2>
      <p className="mt-2 leading-relaxed text-muted">
        当前处于 Milestone 1：左侧播放器已经完整打通 L0 → L3 渐进渲染与实时转场。
        在 M2/M3 自动生图与生视频队列上线前，你可以直接往项目目录放入参考图、关键帧或视频片段，播放器会热监听并立刻升档展示效果。
      </p>

      <div className="mt-4 grid grid-cols-3 gap-2 text-center">
        <div className="rounded border border-blue-500/30 bg-blue-500/10 p-2.5">
          <div className="text-[11px] text-blue-300">L1 参考图</div>
          <div className="mono-num mt-1 text-base font-semibold text-ink">{l1Count}</div>
        </div>
        <div className="rounded border border-violet-500/30 bg-violet-500/10 p-2.5">
          <div className="text-[11px] text-violet-300">L2 关键帧</div>
          <div className="mono-num mt-1 text-base font-semibold text-ink">{l2Count}</div>
        </div>
        <div className="rounded border border-emerald-500/30 bg-emerald-500/10 p-2.5">
          <div className="text-[11px] text-emerald-300">L3 视频</div>
          <div className="mono-num mt-1 text-base font-semibold text-ink">{l3Count}</div>
        </div>
      </div>

      {selectedShot && (
        <div className="mt-4 space-y-2 rounded border border-hairline bg-canvas p-3">
          <div className="font-medium text-ink">
            当前镜头 #{selectedShot.index} ({selectedShot.id}) 约定目录
          </div>
          <div className="text-[11px] text-amber-cinema">
            生成方式：
            {formatVideoStrategyBadge(
              selectedShot.keyframe_strategy.count,
              selectedShot.keyframe_strategy.video_mode,
            )}
          </div>
          <p className="text-[11px] leading-relaxed text-muted">
            {VIDEO_MODE_META[selectedShot.keyframe_strategy.video_mode]?.description}
          </p>
          <p className="text-[11px] text-muted">按以下命名放入文件即自动识别升档：</p>
          <div className="mono-num space-y-1 text-[11px] text-ink/90">
            <div>L1 参考图：refs/{selectedShot.id}_ref.jpg</div>
            <div>L2 首关键帧：keyframes/{selectedShot.id}_kf1.png</div>
            <div>L2 尾关键帧：keyframes/{selectedShot.id}_kf2.png</div>
            <div>L3 成片片段：videos/{selectedShot.id}.mp4</div>
          </div>
        </div>
      )}
    </div>
  )
}
