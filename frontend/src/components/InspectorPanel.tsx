import { useEffect, useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Cpu,
  Crosshair,
  Database,
  Edit3,
  History,
  Lock,
  Music2,
  Plus,
  RefreshCw,
  Save,
  Scissors,
  SlidersHorizontal,
  Sparkles,
  Trash2,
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
  StageLocks,
  StoryboardDocument,
  TransitionType,
  ValidationReport,
  VideoJobState,
  VideoQualityPreset,
} from '../types/studio'
import { BriefEditorModal } from './BriefEditorModal'
import { KeyframeWorkbenchPanel } from './KeyframeWorkbenchPanel'
import { SectionEditorModal } from './SectionEditorModal'
import { ShotAdvancedModal } from './ShotAdvancedModal'
import { StageGateBanner } from './StageGateBanner'
import { StageLockFooter } from './StageLockFooter'
import { ValidationIssuesModal } from './ValidationIssuesModal'
import { ExportWorkbenchPanel } from './ExportWorkbenchPanel'
import { VideoWorkbenchPanel } from './VideoWorkbenchPanel'
import {
  CAMERA_MOVE_LABELS,
  SHOT_SIZE_LABELS,
  TRANSITION_LABELS,
  formatSectionLabel,
  formatVideoStrategyBadge,
} from '../utils/labels'

interface InspectorPanelProps {
  step: PipelineStep
  project: ProjectConfig
  brief: BriefConfig
  mode: ModeConfig | undefined
  music: MusicStructure | null
  sectionHistory: SectionHistory | null
  storyboard: StoryboardDocument | null
  stageLocks?: StageLocks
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
  onOpenReplaceMedia: () => void
  sectionRefineInfo: {
    summary: string
    reasons: Record<string, string>
    model: string
  } | null
  onDismissRefineInfo: () => void
  onGenerateStoryboard: () => Promise<void>
  onOpenStoryboardRegen: () => void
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
  onSelectGalleryReference: (
    shotId: string,
    kfId: string,
    galleryPath: string,
    label?: string,
  ) => Promise<void>
  onOpenRefLibrary: () => void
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
  onToggleStageLock: (step: 1 | 2 | 3 | 4, locked: boolean) => Promise<void>
  onConfirmAllKeyframes: () => Promise<void>
  onOpenAutopilot: () => void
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
    history_keyframe_images: _hist,
    preview_video_url: _vid,
    ...clean
  } = s
  return clean
}

function nextUniqueShotId(shots: Shot[]): string {
  const used = new Set(shots.map((s) => s.id))
  let maxNum = shots.length
  for (const s of shots) {
    const m = /^shot_(\d+)$/.exec(s.id)
    if (m) maxNum = Math.max(maxNum, Number(m[1]))
  }
  let candidate = maxNum + 1
  while (used.has(`shot_${String(candidate).padStart(3, '0')}`)) {
    candidate += 1
  }
  return `shot_${String(candidate).padStart(3, '0')}`
}

const PACING_LABELS: Record<BriefConfig['pacing_preference'], string> = {
  narrative: '舒展叙事',
  balanced: '均衡节奏',
  beat_driven: '踩点快剪',
}

export function InspectorPanel({
  step,
  project,
  brief,
  mode,
  music,
  sectionHistory,
  storyboard,
  stageLocks,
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
  onOpenReplaceMedia,
  sectionRefineInfo,
  onDismissRefineInfo,
  onGenerateStoryboard,
  onOpenStoryboardRegen,
  onSaveShots,
  onApproveStoryboard: _onApproveStoryboard,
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
  onSelectGalleryReference,
  onOpenRefLibrary,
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
  onToggleStageLock,
  onConfirmAllKeyframes,
  onOpenAutopilot,
}: InspectorPanelProps) {
  const effectiveLocks: StageLocks = stageLocks ?? project.stage_locks ?? {
    step1: { locked: false, locked_at: null, locked_by: null },
    step2: { locked: Boolean(storyboard?.approved), locked_at: storyboard?.approved_at ?? null, locked_by: 'director' },
    step3: { locked: false, locked_at: null, locked_by: null },
    step4: { locked: false, locked_at: null, locked_by: null },
  }

  const [sectionModalOpen, setSectionModalOpen] = useState(false)
  const [sectionModalTab, setSectionModalTab] = useState<'edit' | 'history'>('edit')
  const [briefModalOpen, setBriefModalOpen] = useState(false)
  const [shotAdvancedOpen, setShotAdvancedOpen] = useState(false)
  const [validationModalOpen, setValidationModalOpen] = useState(false)

  const [draftShot, setDraftShot] = useState<Shot | null>(
    selectedShot ? stripResolvedFields(selectedShot) : null,
  )

  useEffect(() => {
    setDraftShot(selectedShot ? stripResolvedFields(selectedShot) : null)
  }, [selectedShot])

  useEffect(() => {
    setSectionModalOpen(false)
    setBriefModalOpen(false)
    setShotAdvancedOpen(false)
    setValidationModalOpen(false)
  }, [project.slug])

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

  async function saveUpdatedShot(updatedShot: Shot) {
    const updated = shots
      .map((s) => (s.id === updatedShot.id ? updatedShot : stripResolvedFields(s)))
      .sort((a, b) => a.start_s - b.start_s)
      .map((s, idx) => ({ ...s, index: idx + 1 }))
    await onSaveShots(updated, false)
  }

  async function handleSaveSingleShot() {
    if (!draftShot) return
    await saveUpdatedShot(draftShot)
  }

  async function handleSplitShot(target?: Shot | null) {
    const srcShot = target ?? draftShot
    if (!srcShot) return
    const dur = srcShot.end_s - srcShot.start_s
    if (dur < 1.0) return
    const playheadInside = currentTime > srcShot.start_s + 0.4 && currentTime < srcShot.end_s - 0.4
    const splitRaw = playheadInside ? currentTime : (srcShot.start_s + srcShot.end_s) / 2
    const splitT = snapNearestBeat(splitRaw)
    if (splitT <= srcShot.start_s + 0.35 || splitT >= srcShot.end_s - 0.35) return

    const secondId = nextUniqueShotId(shots)
    const first: Shot = { ...srcShot, end_s: Number(splitT.toFixed(3)) }
    const second: Shot = {
      ...srcShot,
      id: secondId,
      start_s: Number(splitT.toFixed(3)),
      visual_desc: `${srcShot.visual_desc}（接续镜头）`,
      keyframes: [],
      video: defaultVideoSpec(),
    }
    const idx = shots.findIndex((s) => s.id === srcShot.id)
    if (idx < 0) return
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

  async function handleDeleteShot(targetShotId?: string) {
    const idToDelete = targetShotId ?? draftShot?.id
    if (!idToDelete || shots.length <= 1) return
    const idx = shots.findIndex((s) => s.id === idToDelete)
    const remaining = shots
      .filter((s) => s.id !== idToDelete)
      .map(stripResolvedFields)
      .map((s, i) => ({ ...s, index: i + 1 }))
    await onSaveShots(remaining, false)
    const fallbackShot = remaining[Math.min(Math.max(0, idx), remaining.length - 1)]
    if (fallbackShot) {
      onSelectShotId(fallbackShot.id)
      onSeek(fallbackShot.start_s)
    }
  }

  async function handleAddDefaultShot() {
    const lastShot = shots.length ? shots[shots.length - 1] : null
    const maxDur = music?.duration_s ?? (lastShot ? lastShot.end_s + 4 : 4)
    const remainingTail = lastShot ? maxDur - lastShot.end_s : maxDur

    if (lastShot && remainingTail < 0.6) {
      const splitCandidate =
        (draftShot && draftShot.end_s - draftShot.start_s >= 1.0 ? draftShot : null) ||
        ([...shots].reverse().find((s) => s.end_s - s.start_s >= 1.0) ?? null)
      if (splitCandidate) {
        await handleSplitShot(splitCandidate)
        return
      }
    }

    const start = lastShot ? lastShot.end_s : 0
    const end = lastShot
      ? Math.min(maxDur, start + Math.min(4, Math.max(1.2, remainingTail)))
      : Math.min(maxDur, 4)
    const newId = nextUniqueShotId(shots)
    const added: Shot = {
      id: newId,
      index: shots.length + 1,
      section_id: lastShot?.section_id || music?.sections[0]?.id || 'sec_1',
      start_s: Number(start.toFixed(3)),
      end_s: Number((end > start + 0.2 ? end : start + 2.5).toFixed(3)),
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
    onSeek(added.start_s)
  }

  // =====================================================================
  // STEP 1: Music Analysis + Brief (Simplified Summary Cards + Modals)
  // =====================================================================
  if (step === 1) {
    const step1Locked = effectiveLocks.step1.locked
    const musicReady = Boolean(music && music.sections.length > 0)

    return (
      <div className="flex h-full min-h-0 flex-col border-l border-hairline bg-console text-xs">
        <div className="shrink-0 border-b border-hairline px-4 py-3">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-ink">1. 导歌解析与导演简报</h2>
              <p className="text-[11px] text-muted">模式：{mode?.name || project.mode}</p>
            </div>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                disabled={busyAction !== null}
                onClick={onOpenReplaceMedia}
                title="更换当前项目的歌曲或歌词，并归档旧制作内容"
                className="flex items-center gap-1 rounded border border-hairline bg-canvas px-2 py-1.5 text-[11px] text-ink hover:border-amber-cinema/60 disabled:opacity-45"
              >
                <Music2 className="h-3 w-3" />
                换歌/歌词
              </button>
              <button
                type="button"
                disabled={step1Locked || busyAction !== null}
                onClick={onAnalyzeAudio}
                title="重跑音频特征与节拍识别"
                className="flex items-center gap-1 rounded border border-hairline bg-canvas px-2 py-1.5 text-[11px] text-ink hover:border-amber-cinema/60 disabled:opacity-45"
              >
                <RefreshCw className={`h-3 w-3 ${busyAction === 'analyze' ? 'animate-spin' : ''}`} />
                {busyAction === 'analyze' ? '识别中' : '重识别'}
              </button>
              <button
                type="button"
                disabled={step1Locked || busyAction !== null || !music}
                onClick={onRefineSections}
                title="千问 4 语义校正乐段边界"
                className="flex items-center gap-1 rounded border border-amber-cinema/45 bg-amber-cinema/15 px-2.5 py-1.5 text-[11px] font-medium text-amber-cinema hover:bg-amber-cinema/25 disabled:opacity-45"
              >
                <Sparkles className={`h-3 w-3 ${busyAction === 'refine_sections' ? 'animate-pulse' : ''}`} />
                {busyAction === 'refine_sections' ? '校正中...' : '千问校正'}
              </button>
            </div>
          </div>
        </div>

        <div className="min-h-0 flex-1 space-y-3.5 overflow-y-auto p-4">
          {/* Music Card */}
          <section className="space-y-3 rounded-lg border border-hairline bg-canvas p-3.5">
            <div className="flex items-center justify-between gap-2">
              <h3 className="font-semibold text-ink">音乐结构与节拍骨架</h3>
              {music && (
                <div className="flex items-center gap-1.5">
                  {sectionHistory && sectionHistory.snapshots.length > 0 && (
                    <button
                      type="button"
                      onClick={() => {
                        setSectionModalTab('history')
                        setSectionModalOpen(true)
                      }}
                      className="flex items-center gap-1 rounded border border-hairline bg-console px-2 py-1 text-[11px] text-muted hover:text-ink"
                    >
                      <History className="h-3 w-3" />
                      历史 ({sectionHistory.snapshots.length})
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => {
                      setSectionModalTab('edit')
                      setSectionModalOpen(true)
                    }}
                    className="flex items-center gap-1 rounded border border-hairline bg-elevated px-2.5 py-1 text-[11px] font-medium text-ink hover:border-amber-cinema/60"
                  >
                    <Edit3 className="h-3 w-3" />
                    编辑乐段
                  </button>
                </div>
              )}
            </div>

            {music ? (
              <>
                <div className="grid grid-cols-3 gap-2 text-center">
                  <div className="rounded bg-console p-2">
                    <div className="text-[10px] text-muted">BPM</div>
                    <div className="mono-num font-semibold text-amber-cinema">{music.bpm.toFixed(1)}</div>
                  </div>
                  <div className="rounded bg-console p-2">
                    <div className="text-[10px] text-muted">总时长</div>
                    <div className="mono-num font-semibold text-ink">{music.duration_s.toFixed(1)}s</div>
                  </div>
                  <div className="rounded bg-console p-2">
                    <div className="text-[10px] text-muted">乐段 / 歌词</div>
                    <div className="mono-num font-semibold text-ink">
                      {music.sections.length} 段 · {music.lyrics.length} 句
                    </div>
                  </div>
                </div>

                {sectionRefineInfo && (
                  <div className="flex items-start justify-between gap-2 rounded border border-amber-cinema/40 bg-amber-cinema/10 px-2.5 py-2 text-[11px] text-amber-100">
                    <div className="leading-relaxed">
                      <span className="font-medium text-amber-cinema">千问乐段校正：</span>
                      {sectionRefineInfo.summary}
                    </div>
                    <button
                      type="button"
                      onClick={onDismissRefineInfo}
                      className="shrink-0 rounded p-0.5 text-amber-cinema/80 hover:text-amber-cinema"
                    >
                      <X className="h-3 w-3" />
                    </button>
                  </div>
                )}

                <div className="flex flex-wrap gap-1.5">
                  {music.sections.map((sec) => (
                    <button
                      key={sec.id}
                      type="button"
                      onClick={() => onSeek(sec.start_s)}
                      title={`${sec.start_s.toFixed(1)}s - ${sec.end_s.toFixed(1)}s`}
                      className="rounded border border-hairline bg-console px-2 py-1 text-[11px] text-ink transition hover:border-amber-cinema/60 hover:text-amber-cinema"
                    >
                      <span className="font-medium">{formatSectionLabel(sec.label)}</span>
                      <span className="mono-num ml-1 text-[10px] text-muted">
                        {sec.start_s.toFixed(0)}–{sec.end_s.toFixed(0)}s
                      </span>
                    </button>
                  ))}
                </div>
              </>
            ) : (
              <div className="rounded border border-dashed border-hairline bg-console p-5 text-center text-muted">
                尚未解析音频结构，点击右上角「重识别」开始提取节拍与乐段。
              </div>
            )}
          </section>

          {/* Creative Brief Summary Card */}
          <section className="space-y-3 rounded-lg border border-hairline bg-canvas p-3.5">
            <div className="flex items-center justify-between gap-2">
              <h3 className="font-semibold text-ink">导演创作简报 (brief.yaml)</h3>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  disabled={step1Locked || busyAction !== null}
                  onClick={() => onOpenBriefCoCreate(brief)}
                  className="flex items-center gap-1 rounded border border-amber-cinema/45 bg-amber-cinema/15 px-2.5 py-1 text-[11px] font-medium text-amber-cinema hover:bg-amber-cinema/25 disabled:opacity-45"
                >
                  <Sparkles className="h-3 w-3" />
                  千问共创
                </button>
                <button
                  type="button"
                  onClick={() => setBriefModalOpen(true)}
                  className="flex items-center gap-1 rounded border border-hairline bg-elevated px-2.5 py-1 text-[11px] font-medium text-ink hover:border-amber-cinema/60"
                >
                  <Edit3 className="h-3 w-3" />
                  编辑简报
                </button>
              </div>
            </div>

            <div className="flex flex-wrap gap-1.5 text-[11px]">
              <span className="rounded border border-hairline bg-console px-2 py-0.5 text-ink">
                {brief.no_protagonist ? '无主角群像' : '固定主角'}
              </span>
              <span className="rounded border border-hairline bg-console px-2 py-0.5 text-ink">
                {brief.aspect_ratio}
              </span>
              <span className="rounded border border-hairline bg-console px-2 py-0.5 text-ink">
                {PACING_LABELS[brief.pacing_preference]}
              </span>
            </div>

            <div className="space-y-2 text-[11px]">
              <div className="rounded bg-console px-2.5 py-2">
                <span className="text-muted">核心主题：</span>
                <span className="text-ink/95">{brief.theme?.trim() || '（待补充主题故事）'}</span>
              </div>
              <div className="rounded bg-console px-2.5 py-2">
                <span className="text-muted">主角外观设定：</span>
                <span className="whitespace-pre-wrap break-words text-ink/95">
                  {brief.no_protagonist
                    ? '当前为无主角群像模式，不启用主角描述。'
                    : brief.protagonist?.trim() || '（待补充主角外观设定）'}
                </span>
              </div>
              <div className="rounded bg-console px-2.5 py-2">
                <span className="text-muted">视觉风格与材质：</span>
                <span className="text-ink/95">
                  {brief.visual_style?.trim() || '（待补充视觉与材质要求）'}
                </span>
              </div>
              <div className="rounded bg-console px-2.5 py-2">
                <span className="text-muted">色板基调：</span>
                <span className="text-ink/95">{brief.color_palette?.trim() || '（待补充色彩基调）'}</span>
              </div>
            </div>

            {shots.length === 0 && musicReady && !step1Locked && (
              <button
                type="button"
                disabled={busyAction !== null}
                onClick={onGenerateStoryboard}
                className="flex w-full items-center justify-center gap-1.5 rounded border border-amber-cinema/50 bg-amber-cinema/15 py-2 text-xs font-semibold text-amber-cinema hover:bg-amber-cinema/25 disabled:opacity-45"
              >
                <Cpu className="h-3.5 w-3.5" />
                {busyAction === 'generate' ? '千问生成文字分镜中...' : '直接由千问生成文字分镜'}
              </button>
            )}
          </section>
        </div>

        <StageLockFooter
          step={1}
          nextStepLabel="第 2 步分镜"
          lockInfo={effectiveLocks.step1}
          stageLocks={effectiveLocks}
          readinessSummary={
            musicReady ? `已解析 ${music!.sections.length} 乐段 · ${brief.aspect_ratio}` : '待解析音频'
          }
          canLock={musicReady}
          blockReason={!musicReady ? '请先完成音频解析' : null}
          busyAction={busyAction}
          onToggleLock={(locked) => onToggleStageLock(1, locked)}
          onGoToStep={onGoToStep}
          onOpenAutopilot={onOpenAutopilot}
        />

        <SectionEditorModal
          open={sectionModalOpen}
          initialTab={sectionModalTab}
          music={music}
          sectionHistory={sectionHistory}
          currentTime={currentTime}
          locked={step1Locked}
          busyAction={busyAction}
          onClose={() => setSectionModalOpen(false)}
          onSeek={onSeek}
          onSaveSections={onSaveSections}
          onRefineSections={onRefineSections}
          onRollbackSections={onRollbackSections}
          onDeleteSectionSnapshot={onDeleteSectionSnapshot}
          onClearSectionHistory={onClearSectionHistory}
        />

        <BriefEditorModal
          open={briefModalOpen}
          brief={brief}
          locked={step1Locked}
          busyAction={busyAction}
          onClose={() => setBriefModalOpen(false)}
          onSaveBrief={onSaveBrief}
          onOpenCoCreate={onOpenBriefCoCreate}
        />
      </div>
    )
  }

  // =====================================================================
  // STEP 2: Text Storyboard Refinement (Gate + Streamlined Editor + Modals)
  // =====================================================================
  if (step === 2) {
    if (!effectiveLocks.step1.locked) {
      const musicReady = Boolean(music && music.sections.length > 0)
      return (
        <StageGateBanner
          currentStep={2}
          requiredStep={1}
          requiredTitle="1. 导歌解析与导演简报"
          reason="在生成与定稿文字分镜前，请先确认第 1 步的音乐乐段划分与导演创作简报（风格、材质、色板将直接约束全片分镜）。"
          canQuickLockPrev={musicReady}
          busyAction={busyAction}
          onGoToRequired={() => onGoToStep(1)}
          onQuickLockPrev={musicReady ? () => onToggleStageLock(1, true) : undefined}
          onOpenAutopilot={onOpenAutopilot}
        />
      )
    }

    const step2Locked = effectiveLocks.step2.locked || Boolean(storyboard?.approved)
    const errorIssues = validation?.issues.filter((i) => i.severity === 'error') ?? []
    const firstError = errorIssues[0] ?? null
    const firstErrorShot = firstError?.shot_id
      ? shots.find((s) => s.id === firstError.shot_id) ?? null
      : null
    const selectedIndex = selectedShot ? shots.findIndex((s) => s.id === selectedShot.id) : -1
    const shotDirty =
      Boolean(draftShot && selectedShot) &&
      JSON.stringify(draftShot) !== JSON.stringify(stripResolvedFields(selectedShot!))

    return (
      <div className="flex h-full min-h-0 flex-col border-l border-hairline bg-console text-xs">
        {/* Top Action Header */}
        <div className="shrink-0 space-y-2 border-b border-hairline px-4 py-3">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-ink">2. 文字分镜精修</h2>
              <p className="text-[11px] text-muted">
                共 {shots.length} 镜 ·{' '}
                {validation
                  ? `踩拍 ${(validation.beat_alignment_ratio * 100).toFixed(0)}%`
                  : '待生成'}
              </p>
            </div>
            <div className="flex items-center gap-1.5">
              {shots.length > 0 && (
                <button
                  type="button"
                  onClick={onOpenRefLibrary}
                  title="千问推荐全片参考图与本地向量图库匹配"
                  className="flex items-center gap-1 rounded border border-blue-400/45 bg-blue-500/15 px-2.5 py-1.5 text-[11px] font-medium text-blue-200 hover:bg-blue-500/25"
                >
                  <Database className="h-3.5 w-3.5" />
                  参考图库
                </button>
              )}
              <button
                type="button"
                disabled={step2Locked || busyAction !== null || !music}
                onClick={shots.length > 0 ? onOpenStoryboardRegen : onGenerateStoryboard}
                className="flex items-center gap-1 rounded bg-amber-cinema px-2.5 py-1.5 text-[11px] font-semibold text-canvas hover:brightness-110 disabled:opacity-45"
              >
                <Cpu className="h-3.5 w-3.5" />
                {busyAction === 'generate' ? '生成中...' : shots.length > 0 ? '千问重跑' : '生成分镜'}
              </button>
            </div>
          </div>

          {/* Compact Validation Pill */}
          {validation && (
            <div className="flex items-center justify-between gap-2">
              <button
                type="button"
                onClick={() => setValidationModalOpen(true)}
                className={`flex flex-1 items-center justify-between rounded border px-2.5 py-1.5 text-[11px] font-medium transition ${
                  errorIssues.length > 0
                    ? 'border-rose-500/45 bg-rose-500/10 text-rose-200 hover:bg-rose-500/20'
                    : validation.warning_count > 0
                      ? 'border-amber-cinema/40 bg-amber-cinema/10 text-amber-cinema hover:bg-amber-cinema/20'
                      : 'border-emerald-500/35 bg-emerald-500/10 text-emerald-300'
                }`}
              >
                <span className="flex items-center gap-1.5 truncate">
                  {errorIssues.length === 0 ? (
                    <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                  ) : (
                    <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                  )}
                  <span className="truncate">
                    {errorIssues.length > 0
                      ? `${errorIssues.length} 处阻断错误：${firstError?.message}`
                      : validation.warning_count > 0
                        ? `0 错误 · ${validation.warning_count} 条提醒（点击查看）`
                        : '时间轴与分镜规范校验全部通过'}
                  </span>
                </span>
                <span className="shrink-0 text-[10px] underline">明细</span>
              </button>

              {firstErrorShot && errorIssues.length > 0 && (
                <div className="flex shrink-0 items-center gap-1">
                  <button
                    type="button"
                    onClick={() => {
                      onSelectShotId(firstErrorShot.id)
                      onSeek(firstErrorShot.start_s)
                    }}
                    title="定位问题镜头"
                    className="rounded border border-hairline bg-canvas p-1.5 text-amber-cinema hover:border-amber-cinema"
                  >
                    <Crosshair className="h-3.5 w-3.5" />
                  </button>
                  {shots.length > 1 && !step2Locked && (
                    <button
                      type="button"
                      disabled={busyAction !== null}
                      onClick={() => void handleDeleteShot(firstErrorShot.id)}
                      title="删除问题镜头"
                      className="rounded border border-rose-500/40 bg-rose-500/15 p-1.5 text-rose-200 hover:bg-rose-500/25 disabled:opacity-45"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  )}
                </div>
              )}
            </div>
          )}
        </div>

        {/* Scrollable Primary Shot Editor */}
        <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-4">
          {step2Locked && (
            <div className="flex items-center gap-1.5 rounded border border-emerald-500/35 bg-emerald-500/10 px-3 py-1.5 text-[11px] text-emerald-200">
              <Lock className="h-3.5 w-3.5 shrink-0" />
              <span>第 2 步文字分镜已锁定；如需增删或改写分镜，请先在下方点击「解锁修改」。</span>
            </div>
          )}

          {shots.length > 0 && (
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                disabled={selectedIndex <= 0}
                onClick={() => {
                  const prev = shots[selectedIndex - 1]
                  if (prev) {
                    onSelectShotId(prev.id)
                    onSeek(prev.start_s)
                  }
                }}
                title="上一镜"
                className="rounded border border-hairline bg-canvas p-1.5 text-muted hover:border-amber-cinema/60 hover:text-ink disabled:opacity-35"
              >
                <ChevronLeft className="h-3.5 w-3.5" />
              </button>
              <select
                aria-label="选择分镜镜头"
                value={selectedShot?.id ?? ''}
                onChange={(e) => {
                  const target = shots.find((s) => s.id === e.target.value)
                  if (target) {
                    onSelectShotId(target.id)
                    onSeek(target.start_s)
                  }
                }}
                className="min-w-0 flex-1 rounded border border-hairline bg-canvas px-2.5 py-1.5 text-xs text-ink focus:border-amber-cinema focus:outline-none"
              >
                {shots.map((s) => {
                  const hasErr = validation?.issues.some(
                    (iss) => iss.shot_id === s.id && iss.severity === 'error',
                  )
                  return (
                    <option key={s.id} value={s.id}>
                      {hasErr ? '⚠ ' : ''}#{String(s.index).padStart(2, '0')} ({s.start_s.toFixed(1)}–
                      {s.end_s.toFixed(1)}s) {s.visual_desc.slice(0, 22)}
                    </option>
                  )
                })}
              </select>
              <button
                type="button"
                disabled={selectedIndex < 0 || selectedIndex >= shots.length - 1}
                onClick={() => {
                  const next = shots[selectedIndex + 1]
                  if (next) {
                    onSelectShotId(next.id)
                    onSeek(next.start_s)
                  }
                }}
                title="下一镜"
                className="rounded border border-hairline bg-canvas p-1.5 text-muted hover:border-amber-cinema/60 hover:text-ink disabled:opacity-35"
              >
                <ChevronRight className="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                disabled={step2Locked || busyAction !== null}
                onClick={handleAddDefaultShot}
                title="加一镜或自动拆分"
                className="flex shrink-0 items-center gap-1 rounded border border-hairline bg-elevated px-2 py-1.5 text-[11px] text-ink hover:border-amber-cinema/60 disabled:opacity-45"
              >
                <Plus className="h-3 w-3" />
                加镜
              </button>
            </div>
          )}

          {draftShot ? (
            <div className="space-y-3 rounded-lg border border-hairline bg-canvas p-3.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="mono-num font-semibold text-amber-cinema">
                    镜头 #{String(draftShot.index).padStart(2, '0')}
                  </span>
                  <span className="mono-num text-[11px] text-muted">
                    {draftShot.start_s.toFixed(2)}s – {draftShot.end_s.toFixed(2)}s
                  </span>
                </div>

                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    disabled={step2Locked}
                    onClick={() => void handleSplitShot()}
                    title="拆分两镜"
                    className="rounded border border-hairline bg-console p-1 text-muted hover:text-ink disabled:opacity-35"
                  >
                    <Scissors className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    disabled={step2Locked || shots.length <= 1}
                    onClick={() => void handleDeleteShot()}
                    title="删除当前镜"
                    className="rounded border border-hairline bg-console p-1 text-muted hover:text-rose-300 disabled:opacity-35"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={() => setShotAdvancedOpen(true)}
                    className="flex items-center gap-1 rounded border border-amber-cinema/45 bg-amber-cinema/10 px-2 py-1 text-[11px] font-medium text-amber-cinema hover:bg-amber-cinema/20"
                  >
                    <SlidersHorizontal className="h-3 w-3" />
                    参数与转场
                  </button>
                </div>
              </div>

              {/* Parameter summary chips */}
              <div className="flex flex-wrap gap-1.5 text-[10px]">
                <span className="rounded bg-console px-2 py-0.5 text-ink">
                  {SHOT_SIZE_LABELS[draftShot.shot_size] || draftShot.shot_size}
                </span>
                <span className="rounded bg-console px-2 py-0.5 text-ink">
                  {CAMERA_MOVE_LABELS[draftShot.camera_move] || draftShot.camera_move}
                </span>
                <span className="rounded bg-console px-2 py-0.5 text-muted">
                  入 {TRANSITION_LABELS[draftShot.transition_in.type] || draftShot.transition_in.type} / 出{' '}
                  {TRANSITION_LABELS[draftShot.transition_out.type] || draftShot.transition_out.type}
                </span>
                <span className="rounded bg-violet-500/15 px-2 py-0.5 text-violet-200">
                  {formatVideoStrategyBadge(
                    draftShot.keyframe_strategy.count,
                    draftShot.keyframe_strategy.video_mode,
                  )}
                </span>
              </div>

              <div>
                <label className="mb-1 block text-muted">画面分镜描写</label>
                <textarea
                  rows={5}
                  disabled={step2Locked}
                  value={draftShot.visual_desc}
                  onChange={(e) => setDraftShot({ ...draftShot, visual_desc: e.target.value })}
                  className="w-full resize-y rounded border border-hairline bg-console px-2.5 py-2 leading-relaxed text-ink focus:border-amber-cinema focus:outline-none disabled:opacity-55"
                />
              </div>

              <div>
                <label className="mb-1 block text-muted">对应歌词 / 段落提示</label>
                <input
                  type="text"
                  disabled={step2Locked}
                  value={draftShot.lyric}
                  onChange={(e) => setDraftShot({ ...draftShot, lyric: e.target.value })}
                  className="w-full rounded border border-hairline bg-console px-2.5 py-1.5 text-ink focus:border-amber-cinema focus:outline-none disabled:opacity-55"
                />
              </div>

              <button
                type="button"
                disabled={step2Locked || busyAction !== null || !shotDirty}
                onClick={() => void handleSaveSingleShot()}
                className={`flex w-full items-center justify-center gap-1.5 rounded py-2 font-semibold transition disabled:opacity-45 ${
                  shotDirty
                    ? 'bg-amber-cinema text-canvas hover:brightness-110'
                    : 'border border-hairline bg-console text-muted'
                }`}
              >
                <Save className="h-3.5 w-3.5" />
                {busyAction === 'save' ? '保存中...' : shotDirty ? '保存镜头修改' : '当前镜头已保存'}
              </button>
            </div>
          ) : (
            <div className="rounded-lg border border-dashed border-hairline bg-canvas p-8 text-center text-muted">
              当前暂无分镜脚本，点击上方「生成分镜」或直接使用右侧「AI 全自动委托」。
            </div>
          )}
        </div>

        <StageLockFooter
          step={2}
          nextStepLabel="第 3 步关键帧"
          lockInfo={effectiveLocks.step2}
          stageLocks={effectiveLocks}
          readinessSummary={
            shots.length > 0
              ? `共 ${shots.length} 镜 · ${errorIssues.length} 阻断错误`
              : '尚无分镜'
          }
          canLock={shots.length > 0 && errorIssues.length === 0}
          blockReason={
            shots.length === 0
              ? '请先生成分镜'
              : errorIssues.length > 0
                ? `需先修复 ${errorIssues.length} 处错误`
                : null
          }
          busyAction={busyAction}
          onToggleLock={async (locked) => {
            if (locked && shotDirty) {
              await handleSaveSingleShot()
            }
            await onToggleStageLock(2, locked)
          }}
          onGoToStep={onGoToStep}
          onOpenAutopilot={onOpenAutopilot}
        />

        <ShotAdvancedModal
          open={shotAdvancedOpen}
          shot={draftShot}
          beats={music?.beats ?? []}
          canMergeNext={selectedIndex >= 0 && selectedIndex < shots.length - 1}
          locked={step2Locked}
          busyAction={busyAction}
          onClose={() => setShotAdvancedOpen(false)}
          onSaveShot={saveUpdatedShot}
          onMergeWithNext={handleMergeWithNext}
        />

        <ValidationIssuesModal
          open={validationModalOpen}
          validation={validation}
          shots={shots}
          busyAction={busyAction}
          onClose={() => setValidationModalOpen(false)}
          onLocateShot={(s) => {
            onSelectShotId(s.id)
            onSeek(s.start_s)
          }}
          onDeleteShot={handleDeleteShot}
        />
      </div>
    )
  }

  // =====================================================================
  // STEP 3: Keyframes (Gate + 3-Column Workbench)
  // =====================================================================
  if (step === 3) {
    if (!effectiveLocks.step2.locked && !storyboard?.approved) {
      const canLockPrev =
        effectiveLocks.step1.locked &&
        shots.length > 0 &&
        (validation?.error_count ?? 0) === 0
      return (
        <StageGateBanner
          currentStep={3}
          requiredStep={2}
          requiredTitle="2. 文字分镜精修"
          reason="在进入关键帧规划与生图前，请先确认锁定第 2 步文字分镜定稿（确保时间轴与画面描述不再大幅改动）。"
          canQuickLockPrev={canLockPrev}
          busyAction={busyAction}
          onGoToRequired={() => onGoToStep(2)}
          onQuickLockPrev={canLockPrev ? () => onToggleStageLock(2, true) : undefined}
          onOpenAutopilot={onOpenAutopilot}
        />
      )
    }

    return (
      <KeyframeWorkbenchPanel
        projectSlug={project.slug}
        aspectRatio={brief.aspect_ratio || project.aspect_ratio}
        storyboard={storyboard}
        stageLocks={effectiveLocks}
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
        onSelectGalleryReference={onSelectGalleryReference}
        onOpenRefLibrary={onOpenRefLibrary}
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
        onConfirmAllKeyframes={onConfirmAllKeyframes}
        onToggleStageLock={onToggleStageLock}
        onOpenAutopilot={onOpenAutopilot}
      />
    )
  }

  // =====================================================================
  // STEP 4: Video Generation & Transitions (Gate + Workbench)
  // =====================================================================
  if (step === 4) {
    if (!effectiveLocks.step3.locked) {
      return (
        <StageGateBanner
          currentStep={4}
          requiredStep={3}
          requiredTitle="3. 关键帧定稿锁定"
          reason="在渲染动态分镜视频前，请先在第 3 步确认锁定全片关键帧图片（保证 MiniMax H3 图生视频驱动图准确一致）。"
          canQuickLockPrev={false}
          busyAction={busyAction}
          onGoToRequired={() => onGoToStep(3)}
          onOpenAutopilot={onOpenAutopilot}
        />
      )
    }

    return (
      <VideoWorkbenchPanel
        projectSlug={project.slug}
        aspectRatio={brief.aspect_ratio || project.aspect_ratio}
        storyboard={storyboard}
        stageLocks={effectiveLocks}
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
        onToggleStageLock={onToggleStageLock}
        onOpenAutopilot={onOpenAutopilot}
      />
    )
  }

  // =====================================================================
  // STEP 5: Final Export Workbench (Gate + Assembly / Preview / Download)
  // =====================================================================
  const l3Count = shots.filter((s) => s.media_level === 'L3').length

  if (!effectiveLocks.step4.locked) {
    return (
      <StageGateBanner
        currentStep={5}
        requiredStep={4}
        requiredTitle="4. 分镜视频生成与转场"
        reason="请先在第 4 步生成并确认锁定本片视频片段（至少完成 1 镜 L3 成片），再进入最终导出口径汇总。"
        canQuickLockPrev={effectiveLocks.step3.locked && l3Count > 0}
        busyAction={busyAction}
        onGoToRequired={() => onGoToStep(4)}
        onQuickLockPrev={
          effectiveLocks.step3.locked && l3Count > 0 ? () => onToggleStageLock(4, true) : undefined
        }
        onOpenAutopilot={onOpenAutopilot}
      />
    )
  }

  return (
    <div className="flex h-full flex-col overflow-hidden border-l border-hairline bg-canvas p-4">
      <ExportWorkbenchPanel
        projectSlug={project.slug}
        aspectRatio={brief.aspect_ratio || project.aspect_ratio}
        hasAudio={Boolean(project.audio_file)}
        hasLyrics={Boolean(music?.lyrics?.length)}
        shots={shots}
        stageLocks={effectiveLocks}
        onGoToStep={onGoToStep}
      />
    </div>
  )
}
