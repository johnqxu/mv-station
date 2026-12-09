import { useEffect, useMemo, useRef, useState } from 'react'
import {
  AlertTriangle,
  Check,
  Cpu,
  Loader2,
  RotateCcw,
  Send,
  ShieldCheck,
  Sparkles,
  Undo2,
  X,
} from 'lucide-react'
import { studioApi } from '../api/client'
import type {
  MusicStructure,
  PromptCoCreateMessage,
  ResolvedShot,
  ValidationReport,
} from '../types/studio'
import { formatSectionLabel } from '../utils/labels'

interface StoryboardRegenModalProps {
  open: boolean
  slug: string
  music: MusicStructure | null
  shots: ResolvedShot[]
  validation: ValidationReport | null
  running: boolean
  onClose: () => void
  onConfirmGenerate: (opts: {
    directorFeedback: string
    targetSectionIds?: string[]
    referenceCurrentStoryboard: boolean
    snapBeats: boolean
  }) => Promise<void>
}

interface PlanDraft {
  directorFeedback: string
  scope: 'all' | 'sections'
  targetSectionIds: string[]
  pacingNote: string
}

const PLAN_FIELD_LABELS: Record<string, string> = {
  director_feedback: '导演修改意见',
  scope: '重跑范围',
  target_section_ids: '目标段落',
  pacing_note: '节奏备注',
}

const STARTER_PROMPTS = [
  '帮我诊断当前分镜的节奏、景别变化与踩拍问题',
  '主歌部分放慢节奏至 3.5–5 秒，副歌增强快切与推进感',
  '只重跑还没做关键帧和视频的段落，保护已出图段落',
  '减少连续相似大远景，多加中近景与细节特写交替',
]

export function StoryboardRegenModal({
  open,
  slug,
  music,
  shots,
  validation,
  running,
  onClose,
  onConfirmGenerate,
}: StoryboardRegenModalProps) {
  const [messages, setMessages] = useState<PromptCoCreateMessage[]>([])
  const [draft, setDraft] = useState<PlanDraft>({
    directorFeedback: '',
    scope: 'all',
    targetSectionIds: [],
    pacingNote: '',
  })
  const [prevDraft, setPrevDraft] = useState<PlanDraft | null>(null)
  const [highlightedFields, setHighlightedFields] = useState<string[]>([])
  const [referenceCurrent, setReferenceCurrent] = useState(false)
  const [briefNewerThanStoryboard, setBriefNewerThanStoryboard] = useState(false)
  const [staleDraftBackup, setStaleDraftBackup] = useState<PlanDraft | null>(null)
  const [snapBeats, setSnapBeats] = useState(true)
  const [input, setInput] = useState('')
  const [loadingHistory, setLoadingHistory] = useState(false)
  const [sending, setSending] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const chatEndRef = useRef<HTMLDivElement | null>(null)
  const referenceTouchedByUser = useRef(false)

  const sectionsMeta = useMemo(() => {
    const secs = music?.sections ?? []
    return secs.map((sec) => {
      const secShots = shots.filter((s) => s.section_id === sec.id)
      const protectedCount = secShots.filter(
        (s) => s.media_level === 'L2' || s.media_level === 'L3',
      ).length
      return {
        sec,
        shotCount: secShots.length,
        protectedCount,
      }
    })
  }, [music, shots])

  const unprotectedSectionIds = useMemo(
    () => sectionsMeta.filter((m) => m.protectedCount === 0).map((m) => m.sec.id),
    [sectionsMeta],
  )
  const totalProtectedShots = useMemo(
    () => shots.filter((s) => s.media_level === 'L2' || s.media_level === 'L3').length,
    [shots],
  )

  useEffect(() => {
    if (!open || !slug) return
    let cancelled = false
    setLoadingHistory(true)
    setError(null)
    setPrevDraft(null)
    setHighlightedFields([])
    setStaleDraftBackup(null)
    referenceTouchedByUser.current = false

    studioApi
      .getStoryboardCoCreate(slug)
      .then((session) => {
        if (cancelled) return
        setMessages(session.messages || [])
        const newerThanSb = Boolean(session.brief_newer_than_storyboard)
        const newerThanSess = Boolean(session.brief_newer_than_session)
        setBriefNewerThanStoryboard(newerThanSb)

        const loadedDraft: PlanDraft = {
          directorFeedback: session.draft_director_feedback || '',
          scope: session.draft_scope === 'sections' ? 'sections' : 'all',
          targetSectionIds: session.draft_target_section_ids || [],
          pacingNote: session.draft_pacing_note || '',
        }
        const hasOldDraft = Boolean(
          loadedDraft.directorFeedback.trim() ||
            loadedDraft.pacingNote.trim() ||
            loadedDraft.scope === 'sections',
        )

        if (newerThanSess && hasOldDraft) {
          setStaleDraftBackup(loadedDraft)
          setDraft({
            directorFeedback: '',
            scope: 'all',
            targetSectionIds: [],
            pacingNote: '',
          })
          setReferenceCurrent(false)
        } else {
          setDraft(loadedDraft)
          setReferenceCurrent(!newerThanSb && loadedDraft.scope === 'sections')
          const lastAssistant = [...(session.messages || [])]
            .reverse()
            .find((m) => m.role === 'assistant')
          if (lastAssistant?.updated_fields?.length) {
            setHighlightedFields(lastAssistant.updated_fields)
          }
        }
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : String(err))
      })
      .finally(() => {
        if (!cancelled) setLoadingHistory(false)
      })

    return () => {
      cancelled = true
    }
  }, [open, slug])

  useEffect(() => {
    if (!open) return
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [open, messages.length, sending])

  if (!open) return null

  const lastAssistantMsg = [...messages].reverse().find((m) => m.role === 'assistant')
  const quickReplies = lastAssistantMsg?.quick_replies ?? []

  async function sendMessage(text: string) {
    const cleaned = text.trim()
    if (!cleaned || sending || running) return
    setError(null)
    setSending(true)
    const snapshotBefore = { ...draft, targetSectionIds: [...draft.targetSectionIds] }
    setInput('')
    try {
      const res = await studioApi.cocreateStoryboard(slug, {
        message: cleaned,
        current_director_feedback: draft.directorFeedback,
        current_scope: draft.scope,
        current_target_section_ids: draft.targetSectionIds,
        current_pacing_note: draft.pacingNote,
      })
      setMessages(res.session.messages)
      setDraft({
        directorFeedback: res.draft_director_feedback,
        scope: res.draft_scope,
        targetSectionIds: res.draft_target_section_ids,
        pacingNote: res.draft_pacing_note,
      })
      setStaleDraftBackup(null)
      if (!referenceTouchedByUser.current) {
        setReferenceCurrent(!briefNewerThanStoryboard && res.draft_scope === 'sections')
      }
      if (res.updated_fields.length > 0) {
        setPrevDraft(snapshotBefore)
        setHighlightedFields(res.updated_fields)
      } else {
        setHighlightedFields([])
      }
    } catch (err) {
      setInput(cleaned)
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setSending(false)
    }
  }

  async function handleClear() {
    if (sending || running) return
    setError(null)
    try {
      await studioApi.clearStoryboardCoCreate(slug)
      setMessages([])
      setPrevDraft(null)
      setHighlightedFields([])
      setStaleDraftBackup(null)
      if (!referenceTouchedByUser.current) {
        setReferenceCurrent(false)
      }
      setDraft({
        directorFeedback: '',
        scope: 'all',
        targetSectionIds: [],
        pacingNote: '',
      })
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    }
  }

  function toggleSectionId(secId: string) {
    setDraft((prev) => {
      const exists = prev.targetSectionIds.includes(secId)
      const nextIds = exists
        ? prev.targetSectionIds.filter((x) => x !== secId)
        : [...prev.targetSectionIds, secId]
      return {
        ...prev,
        scope: 'sections',
        targetSectionIds: nextIds,
      }
    })
  }

  async function handleConfirmRun() {
    if (sending || running) return
    if (draft.scope === 'sections' && draft.targetSectionIds.length === 0) {
      setError('选择「局部重跑指定段落」时，请至少勾选 1 个目标段落。')
      return
    }
    setError(null)
    const combinedFeedback = [
      draft.directorFeedback.trim(),
      draft.pacingNote.trim() ? `节奏与衔接备注：${draft.pacingNote.trim()}` : '',
    ]
      .filter(Boolean)
      .join('\n')
    await onConfirmGenerate({
      directorFeedback: combinedFeedback,
      targetSectionIds:
        draft.scope === 'sections' && draft.targetSectionIds.length > 0
          ? draft.targetSectionIds
          : undefined,
      referenceCurrentStoryboard: referenceCurrent,
      snapBeats,
    })
    onClose()
  }

  const canConfirm =
    !sending &&
    !running &&
    Boolean(music) &&
    (draft.scope === 'all' || draft.targetSectionIds.length > 0)

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div className="flex h-[86vh] w-full max-w-5xl flex-col overflow-hidden rounded-lg border border-hairline bg-console shadow-2xl">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-hairline px-5 py-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-7 w-7 items-center justify-center rounded bg-amber-cinema/15 text-amber-cinema">
              <Cpu className="h-4 w-4" />
            </div>
            <div>
              <h2 className="text-sm font-semibold text-ink">与千问 4 共创分镜重跑方案</h2>
              <p className="text-[11px] text-muted">
                当前共 {shots.length} 镜 ·{' '}
                {totalProtectedShots > 0
                  ? `含 ${totalProtectedShots} 镜已出图/视频（可通过局部重跑保留）`
                  : '尚未开始出图'}
                {validation ? ` · 踩拍率 ${(validation.beat_alignment_ratio * 100).toFixed(0)}%` : ''}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={sending || running || messages.length === 0}
              onClick={handleClear}
              className="flex items-center gap-1 rounded border border-hairline bg-canvas px-2.5 py-1 text-[11px] text-muted hover:text-ink disabled:opacity-40"
            >
              <RotateCcw className="h-3 w-3" />
              清空重聊
            </button>
            <button
              type="button"
              disabled={running}
              onClick={onClose}
              className="rounded p-1 text-muted hover:bg-elevated hover:text-ink disabled:opacity-40"
              title="关闭"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* Body */}
        <div className="grid min-h-0 flex-1 grid-cols-1 lg:grid-cols-12">
          {/* Left: Multi-turn Co-Create Chat */}
          <div className="flex min-h-0 flex-col border-b border-hairline bg-canvas lg:col-span-6 lg:border-b-0 lg:border-r">
            <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-4 text-xs">
              {loadingHistory ? (
                <div className="flex h-full items-center justify-center gap-2 text-muted">
                  <Loader2 className="h-4 w-4 animate-spin" />
                  正在加载重跑规划记录...
                </div>
              ) : messages.length === 0 ? (
                <div className="flex h-full flex-col justify-center space-y-4 px-1">
                  <div className="rounded-md border border-hairline bg-console p-4">
                    <div className="flex items-center gap-1.5 font-medium text-amber-cinema">
                      <Sparkles className="h-3.5 w-3.5" />
                      先商量再重跑，不盲目覆盖已有成果
                    </div>
                    <p className="mt-1.5 leading-relaxed text-muted">
                      千问 4 已读取本曲段落密度、现有分镜校验问题及关键帧/视频制作进度。你可以先让千问诊断问题、商定改法与重跑范围，右侧方案确认无误后再真正开始重跑。
                    </p>
                  </div>

                  <div>
                    <div className="mb-2 text-[11px] font-medium text-muted">
                      点击快捷切入方向，或在下方直接告诉我哪里不满意：
                    </div>
                    <div className="grid grid-cols-1 gap-2">
                      {STARTER_PROMPTS.map((p) => (
                        <button
                          key={p}
                          type="button"
                          disabled={sending || running}
                          onClick={() => sendMessage(p)}
                          className="rounded border border-hairline bg-console px-3 py-2 text-left leading-snug text-ink transition hover:border-amber-cinema/60 hover:bg-elevated disabled:opacity-50"
                        >
                          {p}
                        </button>
                      ))}
                    </div>
                  </div>
                </div>
              ) : (
                <>
                  {messages.map((msg, idx) => (
                    <div
                      key={`${msg.created_at}-${idx}`}
                      className={`flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}
                    >
                      <div
                        className={`max-w-[90%] rounded-lg px-3.5 py-2.5 leading-relaxed ${
                          msg.role === 'user'
                            ? 'border border-amber-cinema/35 bg-amber-cinema/15 text-ink'
                            : 'border border-hairline bg-console text-ink'
                        }`}
                      >
                        <div className="mb-1 text-[10px] font-medium text-muted">
                          {msg.role === 'user' ? '导演（你）' : '千问 4 分镜策划'}
                        </div>
                        <div className="whitespace-pre-wrap">{msg.content}</div>
                        {msg.role === 'assistant' && msg.updated_fields.length > 0 && (
                          <div className="mt-2 flex flex-wrap items-center gap-1 border-t border-hairline pt-2 text-[10px] text-amber-cinema">
                            <span>已更新右侧重跑方案：</span>
                            {msg.updated_fields.map((f) => (
                              <span key={f} className="rounded bg-amber-cinema/15 px-1.5 py-0.5 font-medium">
                                {PLAN_FIELD_LABELS[f] || f}
                              </span>
                            ))}
                          </div>
                        )}
                      </div>
                    </div>
                  ))}

                  {sending && (
                    <div className="flex justify-start">
                      <div className="flex items-center gap-2 rounded-lg border border-hairline bg-console px-3.5 py-2.5 text-amber-cinema">
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                        <span>千问 4 正在分析当前分镜并生成修改方案...</span>
                      </div>
                    </div>
                  )}

                  {!sending && quickReplies.length > 0 && (
                    <div className="flex flex-wrap items-center gap-1.5 pt-1">
                      <span className="text-[11px] text-muted">继续推敲：</span>
                      {quickReplies.map((qr) => (
                        <button
                          key={qr}
                          type="button"
                          onClick={() => sendMessage(qr)}
                          className="rounded-full border border-amber-cinema/40 bg-amber-cinema/10 px-2.5 py-1 text-[11px] text-amber-cinema transition hover:bg-amber-cinema/20"
                        >
                          {qr}
                        </button>
                      ))}
                    </div>
                  )}
                </>
              )}
              <div ref={chatEndRef} />
            </div>

            {error && (
              <div className="border-t border-rose-500/40 bg-rose-950/50 px-4 py-2 text-[11px] text-rose-200">
                {error}
              </div>
            )}

            <form
              onSubmit={(e) => {
                e.preventDefault()
                sendMessage(input)
              }}
              className="flex items-end gap-2 border-t border-hairline bg-console p-3"
            >
              <textarea
                rows={2}
                value={input}
                disabled={sending || running || loadingHistory}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                    e.preventDefault()
                    sendMessage(input)
                  }
                }}
                placeholder="告诉千问想怎么调分镜（例如：副歌画面太重复，我想加强推进对比；或只重跑还没做图的段落）..."
                className="min-h-[44px] flex-1 resize-none rounded border border-hairline bg-canvas px-3 py-2 text-xs text-ink placeholder:text-muted/70 focus:border-amber-cinema focus:outline-none disabled:opacity-60"
              />
              <button
                type="submit"
                disabled={sending || running || loadingHistory || !input.trim()}
                className="flex h-11 shrink-0 items-center gap-1.5 rounded bg-amber-cinema px-4 text-xs font-semibold text-canvas transition hover:brightness-110 disabled:opacity-45"
              >
                {sending ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Send className="h-3.5 w-3.5" />}
                商量
              </button>
            </form>
          </div>

          {/* Right: Executable Re-Run Plan & Explicit Confirmation */}
          <div className="flex min-h-0 flex-col bg-console lg:col-span-6">
            <div className="flex items-center justify-between border-b border-hairline px-4 py-2.5 text-xs">
              <span className="font-medium text-ink">重跑执行方案（可直接在右侧微调后确认）</span>
              {prevDraft && (
                <button
                  type="button"
                  onClick={() => {
                    setDraft(prevDraft)
                    setPrevDraft(null)
                    setHighlightedFields([])
                  }}
                  className="flex items-center gap-1 rounded border border-hairline bg-canvas px-2 py-1 text-[11px] text-amber-cinema hover:bg-elevated"
                >
                  <Undo2 className="h-3 w-3" />
                  撤回上轮
                </button>
              )}
            </div>

            <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-4 text-xs">
              {staleDraftBackup ? (
                <div className="flex items-start justify-between gap-2 rounded border border-amber-cinema/50 bg-amber-cinema/15 p-2.5 text-[11px] text-amber-100">
                  <div className="flex items-start gap-1.5">
                    <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-cinema" />
                    <span>
                      检测到第 1 步简报已更新：为防止上次残留的重跑指令（如局部重跑或旧设定）覆盖最新视觉风格与材质要求，已自动清空旧指令并切为「重跑整首歌曲 + 全新绘制」。
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      setDraft(staleDraftBackup)
                      setStaleDraftBackup(null)
                      if (!referenceTouchedByUser.current) {
                        setReferenceCurrent(staleDraftBackup.scope === 'sections')
                      }
                    }}
                    className="shrink-0 rounded border border-amber-cinema/50 bg-canvas px-2 py-0.5 text-[10px] text-amber-cinema hover:bg-elevated"
                  >
                    恢复旧指令
                  </button>
                </div>
              ) : (
                briefNewerThanStoryboard && (
                  <div className="flex items-start gap-1.5 rounded border border-amber-cinema/40 bg-amber-cinema/10 p-2.5 text-[11px] text-amber-200">
                    <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-cinema" />
                    <span>
                      检测到第 1 步简报比当前分镜更新：已默认关闭「参考现有分镜」，让千问完全按最新视觉风格、材质肌理与结构重绘。
                    </span>
                  </div>
                )
              )}

              {/* Scope selector */}
              <div className="space-y-2 rounded border border-hairline bg-canvas p-3">
                <div className="flex items-center justify-between">
                  <span className="font-medium text-ink">1. 选择重跑范围</span>
                  {highlightedFields.includes('scope') && (
                    <span className="text-[10px] font-medium text-amber-cinema">千问已更新</span>
                  )}
                </div>

                <div className="grid grid-cols-2 gap-2">
                  <button
                    type="button"
                    onClick={() => {
                      setDraft((prev) => ({ ...prev, scope: 'all' }))
                      if (!referenceTouchedByUser.current) {
                        setReferenceCurrent(false)
                      }
                    }}
                    className={`rounded border px-2.5 py-2 text-left transition ${
                      draft.scope === 'all'
                        ? 'border-amber-cinema bg-amber-cinema/15 text-ink'
                        : 'border-hairline bg-console text-muted hover:text-ink'
                    }`}
                  >
                    <div className="font-semibold">重跑整首歌曲</div>
                    <div className="mt-0.5 text-[10px] opacity-80">生成新版整曲分镜变体</div>
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setDraft((prev) => ({
                        ...prev,
                        scope: 'sections',
                        targetSectionIds:
                          prev.targetSectionIds.length > 0
                            ? prev.targetSectionIds
                            : unprotectedSectionIds.slice(0, sectionsMeta.length),
                      }))
                      if (!referenceTouchedByUser.current) {
                        setReferenceCurrent(!briefNewerThanStoryboard)
                      }
                    }}
                    className={`rounded border px-2.5 py-2 text-left transition ${
                      draft.scope === 'sections'
                        ? 'border-amber-cinema bg-amber-cinema/15 text-ink'
                        : 'border-hairline bg-console text-muted hover:text-ink'
                    }`}
                  >
                    <div className="flex items-center gap-1 font-semibold">
                      <ShieldCheck className="h-3.5 w-3.5 text-emerald-400" />
                      局部重跑指定段落
                    </div>
                    <div className="mt-0.5 text-[10px] opacity-80">其余段落关键帧/视频原样保留</div>
                  </button>
                </div>

                {draft.scope === 'sections' && sectionsMeta.length > 0 && (
                  <div className="space-y-1.5 border-t border-hairline/70 pt-2">
                    <div className="flex items-center justify-between text-[11px]">
                      <span className="text-muted">勾选需要千问重新生成分镜的段落：</span>
                      <div className="flex items-center gap-2">
                        {unprotectedSectionIds.length > 0 && (
                          <button
                            type="button"
                            onClick={() =>
                              setDraft((prev) => ({
                                ...prev,
                                targetSectionIds: unprotectedSectionIds,
                              }))
                            }
                            className="text-[10px] text-amber-cinema hover:underline"
                          >
                            只选未出图段落
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() =>
                            setDraft((prev) => ({
                              ...prev,
                              targetSectionIds: sectionsMeta.map((m) => m.sec.id),
                            }))
                          }
                          className="text-[10px] text-muted hover:text-ink"
                        >
                          全选
                        </button>
                      </div>
                    </div>

                    <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                      {sectionsMeta.map(({ sec, shotCount, protectedCount }) => {
                        const checked = draft.targetSectionIds.includes(sec.id)
                        return (
                          <button
                            key={sec.id}
                            type="button"
                            onClick={() => toggleSectionId(sec.id)}
                            className={`flex items-center justify-between gap-2 rounded border px-2.5 py-1.5 text-left transition ${
                              checked
                                ? 'border-amber-cinema bg-amber-cinema/15 text-ink'
                                : 'border-hairline bg-console text-muted hover:text-ink'
                            }`}
                          >
                            <div className="min-w-0">
                              <div className="truncate font-medium">
                                {formatSectionLabel(sec.label)}{' '}
                                <span className="mono-num text-[10px] opacity-75">
                                  ({sec.start_s.toFixed(0)}–{sec.end_s.toFixed(0)}s)
                                </span>
                              </div>
                              <div className="text-[10px] opacity-80">
                                {shotCount} 镜
                                {protectedCount > 0 ? ` · 含 ${protectedCount} 镜已有图/视频` : ''}
                              </div>
                            </div>
                            <span
                              className={`h-4 w-4 shrink-0 rounded border text-center text-[10px] leading-4 ${
                                checked
                                  ? 'border-amber-cinema bg-amber-cinema font-bold text-canvas'
                                  : 'border-hairline'
                              }`}
                            >
                              {checked ? '✓' : ''}
                            </span>
                          </button>
                        )
                      })}
                    </div>
                  </div>
                )}

                {draft.scope === 'all' && totalProtectedShots > 0 && (
                  <div className="flex items-start gap-1.5 rounded border border-amber-cinema/40 bg-amber-cinema/10 p-2 text-[11px] text-amber-200">
                    <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-cinema" />
                    <span>
                      当前版本已有 {totalProtectedShots} 镜关键帧或视频。整首重跑会新建一个版本变体（原版本可在顶栏版本下拉中保留和切回）；如只想改部分段落，建议切换为「局部重跑指定段落」。
                    </span>
                  </div>
                )}
              </div>

              {/* Director Feedback Input */}
              <div className="space-y-1.5">
                <div className="flex items-center justify-between">
                  <label className="font-medium text-ink">2. 导演修改指令（重跑时优先执行）</label>
                  {highlightedFields.includes('director_feedback') && (
                    <span className="text-[10px] font-medium text-amber-cinema">千问已更新</span>
                  )}
                </div>
                <textarea
                  rows={5}
                  value={draft.directorFeedback}
                  onChange={(e) => setDraft({ ...draft, directorFeedback: e.target.value })}
                  placeholder="可直接输入你的要求，或通过左侧对话让千问帮你整理（例如：前奏慢推展示清晨空军营，副歌每小节切镜并交替使用近景装备材质与远景编队）..."
                  className={`w-full resize-y rounded border bg-canvas px-2.5 py-2 leading-relaxed text-ink focus:border-amber-cinema focus:outline-none ${
                    highlightedFields.includes('director_feedback')
                      ? 'border-amber-cinema ring-1 ring-amber-cinema/40'
                      : 'border-hairline'
                  }`}
                />
              </div>

              {/* Pacing note & options */}
              <div className="space-y-2">
                <div>
                  <label className="mb-1 block text-[11px] text-muted">节奏与衔接备注</label>
                  <input
                    type="text"
                    value={draft.pacingNote}
                    onChange={(e) => setDraft({ ...draft, pacingNote: e.target.value })}
                    placeholder="可选备注，例如：保持衔接现有第 1 段黄昏暖调..."
                    className="w-full rounded border border-hairline bg-canvas px-2.5 py-1.5 text-ink focus:border-amber-cinema focus:outline-none"
                  />
                </div>

                <div className="flex flex-wrap gap-4 pt-1 text-[11px] text-muted">
                  <label className="flex cursor-pointer items-center gap-1.5">
                    <input
                      type="checkbox"
                      checked={referenceCurrent}
                      onChange={(e) => {
                        referenceTouchedByUser.current = true
                        setReferenceCurrent(e.target.checked)
                      }}
                      className="accent-amber-cinema"
                    />
                    参考现有分镜内容定向微调（若刚改了视觉风格/材质，建议取消勾选以防沿用旧文案）
                  </label>
                  <label className="flex cursor-pointer items-center gap-1.5">
                    <input
                      type="checkbox"
                      checked={snapBeats}
                      onChange={(e) => setSnapBeats(e.target.checked)}
                      className="accent-amber-cinema"
                    />
                    切点自动吸附音乐节拍
                  </label>
                </div>
              </div>
            </div>

            <div className="flex items-center justify-between gap-2 border-t border-hairline px-4 py-3">
              <button
                type="button"
                disabled={running}
                onClick={onClose}
                className="rounded border border-hairline bg-canvas px-3 py-1.5 text-xs text-muted hover:text-ink disabled:opacity-45"
              >
                暂不重跑
              </button>
              <button
                type="button"
                disabled={!canConfirm}
                onClick={handleConfirmRun}
                className="flex items-center gap-1.5 rounded bg-amber-cinema px-4 py-2 text-xs font-semibold text-canvas transition hover:brightness-110 disabled:opacity-45"
              >
                {running ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Check className="h-3.5 w-3.5" />
                )}
                {running
                  ? '千问正在按方案重跑分镜...'
                  : draft.scope === 'sections'
                    ? `确认按此方案局部重跑（${draft.targetSectionIds.length} 段）`
                    : '确认按此方案重跑整首分镜'}
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
