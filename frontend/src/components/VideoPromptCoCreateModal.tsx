import { useEffect, useRef, useState } from 'react'
import { Check, Copy, Loader2, RotateCcw, Send, Sparkles, Undo2, Video, X } from 'lucide-react'
import { studioApi } from '../api/client'
import type { PromptCoCreateMessage, ResolvedShot } from '../types/studio'
import { CAMERA_MOVE_LABELS, SHOT_SIZE_LABELS, formatVideoStrategyBadge } from '../utils/labels'

interface VideoPromptCoCreateModalProps {
  open: boolean
  slug: string
  shot: ResolvedShot | null
  aspectRatio: '16:9' | '9:16'
  noProtagonist: boolean
  currentPrompt: string
  onClose: () => void
  onApplyPrompt: (videoPrompt: string) => Promise<void>
}

interface VideoDraftSnapshot {
  video_prompt: string
  motion_notes: string
}

const VIDEO_FIELD_LABELS: Record<string, string> = {
  video_prompt: '动态运镜提示词',
  motion_notes: '运镜导演备注',
}

const STARTER_VIDEO_PROMPTS = [
  '对照首尾帧放慢推进速率，避免主体和背景形变闪烁',
  '加强晨雾飘动、微风衣角与环境光影流动的自然物理质感',
  '强化结尾转场衔接节奏，让画面动势更连贯流畅',
  '精简冗余修饰，突出摄影机轨道运动轨迹和主体神态动作',
]

export function VideoPromptCoCreateModal({
  open,
  slug,
  shot,
  aspectRatio,
  noProtagonist,
  currentPrompt,
  onClose,
  onApplyPrompt,
}: VideoPromptCoCreateModalProps) {
  const [messages, setMessages] = useState<PromptCoCreateMessage[]>([])
  const [draft, setDraft] = useState<VideoDraftSnapshot>({
    video_prompt: currentPrompt,
    motion_notes: '',
  })
  const [prevDraft, setPrevDraft] = useState<VideoDraftSnapshot | null>(null)
  const [highlightedFields, setHighlightedFields] = useState<string[]>([])
  const [input, setInput] = useState('')
  const [loadingHistory, setLoadingHistory] = useState(false)
  const [sending, setSending] = useState(false)
  const [applying, setApplying] = useState(false)
  const [copied, setCopied] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const initialRef = useRef<VideoDraftSnapshot>({
    video_prompt: currentPrompt,
    motion_notes: '',
  })
  initialRef.current = {
    video_prompt: currentPrompt,
    motion_notes: '',
  }

  const chatEndRef = useRef<HTMLDivElement | null>(null)
  const fieldRefs = useRef<Record<string, HTMLDivElement | null>>({})

  useEffect(() => {
    if (!open || !slug || !shot?.id) return
    let cancelled = false
    setLoadingHistory(true)
    setError(null)
    setPrevDraft(null)
    setHighlightedFields([])

    studioApi
      .getVideoPromptCoCreate(slug, shot.id)
      .then((session) => {
        if (cancelled) return
        setMessages(session.messages || [])
        const seed = initialRef.current
        const hasSessionHistory = (session.messages || []).length > 0
        setDraft({
          video_prompt: hasSessionHistory
            ? session.draft_video_prompt || seed.video_prompt
            : seed.video_prompt || session.draft_video_prompt,
          motion_notes: session.draft_motion_notes || '',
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
  }, [open, slug, shot?.id])

  useEffect(() => {
    if (!open) return
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [open, messages.length, sending])

  if (!open || !shot) return null

  const shotId = shot.id
  const durationS = Math.max(0.5, shot.end_s - shot.start_s)
  const videoMode = shot.keyframe_strategy.video_mode
  const lastAssistantMsg = [...messages].reverse().find((m) => m.role === 'assistant')
  const quickReplies = lastAssistantMsg?.quick_replies ?? []

  const firstFrameUrl =
    shot.preview_keyframe_urls.length >= 1 ? shot.preview_keyframe_urls[0] : null
  const lastFrameUrl =
    videoMode === 'fl2v' && shot.preview_keyframe_urls.length >= 2
      ? shot.preview_keyframe_urls[shot.preview_keyframe_urls.length - 1]
      : null

  async function sendMessage(text: string) {
    const cleaned = text.trim()
    if (!cleaned || sending) return
    setError(null)
    setSending(true)
    const snapshotBefore = { ...draft }
    setInput('')
    try {
      const res = await studioApi.cocreateVideoPrompt(slug, shotId, {
        message: cleaned,
        current_video_prompt: draft.video_prompt,
        current_motion_notes: draft.motion_notes,
      })
      setMessages(res.session.messages)
      setDraft({
        video_prompt: res.draft_video_prompt,
        motion_notes: res.draft_motion_notes,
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
      await studioApi.clearVideoPromptCoCreate(slug, shotId)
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
      await onApplyPrompt(draft.video_prompt)
      onClose()
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setApplying(false)
    }
  }

  async function handleCopyPrompt() {
    if (!draft.video_prompt.trim()) return
    try {
      await navigator.clipboard.writeText(draft.video_prompt)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1800)
    } catch {
      // ignore clipboard errors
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
              <Video className="h-4 w-4" />
            </div>
            <div>
              <h2 className="text-sm font-semibold text-ink">与千问 4 共创视频运镜提示词</h2>
              <p className="text-[11px] text-muted">
                镜头 #{String(shot.index).padStart(2, '0')} · {durationS.toFixed(1)}s ·{' '}
                {formatVideoStrategyBadge(shot.keyframe_strategy.count, videoMode)} ·{' '}
                {aspectRatio === '9:16' ? '9:16 竖屏' : '16:9 横屏'}
                {noProtagonist ? ' · 无主角模式' : ''}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={sending || applying || messages.length === 0}
              onClick={handleClearSession}
              className="flex items-center gap-1 rounded border border-hairline bg-canvas px-2.5 py-1 text-[11px] text-muted hover:text-ink disabled:opacity-40"
            >
              <RotateCcw className="h-3 w-3" />
              清空重聊
            </button>
            <button
              type="button"
              onClick={onClose}
              className="rounded p-1 text-muted hover:bg-elevated hover:text-ink"
              title="关闭"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* Body */}
        <div className="grid min-h-0 flex-1 grid-cols-1 lg:grid-cols-12">
          {/* Left: Conversation */}
          <div className="flex min-h-0 flex-col border-b border-hairline bg-canvas lg:col-span-7 lg:border-b-0 lg:border-r">
            <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-4 text-xs">
              {loadingHistory ? (
                <div className="flex h-full items-center justify-center gap-2 text-muted">
                  <Loader2 className="h-4 w-4 animate-spin" />
                  正在加载运镜共创记录...
                </div>
              ) : messages.length === 0 ? (
                <div className="flex h-full flex-col justify-center space-y-4 px-2">
                  <div className="rounded-md border border-hairline bg-console p-4">
                    <div className="flex items-center gap-1.5 font-medium text-amber-cinema">
                      <Sparkles className="h-3.5 w-3.5" />
                      动态摄影指导已就绪
                    </div>
                    <p className="mt-1.5 leading-relaxed text-muted">
                      千问 4 会直接读取本镜已绑定的首/尾关键帧图片、分镜时长（{durationS.toFixed(1)}s）与前后转场。告诉它你想怎么运镜、节奏快慢或物体动作，右侧运镜提示词会实时同步更新。
                    </p>
                  </div>

                  <div>
                    <div className="mb-2 text-[11px] font-medium text-muted">
                      点击快捷运镜方向，或直接在下方输入你的导演意图：
                    </div>
                    <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                      {STARTER_VIDEO_PROMPTS.map((prompt) => (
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
                          {msg.role === 'user' ? '导演（你）' : '千问 4 摄影指导'}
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
                                  {VIDEO_FIELD_LABELS[f] || f}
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
                        <span>千问 4 正在结合首尾关键帧构思运镜并更新提示词...</span>
                      </div>
                    </div>
                  )}

                  {!sending && quickReplies.length > 0 && (
                    <div className="flex flex-wrap items-center gap-1.5 pt-1">
                      <span className="text-[11px] text-muted">继续调优：</span>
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
                disabled={sending || loadingHistory}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                    e.preventDefault()
                    sendMessage(input)
                  }
                }}
                placeholder="输入你的运镜调整想法（例如：放慢推镜速度，先稳住军营建筑再微推到越野车与旗杆）..."
                className="min-h-[44px] flex-1 resize-none rounded border border-hairline bg-canvas px-3 py-2 text-xs text-ink placeholder:text-muted/70 focus:border-amber-cinema focus:outline-none disabled:opacity-60"
              />
              <button
                type="submit"
                disabled={sending || loadingHistory || !input.trim()}
                className="flex h-11 shrink-0 items-center gap-1.5 rounded bg-amber-cinema px-4 text-xs font-semibold text-canvas transition hover:brightness-110 disabled:opacity-45"
              >
                {sending ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Send className="h-3.5 w-3.5" />}
                发送
              </button>
            </form>
          </div>

          {/* Right: Bound Keyframes & Live Draft */}
          <div className="flex min-h-0 flex-col bg-console lg:col-span-5">
            <div className="flex items-center justify-between border-b border-hairline px-4 py-2.5 text-xs">
              <span className="font-medium text-ink">实时运镜提示词草稿</span>
              <div className="flex items-center gap-2">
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
                    撤回上轮改动
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => {
                    setDraft(initialRef.current)
                    setHighlightedFields([])
                  }}
                  className="text-[11px] text-muted hover:text-ink"
                >
                  恢复原文
                </button>
              </div>
            </div>

            <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-4 text-xs">
              <div className="rounded border border-hairline bg-canvas p-2.5 text-[11px]">
                <div className="flex items-center justify-between text-muted">
                  <span className="font-medium">所属文字分镜</span>
                  <span>
                    {SHOT_SIZE_LABELS[shot.shot_size] || shot.shot_size} ·{' '}
                    {CAMERA_MOVE_LABELS[shot.camera_move] || shot.camera_move}
                  </span>
                </div>
                <p className="mt-1 leading-relaxed text-ink/90">{shot.visual_desc}</p>
              </div>

              {(firstFrameUrl || lastFrameUrl) && (
                <div className="space-y-1.5 rounded border border-blue-500/35 bg-canvas p-2.5 text-[11px]">
                  <div className="font-medium text-blue-300">
                    千问已看到当前绑定的关键帧（用于规划连贯动势）
                  </div>
                  <div className={`grid gap-2 ${lastFrameUrl ? 'grid-cols-2' : 'grid-cols-1'}`}>
                    {firstFrameUrl && (
                      <div className="space-y-1">
                        <span className="text-[10px] text-muted">首帧起始图</span>
                        <div className="aspect-video overflow-hidden rounded border border-hairline bg-black/50">
                          <img src={firstFrameUrl} alt="首帧" className="h-full w-full object-cover" />
                        </div>
                      </div>
                    )}
                    {lastFrameUrl && (
                      <div className="space-y-1">
                        <span className="text-[10px] text-muted">尾帧终点图</span>
                        <div className="aspect-video overflow-hidden rounded border border-hairline bg-black/50">
                          <img src={lastFrameUrl} alt="尾帧" className="h-full w-full object-cover" />
                        </div>
                      </div>
                    )}
                  </div>
                </div>
              )}

              <div
                ref={(el) => {
                  fieldRefs.current.video_prompt = el
                }}
              >
                <div className="mb-1 flex items-center justify-between">
                  <label className="font-medium text-ink">动态运镜提示词（用于 MiniMax H3 Video）</label>
                  <div className="flex items-center gap-2">
                    {isFieldUpdated('video_prompt') && (
                      <span className="text-[10px] font-medium text-amber-cinema">千问已更新</span>
                    )}
                    <button
                      type="button"
                      onClick={handleCopyPrompt}
                      className="flex items-center gap-1 text-[11px] text-muted hover:text-amber-cinema"
                    >
                      <Copy className="h-3 w-3" />
                      {copied ? '已复制' : '复制'}
                    </button>
                  </div>
                </div>
                <textarea
                  rows={8}
                  value={draft.video_prompt}
                  onChange={(e) => setDraft({ ...draft, video_prompt: e.target.value })}
                  className={`w-full resize-y rounded border bg-canvas px-2.5 py-2 leading-relaxed text-ink focus:border-amber-cinema focus:outline-none ${
                    isFieldUpdated('video_prompt')
                      ? 'border-amber-cinema ring-1 ring-amber-cinema/40'
                      : 'border-hairline'
                  }`}
                />
              </div>

              <div
                ref={(el) => {
                  fieldRefs.current.motion_notes = el
                }}
              >
                <div className="mb-1 flex items-center justify-between">
                  <label className="font-medium text-ink">运镜导演备注</label>
                  {isFieldUpdated('motion_notes') && (
                    <span className="text-[10px] font-medium text-amber-cinema">千问已更新</span>
                  )}
                </div>
                <textarea
                  rows={2}
                  value={draft.motion_notes}
                  onChange={(e) => setDraft({ ...draft, motion_notes: e.target.value })}
                  placeholder="镜头推拉节奏、稳态控制与转场呼应要点..."
                  className={`w-full resize-y rounded border bg-canvas px-2.5 py-1.5 leading-relaxed text-ink focus:border-amber-cinema focus:outline-none ${
                    isFieldUpdated('motion_notes')
                      ? 'border-amber-cinema ring-1 ring-amber-cinema/40'
                      : 'border-hairline'
                  }`}
                />
              </div>
            </div>

            <div className="flex items-center justify-between gap-2 border-t border-hairline px-4 py-3">
              <button
                type="button"
                onClick={onClose}
                className="rounded border border-hairline bg-canvas px-3 py-1.5 text-xs text-muted hover:text-ink"
              >
                取消
              </button>
              <button
                type="button"
                disabled={applying || sending || !draft.video_prompt.trim()}
                onClick={handleAdoptAndSave}
                className="flex items-center gap-1.5 rounded bg-emerald-500 px-4 py-1.5 text-xs font-semibold text-canvas transition hover:brightness-110 disabled:opacity-45"
              >
                {applying ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Check className="h-3.5 w-3.5" />}
                采纳并保存运镜提示词
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
