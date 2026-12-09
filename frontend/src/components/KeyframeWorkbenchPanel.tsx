import { useEffect, useMemo, useRef, useState } from 'react'
import {
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Database,
  Film,
  ImagePlus,
  Loader2,
  Plus,
  Save,
  Sparkles,
  Wand2,
  X,
} from 'lucide-react'
import type {
  KeyframeItem,
  KeyframeStrategy,
  PipelineStep,
  RefCandidateItem,
  RefRole,
  ResolvedShot,
  StageLocks,
  StoryboardDocument,
  VideoJobState,
} from '../types/studio'
import { StageLockFooter } from './StageLockFooter'
import {
  KEYFRAME_ROLE_ORDER,
  defaultKeyframeTemplate,
  keyframeStatusBadge,
  resolveKeyframeReferences,
  resolveShotSharedReferences,
  shotOptionStatusTag,
  MAX_KEYFRAME_REFS,
} from '../utils/keyframes'
import {
  CAMERA_MOVE_LABELS,
  KEYFRAME_ROLE_LABELS,
  SHOT_SIZE_LABELS,
  VIDEO_MODE_META,
  type VideoMode,
  formatVideoStrategyBadge,
  strategyCountForMode,
} from '../utils/labels'
import { KeyframeDetailPane } from './KeyframeDetailPane'
import { WebRefSearchModal } from './WebRefSearchModal'

export {
  MAX_KEYFRAME_REFS,
  KEYFRAME_ROLE_ORDER,
  normalizeCandidatePreviewUrl,
  resolveKeyframeReferences,
  resolveShotSharedReferences,
} from '../utils/keyframes'

interface KeyframeWorkbenchPanelProps {
  projectSlug: string
  aspectRatio: '16:9' | '9:16'
  storyboard: StoryboardDocument | null
  stageLocks?: StageLocks
  shots: ResolvedShot[]
  selectedShot: ResolvedShot | null
  noProtagonist: boolean
  busyAction: string | null
  recommendInfo: {
    shotId: string
    summary: string
    model: string
  } | null
  onDismissRecommendInfo: () => void
  onSeek: (time: number) => void
  onSelectShotId: (shotId: string) => void
  onGoToStep: (step: PipelineStep) => void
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
  onSelectGalleryReference?: (
    shotId: string,
    kfId: string,
    galleryPath: string,
    label?: string,
  ) => Promise<void>
  onOpenRefLibrary?: () => void
  onUpdateKeyframeReference: (
    shotId: string,
    kfId: string,
    refId: string,
    payload: { label?: string; role?: RefRole; move?: 'up' | 'down' },
  ) => Promise<void>
  onUpscaleKeyframeReference: (shotId: string, kfId: string, refId?: string) => Promise<void>
  onClearKeyframeReference: (shotId: string, kfId: string, refId?: string) => Promise<void>
  genInfoByKf: Record<string, { usedReferenceCount: number; autoFusedReferences: boolean }>
  onOpenPromptCoCreate: (shotId: string, kfId: string) => void
  onSelectKeyframeImage: (
    shotId: string,
    kfId: string,
    selectedKeyframe: string | null,
    confirm: boolean,
  ) => Promise<void>
  activeVideoJob?: VideoJobState | null
  onGenerateShotVideo?: (shotId: string) => Promise<void>
  onPreviewShotInPlayer?: (shot: ResolvedShot) => void
  onConfirmAllKeyframes?: () => Promise<void>
  onToggleStageLock?: (step: 1 | 2 | 3 | 4, locked: boolean) => Promise<void>
  onOpenAutopilot?: () => void
}

type ListScope = 'all' | 'shot'
type ListFilter = 'all' | 'pending' | 'locked'

export function KeyframeWorkbenchPanel({
  projectSlug,
  aspectRatio,
  storyboard: _storyboard,
  stageLocks,
  shots,
  selectedShot,
  noProtagonist,
  busyAction,
  recommendInfo,
  onDismissRecommendInfo,
  onSeek,
  onSelectShotId,
  onGoToStep,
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
  genInfoByKf,
  onOpenPromptCoCreate,
  onSelectKeyframeImage,
  activeVideoJob = null,
  onGenerateShotVideo,
  onPreviewShotInPlayer,
  onConfirmAllKeyframes,
  onToggleStageLock,
  onOpenAutopilot,
}: KeyframeWorkbenchPanelProps) {
  const stageLocked = Boolean(stageLocks?.step3.locked)
  const [draftStrategy, setDraftStrategy] = useState<KeyframeStrategy>(
    selectedShot?.keyframe_strategy ?? { count: 1, video_mode: 'i2v', rationale: '' },
  )
  const [draftKeyframes, setDraftKeyframes] = useState<KeyframeItem[]>(selectedShot?.keyframes ?? [])
  const [selectedKfIdx, setSelectedKfIdx] = useState<number>(0)
  const [dirty, setDirty] = useState(false)

  const [listScope, setListScope] = useState<ListScope>('all')
  const [listFilter, setListFilter] = useState<ListFilter>('all')
  const [shotControlsOpen, setShotControlsOpen] = useState(true)

  const [webSearchTarget, setWebSearchTarget] = useState<{ shotId: string; kfId: string } | null>(
    null,
  )
  const [lightboxInfo, setLightboxInfo] = useState<{
    url: string
    caption: string
    shotId: string
    kfId: string
    selectedRel: string | null
  } | null>(null)

  const pendingKfIdRef = useRef<string | null>(null)
  const prevShotIdRef = useRef<string | null>(selectedShot?.id ?? null)
  const rowRefs = useRef<Record<string, HTMLButtonElement | null>>({})

  const serverSignature = selectedShot
    ? JSON.stringify({
        id: selectedShot.id,
        strategy: selectedShot.keyframe_strategy,
        keyframes: selectedShot.keyframes,
      })
    : ''

  useEffect(() => {
    if (selectedShot) {
      const nextKfs = selectedShot.keyframes ?? []
      setDraftStrategy(selectedShot.keyframe_strategy)
      setDraftKeyframes(nextKfs)
      const sameShot = prevShotIdRef.current === selectedShot.id
      prevShotIdRef.current = selectedShot.id
      const pendingId = pendingKfIdRef.current
      pendingKfIdRef.current = null
      if (pendingId) {
        const found = nextKfs.findIndex((k) => k.id === pendingId)
        setSelectedKfIdx(found >= 0 ? found : 0)
      } else if (sameShot) {
        setSelectedKfIdx((prev) => (nextKfs.length === 0 ? 0 : Math.min(prev, nextKfs.length - 1)))
      } else {
        setSelectedKfIdx(0)
      }
    } else {
      prevShotIdRef.current = null
      pendingKfIdRef.current = null
      setDraftStrategy({ count: 1, video_mode: 'i2v', rationale: '' })
      setDraftKeyframes([])
      setSelectedKfIdx(0)
    }
    setDirty(false)
  }, [serverSignature, selectedShot])

  const safeKfIdx =
    draftKeyframes.length === 0 ? -1 : Math.min(Math.max(0, selectedKfIdx), draftKeyframes.length - 1)
  const activeKf = safeKfIdx >= 0 ? draftKeyframes[safeKfIdx] : null

  useEffect(() => {
    if (!selectedShot) return
    const key = `${selectedShot.id}:${activeKf?.id || '__empty__'}`
    rowRefs.current[key]?.scrollIntoView({
      behavior: 'smooth',
      block: 'nearest',
    })
  }, [selectedShot?.id, activeKf?.id, listScope, listFilter])

  const selectedIndex = selectedShot ? shots.findIndex((s) => s.id === selectedShot.id) : -1
  const plannedShotsCount = shots.filter((s) => (s.keyframes?.length ?? 0) > 0).length
  const totalKeyframesCount = shots.reduce(
    (acc, s) => acc + (s.id === selectedShot?.id ? draftKeyframes.length : (s.keyframes?.length ?? 0)),
    0,
  )
  const confirmedPromptCount = shots.reduce((acc, s) => {
    const kfs = s.id === selectedShot?.id ? draftKeyframes : (s.keyframes ?? [])
    return acc + kfs.filter((kf) => Boolean(kf.prompt_confirmed)).length
  }, 0)
  const generatedImagesCount = shots.reduce((acc, s) => {
    const kfs = s.id === selectedShot?.id ? draftKeyframes : (s.keyframes ?? [])
    return acc + kfs.filter((kf) => Boolean(kf.selected_keyframe)).length
  }, 0)
  const confirmedImagesCount = shots.reduce((acc, s) => {
    const kfs = s.id === selectedShot?.id ? draftKeyframes : (s.keyframes ?? [])
    return acc + kfs.filter((kf) => Boolean(kf.selected_keyframe) && Boolean(kf.image_confirmed)).length
  }, 0)
  const unconfirmedReadyCount = Math.max(0, generatedImagesCount - confirmedImagesCount)
  const readyShotsForStep4 = shots.filter((s) => {
    const mode = s.keyframe_strategy.video_mode
    if (mode === 't2v') return true
    const kfs = [...(s.id === selectedShot?.id ? draftKeyframes : (s.keyframes ?? []))]
      .map((kf, idx) => ({ kf, idx }))
      .sort((a, b) => (KEYFRAME_ROLE_ORDER[a.kf.role] ?? 1) - (KEYFRAME_ROLE_ORDER[b.kf.role] ?? 1) || a.idx - b.idx)
      .map((x) => x.kf)
    const need = mode === 'fl2v' ? 2 : 1
    const withFiles = kfs.filter((k) => Boolean(k.selected_keyframe))
    if (withFiles.length < need) return Boolean(s.preview_video_url) || s.preview_keyframe_urls.length >= need
    if (mode === 'fl2v') return Boolean(withFiles[0]?.image_confirmed) && Boolean(withFiles[withFiles.length - 1]?.image_confirmed)
    return Boolean(withFiles[0]?.image_confirmed)
  }).length
  const allShotsReadyForLock = shots.length > 0 && readyShotsForStep4 === shots.length

  function toProjectMediaUrl(relPath: string | null | undefined): string | null {
    if (!relPath) return null
    return `/api/projects/${projectSlug}/media/${relPath.replace(/^\/+/, '')}`
  }

  async function ensureSyncedToServer(): Promise<void> {
    if (!selectedShot || !dirty) return
    await onUpdateShotKeyframes(selectedShot.id, {
      keyframe_strategy: draftStrategy,
      keyframes: draftKeyframes,
    })
  }

  async function selectShotAt(idx: number) {
    if (idx < 0 || idx >= shots.length) return
    const target = shots[idx]
    if (target.id !== selectedShot?.id && dirty) {
      await ensureSyncedToServer()
    }
    pendingKfIdRef.current = null
    onSelectShotId(target.id)
    onSeek(target.start_s)
  }

  async function handlePickKeyframeRow(
    shot: ResolvedShot,
    kf: KeyframeItem | null,
    kfIdxInShot: number,
  ) {
    if (shot.id !== selectedShot?.id && dirty) {
      await ensureSyncedToServer()
    }
    pendingKfIdRef.current = kf?.id ?? null
    if (shot.id === selectedShot?.id) {
      setSelectedKfIdx(kfIdxInShot >= 0 && kfIdxInShot < draftKeyframes.length ? kfIdxInShot : 0)
      pendingKfIdRef.current = null
    } else {
      onSelectShotId(shot.id)
    }

    const dur = Math.max(0.1, shot.end_s - shot.start_s)
    const targetTime =
      !kf || kf.role === 'first_frame'
        ? shot.start_s + Math.min(0.02, dur * 0.05)
        : kf.role === 'last_frame'
          ? shot.start_s + dur * 0.72
          : shot.start_s + dur * 0.45
    onSeek(Number(targetTime.toFixed(3)))
  }

  function updateDraftKeyframe(idx: number, patch: Partial<KeyframeItem>) {
    setDraftKeyframes((prev) => prev.map((item, i) => (i === idx ? { ...item, ...patch } : item)))
    setDirty(true)
  }

  function handleAddKeyframe() {
    if (!selectedShot || draftKeyframes.length >= 4) return
    const nextIdx = draftKeyframes.length
    const nextList = [...draftKeyframes, defaultKeyframeTemplate(selectedShot, nextIdx)]
    const nextStrategy: KeyframeStrategy = {
      ...draftStrategy,
      count: Math.max(1, Math.min(4, nextList.length)),
      video_mode:
        nextList.length >= 2 && draftStrategy.video_mode === 'i2v'
          ? 'fl2v'
          : draftStrategy.video_mode,
    }
    setDraftKeyframes(nextList)
    setDraftStrategy(nextStrategy)
    setSelectedKfIdx(nextIdx)
    setDirty(true)
  }

  function handleRemoveKeyframe(idx: number) {
    const nextList = draftKeyframes.filter((_, i) => i !== idx)
    const nextStrategy: KeyframeStrategy = {
      ...draftStrategy,
      count: Math.max(1, Math.min(4, nextList.length || 1)),
    }
    setDraftKeyframes(nextList)
    setDraftStrategy(nextStrategy)
    setSelectedKfIdx((prev) =>
      nextList.length === 0 ? 0 : Math.min(prev > idx ? prev - 1 : prev, nextList.length - 1),
    )
    setDirty(true)
  }

  async function handleCommitKeyframes(nextList: KeyframeItem[]) {
    if (!selectedShot) return
    setDraftKeyframes(nextList)
    await onUpdateShotKeyframes(selectedShot.id, {
      keyframe_strategy: draftStrategy,
      keyframes: nextList,
    })
  }

  const recommendingThisShot = busyAction === 'recommend_keyframes'
  const savingKeyframes = busyAction === 'save_keyframes'
  const batchGeneratingThisShot = busyAction === 'generate_all_prompts'
  const batchGeneratingImages = busyAction === 'gen_shot_imgs'
  const confirmedFramesInShot = draftKeyframes.filter((kf) => Boolean(kf.prompt_confirmed))
  const hasMissingConfirmedImages = confirmedFramesInShot.some((kf) => !kf.selected_keyframe)
  const shotSharedRefs = resolveShotSharedReferences(draftKeyframes)
  const hasMissingPrompts = draftKeyframes.some(
    (kf) => Boolean(kf.desc.trim()) && !Boolean(kf.image_prompt?.trim()),
  )
  const hasAnyPrompts = draftKeyframes.some((kf) => Boolean(kf.image_prompt?.trim()))
  const activeRecommendNotice =
    recommendInfo && selectedShot && recommendInfo.shotId === selectedShot.id ? recommendInfo : null

  const groupedShotRows = useMemo(() => {
    const targetShots =
      listScope === 'shot' ? (selectedShot ? [selectedShot] : []) : shots
    return targetShots
      .map((shot) => {
        const kfs = shot.id === selectedShot?.id ? draftKeyframes : (shot.keyframes ?? [])
        const entries = kfs
          .map((kf, kfIdx) => ({ kf, kfIdx, badge: keyframeStatusBadge(kf) }))
          .filter(({ badge }) => {
            if (listFilter === 'locked') return badge.isLocked
            if (listFilter === 'pending') return !badge.isLocked
            return true
          })
        const showEmptyPlaceholder =
          kfs.length === 0 && (listFilter === 'all' || listFilter === 'pending')
        return {
          shot,
          kfsCount: kfs.length,
          entries,
          showEmptyPlaceholder,
        }
      })
      .filter((group) => group.entries.length > 0 || group.showEmptyPlaceholder)
  }, [listScope, listFilter, shots, selectedShot, draftKeyframes])

  // Live lookup for WebRefSearchModal so results & attached refs update immediately
  const liveWebSearchShot = webSearchTarget
    ? shots.find((s) => s.id === webSearchTarget.shotId) ?? null
    : null
  const liveWebSearchKf = liveWebSearchShot
    ? (liveWebSearchShot.id === selectedShot?.id
        ? draftKeyframes
        : liveWebSearchShot.keyframes
      ).find((k) => k.id === webSearchTarget?.kfId) ?? null
    : null
  const liveWebSearchKfIdx =
    liveWebSearchShot && liveWebSearchKf
      ? (liveWebSearchShot.id === selectedShot?.id
          ? draftKeyframes
          : liveWebSearchShot.keyframes
        ).findIndex((k) => k.id === liveWebSearchKf.id)
      : -1

  // Live confirmation state for Lightbox overlay
  const liveLightboxKf = lightboxInfo
    ? (lightboxInfo.shotId === selectedShot?.id
        ? draftKeyframes
        : shots.find((s) => s.id === lightboxInfo.shotId)?.keyframes ?? []
      ).find((k) => k.id === lightboxInfo.kfId) ?? null
    : null

  return (
    <div className="relative h-full min-h-0 border-l border-hairline bg-console text-xs">
      <div className="grid h-full min-h-0 grid-cols-1 lg:grid-cols-[minmax(300px,46%)_minmax(340px,54%)]">
        {/* COLUMN 2: Whole-Shot Controls + All Keyframes Browser */}
        <div className="flex min-h-0 flex-col border-b border-hairline bg-console lg:border-b-0 lg:border-r">
          {/* Header & Progress Strip */}
          <div className="shrink-0 space-y-2 border-b border-hairline px-3 py-2.5">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-ink">3. 关键帧总览与整镜操作</h2>
              {onOpenRefLibrary && shots.length > 0 && (
                <button
                  type="button"
                  onClick={onOpenRefLibrary}
                  className="flex shrink-0 items-center gap-1 rounded border border-blue-400/45 bg-blue-500/15 px-2 py-1 text-[10px] font-medium text-blue-200 transition hover:bg-blue-500/25"
                >
                  <Database className="h-3 w-3" />
                  参考图库匹配
                </button>
              )}
            </div>

            {shots.length > 0 && (
              <div className="grid grid-cols-3 gap-1.5 text-center">
                <div className="rounded border border-hairline bg-canvas px-2 py-1">
                  <span className="text-[10px] text-muted">已规划镜 </span>
                  <span className="mono-num font-semibold text-ink">
                    {plannedShotsCount}/{shots.length}
                  </span>
                </div>
                <div className="rounded border border-hairline bg-canvas px-2 py-1">
                  <span className="text-[10px] text-muted">定稿词 </span>
                  <span className="mono-num font-semibold text-amber-cinema">
                    {confirmedPromptCount}/{totalKeyframesCount || 0}
                  </span>
                </div>
                <div className="rounded border border-hairline bg-canvas px-2 py-1">
                  <span className="text-[10px] text-muted">已出图 </span>
                  <span className="mono-num font-semibold text-emerald-300">
                    {generatedImagesCount}/{totalKeyframesCount || 0}
                  </span>
                </div>
              </div>
            )}
          </div>

          {!shots.length ? (
            <div className="p-4">
              <div className="rounded border border-dashed border-hairline bg-canvas p-5 text-center text-muted">
                尚未生成文字分镜，请先前往第 1 或第 2 步使用千问生成分镜脚本。
              </div>
            </div>
          ) : (
            <>
              {/* Whole-Shot Operation Zone */}
              {selectedShot && (
                <div className="shrink-0 space-y-2 border-b border-hairline bg-canvas/45 px-3 py-2.5">
                  {/* Shot Selector Bar */}
                  <div className="flex items-center gap-1">
                    <button
                      type="button"
                      disabled={selectedIndex <= 0}
                      onClick={() => selectShotAt(selectedIndex - 1)}
                      title="上一镜"
                      className="rounded border border-hairline bg-canvas p-1 text-muted hover:border-amber-cinema/60 hover:text-ink disabled:opacity-35"
                    >
                      <ChevronLeft className="h-3.5 w-3.5" />
                    </button>
                    <select
                      aria-label="选择文字分镜镜头"
                      value={selectedShot.id}
                      onChange={(e) => {
                        const idx = shots.findIndex((s) => s.id === e.target.value)
                        if (idx >= 0) selectShotAt(idx)
                      }}
                      className="min-w-0 flex-1 rounded border border-hairline bg-canvas px-2 py-1 text-xs text-ink focus:border-amber-cinema focus:outline-none"
                    >
                      {shots.map((s) => (
                        <option key={s.id} value={s.id}>
                          #{String(s.index).padStart(2, '0')} ({s.start_s.toFixed(1)}–
                          {s.end_s.toFixed(1)}s · {shotOptionStatusTag(s)}) {s.visual_desc.slice(0, 18)}
                        </option>
                      ))}
                    </select>
                    <button
                      type="button"
                      disabled={selectedIndex < 0 || selectedIndex >= shots.length - 1}
                      onClick={() => selectShotAt(selectedIndex + 1)}
                      title="下一镜"
                      className="rounded border border-hairline bg-canvas p-1 text-muted hover:border-amber-cinema/60 hover:text-ink disabled:opacity-35"
                    >
                      <ChevronRight className="h-3.5 w-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => setShotControlsOpen((v) => !v)}
                      title={shotControlsOpen ? '折叠整镜操作区' : '展开整镜操作区'}
                      className="rounded border border-hairline bg-canvas p-1 text-muted hover:text-ink"
                    >
                      {shotControlsOpen ? (
                        <ChevronUp className="h-3.5 w-3.5" />
                      ) : (
                        <ChevronDown className="h-3.5 w-3.5" />
                      )}
                    </button>
                  </div>

                  {dirty && (
                    <div className="flex items-center justify-between rounded border border-amber-cinema/40 bg-amber-cinema/10 px-2.5 py-1">
                      <span className="text-[11px] text-amber-cinema">本镜关键帧草稿有未保存修改</span>
                      <button
                        type="button"
                        disabled={busyAction !== null}
                        onClick={ensureSyncedToServer}
                        className="flex items-center gap-1 rounded bg-amber-cinema px-2 py-0.5 text-[11px] font-semibold text-canvas hover:brightness-110 disabled:opacity-45"
                      >
                        <Save className="h-3 w-3" />
                        {savingKeyframes ? '保存中...' : '保存改动'}
                      </button>
                    </div>
                  )}

                  {shotControlsOpen && (
                    <div className="space-y-2">
                      {/* Compact shot brief & meta */}
                      <div className="rounded border border-hairline/70 bg-canvas px-2.5 py-1.5">
                        <div className="flex items-center justify-between gap-2 text-[10px] text-muted">
                          <span className="font-medium text-amber-cinema">
                            第 {selectedShot.index} 镜 ·{' '}
                            {(selectedShot.end_s - selectedShot.start_s).toFixed(1)}s
                          </span>
                          <span className="truncate">
                            {SHOT_SIZE_LABELS[selectedShot.shot_size] || selectedShot.shot_size} ·{' '}
                            {CAMERA_MOVE_LABELS[selectedShot.camera_move] || selectedShot.camera_move}
                          </span>
                        </div>
                        <p className="mt-0.5 line-clamp-2 text-[11px] leading-snug text-ink/90">
                          {selectedShot.visual_desc}
                        </p>
                      </div>

                      {/* Strategy + AI Recommend + Add Frame */}
                      <div className="flex flex-wrap items-center gap-1.5">
                        <select
                          aria-label="选择生图与生视频方式"
                          disabled={stageLocked}
                          value={draftStrategy.video_mode}
                          onChange={(e) => {
                            const nextMode = e.target.value as VideoMode
                            setDraftStrategy({
                              ...draftStrategy,
                              video_mode: nextMode,
                              count: strategyCountForMode(nextMode),
                            })
                            setDirty(true)
                          }}
                          title={VIDEO_MODE_META[draftStrategy.video_mode]?.description}
                          className="min-w-0 flex-1 rounded border border-hairline bg-canvas px-2 py-1 text-[11px] text-ink focus:border-amber-cinema focus:outline-none disabled:opacity-50"
                        >
                          <option value="i2v">{VIDEO_MODE_META.i2v.selectLabel}</option>
                          <option value="fl2v">{VIDEO_MODE_META.fl2v.selectLabel}</option>
                          <option value="t2v">{VIDEO_MODE_META.t2v.selectLabel}</option>
                        </select>

                        <button
                          type="button"
                          disabled={stageLocked || busyAction !== null || draftKeyframes.length >= 4}
                          onClick={handleAddKeyframe}
                          className="flex shrink-0 items-center gap-1 rounded border border-hairline bg-canvas px-2 py-1 text-[11px] text-ink hover:border-amber-cinema/60 disabled:opacity-45"
                        >
                          <Plus className="h-3 w-3" />
                          加一帧
                        </button>

                        <button
                          type="button"
                          disabled={stageLocked || busyAction !== null}
                          onClick={() => onRecommendShotKeyframes(selectedShot.id)}
                          title="由千问结合本镜分镜、前后镜衔接与导演简报，自动推荐关键帧数与描述"
                          className="flex shrink-0 items-center gap-1 rounded bg-amber-cinema px-2.5 py-1 text-[11px] font-semibold text-canvas hover:brightness-110 disabled:opacity-45"
                        >
                          {recommendingThisShot ? (
                            <Loader2 className="h-3 w-3 animate-spin" />
                          ) : (
                            <Sparkles className="h-3 w-3" />
                          )}
                          {recommendingThisShot ? '推荐中...' : 'AI 推荐'}
                        </button>
                      </div>

                      {activeRecommendNotice && (
                        <div className="rounded border border-amber-cinema/40 bg-amber-cinema/10 px-2.5 py-1.5 text-[11px]">
                          <div className="flex items-center justify-between gap-2 font-medium text-amber-cinema">
                            <span className="flex items-center gap-1">
                              <Sparkles className="h-3 w-3" />
                              AI 关键帧方案已生成
                            </span>
                            <button
                              type="button"
                              onClick={onDismissRecommendInfo}
                              className="rounded p-0.5 text-amber-cinema/80 hover:bg-amber-cinema/20"
                            >
                              <X className="h-3 w-3" />
                            </button>
                          </div>
                          <p className="mt-0.5 line-clamp-3 leading-relaxed text-ink/90">
                            {activeRecommendNotice.summary}
                          </p>
                        </div>
                      )}

                      {/* Batch Prompt Actions for Current Shot */}
                      {draftKeyframes.length >= 2 && (hasMissingPrompts || hasAnyPrompts) && (
                        <div className="flex items-center gap-1.5">
                          {hasMissingPrompts ? (
                            <>
                              <button
                                type="button"
                                disabled={
                                  busyAction !== null || !draftKeyframes.some((kf) => kf.desc.trim())
                                }
                                onClick={async () => {
                                  await ensureSyncedToServer()
                                  await onGenerateAllShotPrompts(selectedShot.id, false)
                                }}
                                className="flex flex-1 items-center justify-center gap-1 rounded border border-emerald-500/45 bg-emerald-500/15 py-1 text-[11px] font-medium text-emerald-300 hover:bg-emerald-500/25 disabled:opacity-45"
                              >
                                {batchGeneratingThisShot ? (
                                  <Loader2 className="h-3 w-3 animate-spin" />
                                ) : (
                                  <Wand2 className="h-3 w-3" />
                                )}
                                {batchGeneratingThisShot ? '生成中...' : '生成本镜缺失提示词'}
                              </button>
                              {hasAnyPrompts && (
                                <button
                                  type="button"
                                  disabled={
                                    busyAction !== null || !draftKeyframes.some((kf) => kf.desc.trim())
                                  }
                                  onClick={async () => {
                                    await ensureSyncedToServer()
                                    await onGenerateAllShotPrompts(selectedShot.id, true)
                                  }}
                                  className="shrink-0 rounded border border-amber-cinema/50 bg-amber-cinema/15 px-2.5 py-1 text-[11px] font-medium text-amber-cinema hover:bg-amber-cinema/25 disabled:opacity-45"
                                >
                                  全部重写
                                </button>
                              )}
                            </>
                          ) : (
                            <button
                              type="button"
                              disabled={
                                busyAction !== null || !draftKeyframes.some((kf) => kf.desc.trim())
                              }
                              onClick={async () => {
                                await ensureSyncedToServer()
                                await onGenerateAllShotPrompts(selectedShot.id, true)
                              }}
                              className="flex w-full items-center justify-center gap-1.5 rounded border border-amber-cinema/50 bg-amber-cinema/15 py-1 text-[11px] font-medium text-amber-cinema hover:bg-amber-cinema/25 disabled:opacity-45"
                            >
                              {batchGeneratingThisShot ? (
                                <Loader2 className="h-3 w-3 animate-spin" />
                              ) : (
                                <Wand2 className="h-3 w-3" />
                              )}
                              {batchGeneratingThisShot
                                ? '正重写本镜全部提示词...'
                                : shotSharedRefs.length > 0
                                  ? `结合 ${shotSharedRefs.length} 张参考图重写本镜 ${draftKeyframes.length} 帧提示词`
                                  : `全部重写本镜提示词（共 ${draftKeyframes.length} 帧）`}
                            </button>
                          )}
                        </div>
                      )}

                      {/* Batch Image Generation for Current Shot */}
                      {confirmedFramesInShot.length > 0 && (
                        <button
                          type="button"
                          disabled={busyAction !== null}
                          onClick={async () => {
                            await ensureSyncedToServer()
                            await onGenerateShotKeyframeImages(selectedShot.id, !hasMissingConfirmedImages)
                          }}
                          className="flex w-full items-center justify-center gap-1.5 rounded bg-emerald-500 py-1.5 text-[11px] font-semibold text-canvas hover:brightness-110 disabled:opacity-45"
                        >
                          {batchGeneratingImages ? (
                            <Loader2 className="h-3.5 w-3.5 animate-spin" />
                          ) : (
                            <ImagePlus className="h-3.5 w-3.5" />
                          )}
                          {batchGeneratingImages
                            ? 'MiniMax H3 批量生图中...'
                            : hasMissingConfirmedImages
                              ? `批量生成本镜已定稿关键帧图（${confirmedFramesInShot.length} 帧）`
                              : '全部重生成本镜已定稿关键帧图'}
                        </button>
                      )}

                      {/* Compact Step 3 -> Step 4 Handoff Strip */}
                      {(() => {
                        const videoMode = selectedShot.keyframe_strategy.video_mode
                        const kfCount = selectedShot.preview_keyframe_urls.length
                        const canMakeVideo =
                          videoMode === 't2v' || (videoMode === 'fl2v' ? kfCount >= 2 : kfCount >= 1)
                        if (!canMakeVideo) return null

                        const orderedKfs = [...draftKeyframes]
                          .map((item, idx) => ({ item, idx }))
                          .sort(
                            (a, b) =>
                              (KEYFRAME_ROLE_ORDER[a.item.role] ?? 1) -
                                (KEYFRAME_ROLE_ORDER[b.item.role] ?? 1) || a.idx - b.idx,
                          )
                          .map((x) => x.item)
                        const requiredKfs =
                          videoMode === 't2v'
                            ? []
                            : videoMode === 'fl2v'
                              ? orderedKfs.length >= 2
                                ? [orderedKfs[0], orderedKfs[orderedKfs.length - 1]]
                                : orderedKfs
                              : orderedKfs.slice(0, 1)
                        const unconfirmedKfs = requiredKfs.filter(
                          (item) => Boolean(item.selected_keyframe) && !Boolean(item.image_confirmed),
                        )
                        const allConfirmed =
                          videoMode === 't2v' ||
                          (requiredKfs.length > 0 &&
                            requiredKfs.every(
                              (item) => Boolean(item.selected_keyframe) && Boolean(item.image_confirmed),
                            ))
                        const isRendering =
                          Boolean(activeVideoJob) &&
                          (activeVideoJob?.status === 'queued' || activeVideoJob?.status === 'running')

                        return (
                          <div
                            className={`space-y-1.5 rounded border p-2 ${
                              allConfirmed
                                ? 'border-emerald-500/40 bg-emerald-500/10'
                                : 'border-amber-cinema/50 bg-amber-cinema/10'
                            }`}
                          >
                            <div className="flex items-center justify-between gap-2 text-[11px]">
                              <span
                                className={`flex items-center gap-1 font-medium ${
                                  allConfirmed ? 'text-emerald-300' : 'text-amber-cinema'
                                }`}
                              >
                                <Film className="h-3 w-3 shrink-0" />
                                <span className="truncate">
                                  {selectedShot.media_level === 'L3'
                                    ? '本镜已生成视频成片 (L3)'
                                    : allConfirmed
                                      ? '关键帧已锁定，可生视频'
                                      : '请先锁定首/尾关键帧再生视频'}
                                </span>
                              </span>
                              <button
                                type="button"
                                onClick={() => onGoToStep(4)}
                                className="shrink-0 text-[10px] font-medium text-amber-cinema hover:underline"
                              >
                                去第 4 步 →
                              </button>
                            </div>

                            {isRendering && activeVideoJob ? (
                              <div className="flex items-center justify-between text-[10px] text-amber-cinema">
                                <span className="flex items-center gap-1">
                                  <Loader2 className="h-3 w-3 animate-spin" />
                                  {activeVideoJob.stage}
                                </span>
                                <span className="mono-num font-semibold">
                                  {activeVideoJob.progress_pct}%
                                </span>
                              </div>
                            ) : selectedShot.media_level === 'L3' ? (
                              <div className="flex gap-1.5">
                                {onPreviewShotInPlayer && (
                                  <button
                                    type="button"
                                    onClick={() => onPreviewShotInPlayer(selectedShot)}
                                    className="flex-1 rounded bg-emerald-500 px-2 py-1 text-[10px] font-semibold text-canvas hover:brightness-110"
                                  >
                                    同步音乐预览
                                  </button>
                                )}
                                <button
                                  type="button"
                                  onClick={() => onGoToStep(4)}
                                  className="rounded border border-hairline bg-console px-2 py-1 text-[10px] text-ink hover:border-amber-cinema/60"
                                >
                                  第 4 步微调
                                </button>
                              </div>
                            ) : !allConfirmed && unconfirmedKfs.length > 0 ? (
                              <button
                                type="button"
                                disabled={busyAction !== null}
                                onClick={async () => {
                                  await ensureSyncedToServer()
                                  for (const item of unconfirmedKfs) {
                                    await onSelectKeyframeImage(
                                      selectedShot.id,
                                      item.id,
                                      item.selected_keyframe,
                                      true,
                                    )
                                  }
                                }}
                                className="flex w-full items-center justify-center gap-1 rounded bg-amber-cinema px-2 py-1 text-[10px] font-semibold text-canvas hover:brightness-110 disabled:opacity-45"
                              >
                                <Check className="h-3 w-3" />
                                一键锁定当前首/尾帧图片（{unconfirmedKfs.length} 张）
                              </button>
                            ) : (
                              onGenerateShotVideo && (
                                <button
                                  type="button"
                                  disabled={busyAction !== null}
                                  onClick={async () => {
                                    await onGenerateShotVideo(selectedShot.id)
                                    onGoToStep(4)
                                  }}
                                  className="flex w-full items-center justify-center gap-1 rounded bg-emerald-500 px-2 py-1 text-[10px] font-semibold text-canvas hover:brightness-110 disabled:opacity-45"
                                >
                                  <Film className="h-3 w-3" />
                                  生成本镜视频（快速预览）
                                </button>
                              )
                            )}
                          </div>
                        )
                      })()}

                    </div>
                  )}
                </div>
              )}

              {/* All Keyframes List Zone */}
              <div className="flex min-h-0 flex-1 flex-col">
                <div className="flex shrink-0 flex-wrap items-center justify-between gap-1.5 border-b border-hairline bg-console px-3 py-2">
                  <div className="flex items-center rounded border border-hairline bg-canvas p-0.5 text-[10px]">
                    <button
                      type="button"
                      onClick={() => setListScope('all')}
                      className={`rounded px-2 py-0.5 font-medium transition ${
                        listScope === 'all'
                          ? 'bg-amber-cinema text-canvas'
                          : 'text-muted hover:text-ink'
                      }`}
                    >
                      全片 ({totalKeyframesCount})
                    </button>
                    <button
                      type="button"
                      onClick={() => setListScope('shot')}
                      className={`rounded px-2 py-0.5 font-medium transition ${
                        listScope === 'shot'
                          ? 'bg-amber-cinema text-canvas'
                          : 'text-muted hover:text-ink'
                      }`}
                    >
                      本镜 ({draftKeyframes.length})
                    </button>
                  </div>

                  <div className="flex items-center gap-1 text-[10px]">
                    {(
                      [
                        { id: 'all', label: '全部' },
                        { id: 'pending', label: '待处理' },
                        { id: 'locked', label: '已锁定' },
                      ] as const
                    ).map((f) => (
                      <button
                        key={f.id}
                        type="button"
                        onClick={() => setListFilter(f.id)}
                        className={`rounded border px-1.5 py-0.5 transition ${
                          listFilter === f.id
                            ? 'border-amber-cinema/60 bg-amber-cinema/15 text-amber-cinema'
                            : 'border-hairline bg-canvas text-muted hover:text-ink'
                        }`}
                      >
                        {f.label}
                      </button>
                    ))}
                  </div>
                </div>

                <div className="min-h-0 flex-1 space-y-2.5 overflow-y-auto p-2.5">
                  {groupedShotRows.length === 0 ? (
                    <div className="rounded border border-dashed border-hairline bg-canvas p-5 text-center text-[11px] text-muted">
                      当前筛选条件下没有匹配的关键帧。
                    </div>
                  ) : (
                    groupedShotRows.map(({ shot, entries, showEmptyPlaceholder }) => {
                      const isCurrentShot = shot.id === selectedShot?.id
                      return (
                        <div key={shot.id} className="space-y-1">
                          {listScope === 'all' && (
                            <div className="flex items-center justify-between gap-2 px-1 pt-0.5 text-[10px]">
                              <div className="flex min-w-0 items-center gap-1.5">
                                <span
                                  className={`mono-num font-semibold ${
                                    isCurrentShot ? 'text-amber-cinema' : 'text-muted'
                                  }`}
                                >
                                  #{String(shot.index).padStart(2, '0')}
                                </span>
                                <span className="mono-num shrink-0 text-muted/80">
                                  {shot.start_s.toFixed(1)}–{shot.end_s.toFixed(1)}s
                                </span>
                                <span className="truncate text-muted">
                                  {shot.visual_desc}
                                </span>
                              </div>
                              <span className="shrink-0 text-[9px] text-muted/80">
                                {formatVideoStrategyBadge(
                                  shot.keyframe_strategy.count,
                                  shot.keyframe_strategy.video_mode,
                                )}
                              </span>
                            </div>
                          )}

                          {showEmptyPlaceholder ? (
                            <button
                              ref={(el) => {
                                rowRefs.current[`${shot.id}:__empty__`] = el
                              }}
                              type="button"
                              onClick={() => handlePickKeyframeRow(shot, null, -1)}
                              className={`flex w-full items-center justify-between rounded border border-dashed px-2.5 py-2 text-left text-[11px] transition ${
                                isCurrentShot
                                  ? 'border-amber-cinema bg-elevated text-amber-cinema'
                                  : 'border-hairline bg-canvas/70 text-muted hover:border-slate-500 hover:text-ink'
                              }`}
                            >
                              <span>暂无关键帧 · 点击进入右侧规划或手动添加</span>
                              <Plus className="h-3.5 w-3.5 shrink-0" />
                            </button>
                          ) : (
                            entries.map(({ kf, kfIdx, badge }) => {
                              const isSelectedRow = isCurrentShot && activeKf?.id === kf.id
                              const rowRefsList = resolveKeyframeReferences(kf)
                              const thumbUrl =
                                toProjectMediaUrl(kf.selected_keyframe) ||
                                toProjectMediaUrl(rowRefsList[0]?.path)
                              const rowKey = `${shot.id}:${kf.id}`

                              return (
                                <button
                                  key={rowKey}
                                  ref={(el) => {
                                    rowRefs.current[rowKey] = el
                                  }}
                                  type="button"
                                  onClick={() => handlePickKeyframeRow(shot, kf, kfIdx)}
                                  className={`group flex w-full items-center gap-2.5 rounded border p-1.5 text-left transition ${
                                    isSelectedRow
                                      ? 'border-amber-cinema bg-elevated shadow-sm ring-1 ring-amber-cinema/40'
                                      : 'border-hairline bg-canvas hover:border-slate-600'
                                  }`}
                                >
                                  <div className="relative h-10 w-16 shrink-0 overflow-hidden rounded border border-hairline bg-black/50">
                                    {thumbUrl ? (
                                      <img
                                        src={thumbUrl}
                                        alt={kf.desc || `帧 ${kfIdx + 1}`}
                                        className="h-full w-full object-cover"
                                      />
                                    ) : (
                                      <div className="flex h-full w-full items-center justify-center text-muted/60">
                                        <ImagePlus className="h-3.5 w-3.5" />
                                      </div>
                                    )}
                                    {badge.isLocked && (
                                      <span className="absolute bottom-0.5 right-0.5 rounded bg-emerald-500 px-1 text-[8px] font-bold text-canvas">
                                        ✓
                                      </span>
                                    )}
                                  </div>

                                  <div className="min-w-0 flex-1 space-y-0.5">
                                    <div className="flex items-center justify-between gap-1.5">
                                      <div className="flex items-center gap-1 truncate">
                                        <span className="mono-num font-semibold text-ink">
                                          帧{kfIdx + 1}
                                        </span>
                                        <span className="text-[10px] text-amber-cinema/90">
                                          {KEYFRAME_ROLE_LABELS[kf.role] || kf.role}
                                        </span>
                                        {rowRefsList.length > 0 && (
                                          <span className="mono-num rounded bg-blue-500/15 px-1 text-[9px] text-blue-300">
                                            参考{rowRefsList.length}
                                          </span>
                                        )}
                                      </div>
                                      <span
                                        className={`shrink-0 rounded border px-1 py-0 text-[9px] ${badge.className}`}
                                      >
                                        {badge.shortLabel}
                                      </span>
                                    </div>
                                    <p className="truncate text-[11px] text-muted">
                                      {kf.desc?.trim() || '（待补充关键帧画面描述）'}
                                    </p>
                                  </div>
                                </button>
                              )
                            })
                          )}
                        </div>
                      )
                    })
                  )}
                </div>
              </div>
            </>
          )}

          {onToggleStageLock && onOpenAutopilot && (
            <StageLockFooter
              step={3}
              nextStepLabel="第 4 步视频"
              lockInfo={stageLocks?.step3}
              stageLocks={stageLocks}
              readinessSummary={`视频就绪镜头 ${readyShotsForStep4}/${shots.length}${
                unconfirmedReadyCount > 0 ? ` · 待确认图 ${unconfirmedReadyCount} 张` : ''
              }`}
              canLock={allShotsReadyForLock}
              blockReason={
                shots.length === 0
                  ? '尚无分镜'
                  : !allShotsReadyForLock
                    ? `还有 ${shots.length - readyShotsForStep4} 镜待出图或确认`
                    : null
              }
              busyAction={busyAction}
              secondaryAction={
                unconfirmedReadyCount > 0 && onConfirmAllKeyframes && !stageLocked
                  ? {
                      label: `确认全部已出图 (${unconfirmedReadyCount})`,
                      loading: busyAction === 'confirm_all_kfs',
                      onClick: onConfirmAllKeyframes,
                    }
                  : undefined
              }
              onToggleLock={(locked) => onToggleStageLock(3, locked)}
              onGoToStep={onGoToStep}
              onOpenAutopilot={onOpenAutopilot}
            />
          )}
        </div>

        {/* COLUMN 3: Single Selected Keyframe Detail Inspector */}
        <div className="min-h-0 overflow-hidden bg-console">
          <KeyframeDetailPane
            aspectRatio={aspectRatio}
            stageLocked={stageLocked}
            selectedShot={selectedShot}
            activeKf={activeKf}
            activeKfIdx={safeKfIdx}
            draftKeyframes={draftKeyframes}
            draftStrategy={draftStrategy}
            shotSharedRefs={shotSharedRefs}
            noProtagonist={noProtagonist}
            busyAction={busyAction}
            genInfoByKf={genInfoByKf}
            toProjectMediaUrl={toProjectMediaUrl}
            onSelectKfIdx={(fIdx) => {
              setSelectedKfIdx(fIdx)
              if (selectedShot && draftKeyframes[fIdx]) {
                const targetKf = draftKeyframes[fIdx]
                const dur = Math.max(0.1, selectedShot.end_s - selectedShot.start_s)
                const t =
                  targetKf.role === 'first_frame'
                    ? selectedShot.start_s + Math.min(0.02, dur * 0.05)
                    : targetKf.role === 'last_frame'
                      ? selectedShot.start_s + dur * 0.72
                      : selectedShot.start_s + dur * 0.45
                onSeek(Number(t.toFixed(3)))
              }
            }}
            onAddKeyframe={handleAddKeyframe}
            onRemoveKeyframe={handleRemoveKeyframe}
            onUpdateDraftKeyframe={updateDraftKeyframe}
            onCommitKeyframes={handleCommitKeyframes}
            onRecommendShotKeyframes={onRecommendShotKeyframes}
            ensureSyncedToServer={ensureSyncedToServer}
            onGenerateKeyframePrompt={onGenerateKeyframePrompt}
            onGenerateKeyframeImage={onGenerateKeyframeImage}
            onUploadKeyframeReference={onUploadKeyframeReference}
            onOpenWebSearch={(shotId, kf) => setWebSearchTarget({ shotId, kfId: kf.id })}
            onUpdateKeyframeReference={onUpdateKeyframeReference}
            onUpscaleKeyframeReference={onUpscaleKeyframeReference}
            onClearKeyframeReference={onClearKeyframeReference}
            onOpenPromptCoCreate={onOpenPromptCoCreate}
            onSelectKeyframeImage={onSelectKeyframeImage}
            onOpenLightbox={(url, caption, kf) => {
              if (!selectedShot) return
              setLightboxInfo({
                url,
                caption,
                shotId: selectedShot.id,
                kfId: kf.id,
                selectedRel: kf.selected_keyframe,
              })
            }}
          />
        </div>
      </div>

      {/* Floating Modal: Web Reference Search */}
      {webSearchTarget && liveWebSearchShot && liveWebSearchKf && (
        <WebRefSearchModal
          open={true}
          shotIndex={liveWebSearchShot.index}
          keyframeLabel={`帧 ${Math.max(1, liveWebSearchKfIdx + 1)} · ${
            KEYFRAME_ROLE_LABELS[liveWebSearchKf.role] || liveWebSearchKf.role
          }`}
          keyframeId={liveWebSearchKf.id}
          initialQuery={
            liveWebSearchKf.search_queries?.[0] ||
            liveWebSearchKf.desc?.slice(0, 24) ||
            liveWebSearchShot.visual_desc.slice(0, 24)
          }
          initialQueryZh={
            liveWebSearchKf.desc?.slice(0, 24) || liveWebSearchShot.visual_desc.slice(0, 24)
          }
          suggestedQueries={liveWebSearchKf.search_queries ?? []}
          candidates={liveWebSearchKf.ref_candidates ?? []}
          attachedRefs={resolveKeyframeReferences(liveWebSearchKf)}
          maxRefs={MAX_KEYFRAME_REFS}
          busyAction={busyAction}
          toProjectMediaUrl={toProjectMediaUrl}
          onClose={() => setWebSearchTarget(null)}
          onSearch={async (q) => {
            await ensureSyncedToServer()
            await onSearchKeyframeReferences(liveWebSearchShot.id, liveWebSearchKf.id, q)
          }}
          onSelectCandidate={async (cand, label) => {
            await ensureSyncedToServer()
            await onSelectWebReference(liveWebSearchShot.id, liveWebSearchKf.id, cand, label)
          }}
          onSelectGalleryCandidate={
            onSelectGalleryReference
              ? async (cand, label) => {
                  await ensureSyncedToServer()
                  await onSelectGalleryReference(
                    liveWebSearchShot.id,
                    liveWebSearchKf.id,
                    cand.path,
                    label,
                  )
                }
              : undefined
          }
          onRemoveRef={async (refId) => {
            await ensureSyncedToServer()
            await onClearKeyframeReference(liveWebSearchShot.id, liveWebSearchKf.id, refId)
          }}
        />
      )}

      {/* Floating Modal: Full-Res Image Lightbox */}
      {lightboxInfo && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/85 p-4 backdrop-blur-sm"
          onClick={() => setLightboxInfo(null)}
        >
          <div
            className="flex max-h-[90vh] max-w-5xl flex-col overflow-hidden rounded-lg border border-hairline bg-console shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between border-b border-hairline px-4 py-2.5 text-xs">
              <span className="font-medium text-ink">{lightboxInfo.caption}</span>
              <div className="flex items-center gap-2">
                {liveLightboxKf && (
                  <button
                    type="button"
                    disabled={busyAction !== null}
                    onClick={async () => {
                      await ensureSyncedToServer()
                      await onSelectKeyframeImage(
                        lightboxInfo.shotId,
                        lightboxInfo.kfId,
                        lightboxInfo.selectedRel,
                        !Boolean(liveLightboxKf.image_confirmed),
                      )
                    }}
                    className={`flex items-center gap-1 rounded px-2.5 py-1 text-[11px] font-semibold transition disabled:opacity-45 ${
                      liveLightboxKf.image_confirmed
                        ? 'border border-emerald-500/45 bg-emerald-500/20 text-emerald-300'
                        : 'bg-emerald-500 text-canvas hover:brightness-110'
                    }`}
                  >
                    <Check className="h-3.5 w-3.5" />
                    {liveLightboxKf.image_confirmed ? '已确认锁定（点击取消）' : '确认锁定此图为关键帧'}
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => setLightboxInfo(null)}
                  className="rounded p-1 text-muted hover:bg-elevated hover:text-ink"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
            </div>
            <div className="flex min-h-0 flex-1 items-center justify-center bg-black p-3">
              <img
                src={lightboxInfo.url}
                alt={lightboxInfo.caption}
                className="max-h-[78vh] max-w-full rounded object-contain"
              />
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
