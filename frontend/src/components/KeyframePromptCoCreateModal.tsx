import { useEffect, useRef, useState } from 'react'
import { Check, Copy, Loader2, RotateCcw, Send, Sparkles, Undo2, X } from 'lucide-react'
import { studioApi } from '../api/client'
import type {
  KeyframeItem,
  KeyframeReferenceItem,
  PromptCoCreateMessage,
  ResolvedShot,
} from '../types/studio'
import { resolveKeyframeReferences, resolveShotSharedReferences } from './KeyframeWorkbenchPanel'
import { KEYFRAME_ROLE_LABELS } from '../utils/labels'

interface KeyframePromptCoCreateModalProps {
  open: boolean
  slug: string
  shot: ResolvedShot | null
  keyframe: KeyframeItem | null
  aspectRatio: '16:9' | '9:16'
  noProtagonist: boolean
  onClose: () => void
  onApplyPrompt: (updates: {
    image_prompt: string
    negative_prompt: string
    prompt_notes: string
    desc: string
  }) => Promise<void>
}

interface PromptDraftSnapshot {
  image_prompt: string
  negative_prompt: string
  prompt_notes: string
  desc: string
}

const PROMPT_FIELD_LABELS: Record<string, string> = {
  image_prompt: '正向生图提示词',
  negative_prompt: '负向排除词',
  prompt_notes: '构图与光影说明',
  desc: '关键帧描述',
}

const STARTER_OPTIMIZE_PROMPTS = [
  '强化电影级光影层次、镜头焦段与主体材质细节',
  '突出视觉焦点与景深对比，删减多余杂乱背景元素',
  '把色调和灯光进一步贴合全片色板基调',
  '精简冗余修饰词，让主体姿态与构图指向更精准',
]

export function KeyframePromptCoCreateModal({
  open,
  slug,
  shot,
  keyframe,
  aspectRatio,
  noProtagonist,
  onClose,
  onApplyPrompt,
}: KeyframePromptCoCreateModalProps) {
  const [messages, setMessages] = useState<PromptCoCreateMessage[]>([])
  const [draft, setDraft] = useState<PromptDraftSnapshot>({
    image_prompt: keyframe?.image_prompt ?? '',
    negative_prompt: keyframe?.negative_prompt ?? '',
    prompt_notes: keyframe?.prompt_notes ?? '',
    desc: keyframe?.desc ?? '',
  })
  const [prevDraft, setPrevDraft] = useState<PromptDraftSnapshot | null>(null)
  const [highlightedFields, setHighlightedFields] = useState<string[]>([])
  const [input, setInput] = useState('')
  const [loadingHistory, setLoadingHistory] = useState(false)
  const [sending, setSending] = useState(false)
  const [applying, setApplying] = useState(false)
  const [copied, setCopied] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const initialRef = useRef<PromptDraftSnapshot>(draft)
  initialRef.current = {
    image_prompt: keyframe?.image_prompt ?? '',
    negative_prompt: keyframe?.negative_prompt ?? '',
    prompt_notes: keyframe?.prompt_notes ?? '',
    desc: keyframe?.desc ?? '',
  }

  const chatEndRef = useRef<HTMLDivElement | null>(null)
  const fieldRefs = useRef<Record<string, HTMLDivElement | null>>({})

  useEffect(() => {
    if (!open || !slug || !shot?.id || !keyframe?.id) return
    let cancelled = false
    setLoadingHistory(true)
    setError(null)
    setPrevDraft(null)
    setHighlightedFields([])

    studioApi
      .getKeyframePromptCoCreate(slug, shot.id, keyframe.id)
      .then((session) => {
        if (cancelled) return
        setMessages(session.messages || [])
        const seed = initialRef.current
        const hasSessionHistory = (session.messages || []).length > 0
        setDraft({
          image_prompt: hasSessionHistory
            ? session.draft_image_prompt || seed.image_prompt
            : seed.image_prompt || session.draft_image_prompt,
          negative_prompt: hasSessionHistory
            ? session.draft_negative_prompt || seed.negative_prompt
            : seed.negative_prompt || session.draft_negative_prompt,
          prompt_notes: hasSessionHistory
            ? session.draft_prompt_notes || seed.prompt_notes
            : seed.prompt_notes || session.draft_prompt_notes,
          desc: hasSessionHistory
            ? session.draft_desc || seed.desc
            : seed.desc || session.draft_desc,
        })
        const lastAssistant = [...(session.messages || [])]
          .reverse()
          .find((m) => m.role === 'assistant')
        if (lastAssistant?.updated_fields?.length) {
          setHighlightedFields(lastAssistant.updated_fields)
        }
      })
      .catch((err) => {
        if (cancelled) return
        setDraft(initialRef.current)
        setError(err instanceof Error ? err.message : String(err))
      })
      .finally(() => {
        if (!cancelled) setLoadingHistory(false)
      })

    return () => {
      cancelled = true
    }
  }, [open, slug, shot?.id, keyframe?.id])

  useEffect(() => {
    if (!open) return
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [open, messages.length, sending])

  if (!open || !shot || !keyframe) return null

  const shotId = shot.id
  const keyframeId = keyframe.id
  const roleLabel = KEYFRAME_ROLE_LABELS[keyframe.role] || '关键帧'
  const lastAssistantMsg = [...messages].reverse().find((m) => m.role === 'assistant')
  const quickReplies = lastAssistantMsg?.quick_replies ?? []
  const ownRefs = resolveKeyframeReferences(keyframe)
  const shotSharedRefs = resolveShotSharedReferences(shot.keyframes)
  const inheritedFromShot = ownRefs.length === 0 && shotSharedRefs.length > 0
  const attachedRefs: KeyframeReferenceItem[] = ownRefs.length > 0 ? ownRefs : shotSharedRefs

  async function sendMessage(text: string) {
    const cleaned = text.trim()
    if (!cleaned || sending) return
    setError(null)
    setSending(true)
    const snapshotBefore = { ...draft }
    setInput('')

    try {
      const res = await studioApi.cocreateKeyframePrompt(slug, shotId, keyframeId, {
        message: cleaned,
        current_image_prompt: draft.image_prompt,
        current_negative_prompt: draft.negative_prompt,
        current_prompt_notes: draft.prompt_notes,
        current_desc: draft.desc,
      })
      setMessages(res.session.messages)
      setDraft({
        image_prompt: res.draft_image_prompt,
        negative_prompt: res.draft_negative_prompt,
        prompt_notes: res.draft_prompt_notes,
        desc: res.draft_desc,
      })
      if (res.updated_fields.length > 0) {
        setPrevDraft(snapshotBefore)
        setHighlightedFields(res.updated_fields)
        const firstUpdated = res.updated_fields[0]
        window.requestAnimationFrame(() => {
          fieldRefs.current[firstUpdated]?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
        })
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

  async function handleClearSession() {
    if (sending || applying) return
    setError(null)
    try {
      await studioApi.clearKeyframePromptCoCreate(slug, shotId, keyframeId)
      setMessages([])
      setPrevDraft(null)
      setHighlightedFields([])
      setDraft(initialRef.current)
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    }
  }

  async function handleAdoptAndSave() {
    if (applying || sending) return
    setError(null)
    setApplying(true)
    try {
      await onApplyPrompt(draft)
      onClose()
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setApplying(false)
    }
  }

  async function handleCopyPrompt() {
    if (!draft.image_prompt.trim()) return
    try {
      await navigator.clipboard.writeText(draft.image_prompt)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1800)
    } catch {
      // ignore clipboard restrictions
    }
  }

  function isFieldUpdated(field: string): boolean {
    return highlightedFields.includes(field)
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div className="flex h-[84vh] w-full max-w-5xl flex-col overflow-hidden rounded-lg border border-hairline bg-console shadow-2xl">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-hairline px-5 py-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-7 w-7 items-center justify-center rounded bg-amber-cinema/15 text-amber-cinema">
              <Sparkles className="h-4 w-4" />
            </div>
            <div>
              <h2 className="text-sm font-semibold text-ink">与千问 4 优化生图提示词</h2>
              <p className="text-[11px] text-muted">
                镜头 #{String(shot.index).padStart(2, '0')} · {roleLabel} · {aspectRatio === '9:16' ? '9:16 竖屏' : '16:9 横屏'}
                {noProtagonist ? ' · 无主角模式' : ''}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={sending || applying || messages.length === 0}
              onClick={handleClearSession}
              title="清空提示词对话记录"
              className="flex items-center gap-1 rounded border border-hairline bg-canvas px-2.5 py-1 text-xs text-muted hover:border-amber-cinema/50 hover:text-ink disabled:opacity-40"
            >
              <RotateCcw className="h-3 w-3" />
              清空重聊
            </button>
            <button
              type="button"
              onClick={onClose}
              aria-label="关闭提示词优化窗口"
              className="rounded p-1 text-muted hover:bg-elevated hover:text-ink"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {error && (
          <div className="flex items-center justify-between border-b border-rose-500/40 bg-rose-500/10 px-5 py-1.5 text-xs text-rose-300">
            <span>{error}</span>
            <button type="button" onClick={() => setError(null)} className="underline">
              关闭
            </button>
          </div>
        )}

        {/* Dual Pane Body */}
        <div className="grid min-h-0 flex-1 grid-cols-1 lg:grid-cols-12">
          {/* Left Pane: Chat */}
          <div className="flex min-h-0 flex-col border-b border-hairline bg-canvas lg:col-span-7 lg:border-b-0 lg:border-r">
            <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-4 text-xs">
              {loadingHistory ? (
                <div className="flex h-full items-center justify-center gap-2 text-muted">
                  <Loader2 className="h-4 w-4 animate-spin" />
                  正在加载提示词共创记录...
                </div>
              ) : messages.length === 0 ? (
                <div className="flex h-full flex-col justify-center space-y-4 px-2">
                  <div className="rounded-md border border-hairline bg-console p-4">
                    <div className="flex items-center gap-1.5 font-medium text-amber-cinema">
                      <Sparkles className="h-3.5 w-3.5" />
                      提示词精修搭档已就绪
                    </div>
                    <p className="mt-1.5 leading-relaxed text-muted">
                      千问 4 已读取当前镜头的分镜上下文、前后镜衔接与关键帧描述，你可以直接告诉它想改的景别、光线、主体姿态或氛围强度，右侧生图提示词会实时同步更新。
                    </p>
                  </div>

                  <div>
                    <div className="mb-2 text-[11px] font-medium text-muted">
                      点击快捷优化方向，或直接在下方输入你的要求：
                    </div>
                    <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                      {STARTER_OPTIMIZE_PROMPTS.map((prompt) => (
                        <button
                          key={prompt}
                          type="button"
                          disabled={sending}
                          onClick={() => sendMessage(prompt)}
                          className="rounded border border-hairline bg-console px-3 py-2 text-left leading-snug text-ink transition hover:border-amber-cinema/60 hover:bg-elevated disabled:opacity-50"
                        >
                          {prompt}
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
                        className={`max-w-[88%] rounded-lg px-3.5 py-2.5 leading-relaxed ${
                          msg.role === 'user'
                            ? 'border border-amber-cinema/35 bg-amber-cinema/15 text-ink'
                            : 'border border-hairline bg-console text-ink'
                        }`}
                      >
                        <div className="mb-1 text-[10px] font-medium text-muted">
                          {msg.role === 'user' ? '导演（你）' : '千问 4 提示词顾问'}
                        </div>
                        <div className="whitespace-pre-wrap">{msg.content}</div>
                        {msg.role === 'assistant' &&
                          (msg.updated_fields.length > 0 ? (
                            <div className="mt-2 flex flex-wrap items-center gap-1 border-t border-hairline pt-2 text-[10px] text-amber-cinema">
                              <span>已同步右侧草稿：</span>
                              {msg.updated_fields.map((f) => (
                                <span
                                  key={f}
                                  className="rounded bg-amber-cinema/15 px-1.5 py-0.5 font-medium"
                                >
                                  {PROMPT_FIELD_LABELS[f] || f}
                                </span>
                              ))}
                            </div>
                          ) : (
                            <div className="mt-2 border-t border-hairline pt-1.5 text-[10px] text-muted">
                              本轮为讨论说明，右侧提示词未变动
                            </div>
                          ))}
                      </div>
                    </div>
                  ))}

                  {sending && (
                    <div className="flex justify-start">
                      <div className="flex items-center gap-2 rounded-lg border border-hairline bg-console px-3.5 py-2.5 text-amber-cinema">
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                        <span>千问 4 正在推敲镜头画面并更新提示词草稿...</span>
                      </div>
                    </div>
                  )}

                  {!sending && quickReplies.length > 0 && (
                    <div className="flex flex-wrap items-center gap-1.5 pt-1">
                      <span className="text-[11px] text-muted">继续优化：</span>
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
                  <div ref={chatEndRef} />
                </>
              )}
            </div>

            {/* Chat Input Bar */}
            <div className="border-t border-hairline bg-console p-3">
              <div className="flex items-end gap-2">
                <textarea
                  rows={2}
                  value={input}
                  disabled={sending}
                  onChange={(e) => setInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && !e.shiftKey) {
                      e.preventDefault()
                      sendMessage(input)
                    }
                  }}
                  placeholder="告诉千问怎么改提示词，例如「景别再拉近到特写」「加上逆光金色金属反光」..."
                  className="min-h-[44px] flex-1 resize-none rounded border border-hairline bg-canvas px-3 py-2 text-xs text-ink focus:border-amber-cinema focus:outline-none disabled:opacity-60"
                />
                <button
                  type="button"
                  disabled={sending || !input.trim()}
                  onClick={() => sendMessage(input)}
                  className="flex h-10 shrink-0 items-center gap-1.5 rounded bg-amber-cinema px-3.5 text-xs font-semibold text-canvas hover:brightness-110 disabled:opacity-45"
                >
                  {sending ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Send className="h-3.5 w-3.5" />}
                  {sending ? '优化中' : '发送'}
                </button>
              </div>
            </div>
          </div>

          {/* Right Pane: Live Prompt Draft Preview & Manual Fine-Tuning */}
          <div className="flex min-h-0 flex-col bg-console lg:col-span-5">
            <div className="flex items-center justify-between gap-2 border-b border-hairline px-4 py-2 text-xs">
              <span className="truncate font-medium text-ink">实时生图提示词草稿</span>
              <div className="flex shrink-0 items-center gap-1.5">
                {highlightedFields.length > 0 && (
                  <span className="rounded bg-amber-cinema/15 px-1.5 py-0.5 text-[10px] text-amber-cinema">
                    更新 {highlightedFields.length} 项
                  </span>
                )}
                <button
                  type="button"
                  disabled={sending || applying || messages.length === 0}
                  onClick={() =>
                    sendMessage(
                      '请把我们刚才对话里达成的所有调整要点，完整润色并同步更新到右侧的正向生图提示词与相关字段',
                    )
                  }
                  title="把当前聊天里已经商定的修改意见同步写入右侧提示词"
                  className="flex items-center gap-1 rounded border border-amber-cinema/45 bg-amber-cinema/10 px-2 py-0.5 text-[11px] font-medium text-amber-cinema transition hover:bg-amber-cinema/20 disabled:opacity-40"
                >
                  <Sparkles className="h-3 w-3" />
                  提炼对话同步
                </button>
              </div>
            </div>

            <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-4 text-xs">
              <div className="rounded border border-hairline bg-canvas p-2.5 text-[11px]">
                <div className="font-medium text-muted">所属文字分镜</div>
                <p className="mt-1 leading-relaxed text-ink/90">{shot.visual_desc}</p>
              </div>

              {attachedRefs.length > 0 && (
                <div className="space-y-1.5 rounded border border-blue-500/35 bg-canvas p-2.5 text-[11px]">
                  <div className="flex items-center justify-between">
                    <span className="font-medium text-blue-300">
                      已挂载 {attachedRefs.length} 张参考图{inheritedFromShot ? '（复用同镜）' : ''}（千问可看图 · 点击可插入标记）
                    </span>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {attachedRefs.map((ref, idx) => {
                      const picNum = idx + 1
                      const url = `/api/projects/${slug}/media/${ref.path.replace(/^\/+/, '')}`
                      return (
                        <button
                          key={ref.id}
                          type="button"
                          onClick={() => {
                            const tag = `<Picture ${picNum}>`
                            const cur = draft.image_prompt
                            setDraft({
                              ...draft,
                              image_prompt: cur.trim() ? `${cur.trim()} ${tag}` : tag,
                            })
                          }}
                          title={`点击在正向提示词末尾插入 <Picture ${picNum}>`}
                          className="flex items-center gap-1.5 rounded border border-hairline bg-console p-1 pr-2 text-left hover:border-blue-400"
                        >
                          <img
                            src={url}
                            alt={ref.label || `图${picNum}`}
                            className="h-8 w-12 rounded object-cover"
                          />
                          <div className="leading-tight">
                            <div className="mono-num text-[10px] font-semibold text-blue-300">
                              &lt;Picture {picNum}&gt;
                            </div>
                            {ref.label && (
                              <div className="max-w-[90px] truncate text-[10px] text-muted">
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

              <div
                ref={(el) => {
                  fieldRefs.current.image_prompt = el
                }}
              >
                <div className="mb-1 flex items-center justify-between">
                  <label className="font-medium text-ink">正向生图提示词</label>
                  <div className="flex items-center gap-2">
                    {isFieldUpdated('image_prompt') && (
                      <span className="text-[10px] font-medium text-amber-cinema">千问已更新</span>
                    )}
                    <button
                      type="button"
                      disabled={!draft.image_prompt.trim()}
                      onClick={handleCopyPrompt}
                      className="flex items-center gap-1 text-[11px] text-muted hover:text-amber-cinema disabled:opacity-40"
                    >
                      <Copy className="h-3 w-3" />
                      {copied ? '已复制' : '复制'}
                    </button>
                  </div>
                </div>
                <textarea
                  rows={7}
                  value={draft.image_prompt}
                  onChange={(e) => setDraft({ ...draft, image_prompt: e.target.value })}
                  placeholder="可直接手改，或在左侧告诉千问你希望调整的方向..."
                  className={`w-full resize-y rounded border bg-canvas px-2.5 py-2 leading-relaxed text-ink focus:border-amber-cinema focus:outline-none ${
                    isFieldUpdated('image_prompt')
                      ? 'border-amber-cinema ring-1 ring-amber-cinema/40'
                      : 'border-hairline'
                  }`}
                />
              </div>

              <div
                ref={(el) => {
                  fieldRefs.current.negative_prompt = el
                }}
              >
                <div className="mb-1 flex items-center justify-between">
                  <label className="text-muted">负向排除词（避免出现的画面瑕疵）</label>
                  {isFieldUpdated('negative_prompt') && (
                    <span className="text-[10px] font-medium text-amber-cinema">千问已更新</span>
                  )}
                </div>
                <textarea
                  rows={2}
                  value={draft.negative_prompt}
                  onChange={(e) => setDraft({ ...draft, negative_prompt: e.target.value })}
                  className={`w-full resize-y rounded border bg-canvas px-2.5 py-1.5 leading-relaxed text-ink focus:border-amber-cinema focus:outline-none ${
                    isFieldUpdated('negative_prompt')
                      ? 'border-amber-cinema ring-1 ring-amber-cinema/40'
                      : 'border-hairline'
                  }`}
                />
              </div>

              <div
                ref={(el) => {
                  fieldRefs.current.prompt_notes = el
                }}
              >
                <div className="mb-1 flex items-center justify-between">
                  <label className="text-muted">构图与光影说明</label>
                  {isFieldUpdated('prompt_notes') && (
                    <span className="text-[10px] font-medium text-amber-cinema">千问已更新</span>
                  )}
                </div>
                <textarea
                  rows={2}
                  value={draft.prompt_notes}
                  onChange={(e) => setDraft({ ...draft, prompt_notes: e.target.value })}
                  className={`w-full resize-y rounded border bg-canvas px-2.5 py-1.5 leading-relaxed text-ink focus:border-amber-cinema focus:outline-none ${
                    isFieldUpdated('prompt_notes')
                      ? 'border-amber-cinema ring-1 ring-amber-cinema/40'
                      : 'border-hairline'
                  }`}
                />
              </div>

              <div
                ref={(el) => {
                  fieldRefs.current.desc = el
                }}
              >
                <div className="mb-1 flex items-center justify-between">
                  <label className="text-muted">关键帧画面描述（参考底稿）</label>
                  {isFieldUpdated('desc') && (
                    <span className="text-[10px] font-medium text-amber-cinema">千问已更新</span>
                  )}
                </div>
                <textarea
                  rows={2}
                  value={draft.desc}
                  onChange={(e) => setDraft({ ...draft, desc: e.target.value })}
                  className={`w-full resize-y rounded border bg-canvas px-2.5 py-1.5 leading-relaxed text-ink focus:border-amber-cinema focus:outline-none ${
                    isFieldUpdated('desc')
                      ? 'border-amber-cinema ring-1 ring-amber-cinema/40'
                      : 'border-hairline'
                  }`}
                />
              </div>
            </div>

            {/* Footer Actions */}
            <div className="flex items-center gap-2 border-t border-hairline p-3 text-xs">
              {prevDraft && (
                <button
                  type="button"
                  disabled={sending || applying}
                  onClick={() => {
                    setDraft(prevDraft)
                    setPrevDraft(null)
                    setHighlightedFields([])
                  }}
                  className="flex items-center gap-1 rounded border border-hairline bg-canvas px-2.5 py-2 text-muted hover:border-amber-cinema/50 hover:text-ink disabled:opacity-45"
                >
                  <Undo2 className="h-3.5 w-3.5" />
                  撤销上次建议
                </button>
              )}
              <button
                type="button"
                disabled={sending || applying || !draft.image_prompt.trim()}
                onClick={handleAdoptAndSave}
                className="flex flex-1 items-center justify-center gap-1.5 rounded bg-emerald-500 py-2 font-semibold text-canvas hover:brightness-110 disabled:opacity-45"
              >
                {applying ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Check className="h-3.5 w-3.5" />}
                {applying ? '正在保存...' : '采纳并保存提示词'}
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
