import { useEffect, useRef, useState } from 'react'
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  ArrowUpRight,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Copy,
  Film,
  FolderOpen,
  Globe,
  ImagePlus,
  Loader2,
  MessageSquareMore,
  Plus,
  RefreshCw,
  Save,
  Search,
  Sparkles,
  Trash2,
  Upload,
  Wand2,
  X,
} from 'lucide-react'
import type {
  KeyframeItem,
  KeyframeReferenceItem,
  KeyframeStrategy,
  PipelineStep,
  RefCandidateItem,
  RefRole,
  ResolvedShot,
  StoryboardDocument,
  VideoJobState,
} from '../types/studio'
import {
  CAMERA_MOVE_LABELS,
  KEYFRAME_ROLE_LABELS,
  SHOT_SIZE_LABELS,
  VIDEO_MODE_META,
  formatVideoStrategyBadge,
} from '../utils/labels'

interface KeyframeWorkbenchPanelProps {
  projectSlug: string
  aspectRatio: '16:9' | '9:16'
  storyboard: StoryboardDocument | null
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
}

function defaultKeyframeTemplate(shot: ResolvedShot, index: number): KeyframeItem {
  const role: KeyframeItem['role'] =
    index === 0 ? 'first_frame' : index === 1 ? 'last_frame' : 'mid_frame'
  return {
    id: `${shot.id}_kf_${index + 1}`,
    role,
    desc: index === 0 ? shot.visual_desc : '',
    search_queries: [],
    ref_candidates: [],
    selected_ref_hd: null,
    use_character_anchor: false,
    generated_candidates: [],
    selected_keyframe: null,
    status: 'planned',
    image_prompt: '',
    negative_prompt: '',
    prompt_notes: '',
    desc_confirmed: false,
    prompt_confirmed: false,
    image_confirmed: false,
  }
}

function keyframeStatusBadge(kf: KeyframeItem): { label: string; className: string } {
  if (kf.selected_keyframe && kf.image_confirmed) {
    return {
      label: '已确认图片',
      className: 'border-emerald-500/50 bg-emerald-500/20 text-emerald-300',
    }
  }
  if (kf.selected_keyframe) {
    return {
      label: '待确认图片',
      className: 'border-amber-cinema/50 bg-amber-cinema/15 text-amber-cinema',
    }
  }
  if (kf.prompt_confirmed) {
    return {
      label: '提示词已定稿',
      className: 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300',
    }
  }
  if (kf.image_prompt?.trim()) {
    return {
      label: '已生成提示词',
      className: 'border-amber-cinema/45 bg-amber-cinema/15 text-amber-cinema',
    }
  }
  if (kf.desc_confirmed) {
    return {
      label: '描述已确认',
      className: 'border-sky-400/40 bg-sky-400/15 text-sky-300',
    }
  }
  return {
    label: '待完善描述',
    className: 'border-hairline bg-console text-muted',
  }
}

function shotOptionStatusTag(shot: ResolvedShot): string {
  const kfs = shot.keyframes || []
  if (!kfs.length) return '待规划'
  if (kfs.every((kf) => Boolean(kf.prompt_confirmed))) return '已定稿'
  if (kfs.some((kf) => Boolean(kf.image_prompt?.trim()))) return '有提示词'
  return `${kfs.length}帧`
}

function normalizeCandidatePreviewUrl(url: string | undefined): string {
  if (!url) return ''
  return url.replace(/^https?:\/\/ts(\d+)\.mm\.bing\.net\//i, 'https://tse$1-mm.cn.bing.net/')
}

const MAX_KEYFRAME_REFS = 8

const REF_ROLE_OPTIONS: { value: RefRole; label: string }[] = [
  { value: 'subject', label: '主体物体' },
  { value: 'scene', label: '场景环境' },
  { value: 'style', label: '色调风格' },
  { value: 'composition', label: '构图视角' },
  { value: 'character', label: '人物角色' },
]

export function resolveKeyframeReferences(kf: KeyframeItem): KeyframeReferenceItem[] {
  if (kf.reference_images && kf.reference_images.length > 0) {
    return kf.reference_images
  }
  if (kf.selected_ref_hd) {
    return [
      {
        id: 'ref_1',
        path: kf.selected_ref_hd,
        label: '',
        role: 'subject',
        source: kf.ref_source || 'upload',
        orig_width: kf.ref_orig_width || 0,
        orig_height: kf.ref_orig_height || 0,
        width: kf.ref_width || 0,
        height: kf.ref_height || 0,
        upscaled: Boolean(kf.ref_upscaled),
        upscale_method: kf.ref_upscale_method || '',
      },
    ]
  }
  return []
}

const KEYFRAME_ROLE_ORDER: Record<KeyframeItem['role'], number> = {
  first_frame: 0,
  mid_frame: 1,
  last_frame: 2,
}

export function resolveShotSharedReferences(keyframes: KeyframeItem[]): KeyframeReferenceItem[] {
  const ordered = [...keyframes]
    .map((kf, idx) => ({ kf, idx }))
    .sort(
      (a, b) =>
        (KEYFRAME_ROLE_ORDER[a.kf.role] ?? 1) - (KEYFRAME_ROLE_ORDER[b.kf.role] ?? 1) ||
        a.idx - b.idx,
    )
  const seenPaths = new Set<string>()
  const out: KeyframeReferenceItem[] = []
  for (const { kf } of ordered) {
    for (const ref of resolveKeyframeReferences(kf)) {
      if (!ref.path || seenPaths.has(ref.path)) continue
      seenPaths.add(ref.path)
      out.push(ref)
      if (out.length >= MAX_KEYFRAME_REFS) return out
    }
  }
  return out
}

export function KeyframeWorkbenchPanel({
  projectSlug,
  aspectRatio,
  storyboard,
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
  onUpdateKeyframeReference,
  onUpscaleKeyframeReference,
  onClearKeyframeReference,
  genInfoByKf,
  onOpenPromptCoCreate,
  onSelectKeyframeImage,
  activeVideoJob = null,
  onGenerateShotVideo,
  onPreviewShotInPlayer,
}: KeyframeWorkbenchPanelProps) {
  const [draftStrategy, setDraftStrategy] = useState<KeyframeStrategy>(
    selectedShot?.keyframe_strategy ?? { count: 1, video_mode: 'i2v', rationale: '' },
  )
  const [draftKeyframes, setDraftKeyframes] = useState<KeyframeItem[]>(selectedShot?.keyframes ?? [])
  const [dirty, setDirty] = useState(false)
  const [copiedKfId, setCopiedKfId] = useState<string | null>(null)
  const [dropInOpen, setDropInOpen] = useState(false)
  const [openSearchByKf, setOpenSearchByKf] = useState<Record<string, boolean>>({})
  const [searchQueryByKf, setSearchQueryByKf] = useState<Record<string, string>>({})
  const [useRefByKf, setUseRefByKf] = useState<Record<string, boolean>>({})
  const [labelDraftByRef, setLabelDraftByRef] = useState<Record<string, string>>({})
  const [shotHistoryOpenByKf, setShotHistoryOpenByKf] = useState<Record<string, boolean>>({})
  const fileInputRefs = useRef<Record<string, HTMLInputElement | null>>({})
  const promptTextareaRefs = useRef<Record<string, HTMLTextAreaElement | null>>({})

  const serverSignature = selectedShot
    ? JSON.stringify({
        id: selectedShot.id,
        strategy: selectedShot.keyframe_strategy,
        keyframes: selectedShot.keyframes,
      })
    : ''

  useEffect(() => {
    if (selectedShot) {
      setDraftStrategy(selectedShot.keyframe_strategy)
      setDraftKeyframes(selectedShot.keyframes)
    } else {
      setDraftStrategy({ count: 1, video_mode: 'i2v', rationale: '' })
      setDraftKeyframes([])
    }
    setDirty(false)
  }, [serverSignature, selectedShot])

  const selectedIndex = selectedShot ? shots.findIndex((s) => s.id === selectedShot.id) : -1
  const plannedShotsCount = shots.filter((s) => (s.keyframes?.length ?? 0) > 0).length
  const totalKeyframesCount = shots.reduce((acc, s) => acc + (s.keyframes?.length ?? 0), 0)
  const confirmedPromptCount = shots.reduce(
    (acc, s) => acc + (s.keyframes?.filter((kf) => Boolean(kf.prompt_confirmed)).length ?? 0),
    0,
  )
  const generatedImagesCount = shots.reduce(
    (acc, s) => acc + (s.keyframes?.filter((kf) => Boolean(kf.selected_keyframe)).length ?? 0),
    0,
  )

  const l1Count = shots.filter((s) => s.media_level === 'L1').length
  const l2Count = shots.filter((s) => s.media_level === 'L2').length

  function selectShotAt(idx: number) {
    if (idx < 0 || idx >= shots.length) return
    const target = shots[idx]
    onSelectShotId(target.id)
    onSeek(target.start_s)
  }

  function updateDraftKeyframe(idx: number, patch: Partial<KeyframeItem>) {
    setDraftKeyframes((prev) =>
      prev.map((item, i) => (i === idx ? { ...item, ...patch } : item)),
    )
    setDirty(true)
  }

  function handleAddKeyframe() {
    if (!selectedShot || draftKeyframes.length >= 4) return
    const nextList = [...draftKeyframes, defaultKeyframeTemplate(selectedShot, draftKeyframes.length)]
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
    setDirty(true)
  }

  async function ensureSyncedToServer(): Promise<void> {
    if (!selectedShot || !dirty) return
    await onUpdateShotKeyframes(selectedShot.id, {
      keyframe_strategy: draftStrategy,
      keyframes: draftKeyframes,
    })
  }

  async function handleCopyPrompt(kfId: string, promptText: string) {
    if (!promptText.trim()) return
    try {
      await navigator.clipboard.writeText(promptText)
      setCopiedKfId(kfId)
      window.setTimeout(() => setCopiedKfId((prev) => (prev === kfId ? null : prev)), 1600)
    } catch {
      // ignore clipboard errors
    }
  }

  function insertPictureTag(kfIdx: number, kf: KeyframeItem, picIndex: number) {
    const tag = `<Picture ${picIndex}>`
    const cur = kf.image_prompt ?? ''
    const textarea = promptTextareaRefs.current[kf.id]
    let nextPrompt = cur
    if (textarea && typeof textarea.selectionStart === 'number') {
      const start = textarea.selectionStart
      const end = textarea.selectionEnd ?? start
      const before = cur.slice(0, start)
      const after = cur.slice(end)
      const padBefore = before && !before.endsWith(' ') && !before.endsWith('\n') ? ' ' : ''
      const padAfter = after && !after.startsWith(' ') && !after.startsWith('，') ? ' ' : ''
      nextPrompt = `${before}${padBefore}${tag}${padAfter}${after}`
    } else if (!cur.trim()) {
      nextPrompt = `参考 ${tag}，${kf.desc || ''}`
    } else {
      nextPrompt = `${cur.trim()} ${tag}`
    }
    updateDraftKeyframe(kfIdx, {
      image_prompt: nextPrompt,
      desc_confirmed: true,
      prompt_confirmed: false,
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

  function toProjectMediaUrl(relPath: string | null | undefined): string | null {
    if (!relPath) return null
    return `/api/projects/${projectSlug}/media/${relPath.replace(/^\/+/, '')}`
  }

  return (
    <div className="flex h-full flex-col overflow-y-auto border-l border-hairline bg-console p-4 text-xs">
      {/* Header */}
      <div className="mb-3 flex items-start justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold text-ink">3. 关键帧与生图提示词</h2>
          <p className="text-muted">逐镜挑选并确认关键帧描述，再生成并精修图片提示词</p>
        </div>
        {storyboard?.approved ? (
          <span className="flex shrink-0 items-center gap-1 rounded border border-emerald-500/40 bg-emerald-500/15 px-2 py-0.5 text-[11px] font-medium text-emerald-300">
            <CheckCircle2 className="h-3 w-3" />
            分镜已定稿
          </span>
        ) : (
          shots.length > 0 && (
            <button
              type="button"
              onClick={() => onGoToStep(2)}
              className="flex shrink-0 items-center gap-1 rounded border border-amber-cinema/50 bg-amber-cinema/10 px-2 py-0.5 text-[11px] text-amber-cinema hover:bg-amber-cinema/20"
            >
              <AlertTriangle className="h-3 w-3" />
              先去确认第 2 步
            </button>
          )
        )}
      </div>

      {/* Songwide Keyframe & Prompt Progress Summary */}
      {shots.length > 0 && (
        <div className="mb-3 grid grid-cols-3 gap-2 text-center">
          <div className="rounded border border-hairline bg-canvas p-2">
            <div className="text-[11px] text-muted">已规划镜头</div>
            <div className="mono-num mt-0.5 text-sm font-semibold text-ink">
              {plannedShotsCount}/{shots.length}
            </div>
          </div>
          <div className="rounded border border-hairline bg-canvas p-2">
            <div className="text-[11px] text-muted">已定稿提示词</div>
            <div className="mono-num mt-0.5 text-sm font-semibold text-amber-cinema">
              {confirmedPromptCount}/{totalKeyframesCount || 0}
            </div>
          </div>
          <div className="rounded border border-hairline bg-canvas p-2">
            <div className="text-[11px] text-muted">已出图关键帧</div>
            <div className="mono-num mt-0.5 text-sm font-semibold text-emerald-300">
              {generatedImagesCount}/{totalKeyframesCount || 0}
            </div>
          </div>
        </div>
      )}

      {!shots.length ? (
        <div className="rounded border border-dashed border-hairline bg-canvas p-6 text-center text-muted">
          尚未生成文字分镜，请先前往第 1 或第 2 步使用千问生成分镜脚本。
        </div>
      ) : (
        selectedShot && (
          <div className="space-y-3">
            {/* Shot Selector Bar */}
            <div className="space-y-2 rounded border border-hairline bg-canvas p-2.5">
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  disabled={selectedIndex <= 0}
                  onClick={() => selectShotAt(selectedIndex - 1)}
                  title="上一镜"
                  className="rounded border border-hairline bg-console p-1.5 text-muted hover:border-amber-cinema/60 hover:text-ink disabled:opacity-35"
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
                  className="min-w-0 flex-1 rounded border border-hairline bg-console px-2 py-1.5 text-xs text-ink focus:border-amber-cinema focus:outline-none"
                >
                  {shots.map((s) => (
                    <option key={s.id} value={s.id}>
                      #{String(s.index).padStart(2, '0')} ({s.start_s.toFixed(1)}–{s.end_s.toFixed(1)}s ·{' '}
                      {shotOptionStatusTag(s)}) {s.visual_desc.slice(0, 22)}
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  disabled={selectedIndex < 0 || selectedIndex >= shots.length - 1}
                  onClick={() => selectShotAt(selectedIndex + 1)}
                  title="下一镜"
                  className="rounded border border-hairline bg-console p-1.5 text-muted hover:border-amber-cinema/60 hover:text-ink disabled:opacity-35"
                >
                  <ChevronRight className="h-3.5 w-3.5" />
                </button>
              </div>

              <div className="rounded bg-console/70 px-2.5 py-2">
                <div className="flex flex-wrap items-center justify-between gap-1 text-[11px] text-muted">
                  <span className="font-medium text-amber-cinema">
                    第 {selectedShot.index} 镜 · {(selectedShot.end_s - selectedShot.start_s).toFixed(1)}s
                  </span>
                  <span>
                    {SHOT_SIZE_LABELS[selectedShot.shot_size] || selectedShot.shot_size} ·{' '}
                    {CAMERA_MOVE_LABELS[selectedShot.camera_move] || selectedShot.camera_move}
                  </span>
                </div>
                <p className="mt-1 leading-relaxed text-ink">{selectedShot.visual_desc}</p>
                {selectedShot.lyric && (
                  <p className="mt-1 text-[11px] text-muted">歌词：{selectedShot.lyric}</p>
                )}
              </div>
            </div>

            {/* Recommendation & Strategy Bar */}
            <div className="space-y-2 rounded border border-hairline bg-canvas p-2.5">
              <div className="flex flex-wrap items-center justify-between gap-1.5">
                <span className="font-medium text-ink">
                  本镜关键帧策略 · {formatVideoStrategyBadge(draftStrategy.count, draftStrategy.video_mode)}
                </span>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    disabled={busyAction !== null || draftKeyframes.length >= 4}
                    onClick={handleAddKeyframe}
                    className="flex items-center gap-1 rounded border border-hairline bg-console px-2 py-1 text-[11px] text-ink hover:border-amber-cinema/60 disabled:opacity-45"
                  >
                    <Plus className="h-3 w-3" />
                    新增关键帧
                  </button>
                  <button
                    type="button"
                    disabled={busyAction !== null}
                    onClick={() => onRecommendShotKeyframes(selectedShot.id)}
                    title="由千问结合本镜分镜、前后镜衔接与导演简报，自动推荐关键帧数与描述"
                    className="flex items-center gap-1 rounded bg-amber-cinema px-2.5 py-1 text-[11px] font-semibold text-canvas hover:brightness-110 disabled:opacity-45"
                  >
                    {recommendingThisShot ? (
                      <Loader2 className="h-3 w-3 animate-spin" />
                    ) : (
                      <Sparkles className="h-3 w-3" />
                    )}
                    {recommendingThisShot ? 'AI 推荐中...' : 'AI 推荐关键帧'}
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2">
                <select
                  value={draftStrategy.count}
                  onChange={(e) => {
                    setDraftStrategy({ ...draftStrategy, count: Number(e.target.value) })
                    setDirty(true)
                  }}
                  className="rounded border border-hairline bg-console px-2 py-1 text-[11px] text-ink"
                >
                  <option value={1}>1张关键帧（仅画开头图）</option>
                  <option value={2}>2张关键帧（画开头 + 结尾图）</option>
                  <option value={3}>3张关键帧（多段关键帧）</option>
                  <option value={4}>4张关键帧（多段精细关键帧）</option>
                </select>
                <select
                  value={draftStrategy.video_mode}
                  onChange={(e) => {
                    setDraftStrategy({
                      ...draftStrategy,
                      video_mode: e.target.value as 't2v' | 'i2v' | 'fl2v',
                    })
                    setDirty(true)
                  }}
                  className="rounded border border-hairline bg-console px-2 py-1 text-[11px] text-ink"
                >
                  <option value="i2v">{VIDEO_MODE_META.i2v.selectLabel}</option>
                  <option value="fl2v">{VIDEO_MODE_META.fl2v.selectLabel}</option>
                  <option value="t2v">{VIDEO_MODE_META.t2v.selectLabel}</option>
                </select>
              </div>
              <p className="text-[11px] leading-relaxed text-muted">
                {VIDEO_MODE_META[draftStrategy.video_mode]?.description}
                {draftStrategy.rationale ? `（理由：${draftStrategy.rationale}）` : ''}
              </p>

              {dirty && (
                <div className="flex items-center justify-between rounded border border-amber-cinema/40 bg-amber-cinema/10 px-2.5 py-1.5">
                  <span className="text-[11px] text-amber-cinema">本镜关键帧草稿有未保存修改</span>
                  <button
                    type="button"
                    disabled={busyAction !== null}
                    onClick={ensureSyncedToServer}
                    className="flex items-center gap-1 rounded bg-amber-cinema px-2 py-0.5 text-[11px] font-semibold text-canvas hover:brightness-110 disabled:opacity-45"
                  >
                    <Save className="h-3 w-3" />
                    {savingKeyframes ? '保存中...' : '保存本镜改动'}
                  </button>
                </div>
              )}

              {activeRecommendNotice && (
                <div className="rounded border border-amber-cinema/40 bg-amber-cinema/10 p-2 text-[11px]">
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
                  <p className="mt-1 leading-relaxed text-ink/90">{activeRecommendNotice.summary}</p>
                </div>
              )}

              {draftKeyframes.length >= 2 && (hasMissingPrompts || hasAnyPrompts) && (
                <div className="flex items-center gap-1.5">
                  {hasMissingPrompts ? (
                    <>
                      <button
                        type="button"
                        disabled={busyAction !== null || !draftKeyframes.some((kf) => kf.desc.trim())}
                        onClick={async () => {
                          await ensureSyncedToServer()
                          await onGenerateAllShotPrompts(selectedShot.id, false)
                        }}
                        className="flex flex-1 items-center justify-center gap-1.5 rounded border border-emerald-500/45 bg-emerald-500/15 py-1.5 text-[11px] font-medium text-emerald-300 hover:bg-emerald-500/25 disabled:opacity-45"
                      >
                        {batchGeneratingThisShot ? (
                          <Loader2 className="h-3.5 w-3.5 animate-spin" />
                        ) : (
                          <Wand2 className="h-3.5 w-3.5" />
                        )}
                        {batchGeneratingThisShot
                          ? '正在批量生成本镜提示词...'
                          : '批量确认描述并生成本镜缺失的图片提示词'}
                      </button>
                      {hasAnyPrompts && (
                        <button
                          type="button"
                          disabled={busyAction !== null || !draftKeyframes.some((kf) => kf.desc.trim())}
                          onClick={async () => {
                            await ensureSyncedToServer()
                            await onGenerateAllShotPrompts(selectedShot.id, true)
                          }}
                          title="按当前参考图与首尾帧衔接关系全部重新生成所有帧的提示词"
                          className="shrink-0 rounded border border-amber-cinema/50 bg-amber-cinema/15 px-2.5 py-1.5 text-[11px] font-medium text-amber-cinema hover:bg-amber-cinema/25 disabled:opacity-45"
                        >
                          全部重写
                        </button>
                      )}
                    </>
                  ) : (
                    <button
                      type="button"
                      disabled={busyAction !== null || !draftKeyframes.some((kf) => kf.desc.trim())}
                      onClick={async () => {
                        await ensureSyncedToServer()
                        await onGenerateAllShotPrompts(selectedShot.id, true)
                      }}
                      className="flex w-full items-center justify-center gap-1.5 rounded border border-amber-cinema/50 bg-amber-cinema/15 py-1.5 text-[11px] font-medium text-amber-cinema hover:bg-amber-cinema/25 disabled:opacity-45"
                    >
                      {batchGeneratingThisShot ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <Wand2 className="h-3.5 w-3.5" />
                      )}
                      {batchGeneratingThisShot
                        ? '千问正在重写本镜全部关键帧提示词...'
                        : shotSharedRefs.length > 0
                          ? `结合 ${shotSharedRefs.length} 张参考图全部重写本镜提示词（共 ${draftKeyframes.length} 帧）`
                          : `全部重写本镜图片提示词（共 ${draftKeyframes.length} 帧）`}
                    </button>
                  )}
                </div>
              )}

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
                    ? 'MiniMax H3 批量生图中（约 15–45 秒/张）...'
                    : hasMissingConfirmedImages
                      ? '生成本镜所有已定稿关键帧图片（并应用到工作台）'
                      : '全部重新生成本镜已定稿关键帧图片'}
                </button>
              )}
            </div>

            {/* Keyframe Cards */}
            {draftKeyframes.length === 0 ? (
              <div className="rounded border border-dashed border-hairline bg-canvas p-5 text-center text-muted">
                <ImagePlus className="mx-auto mb-2 h-5 w-5 text-amber-cinema/80" />
                <p>当前镜头还没有配置关键帧。</p>
                <p className="mt-1 text-[11px]">
                  点击上方「AI 推荐关键帧」，或手动「新增关键帧」来确定画面细节。
                </p>
              </div>
            ) : (
              <div className="space-y-3">
                {draftKeyframes.map((kf, idx) => {
                  const statusMeta = keyframeStatusBadge(kf)
                  const generatingThisPrompt = busyAction === `prompt:${kf.id}`
                  const hasPrompt = Boolean(kf.image_prompt?.trim())
                  const hasDesc = Boolean(kf.desc?.trim())
                  const ownRefs = resolveKeyframeReferences(kf)
                  const inheritedFromShot = ownRefs.length === 0 && shotSharedRefs.length > 0
                  const refs = ownRefs.length > 0 ? ownRefs : shotSharedRefs
                  const hasPictureTag = /<Picture\s+\d+>/i.test(kf.image_prompt || '')
                  const isSearchOpen = Boolean(openSearchByKf[kf.id])
                  const queryVal =
                    searchQueryByKf[kf.id] ??
                    (kf.search_queries?.[0] ||
                      kf.desc?.slice(0, 22) ||
                      selectedShot.visual_desc.slice(0, 22))
                  const refBusy =
                    busyAction === `ref_up:${kf.id}` ||
                    busyAction === `ref_search:${kf.id}` ||
                    busyAction === `ref_web:${kf.id}` ||
                    busyAction === `ref_upscale:${kf.id}` ||
                    busyAction === `ref_del:${kf.id}` ||
                    Boolean(busyAction?.startsWith(`ref_patch:${kf.id}:`))
                  const candidates = kf.ref_candidates ?? []
                  const useRef = useRefByKf[kf.id] ?? true
                  const genInfo = genInfoByKf[kf.id]

                  return (
                    <div
                      key={kf.id || idx}
                      className="space-y-2.5 rounded border border-hairline bg-canvas p-3"
                    >
                      {/* Keyframe Card Header */}
                      <div className="flex flex-wrap items-center justify-between gap-1.5">
                        <div className="flex items-center gap-1.5">
                          <span className="mono-num font-semibold text-amber-cinema">
                            帧 {idx + 1}
                          </span>
                          <select
                            aria-label={`选择第 ${idx + 1} 帧位置`}
                            value={kf.role}
                            onChange={(e) =>
                              updateDraftKeyframe(idx, {
                                role: e.target.value as KeyframeItem['role'],
                              })
                            }
                            className="rounded border border-hairline bg-console px-1.5 py-0.5 text-[11px] text-ink"
                          >
                            {Object.entries(KEYFRAME_ROLE_LABELS).map(([k, lbl]) => (
                              <option key={k} value={k}>
                                {lbl}
                              </option>
                            ))}
                          </select>
                          <span
                            className={`rounded border px-1.5 py-0.5 text-[10px] ${statusMeta.className}`}
                          >
                            {statusMeta.label}
                          </span>
                        </div>

                        <div className="flex items-center gap-1.5">
                          {!noProtagonist && (
                            <label className="flex cursor-pointer items-center gap-1 text-[11px] text-muted">
                              <input
                                type="checkbox"
                                checked={kf.use_character_anchor}
                                onChange={(e) =>
                                  updateDraftKeyframe(idx, {
                                    use_character_anchor: e.target.checked,
                                  })
                                }
                                className="accent-amber-cinema"
                              />
                              锁定主角
                            </label>
                          )}
                          <button
                            type="button"
                            disabled={busyAction !== null}
                            onClick={() => handleRemoveKeyframe(idx)}
                            title="删除该关键帧"
                            className="rounded p-1 text-muted hover:bg-rose-500/20 hover:text-rose-300 disabled:opacity-40"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </div>

                      {/* Step A: Keyframe Scene Description */}
                      <div>
                        <div className="mb-1 flex items-center justify-between">
                          <label className="font-medium text-ink">1. 关键帧画面描述</label>
                          {kf.desc_confirmed && (
                            <span className="text-[10px] text-sky-300">已定好描述</span>
                          )}
                        </div>
                        <textarea
                          rows={3}
                          value={kf.desc}
                          onChange={(e) =>
                            updateDraftKeyframe(idx, {
                              desc: e.target.value,
                              desc_confirmed: false,
                            })
                          }
                          placeholder="具体描写这一帧画面里的主体、动作、景别、光影与色彩..."
                          className="w-full resize-y rounded border border-hairline bg-console px-2.5 py-1.5 leading-relaxed text-ink focus:border-amber-cinema focus:outline-none"
                        />
                        <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                          <button
                            type="button"
                            disabled={busyAction !== null || !hasDesc}
                            onClick={async () => {
                              await ensureSyncedToServer()
                              await onGenerateKeyframePrompt(selectedShot.id, kf.id, kf.desc)
                            }}
                            className="flex flex-1 items-center justify-center gap-1.5 rounded bg-amber-cinema py-1.5 text-[11px] font-semibold text-canvas hover:brightness-110 disabled:opacity-45"
                          >
                            {generatingThisPrompt ? (
                              <Loader2 className="h-3.5 w-3.5 animate-spin" />
                            ) : (
                              <Wand2 className="h-3.5 w-3.5" />
                            )}
                            {generatingThisPrompt
                              ? '千问正在看图生成提示词...'
                              : refs.length > 0
                                ? hasPrompt && kf.desc_confirmed
                                  ? `结合 ${refs.length} 张参考图重写提示词`
                                  : `确认描述并结合 ${refs.length} 张参考图生成提示词`
                                : hasPrompt && kf.desc_confirmed
                                  ? '按此描述重新生成提示词'
                                  : '确认描述并生成图片提示词'}
                          </button>

                          {!hasPrompt && (
                            <button
                              type="button"
                              disabled={busyAction !== null}
                              onClick={() => updateDraftKeyframe(idx, { image_prompt: kf.desc })}
                              className="rounded border border-hairline bg-console px-2 py-1.5 text-[11px] text-muted hover:border-amber-cinema/50 hover:text-ink"
                            >
                              手写提示词
                            </button>
                          )}
                        </div>
                      </div>

                      {/* Step B: Multi-Reference Image Pool (above prompt so objects anchor prompt) */}
                      <div className="space-y-2 border-t border-hairline/70 pt-2">
                        <div className="flex flex-wrap items-center justify-between gap-1.5">
                          <span className="font-medium text-ink">
                            2. 画面参考图
                            <span className="ml-1 text-[10px] font-normal text-muted">
                              {inheritedFromShot
                                ? `（已自动复用同镜 ${refs.length} 张 · 可单独上传覆盖）`
                                : `（已选 ${ownRefs.length}/${MAX_KEYFRAME_REFS} · 多图对应 图1/图2 约束不同物体）`}
                            </span>
                          </span>

                          <div className="flex items-center gap-1">
                            {ownRefs.length >= 2 && (
                              <button
                                type="button"
                                disabled={busyAction !== null}
                                onClick={() => onClearKeyframeReference(selectedShot.id, kf.id)}
                                className="rounded border border-hairline bg-console px-1.5 py-1 text-[10px] text-muted hover:border-rose-400/50 hover:text-rose-300 disabled:opacity-45"
                              >
                                清空全部
                              </button>
                            )}
                            <input
                              ref={(el) => {
                                fileInputRefs.current[kf.id] = el
                              }}
                              type="file"
                              accept="image/*"
                              multiple
                              className="hidden"
                              onChange={async (e) => {
                                const pickedList = e.target.files ? Array.from(e.target.files) : []
                                e.target.value = ''
                                if (!pickedList.length) return
                                await ensureSyncedToServer()
                                await onUploadKeyframeReference(selectedShot.id, kf.id, pickedList)
                              }}
                            />
                            <button
                              type="button"
                              disabled={busyAction !== null || ownRefs.length >= MAX_KEYFRAME_REFS}
                              onClick={() => fileInputRefs.current[kf.id]?.click()}
                              title="支持一次多选或多次追加上传，低清图自动插值超分"
                              className="flex items-center gap-1 rounded border border-hairline bg-console px-2 py-1 text-[11px] text-ink hover:border-blue-400/60 disabled:opacity-45"
                            >
                              {busyAction === `ref_up:${kf.id}` ? (
                                <Loader2 className="h-3 w-3 animate-spin" />
                              ) : (
                                <Upload className="h-3 w-3" />
                              )}
                              上传参考图
                            </button>
                            <button
                              type="button"
                              disabled={busyAction !== null}
                              onClick={async () => {
                                const nextOpen = !isSearchOpen
                                setOpenSearchByKf((prev) => ({ ...prev, [kf.id]: nextOpen }))
                                if (nextOpen && candidates.length === 0 && queryVal.trim()) {
                                  await ensureSyncedToServer()
                                  await onSearchKeyframeReferences(
                                    selectedShot.id,
                                    kf.id,
                                    queryVal.trim(),
                                  )
                                }
                              }}
                              className={`flex items-center gap-1 rounded border px-2 py-1 text-[11px] disabled:opacity-45 ${
                                isSearchOpen
                                  ? 'border-blue-400/60 bg-blue-500/15 text-blue-300'
                                  : 'border-hairline bg-console text-ink hover:border-blue-400/60'
                              }`}
                            >
                              <Globe className="h-3 w-3" />
                              联网找参考图
                            </button>
                          </div>
                        </div>

                        {inheritedFromShot && (
                          <div className="space-y-1.5 rounded border border-blue-500/30 bg-blue-500/10 p-2 text-[10px]">
                            <div className="text-blue-200">
                              本帧未单独上传，已自动共享同镜 {refs.length} 张参考图（重写提示词与生图时自动带入；单独上传则优先使用本帧图）。
                            </div>
                            <div className="flex flex-wrap gap-1.5">
                              {refs.map((ref, rIdx) => {
                                const itemUrl = toProjectMediaUrl(ref.path)
                                if (!itemUrl) return null
                                const picNum = rIdx + 1
                                return (
                                  <button
                                    key={`shared-${ref.id}`}
                                    type="button"
                                    onClick={() => insertPictureTag(idx, kf, picNum)}
                                    title={`点击将 <Picture ${picNum}> 插入本帧提示词`}
                                    className="flex items-center gap-1.5 rounded border border-blue-400/35 bg-console/80 p-1 pr-2 text-left hover:border-blue-400"
                                  >
                                    <img
                                      src={itemUrl}
                                      alt={ref.label || `图${picNum}`}
                                      className="h-8 w-12 rounded object-cover"
                                    />
                                    <div className="leading-tight">
                                      <div className="mono-num font-semibold text-blue-300">
                                        图{picNum}
                                      </div>
                                      {ref.label && (
                                        <div className="max-w-[80px] truncate text-muted">
                                          {ref.label}
                                        </div>
                                      )}
                                    </div>
                                  </button>
                                )
                              })}
                            </div>
                          </div>
                        )}

                        {ownRefs.length > 0 && (
                          <div className="space-y-1.5">
                            {ownRefs.map((ref, rIdx) => {
                              const itemUrl = toProjectMediaUrl(ref.path)
                              if (!itemUrl) return null
                              const picNum = rIdx + 1
                              const labelKey = `${kf.id}:${ref.id}`
                              const labelVal =
                                labelDraftByRef[labelKey] !== undefined
                                  ? labelDraftByRef[labelKey]
                                  : (ref.label ?? '')
                              const canUpscaleMore =
                                Math.max(ref.width || 0, ref.height || 0) < 1920

                              const commitLabel = async () => {
                                const nextTrimmed = labelVal.trim()
                                const curTrimmed = (ref.label || '').trim()
                                if (nextTrimmed === curTrimmed) return
                                await ensureSyncedToServer()
                                await onUpdateKeyframeReference(selectedShot.id, kf.id, ref.id, {
                                  label: nextTrimmed,
                                })
                                setLabelDraftByRef((prev) => {
                                  const next = { ...prev }
                                  delete next[labelKey]
                                  return next
                                })
                              }

                              return (
                                <div
                                  key={ref.id}
                                  className="space-y-1.5 rounded border border-blue-500/35 bg-console/70 p-2"
                                >
                                  <div className="flex items-start gap-2">
                                    <div className="relative h-14 w-24 shrink-0 overflow-hidden rounded border border-hairline bg-black/50">
                                      <img
                                        src={itemUrl}
                                        alt={ref.label || `图${picNum}`}
                                        className="h-full w-full object-cover"
                                      />
                                      <button
                                        type="button"
                                        onClick={() => insertPictureTag(idx, kf, picNum)}
                                        title={`点击将 <Picture ${picNum}> 插入下方生图提示词`}
                                        className="mono-num absolute left-1 top-1 rounded bg-blue-600/90 px-1 py-0.5 text-[9px] font-semibold text-white hover:bg-blue-500"
                                      >
                                        图{picNum}
                                      </button>
                                    </div>
                                    <div className="min-w-0 flex-1 space-y-1">
                                      <div className="flex flex-wrap items-center gap-1">
                                        <button
                                          type="button"
                                          onClick={() => insertPictureTag(idx, kf, picNum)}
                                          title={`点击插入 <Picture ${picNum}> 到生图提示词`}
                                          className="mono-num rounded border border-blue-400/45 bg-blue-500/15 px-1.5 py-0.5 text-[10px] font-medium text-blue-300 hover:bg-blue-500/25"
                                        >
                                          &lt;Picture {picNum}&gt;
                                        </button>
                                        {ref.upscaled ? (
                                          <span className="mono-num rounded border border-emerald-500/40 bg-emerald-500/15 px-1.5 py-0.5 text-[10px] text-emerald-300">
                                            超分 {ref.orig_width}×{ref.orig_height} → {ref.width}×{ref.height}
                                          </span>
                                        ) : ref.width ? (
                                          <span className="mono-num rounded border border-hairline bg-canvas px-1.5 py-0.5 text-[10px] text-muted">
                                            {ref.width}×{ref.height}
                                          </span>
                                        ) : null}
                                      </div>

                                      <div className="flex flex-wrap items-center gap-1">
                                        {refs.length > 1 && (
                                          <>
                                            <button
                                              type="button"
                                              disabled={busyAction !== null || rIdx === 0}
                                              onClick={() =>
                                                onUpdateKeyframeReference(
                                                  selectedShot.id,
                                                  kf.id,
                                                  ref.id,
                                                  { move: 'up' },
                                                )
                                              }
                                              title="上移（改变 Picture 序号）"
                                              className="rounded border border-hairline bg-canvas p-0.5 text-muted hover:text-ink disabled:opacity-35"
                                            >
                                              <ArrowUp className="h-3 w-3" />
                                            </button>
                                            <button
                                              type="button"
                                              disabled={
                                                busyAction !== null || rIdx === refs.length - 1
                                              }
                                              onClick={() =>
                                                onUpdateKeyframeReference(
                                                  selectedShot.id,
                                                  kf.id,
                                                  ref.id,
                                                  { move: 'down' },
                                                )
                                              }
                                              title="下移（改变 Picture 序号）"
                                              className="rounded border border-hairline bg-canvas p-0.5 text-muted hover:text-ink disabled:opacity-35"
                                            >
                                              <ArrowDown className="h-3 w-3" />
                                            </button>
                                          </>
                                        )}
                                        {canUpscaleMore && (
                                          <button
                                            type="button"
                                            disabled={busyAction !== null}
                                            onClick={() =>
                                              onUpscaleKeyframeReference(
                                                selectedShot.id,
                                                kf.id,
                                                ref.id,
                                              )
                                            }
                                            className="flex items-center gap-0.5 rounded border border-hairline bg-canvas px-1.5 py-0.5 text-[10px] text-ink hover:border-amber-cinema/60 disabled:opacity-45"
                                          >
                                            <ArrowUpRight className="h-2.5 w-2.5" />
                                            超分 2×
                                          </button>
                                        )}
                                        <button
                                          type="button"
                                          disabled={busyAction !== null}
                                          onClick={() =>
                                            onClearKeyframeReference(
                                              selectedShot.id,
                                              kf.id,
                                              ref.id,
                                            )
                                          }
                                          className="rounded border border-hairline bg-canvas px-1.5 py-0.5 text-[10px] text-muted hover:border-rose-400/50 hover:text-rose-300 disabled:opacity-45"
                                        >
                                          移除
                                        </button>
                                      </div>
                                    </div>
                                  </div>

                                  {/* Object label + role binding row */}
                                  <div className="flex items-center gap-1.5">
                                    <select
                                      aria-label={`图 ${picNum} 约束角色`}
                                      disabled={busyAction !== null}
                                      value={ref.role}
                                      onChange={async (e) => {
                                        await ensureSyncedToServer()
                                        await onUpdateKeyframeReference(
                                          selectedShot.id,
                                          kf.id,
                                          ref.id,
                                          { role: e.target.value as RefRole },
                                        )
                                      }}
                                      className="rounded border border-hairline bg-canvas px-1.5 py-0.5 text-[10px] text-ink"
                                    >
                                      {REF_ROLE_OPTIONS.map((opt) => (
                                        <option key={opt.value} value={opt.value}>
                                          {opt.label}
                                        </option>
                                      ))}
                                    </select>
                                    <input
                                      type="text"
                                      value={labelVal}
                                      disabled={busyAction !== null}
                                      onChange={(e) =>
                                        setLabelDraftByRef((prev) => ({
                                          ...prev,
                                          [labelKey]: e.target.value,
                                        }))
                                      }
                                      onBlur={commitLabel}
                                      onKeyDown={(e) => {
                                        if (e.key === 'Enter') {
                                          e.preventDefault()
                                          e.currentTarget.blur()
                                        }
                                      }}
                                      placeholder="标注约束对象（如：营房建筑 / 装甲车）"
                                      className="min-w-0 flex-1 rounded border border-hairline bg-canvas px-2 py-0.5 text-[10px] text-ink focus:border-blue-400 focus:outline-none"
                                    />
                                  </div>
                                </div>
                              )
                            })}
                          </div>
                        )}

                        {isSearchOpen && (
                          <div className="space-y-2 rounded border border-hairline bg-console/70 p-2">
                            <div className="flex items-center gap-1.5">
                              <input
                                type="text"
                                value={queryVal}
                                onChange={(e) =>
                                  setSearchQueryByKf((prev) => ({
                                    ...prev,
                                    [kf.id]: e.target.value,
                                  }))
                                }
                                onKeyDown={async (e) => {
                                  if (e.key === 'Enter' && queryVal.trim() && !refBusy) {
                                    e.preventDefault()
                                    await ensureSyncedToServer()
                                    await onSearchKeyframeReferences(
                                      selectedShot.id,
                                      kf.id,
                                      queryVal.trim(),
                                    )
                                  }
                                }}
                                placeholder="输入中英文搜图关键词（如 营房 / misty ocean warship）..."
                                className="min-w-0 flex-1 rounded border border-hairline bg-canvas px-2 py-1 text-[11px] text-ink focus:border-blue-400 focus:outline-none"
                              />
                              <button
                                type="button"
                                disabled={busyAction !== null || !queryVal.trim()}
                                onClick={async () => {
                                  await ensureSyncedToServer()
                                  await onSearchKeyframeReferences(
                                    selectedShot.id,
                                    kf.id,
                                    queryVal.trim(),
                                  )
                                }}
                                className="flex shrink-0 items-center gap-1 rounded bg-blue-500 px-2.5 py-1 text-[11px] font-medium text-white hover:brightness-110 disabled:opacity-45"
                              >
                                {busyAction === `ref_search:${kf.id}` ? (
                                  <Loader2 className="h-3 w-3 animate-spin" />
                                ) : (
                                  <Search className="h-3 w-3" />
                                )}
                                搜索
                              </button>
                            </div>

                            {busyAction === `ref_web:${kf.id}` && (
                              <div className="flex items-center gap-1.5 text-[11px] text-blue-300">
                                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                                正在下载原图并检测分辨率，低于高清阈值将自动插值超分...
                              </div>
                            )}

                            {candidates.length > 0 ? (
                              <>
                                <div className="text-[10px] text-muted">
                                  点选即追加挂载为 图1/图2…（最多 {MAX_KEYFRAME_REFS} 张），再搜其他物体可继续追加
                                </div>
                                <div className="grid max-h-56 grid-cols-3 gap-1.5 overflow-y-auto pr-0.5">
                                  {candidates.map((cand, cIdx) => {
                                    const previewSrc =
                                      normalizeCandidatePreviewUrl(cand.thumb_url) ||
                                      cand.url_or_path
                                    return (
                                      <button
                                        key={`${cand.url_or_path}-${cIdx}`}
                                        type="button"
                                        disabled={
                                          busyAction !== null || refs.length >= MAX_KEYFRAME_REFS
                                        }
                                        onClick={async () => {
                                          await ensureSyncedToServer()
                                          await onSelectWebReference(
                                            selectedShot.id,
                                            kf.id,
                                            cand,
                                            queryVal.trim(),
                                          )
                                        }}
                                        title={cand.title || cand.url_or_path}
                                        className="group relative aspect-video overflow-hidden rounded border border-hairline bg-black/50 text-left hover:border-blue-400 disabled:opacity-45"
                                      >
                                        <img
                                          src={previewSrc}
                                          alt={cand.title || '候选参考图'}
                                          referrerPolicy="no-referrer"
                                          onError={(e) => {
                                            const img = e.currentTarget
                                            if (
                                              cand.url_or_path &&
                                              previewSrc !== cand.url_or_path &&
                                              !img.dataset.fallbackTried
                                            ) {
                                              img.dataset.fallbackTried = '1'
                                              img.src = cand.url_or_path
                                            }
                                          }}
                                          className="h-full w-full object-cover transition group-hover:scale-105"
                                        />
                                        <div className="pointer-events-none absolute inset-x-0 bottom-0 flex items-center justify-between bg-black/70 px-1 py-0.5 text-[9px] text-ink/90">
                                          <span className="truncate">
                                            {cand.source === 'wikimedia' ? 'Wiki' : 'Bing'}
                                          </span>
                                          {cand.width > 0 && cand.height > 0 && (
                                            <span className="mono-num shrink-0">
                                              {cand.width}×{cand.height}
                                            </span>
                                          )}
                                        </div>
                                      </button>
                                    )
                                  })}
                                </div>
                              </>
                            ) : (
                              busyAction !== `ref_search:${kf.id}` && (
                                <p className="py-2 text-center text-[11px] text-muted">
                                  点击「搜索」获取网络高清参考图候选，点选即追加并自动超分提清。
                                </p>
                              )
                            )}
                          </div>
                        )}
                      </div>

                      {/* Step C: Image Generation Prompt & LLM Refinement */}
                      {(hasPrompt || kf.desc_confirmed) && (
                        <div className="space-y-2 border-t border-hairline pt-2.5">
                          <div className="flex items-center justify-between">
                            <label className="font-medium text-ink">
                              3. 生图提示词（可用 &lt;Picture 1&gt; 引用参考图）
                            </label>
                            <div className="flex items-center gap-2">
                              <button
                                type="button"
                                disabled={!hasPrompt}
                                onClick={() => handleCopyPrompt(kf.id, kf.image_prompt || '')}
                                className="flex items-center gap-1 text-[11px] text-muted hover:text-amber-cinema disabled:opacity-40"
                              >
                                <Copy className="h-3 w-3" />
                                {copiedKfId === kf.id ? '已复制' : '复制'}
                              </button>
                            </div>
                          </div>

                          {refs.length > 0 && (
                            <div className="space-y-1.5">
                              <div className="flex flex-wrap items-center gap-1">
                                <span className="text-[10px] text-muted">插入引用：</span>
                                {refs.map((ref, rIdx) => (
                                  <button
                                    key={ref.id}
                                    type="button"
                                    onClick={() => insertPictureTag(idx, kf, rIdx + 1)}
                                    className="mono-num rounded border border-blue-400/40 bg-blue-500/10 px-1.5 py-0.5 text-[10px] text-blue-300 hover:bg-blue-500/20"
                                  >
                                    + &lt;Picture {rIdx + 1}&gt;{ref.label ? ` ${ref.label}` : ''}
                                  </button>
                                ))}
                              </div>

                              {hasPrompt && !hasPictureTag && (
                                <div className="flex items-center justify-between gap-2 rounded border border-amber-cinema/45 bg-amber-cinema/10 px-2 py-1.5 text-[10px] text-amber-cinema">
                                  <span>
                                    提示词尚未写入 &lt;Picture 1&gt;，点击右侧可由千问看图改写以防与参考图主体冲突（生图时也会自动看图融合）。
                                  </span>
                                  <button
                                    type="button"
                                    disabled={busyAction !== null || !hasDesc}
                                    onClick={async () => {
                                      await ensureSyncedToServer()
                                      await onGenerateKeyframePrompt(
                                        selectedShot.id,
                                        kf.id,
                                        kf.desc,
                                      )
                                    }}
                                    className="shrink-0 rounded bg-amber-cinema px-2 py-1 font-semibold text-canvas hover:brightness-110 disabled:opacity-45"
                                  >
                                    千问看图融合
                                  </button>
                                </div>
                              )}
                            </div>
                          )}

                          <textarea
                            ref={(el) => {
                              promptTextareaRefs.current[kf.id] = el
                            }}
                            rows={4}
                            value={kf.image_prompt ?? ''}
                            onChange={(e) =>
                              updateDraftKeyframe(idx, {
                                image_prompt: e.target.value,
                                prompt_confirmed: false,
                              })
                            }
                            placeholder="点击上方「确认描述并生成图片提示词」由千问结合参考图自动生成，或直接填写..."
                            className="w-full resize-y rounded border border-hairline bg-console px-2.5 py-1.5 leading-relaxed text-ink focus:border-amber-cinema focus:outline-none"
                          />

                          <div>
                            <label className="mb-1 block text-[11px] text-muted">
                              负向排除词（不想出现在图里的内容）
                            </label>
                            <textarea
                              rows={2}
                              value={kf.negative_prompt ?? ''}
                              onChange={(e) =>
                                updateDraftKeyframe(idx, {
                                  negative_prompt: e.target.value,
                                  prompt_confirmed: false,
                                })
                              }
                              placeholder="例如：画面水印文字，人体手指变形，廉价塑料质感..."
                              className="w-full resize-y rounded border border-hairline bg-console px-2 py-1 text-[11px] leading-relaxed text-ink/90 focus:border-amber-cinema focus:outline-none"
                            />
                          </div>

                          {kf.prompt_notes && (
                            <p className="rounded bg-console/60 px-2 py-1 text-[11px] leading-relaxed text-muted">
                              光影与构图说明：{kf.prompt_notes}
                            </p>
                          )}

                          <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                            <button
                              type="button"
                              disabled={busyAction !== null}
                              onClick={async () => {
                                await ensureSyncedToServer()
                                onOpenPromptCoCreate(selectedShot.id, kf.id)
                              }}
                              className="flex flex-1 items-center justify-center gap-1 rounded border border-amber-cinema/50 bg-amber-cinema/15 py-1.5 text-[11px] font-medium text-amber-cinema hover:bg-amber-cinema/25 disabled:opacity-45"
                            >
                              <MessageSquareMore className="h-3.5 w-3.5" />
                              与千问优化提示词
                            </button>

                            <button
                              type="button"
                              disabled={busyAction !== null || !hasPrompt}
                              onClick={async () => {
                                const nextConfirmed = !kf.prompt_confirmed
                                const nextList = draftKeyframes.map((item, i) =>
                                  i === idx
                                    ? {
                                        ...item,
                                        desc_confirmed: true,
                                        prompt_confirmed: nextConfirmed,
                                      }
                                    : item,
                                )
                                setDraftKeyframes(nextList)
                                await onUpdateShotKeyframes(selectedShot.id, {
                                  keyframe_strategy: draftStrategy,
                                  keyframes: nextList,
                                })
                              }}
                              className={`flex items-center gap-1 rounded px-2.5 py-1.5 text-[11px] font-semibold transition disabled:opacity-45 ${
                                kf.prompt_confirmed
                                  ? 'border border-emerald-500/45 bg-emerald-500/20 text-emerald-300 hover:bg-emerald-500/30'
                                  : 'bg-emerald-500 text-canvas hover:brightness-110'
                              }`}
                            >
                              <Check className="h-3.5 w-3.5" />
                              {kf.prompt_confirmed ? '已定稿（点击取消）' : '确认定稿'}
                            </button>
                          </div>
                        </div>
                      )}

                      {/* Step D: MiniMax H3 Image Generation & Candidate Switch */}
                      {(hasPrompt || kf.desc_confirmed || Boolean(kf.selected_keyframe)) && (
                        <div className="space-y-2 border-t border-hairline/70 pt-2">
                          <div className="flex items-center justify-between">
                            <span className="font-medium text-ink">4. 关键帧图片（MiniMax H3）</span>
                            {kf.selected_keyframe && (
                              <span
                                className={`rounded border px-1.5 py-0.5 text-[10px] ${
                                  kf.image_confirmed
                                    ? 'border-emerald-500/50 bg-emerald-500/20 text-emerald-300'
                                    : 'border-amber-cinema/50 bg-amber-cinema/15 text-amber-cinema'
                                }`}
                              >
                                {kf.image_confirmed ? '✓ 已确认锁定为视频关键帧' : '⚠ 待确认锁定'}
                              </span>
                            )}
                          </div>

                          {(() => {
                            const selectedImgUrl = toProjectMediaUrl(kf.selected_keyframe)
                            const genCandidates = kf.generated_candidates ?? []
                            const shotHistory = selectedShot.history_keyframe_images ?? []
                            const showShotHistory = Boolean(shotHistoryOpenByKf[kf.id])
                            const generatingThisImage =
                              busyAction === `gen_img:${kf.id}` || batchGeneratingImages
                            const selectingThisImage = busyAction === `kf_img_sel:${kf.id}`
                            const hasRefImg = refs.length > 0
                            const refSummary = refs
                              .map((r, rIdx) => `图${rIdx + 1}${r.label ? ' ' + r.label : ''}`)
                              .join('、')

                            return (
                              <>
                                {hasRefImg && (
                                  <label className="flex cursor-pointer items-center justify-between gap-2 rounded border border-blue-500/30 bg-blue-500/10 px-2 py-1 text-[11px] text-blue-200">
                                    <span className="truncate">
                                      生图时传入 {refs.length} 张参考图{inheritedFromShot ? '（复用同镜）' : ''}（{refSummary}）
                                    </span>
                                    <input
                                      type="checkbox"
                                      checked={useRef}
                                      onChange={(e) =>
                                        setUseRefByKf((prev) => ({
                                          ...prev,
                                          [kf.id]: e.target.checked,
                                        }))
                                      }
                                      className="accent-blue-400"
                                    />
                                  </label>
                                )}

                                {genInfo && genInfo.usedReferenceCount > 0 && (
                                  <div className="rounded border border-emerald-500/35 bg-emerald-500/10 px-2 py-1 text-[10px] text-emerald-300">
                                    本次已传入 {genInfo.usedReferenceCount} 张参考图参与生图
                                    {genInfo.autoFusedReferences
                                      ? '（并已自动看图融合提示词）'
                                      : ''}
                                  </div>
                                )}

                                {selectedImgUrl && (
                                  <div className="space-y-2">
                                    <div
                                      className={`overflow-hidden rounded border bg-black/50 ${
                                        kf.image_confirmed
                                          ? 'border-emerald-500/60 ring-1 ring-emerald-500/30'
                                          : 'border-amber-cinema/50'
                                      } ${
                                        aspectRatio === '9:16'
                                          ? 'mx-auto aspect-[9/16] max-h-56'
                                          : 'aspect-video w-full'
                                      }`}
                                    >
                                      <img
                                        src={selectedImgUrl}
                                        alt={kf.desc || kf.id}
                                        className="h-full w-full object-cover"
                                      />
                                    </div>

                                    {kf.image_confirmed ? (
                                      <div className="flex items-center justify-between gap-2 rounded border border-emerald-500/40 bg-emerald-500/10 px-2.5 py-1.5 text-[11px] text-emerald-300">
                                        <span className="flex items-center gap-1.5 font-medium">
                                          <CheckCircle2 className="h-3.5 w-3.5" />
                                          已确认锁定（生成视频将使用此图）
                                        </span>
                                        <button
                                          type="button"
                                          disabled={busyAction !== null}
                                          onClick={async () => {
                                            await ensureSyncedToServer()
                                            await onSelectKeyframeImage(
                                              selectedShot.id,
                                              kf.id,
                                              kf.selected_keyframe,
                                              false,
                                            )
                                          }}
                                          className="text-[10px] text-muted underline hover:text-ink disabled:opacity-45"
                                        >
                                          取消锁定
                                        </button>
                                      </div>
                                    ) : (
                                      <button
                                        type="button"
                                        disabled={busyAction !== null}
                                        onClick={async () => {
                                          await ensureSyncedToServer()
                                          await onSelectKeyframeImage(
                                            selectedShot.id,
                                            kf.id,
                                            kf.selected_keyframe,
                                            true,
                                          )
                                        }}
                                        className="flex w-full items-center justify-center gap-1.5 rounded bg-emerald-500 py-1.5 text-[11px] font-semibold text-canvas transition hover:brightness-110 disabled:opacity-45"
                                      >
                                        {selectingThisImage ? (
                                          <Loader2 className="h-3.5 w-3.5 animate-spin" />
                                        ) : (
                                          <Check className="h-3.5 w-3.5" />
                                        )}
                                        确认锁定此图为最终关键帧
                                      </button>
                                    )}
                                  </div>
                                )}

                                {(genCandidates.length >= 1 || shotHistory.length >= 1) && (
                                  <div className="space-y-1.5 rounded border border-hairline/70 bg-console/60 p-2">
                                    <div className="flex items-center justify-between gap-2">
                                      <span className="text-[10px] text-muted">
                                        {genCandidates.length > 0
                                          ? `历史候选图（共 ${genCandidates.length} 张 · 点击切换预览再确认）`
                                          : '从本镜全部历史图片选取'}
                                      </span>
                                      {shotHistory.length > genCandidates.length && (
                                        <button
                                          type="button"
                                          onClick={() =>
                                            setShotHistoryOpenByKf((prev) => ({
                                              ...prev,
                                              [kf.id]: !showShotHistory,
                                            }))
                                          }
                                          className="text-[10px] text-amber-cinema hover:underline"
                                        >
                                          {showShotHistory
                                            ? '收起本镜全部历史'
                                            : `从本镜全部历史选取 (${shotHistory.length})`}
                                        </button>
                                      )}
                                    </div>

                                    {genCandidates.length > 0 && (
                                      <div className="flex flex-wrap gap-1.5">
                                        {genCandidates.map((candRel, cIdx) => {
                                          const candUrl = toProjectMediaUrl(candRel)
                                          if (!candUrl) return null
                                          const isSelected = candRel === kf.selected_keyframe
                                          const isLocked = isSelected && Boolean(kf.image_confirmed)
                                          const fname = candRel.split('/').pop() || candRel
                                          return (
                                            <button
                                              key={candRel}
                                              type="button"
                                              disabled={busyAction !== null}
                                              onClick={async () => {
                                                await ensureSyncedToServer()
                                                await onSelectKeyframeImage(
                                                  selectedShot.id,
                                                  kf.id,
                                                  candRel,
                                                  isSelected ? Boolean(kf.image_confirmed) : false,
                                                )
                                              }}
                                              title={`候选 #${cIdx + 1}: ${fname}`}
                                              className={`relative h-12 w-20 overflow-hidden rounded border transition ${
                                                isLocked
                                                  ? 'border-emerald-400 ring-1 ring-emerald-400/60'
                                                  : isSelected
                                                    ? 'border-amber-cinema ring-1 ring-amber-cinema/50'
                                                    : 'border-hairline opacity-75 hover:opacity-100'
                                              }`}
                                            >
                                              <img
                                                src={candUrl}
                                                alt={`候选 ${cIdx + 1}`}
                                                className="h-full w-full object-cover"
                                              />
                                              <span className="mono-num absolute left-0.5 top-0.5 rounded bg-black/75 px-1 text-[9px] text-ink">
                                                #{cIdx + 1}
                                              </span>
                                              {isLocked && (
                                                <span className="absolute bottom-0.5 right-0.5 rounded bg-emerald-500 px-1 text-[9px] font-semibold text-canvas">
                                                  已锁
                                                </span>
                                              )}
                                            </button>
                                          )
                                        })}
                                      </div>
                                    )}

                                    {(showShotHistory || genCandidates.length === 0) && shotHistory.length > 0 && (
                                      <div className="space-y-1 border-t border-hairline/70 pt-1.5">
                                        <span className="block text-[10px] text-amber-cinema">
                                          本镜所有历史生成图（点击直接选定并锁定给当前帧）：
                                        </span>
                                        <div className="flex flex-wrap gap-1.5">
                                          {shotHistory.map((histRel, hIdx) => {
                                            const histUrl = toProjectMediaUrl(histRel)
                                            if (!histUrl) return null
                                            const isLocked =
                                              histRel === kf.selected_keyframe && Boolean(kf.image_confirmed)
                                            const fname = histRel.split('/').pop() || histRel
                                            return (
                                              <button
                                                key={`all-${histRel}`}
                                                type="button"
                                                disabled={busyAction !== null}
                                                onClick={async () => {
                                                  await ensureSyncedToServer()
                                                  await onSelectKeyframeImage(
                                                    selectedShot.id,
                                                    kf.id,
                                                    histRel,
                                                    true,
                                                  )
                                                }}
                                                title={`选定并确认：${fname}`}
                                                className={`relative h-12 w-20 overflow-hidden rounded border transition ${
                                                  isLocked
                                                    ? 'border-emerald-400 ring-1 ring-emerald-400/60'
                                                    : 'border-hairline opacity-80 hover:border-amber-cinema hover:opacity-100'
                                                }`}
                                              >
                                                <img
                                                  src={histUrl}
                                                  alt={fname}
                                                  className="h-full w-full object-cover"
                                                />
                                                <span className="mono-num absolute left-0.5 top-0.5 rounded bg-black/75 px-1 text-[9px] text-ink">
                                                  图{hIdx + 1}
                                                </span>
                                              </button>
                                            )
                                          })}
                                        </div>
                                      </div>
                                    )}
                                  </div>
                                )}

                                {kf.prompt_confirmed ? (
                                  <button
                                    type="button"
                                    disabled={busyAction !== null}
                                    onClick={async () => {
                                      await ensureSyncedToServer()
                                      await onGenerateKeyframeImage(
                                        selectedShot.id,
                                        kf.id,
                                        kf.image_prompt,
                                        hasRefImg && useRef,
                                      )
                                    }}
                                    className={`flex w-full items-center justify-center gap-1.5 rounded py-1.5 text-[11px] font-semibold transition disabled:opacity-45 ${
                                      selectedImgUrl
                                        ? 'border border-hairline bg-console text-ink hover:border-amber-cinema/60'
                                        : 'bg-emerald-500 text-canvas hover:brightness-110'
                                    }`}
                                  >
                                    {generatingThisImage ? (
                                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                                    ) : selectedImgUrl ? (
                                      <RefreshCw className="h-3.5 w-3.5" />
                                    ) : (
                                      <ImagePlus className="h-3.5 w-3.5" />
                                    )}
                                    {generatingThisImage
                                      ? hasRefImg && useRef
                                        ? `正结合 ${refs.length} 张参考图生成中（约 25–75 秒）...`
                                        : 'MiniMax H3 生图中（约 15–45 秒）...'
                                      : selectedImgUrl
                                        ? hasRefImg && useRef
                                          ? `参考 ${refs.length} 张图重新生成`
                                          : '重新生成一张'
                                        : hasRefImg && useRef
                                          ? `参考 ${refs.length} 张图生成关键帧（MiniMax H3）`
                                          : '生成关键帧图片（MiniMax H3）'}
                                  </button>
                                ) : (
                                  hasPrompt && (
                                    <div className="flex items-center justify-between gap-2 rounded border border-dashed border-hairline bg-console/60 px-2.5 py-1.5 text-[11px] text-muted">
                                      <span>先点上方「确认定稿」即可生图</span>
                                      <button
                                        type="button"
                                        disabled={busyAction !== null}
                                        onClick={async () => {
                                          const nextList = draftKeyframes.map((item, i) =>
                                            i === idx
                                              ? {
                                                  ...item,
                                                  desc_confirmed: true,
                                                  prompt_confirmed: true,
                                                }
                                              : item,
                                          )
                                          setDraftKeyframes(nextList)
                                          await onUpdateShotKeyframes(selectedShot.id, {
                                            keyframe_strategy: draftStrategy,
                                            keyframes: nextList,
                                          })
                                          await onGenerateKeyframeImage(
                                            selectedShot.id,
                                            kf.id,
                                            kf.image_prompt,
                                            hasRefImg && useRef,
                                          )
                                        }}
                                        className="shrink-0 rounded bg-emerald-500/20 px-2 py-0.5 font-medium text-emerald-300 hover:bg-emerald-500/30 disabled:opacity-45"
                                      >
                                        定稿并生图
                                      </button>
                                    </div>
                                  )
                                )}
                              </>
                            )
                          })()}
                        </div>
                      )}
                    </div>
                  )
                })}
              </div>
            )}

            {/* Step 3 -> Step 4 Video Generation Handoff */}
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
                  className={`space-y-2 rounded border p-3 ${
                    allConfirmed
                      ? 'border-emerald-500/40 bg-emerald-500/10'
                      : 'border-amber-cinema/50 bg-amber-cinema/10'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span
                      className={`flex items-center gap-1.5 text-[11px] font-semibold ${
                        allConfirmed ? 'text-emerald-300' : 'text-amber-cinema'
                      }`}
                    >
                      <Film className="h-3.5 w-3.5" />
                      {selectedShot.media_level === 'L3'
                        ? '本镜关键帧已升级为视频成片 (L3)'
                        : allConfirmed
                          ? '关键帧已确认锁定，可进入第 4 步生成本镜视频'
                          : '已有关键帧图片，请先确认锁定再生成视频（避免用错旧图）'}
                    </span>
                    <button
                      type="button"
                      onClick={() => onGoToStep(4)}
                      className="text-[11px] font-medium text-amber-cinema hover:underline"
                    >
                      前往第 4 步 →
                    </button>
                  </div>

                  {isRendering && activeVideoJob ? (
                    <div className="flex items-center justify-between text-[11px] text-amber-cinema">
                      <span className="flex items-center gap-1.5">
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                        {activeVideoJob.stage}
                      </span>
                      <span className="mono-num font-semibold">{activeVideoJob.progress_pct}%</span>
                    </div>
                  ) : selectedShot.media_level === 'L3' ? (
                    <div className="flex flex-wrap gap-2">
                      {onPreviewShotInPlayer && (
                        <button
                          type="button"
                          onClick={() => onPreviewShotInPlayer(selectedShot)}
                          className="flex flex-1 items-center justify-center gap-1.5 rounded bg-emerald-500 px-2.5 py-1.5 text-[11px] font-semibold text-canvas hover:brightness-110"
                        >
                          在导演台同步音乐预览
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => onGoToStep(4)}
                        className="rounded border border-hairline bg-console px-2.5 py-1.5 text-[11px] font-medium text-ink hover:border-amber-cinema/60"
                      >
                        去第 4 步微调 / 重生成
                      </button>
                    </div>
                  ) : !allConfirmed && unconfirmedKfs.length > 0 ? (
                    <div className="flex flex-wrap gap-2">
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
                        className="flex flex-1 items-center justify-center gap-1.5 rounded bg-amber-cinema px-2.5 py-1.5 text-[11px] font-semibold text-canvas hover:brightness-110 disabled:opacity-45"
                      >
                        <Check className="h-3.5 w-3.5" />
                        一键确认锁定当前首/尾帧图片（{unconfirmedKfs.length} 张）
                      </button>
                      <button
                        type="button"
                        onClick={() => onGoToStep(4)}
                        className="rounded border border-hairline bg-console px-2.5 py-1.5 text-[11px] font-medium text-ink hover:border-amber-cinema/60"
                      >
                        前往第 4 步选图
                      </button>
                    </div>
                  ) : (
                    <div className="flex flex-wrap gap-2">
                      {onGenerateShotVideo && (
                        <button
                          type="button"
                          disabled={busyAction !== null}
                          onClick={async () => {
                            await onGenerateShotVideo(selectedShot.id)
                            onGoToStep(4)
                          }}
                          className="flex flex-1 items-center justify-center gap-1.5 rounded bg-emerald-500 px-2.5 py-1.5 text-[11px] font-semibold text-canvas hover:brightness-110 disabled:opacity-45"
                        >
                          <Film className="h-3.5 w-3.5" />
                          生成本镜视频（快速预览）
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => onGoToStep(4)}
                        className="rounded border border-hairline bg-console px-2.5 py-1.5 text-[11px] font-medium text-ink hover:border-amber-cinema/60"
                      >
                        进入第 4 步配参数
                      </button>
                    </div>
                  )}
                </div>
              )
            })()}

            {/* Collapsible File-First Convention Guide (L1/L2 local file drop-in) */}
            <div className="rounded border border-hairline bg-canvas">
              <button
                type="button"
                onClick={() => setDropInOpen((v) => !v)}
                className="flex w-full items-center justify-between px-3 py-2 text-[11px] text-muted hover:text-ink"
              >
                <span className="flex items-center gap-1.5">
                  <FolderOpen className="h-3.5 w-3.5 text-amber-cinema/80" />
                  高级：手动放置本地参考图 / 关键帧图目录（已就绪 参考图 {l1Count} · 关键帧 {l2Count}）
                </span>
                {dropInOpen ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
              </button>
              {dropInOpen && (
                <div className="space-y-1 border-t border-hairline px-3 py-2 text-[11px] text-muted">
                  <p>放入以下路径后播放器会热监听自动升级画质预览：</p>
                  <div className="mono-num space-y-0.5 text-ink/85">
                    <div>L1 参考图：refs/{selectedShot.id}_ref.jpg</div>
                    <div>L2 首关键帧：keyframes/{selectedShot.id}_kf1.png</div>
                    <div>L2 尾关键帧：keyframes/{selectedShot.id}_kf2.png</div>
                  </div>
                </div>
              )}
            </div>
          </div>
        )
      )}
    </div>
  )
}
