import { useRef, useState } from 'react'
import {
  ArrowDown,
  ArrowUp,
  ArrowUpRight,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Copy,
  Globe,
  ImagePlus,
  Loader2,
  Lock,
  Maximize2,
  MessageSquareMore,
  Plus,
  RefreshCw,
  Sparkles,
  Trash2,
  Upload,
  Wand2,
} from 'lucide-react'
import type {
  KeyframeItem,
  KeyframeReferenceItem,
  KeyframeStrategy,
  RefRole,
  ResolvedShot,
} from '../types/studio'
import {
  MAX_KEYFRAME_REFS,
  REF_ROLE_OPTIONS,
  keyframeStatusBadge,
  resolveKeyframeReferences,
} from '../utils/keyframes'
import { KEYFRAME_ROLE_LABELS } from '../utils/labels'

interface KeyframeDetailPaneProps {
  aspectRatio: '16:9' | '9:16'
  stageLocked?: boolean
  selectedShot: ResolvedShot | null
  activeKf: KeyframeItem | null
  activeKfIdx: number
  draftKeyframes: KeyframeItem[]
  draftStrategy: KeyframeStrategy
  shotSharedRefs: KeyframeReferenceItem[]
  noProtagonist: boolean
  busyAction: string | null
  genInfoByKf: Record<string, { usedReferenceCount: number; autoFusedReferences: boolean }>
  toProjectMediaUrl: (relPath: string | null | undefined) => string | null
  onSelectKfIdx: (idx: number) => void
  onAddKeyframe: () => void
  onRemoveKeyframe: (idx: number) => void
  onUpdateDraftKeyframe: (idx: number, patch: Partial<KeyframeItem>) => void
  onCommitKeyframes: (nextList: KeyframeItem[]) => Promise<void>
  onRecommendShotKeyframes: (shotId: string) => Promise<void>
  ensureSyncedToServer: () => Promise<void>
  onGenerateKeyframePrompt: (shotId: string, kfId: string, desc: string) => Promise<void>
  onGenerateKeyframeImage: (
    shotId: string,
    kfId: string,
    prompt?: string,
    useReference?: boolean,
  ) => Promise<void>
  onUploadKeyframeReference: (shotId: string, kfId: string, files: File[]) => Promise<void>
  onOpenWebSearch: (shotId: string, kf: KeyframeItem) => void
  onUpdateKeyframeReference: (
    shotId: string,
    kfId: string,
    refId: string,
    payload: { label?: string; role?: RefRole; move?: 'up' | 'down' },
  ) => Promise<void>
  onUpscaleKeyframeReference: (shotId: string, kfId: string, refId?: string) => Promise<void>
  onClearKeyframeReference: (shotId: string, kfId: string, refId?: string) => Promise<void>
  onOpenPromptCoCreate: (shotId: string, kfId: string) => void
  onSelectKeyframeImage: (
    shotId: string,
    kfId: string,
    selectedKeyframe: string | null,
    confirm: boolean,
  ) => Promise<void>
  onOpenLightbox: (url: string, caption: string, kf: KeyframeItem) => void
}

export function KeyframeDetailPane({
  aspectRatio,
  stageLocked = false,
  selectedShot,
  activeKf,
  activeKfIdx,
  draftKeyframes,
  draftStrategy: _draftStrategy,
  shotSharedRefs,
  noProtagonist,
  busyAction,
  genInfoByKf,
  toProjectMediaUrl,
  onSelectKfIdx,
  onAddKeyframe,
  onRemoveKeyframe,
  onUpdateDraftKeyframe,
  onCommitKeyframes,
  onRecommendShotKeyframes,
  ensureSyncedToServer,
  onGenerateKeyframePrompt,
  onGenerateKeyframeImage,
  onUploadKeyframeReference,
  onOpenWebSearch,
  onUpdateKeyframeReference,
  onUpscaleKeyframeReference,
  onClearKeyframeReference,
  onOpenPromptCoCreate,
  onSelectKeyframeImage,
  onOpenLightbox,
}: KeyframeDetailPaneProps) {
  const [copiedKfId, setCopiedKfId] = useState<string | null>(null)
  const [useRefByKf, setUseRefByKf] = useState<Record<string, boolean>>({})
  const [labelDraftByRef, setLabelDraftByRef] = useState<Record<string, string>>({})
  const [shotHistoryOpenByKf, setShotHistoryOpenByKf] = useState<Record<string, boolean>>({})
  const [advancedPromptOpen, setAdvancedPromptOpen] = useState(false)
  const uiDisabled = stageLocked || busyAction !== null

  const fileInputRef = useRef<HTMLInputElement | null>(null)
  const promptTextareaRef = useRef<HTMLTextAreaElement | null>(null)

  if (!selectedShot) {
    return (
      <div className="flex h-full items-center justify-center bg-console p-6 text-center text-xs text-muted">
        请先生成文字分镜，再在左侧点击任意镜头或关键帧进行编辑。
      </div>
    )
  }

  if (!activeKf || activeKfIdx < 0) {
    const recommendingThisShot = busyAction === 'recommend_keyframes'
    return (
      <div className="flex h-full flex-col items-center justify-center bg-console p-6 text-center text-xs">
        <div className="max-w-sm space-y-3 rounded-lg border border-dashed border-hairline bg-canvas p-5">
          <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-full bg-amber-cinema/15 text-amber-cinema">
            <ImagePlus className="h-5 w-5" />
          </div>
          <div>
            <div className="text-sm font-semibold text-ink">
              第 {selectedShot.index} 镜暂无关键帧
            </div>
            <p className="mt-1 line-clamp-2 text-[11px] leading-relaxed text-muted">
              {selectedShot.visual_desc}
            </p>
          </div>
          <div className="flex items-center justify-center gap-2 pt-1">
            <button
              type="button"
              disabled={busyAction !== null}
              onClick={() => onRecommendShotKeyframes(selectedShot.id)}
              className="flex items-center gap-1.5 rounded bg-amber-cinema px-3 py-1.5 text-xs font-semibold text-canvas hover:brightness-110 disabled:opacity-45"
            >
              {recommendingThisShot ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Sparkles className="h-3.5 w-3.5" />
              )}
              {recommendingThisShot ? 'AI 推荐中...' : 'AI 推荐本镜关键帧'}
            </button>
            <button
              type="button"
              disabled={busyAction !== null}
              onClick={onAddKeyframe}
              className="flex items-center gap-1 rounded border border-hairline bg-console px-3 py-1.5 text-xs text-ink hover:border-amber-cinema/60 disabled:opacity-45"
            >
              <Plus className="h-3.5 w-3.5" />
              手动新增关键帧
            </button>
          </div>
        </div>
      </div>
    )
  }

  const kf = activeKf
  const idx = activeKfIdx
  const statusMeta = keyframeStatusBadge(kf)
  const generatingThisPrompt = busyAction === `prompt:${kf.id}`
  const batchGeneratingImages = busyAction === 'gen_shot_imgs'
  const generatingThisImage = busyAction === `gen_img:${kf.id}` || batchGeneratingImages
  const selectingThisImage = busyAction === `kf_img_sel:${kf.id}`
  const hasPrompt = Boolean(kf.image_prompt?.trim())
  const hasDesc = Boolean(kf.desc?.trim())
  const ownRefs = resolveKeyframeReferences(kf)
  const inheritedFromShot = ownRefs.length === 0 && shotSharedRefs.length > 0
  const refs = ownRefs.length > 0 ? ownRefs : shotSharedRefs
  const hasPictureTag = /<Picture\s+\d+>/i.test(kf.image_prompt || '')
  const enableRefForGen = useRefByKf[kf.id] ?? true
  const genInfo = genInfoByKf[kf.id]
  const selectedImgUrl = toProjectMediaUrl(kf.selected_keyframe)
  const genCandidates = kf.generated_candidates ?? []
  const shotHistory = selectedShot.history_keyframe_images ?? []
  const showShotHistory = Boolean(shotHistoryOpenByKf[kf.id])
  const hasRefImg = refs.length > 0
  const refSummary = refs
    .map((r, rIdx) => `图${rIdx + 1}${r.label ? ' ' + r.label : ''}`)
    .join('、')

  async function handleCopyPrompt(text: string) {
    if (!text.trim()) return
    try {
      await navigator.clipboard.writeText(text)
      setCopiedKfId(kf.id)
      window.setTimeout(() => setCopiedKfId((prev) => (prev === kf.id ? null : prev)), 1600)
    } catch {
      // ignore clipboard errors
    }
  }

  function insertPictureTag(picIndex: number) {
    const tag = `<Picture ${picIndex}>`
    const cur = kf.image_prompt ?? ''
    const textarea = promptTextareaRef.current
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
    onUpdateDraftKeyframe(idx, {
      image_prompt: nextPrompt,
      desc_confirmed: true,
      prompt_confirmed: false,
    })
  }

  return (
    <div className="flex h-full min-h-0 flex-col bg-console text-xs">
      {/* Sticky Single-Keyframe Header + Quick Frame Tabs */}
      <div className="shrink-0 space-y-2 border-b border-hairline bg-console/95 px-3.5 py-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="mono-num font-semibold text-amber-cinema">
              #{String(selectedShot.index).padStart(2, '0')} 镜 · 帧 {idx + 1}
            </span>
            <select
              aria-label={`选择第 ${idx + 1} 帧位置`}
              value={kf.role}
              onChange={(e) =>
                onUpdateDraftKeyframe(idx, {
                  role: e.target.value as KeyframeItem['role'],
                })
              }
              className="rounded border border-hairline bg-canvas px-1.5 py-0.5 text-[11px] text-ink focus:border-amber-cinema focus:outline-none"
            >
              {Object.entries(KEYFRAME_ROLE_LABELS).map(([k, lbl]) => (
                <option key={k} value={k}>
                  {lbl}
                </option>
              ))}
            </select>
            <span className={`rounded border px-1.5 py-0.5 text-[10px] ${statusMeta.className}`}>
              {statusMeta.label}
            </span>
          </div>

          <div className="flex items-center gap-2">
            {!noProtagonist && (
              <label className="flex cursor-pointer items-center gap-1 text-[11px] text-muted hover:text-ink">
                <input
                  type="checkbox"
                  checked={kf.use_character_anchor}
                  onChange={(e) =>
                    onUpdateDraftKeyframe(idx, {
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
              onClick={() => onRemoveKeyframe(idx)}
              title="删除该关键帧"
              className="rounded p-1 text-muted hover:bg-rose-500/20 hover:text-rose-300 disabled:opacity-40"
            >
              <Trash2 className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>

        {/* Quick switcher pills inside current shot */}
        <div className="flex flex-wrap items-center gap-1.5">
          {draftKeyframes.map((item, fIdx) => {
            const active = fIdx === idx
            const badge = keyframeStatusBadge(item)
            return (
              <button
                key={item.id || fIdx}
                type="button"
                onClick={() => onSelectKfIdx(fIdx)}
                className={`flex items-center gap-1 rounded border px-2 py-0.5 text-[11px] transition ${
                  active
                    ? 'border-amber-cinema bg-amber-cinema/15 font-semibold text-amber-cinema'
                    : 'border-hairline bg-canvas text-muted hover:border-slate-500 hover:text-ink'
                }`}
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    badge.isLocked
                      ? 'bg-emerald-400'
                      : item.selected_keyframe
                        ? 'bg-amber-cinema'
                        : item.prompt_confirmed
                          ? 'bg-emerald-400/70'
                          : 'bg-slate-500'
                  }`}
                />
                帧{fIdx + 1} · {KEYFRAME_ROLE_LABELS[item.role] || item.role}
              </button>
            )
          })}
          {draftKeyframes.length < 4 && (
            <button
              type="button"
              disabled={busyAction !== null}
              onClick={onAddKeyframe}
              className="flex items-center gap-0.5 rounded border border-dashed border-hairline px-2 py-0.5 text-[11px] text-muted hover:border-amber-cinema/60 hover:text-amber-cinema disabled:opacity-45"
            >
              <Plus className="h-3 w-3" />
              新增帧
            </button>
          )}
        </div>
      </div>

      {/* Scrollable Inspector Sections */}
      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-3.5">
        {stageLocked && (
          <div className="flex items-center gap-1.5 rounded border border-emerald-500/35 bg-emerald-500/10 px-3 py-1.5 text-[11px] text-emerald-200">
            <Lock className="h-3.5 w-3.5 shrink-0" />
            <span>第 3 步已确认锁定；如需重新生图或修改，请先在中间栏底部点击「解锁修改」。</span>
          </div>
        )}
        {/* 1. Description */}
        <section className="space-y-1.5 rounded border border-hairline bg-canvas p-3">
          <div className="flex items-center justify-between">
            <label className="font-medium text-ink">1. 关键帧画面描述</label>
            {kf.desc_confirmed && <span className="text-[10px] text-sky-300">✓ 已确认描述</span>}
          </div>
          <textarea
            rows={3}
            disabled={stageLocked}
            value={kf.desc}
            onChange={(e) =>
              onUpdateDraftKeyframe(idx, {
                desc: e.target.value,
                desc_confirmed: false,
              })
            }
            placeholder="具体描写这一帧画面里的主体、动作、景别、光影与色彩..."
            className="w-full resize-y rounded border border-hairline bg-console px-2.5 py-1.5 leading-relaxed text-ink focus:border-amber-cinema focus:outline-none disabled:opacity-55"
          />
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              disabled={uiDisabled || !hasDesc}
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
                disabled={busyAction !== null || !hasDesc}
                onClick={() => onUpdateDraftKeyframe(idx, { image_prompt: kf.desc })}
                className="rounded border border-hairline bg-console px-2.5 py-1.5 text-[11px] text-muted hover:border-amber-cinema/50 hover:text-ink disabled:opacity-40"
              >
                填入描述作提示词
              </button>
            )}
          </div>
        </section>

        {/* 2. Multi-Reference Images */}
        <section className="space-y-2 rounded border border-hairline bg-canvas p-3">
          <div className="flex flex-wrap items-center justify-between gap-1.5">
            <span className="font-medium text-ink">
              2. 画面参考图
              <span className="ml-1 text-[10px] font-normal text-muted">
                {inheritedFromShot
                  ? `（已复用同镜 ${refs.length} 张）`
                  : `（${ownRefs.length}/${MAX_KEYFRAME_REFS} · 多图约束不同物体）`}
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
                ref={fileInputRef}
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
                onClick={() => fileInputRef.current?.click()}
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
                  await ensureSyncedToServer()
                  onOpenWebSearch(selectedShot.id, kf)
                }}
                className="flex items-center gap-1 rounded border border-blue-400/45 bg-blue-500/15 px-2 py-1 text-[11px] text-blue-300 hover:bg-blue-500/25 disabled:opacity-45"
              >
                <Globe className="h-3 w-3" />
                联网找参考图
              </button>
            </div>
          </div>

          {inheritedFromShot && (
            <div className="space-y-1.5 rounded border border-blue-500/30 bg-blue-500/10 p-2 text-[10px]">
              <div className="text-blue-200">
                本帧未单独上传，已自动共享同镜 {refs.length} 张参考图（点击可插入 &lt;Picture N&gt;）。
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
                      onClick={() => insertPictureTag(picNum)}
                      title={`点击将 <Picture ${picNum}> 插入下方提示词`}
                      className="flex items-center gap-1.5 rounded border border-blue-400/35 bg-console/80 p-1 pr-2 text-left hover:border-blue-400"
                    >
                      <img
                        src={itemUrl}
                        alt={ref.label || `图${picNum}`}
                        className="h-8 w-12 rounded object-cover"
                      />
                      <div className="leading-tight">
                        <div className="mono-num font-semibold text-blue-300">图{picNum}</div>
                        {ref.label && (
                          <div className="max-w-[80px] truncate text-muted">{ref.label}</div>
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
                const canUpscaleMore = Math.max(ref.width || 0, ref.height || 0) < 1920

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
                          onClick={() => insertPictureTag(picNum)}
                          title={`点击将 <Picture ${picNum}> 插入下方提示词`}
                          className="mono-num absolute left-1 top-1 rounded bg-blue-600/90 px-1 py-0.5 text-[9px] font-semibold text-white hover:bg-blue-500"
                        >
                          图{picNum}
                        </button>
                      </div>
                      <div className="min-w-0 flex-1 space-y-1">
                        <div className="flex flex-wrap items-center gap-1">
                          <button
                            type="button"
                            onClick={() => insertPictureTag(picNum)}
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
                                  onUpdateKeyframeReference(selectedShot.id, kf.id, ref.id, {
                                    move: 'up',
                                  })
                                }
                                title="上移（改变 Picture 序号）"
                                className="rounded border border-hairline bg-canvas p-0.5 text-muted hover:text-ink disabled:opacity-35"
                              >
                                <ArrowUp className="h-3 w-3" />
                              </button>
                              <button
                                type="button"
                                disabled={busyAction !== null || rIdx === refs.length - 1}
                                onClick={() =>
                                  onUpdateKeyframeReference(selectedShot.id, kf.id, ref.id, {
                                    move: 'down',
                                  })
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
                                onUpscaleKeyframeReference(selectedShot.id, kf.id, ref.id)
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
                              onClearKeyframeReference(selectedShot.id, kf.id, ref.id)
                            }
                            className="rounded border border-hairline bg-canvas px-1.5 py-0.5 text-[10px] text-muted hover:border-rose-400/50 hover:text-rose-300 disabled:opacity-45"
                          >
                            移除
                          </button>
                        </div>
                      </div>
                    </div>

                    <div className="flex items-center gap-1.5">
                      <select
                        aria-label={`图 ${picNum} 约束角色`}
                        disabled={busyAction !== null}
                        value={ref.role}
                        onChange={async (e) => {
                          await ensureSyncedToServer()
                          await onUpdateKeyframeReference(selectedShot.id, kf.id, ref.id, {
                            role: e.target.value as RefRole,
                          })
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

          {ownRefs.length === 0 && !inheritedFromShot && (
            <p className="text-[11px] text-muted">
              暂未绑定参考图。可上传本地图片，或点击「联网找参考图」在浮窗中检索多图作为物体/风格参考。
            </p>
          )}
        </section>

        {/* 3. Prompt & AI Co-Creation (Always visible) */}
        <section className="space-y-2 rounded border border-hairline bg-canvas p-3">
          <div className="flex items-center justify-between gap-2">
            <label className="font-medium text-ink">
              3. 生图提示词与 AI 共创
            </label>
            <button
              type="button"
              disabled={!hasPrompt}
              onClick={() => handleCopyPrompt(kf.image_prompt || '')}
              className="flex items-center gap-1 text-[11px] text-muted hover:text-amber-cinema disabled:opacity-40"
            >
              <Copy className="h-3 w-3" />
              {copiedKfId === kf.id ? '已复制' : '复制'}
            </button>
          </div>

          {refs.length > 0 && (
            <div className="space-y-1.5">
              <div className="flex flex-wrap items-center gap-1">
                <span className="text-[10px] text-muted">插入引用：</span>
                {refs.map((ref, rIdx) => (
                  <button
                    key={ref.id}
                    type="button"
                    onClick={() => insertPictureTag(rIdx + 1)}
                    className="mono-num rounded border border-blue-400/40 bg-blue-500/10 px-1.5 py-0.5 text-[10px] text-blue-300 hover:bg-blue-500/20"
                  >
                    + &lt;Picture {rIdx + 1}&gt;{ref.label ? ` ${ref.label}` : ''}
                  </button>
                ))}
              </div>

              {hasPrompt && !hasPictureTag && (
                <div className="flex items-center justify-between gap-2 rounded border border-amber-cinema/45 bg-amber-cinema/10 px-2 py-1.5 text-[10px] text-amber-cinema">
                  <span>
                    尚未写入 &lt;Picture 1&gt;，点击右侧可由千问看图融合改写（生图时也会自动看图融合）。
                  </span>
                  <button
                    type="button"
                    disabled={busyAction !== null || !hasDesc}
                    onClick={async () => {
                      await ensureSyncedToServer()
                      await onGenerateKeyframePrompt(selectedShot.id, kf.id, kf.desc)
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
            ref={promptTextareaRef}
            rows={4}
            disabled={stageLocked}
            value={kf.image_prompt ?? ''}
            onChange={(e) =>
              onUpdateDraftKeyframe(idx, {
                image_prompt: e.target.value,
                prompt_confirmed: false,
              })
            }
            placeholder="点击上方「确认描述并生成图片提示词」自动生成，或点下方「与千问 AI 共创提示词」展开共创浮窗..."
            className="w-full resize-y rounded border border-hairline bg-console px-2.5 py-1.5 leading-relaxed text-ink focus:border-amber-cinema focus:outline-none disabled:opacity-55"
          />

          <div>
            <button
              type="button"
              onClick={() => setAdvancedPromptOpen((v) => !v)}
              className="flex w-full items-center justify-between rounded border border-hairline/70 bg-console/70 px-2.5 py-1.5 text-[11px] text-muted hover:text-ink"
            >
              <span>
                高级选项：负向排除词与光影备注
                {(kf.negative_prompt || kf.prompt_notes) && '（已填写）'}
              </span>
              {advancedPromptOpen ? (
                <ChevronUp className="h-3.5 w-3.5" />
              ) : (
                <ChevronDown className="h-3.5 w-3.5" />
              )}
            </button>

            {advancedPromptOpen && (
              <div className="mt-2 space-y-2 rounded border border-hairline/70 bg-console/50 p-2.5">
                <div>
                  <label className="mb-1 block text-[11px] text-muted">
                    负向排除词（不想出现在图里的内容）
                  </label>
                  <textarea
                    rows={2}
                    disabled={stageLocked}
                    value={kf.negative_prompt ?? ''}
                    onChange={(e) =>
                      onUpdateDraftKeyframe(idx, {
                        negative_prompt: e.target.value,
                        prompt_confirmed: false,
                      })
                    }
                    placeholder="例如：画面水印文字，人体手指变形，廉价塑料质感..."
                    className="w-full resize-y rounded border border-hairline bg-console px-2 py-1 text-[11px] leading-relaxed text-ink/90 focus:border-amber-cinema focus:outline-none disabled:opacity-55"
                  />
                </div>
                {kf.prompt_notes && (
                  <p className="rounded bg-canvas px-2 py-1 text-[11px] leading-relaxed text-muted">
                    光影与构图说明：{kf.prompt_notes}
                  </p>
                )}
              </div>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
            <button
              type="button"
              disabled={uiDisabled}
              onClick={async () => {
                await ensureSyncedToServer()
                onOpenPromptCoCreate(selectedShot.id, kf.id)
              }}
              className="flex flex-1 items-center justify-center gap-1.5 rounded border border-amber-cinema/50 bg-amber-cinema/15 py-1.5 text-[11px] font-semibold text-amber-cinema hover:bg-amber-cinema/25 disabled:opacity-45"
            >
              <MessageSquareMore className="h-3.5 w-3.5" />
              与千问 AI 共创提示词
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
                await onCommitKeyframes(nextList)
              }}
              className={`flex items-center gap-1 rounded px-3 py-1.5 text-[11px] font-semibold transition disabled:opacity-45 ${
                kf.prompt_confirmed
                  ? 'border border-emerald-500/45 bg-emerald-500/20 text-emerald-300 hover:bg-emerald-500/30'
                  : 'bg-emerald-500 text-canvas hover:brightness-110'
              }`}
            >
              <Check className="h-3.5 w-3.5" />
              {kf.prompt_confirmed ? '已定稿（点击取消）' : '确认定稿'}
            </button>
          </div>
        </section>

        {/* 4. MiniMax H3 Image Generation & Explicit Confirmation */}
        <section className="space-y-2 rounded border border-hairline bg-canvas p-3">
          <div className="flex items-center justify-between gap-2">
            <span className="font-medium text-ink">4. 关键帧图片（MiniMax H3）</span>
            {kf.selected_keyframe && (
              <span
                className={`rounded border px-1.5 py-0.5 text-[10px] ${
                  kf.image_confirmed
                    ? 'border-emerald-500/50 bg-emerald-500/20 text-emerald-300'
                    : 'border-amber-cinema/50 bg-amber-cinema/15 text-amber-cinema'
                }`}
              >
                {kf.image_confirmed ? '✓ 已锁定为视频关键帧' : '⚠ 待确认锁定'}
              </span>
            )}
          </div>

          {hasRefImg && (
            <label className="flex cursor-pointer items-center justify-between gap-2 rounded border border-blue-500/30 bg-blue-500/10 px-2.5 py-1.5 text-[11px] text-blue-200">
              <span className="truncate">
                生图时传入 {refs.length} 张参考图{inheritedFromShot ? '（复用同镜）' : ''}（{refSummary}）
              </span>
              <input
                type="checkbox"
                checked={enableRefForGen}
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
            <div className="rounded border border-emerald-500/35 bg-emerald-500/10 px-2.5 py-1 text-[10px] text-emerald-300">
              本次已传入 {genInfo.usedReferenceCount} 张参考图参与生图
              {genInfo.autoFusedReferences ? '（并已自动看图融合提示词）' : ''}
            </div>
          )}

          {selectedImgUrl && (
            <div className="space-y-2">
              <button
                type="button"
                onClick={() =>
                  onOpenLightbox(
                    selectedImgUrl,
                    `第 ${selectedShot.index} 镜 · 帧 ${idx + 1}（${KEYFRAME_ROLE_LABELS[kf.role] || kf.role}）`,
                    kf,
                  )
                }
                title="点击放大查看高清原图"
                className={`group relative block overflow-hidden rounded border bg-black/50 ${
                  kf.image_confirmed
                    ? 'border-emerald-500/60 ring-1 ring-emerald-500/30'
                    : 'border-amber-cinema/50'
                } ${aspectRatio === '9:16' ? 'mx-auto aspect-[9/16] max-h-60' : 'aspect-video w-full'}`}
              >
                <img
                  src={selectedImgUrl}
                  alt={kf.desc || kf.id}
                  className="h-full w-full object-cover"
                />
                <span className="pointer-events-none absolute right-2 top-2 flex items-center gap-1 rounded bg-black/75 px-1.5 py-0.5 text-[10px] text-ink opacity-0 transition group-hover:opacity-100">
                  <Maximize2 className="h-3 w-3" />
                  查看大图
                </span>
              </button>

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
              disabled={uiDisabled}
              onClick={async () => {
                await ensureSyncedToServer()
                await onGenerateKeyframeImage(
                  selectedShot.id,
                  kf.id,
                  kf.image_prompt,
                  hasRefImg && enableRefForGen,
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
                ? hasRefImg && enableRefForGen
                  ? `正结合 ${refs.length} 张参考图生成中（约 25–75 秒）...`
                  : 'MiniMax H3 生图中（约 15–45 秒）...'
                : selectedImgUrl
                  ? hasRefImg && enableRefForGen
                    ? `参考 ${refs.length} 张图重新生成`
                    : '重新生成一张'
                  : hasRefImg && enableRefForGen
                    ? `参考 ${refs.length} 张图生成关键帧（MiniMax H3）`
                    : '生成关键帧图片（MiniMax H3）'}
            </button>
          ) : hasPrompt ? (
            <div className="flex items-center justify-between gap-2 rounded border border-dashed border-hairline bg-console/60 px-2.5 py-1.5 text-[11px] text-muted">
              <span>先确认提示词定稿即可调用生图</span>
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
                  await onCommitKeyframes(nextList)
                  await onGenerateKeyframeImage(
                    selectedShot.id,
                    kf.id,
                    kf.image_prompt,
                    hasRefImg && enableRefForGen,
                  )
                }}
                className="shrink-0 rounded bg-emerald-500/20 px-2.5 py-1 font-medium text-emerald-300 hover:bg-emerald-500/30 disabled:opacity-45"
              >
                定稿并生图
              </button>
            </div>
          ) : (
            <p className="text-[11px] text-muted">
              先通过第 1/3 步生成或填写生图提示词后，即可在此调用 MiniMax H3 出图并锁定确认。
            </p>
          )}
        </section>
      </div>
    </div>
  )
}
