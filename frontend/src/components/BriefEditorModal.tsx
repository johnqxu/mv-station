import { useEffect, useState } from 'react'
import { Save, Sparkles, X } from 'lucide-react'
import type { BriefConfig } from '../types/studio'

interface BriefEditorModalProps {
  open: boolean
  brief: BriefConfig
  locked?: boolean
  busyAction: string | null
  onClose: () => void
  onSaveBrief: (brief: BriefConfig) => Promise<void>
  onOpenCoCreate: (currentDraft: BriefConfig) => void
}

export function BriefEditorModal({
  open,
  brief,
  locked = false,
  busyAction,
  onClose,
  onSaveBrief,
  onOpenCoCreate,
}: BriefEditorModalProps) {
  const [draft, setDraft] = useState<BriefConfig>(brief)

  useEffect(() => {
    if (open) setDraft(brief)
  }, [open, brief])

  useEffect(() => {
    if (!open) return
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [open, onClose])

  if (!open) return null

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div className="flex max-h-[88vh] w-full max-w-3xl flex-col overflow-hidden rounded-xl border border-hairline bg-console text-xs shadow-2xl">
        <div className="flex items-center justify-between border-b border-hairline px-5 py-3.5">
          <div className="flex items-center gap-3">
            <h2 className="text-sm font-semibold text-ink">编辑导演创作简报 (brief.yaml)</h2>
            <button
              type="button"
              disabled={locked || busyAction !== null}
              onClick={() => {
                onClose()
                onOpenCoCreate(draft)
              }}
              className="flex items-center gap-1 rounded border border-amber-cinema/45 bg-amber-cinema/15 px-2.5 py-1 text-[11px] font-medium text-amber-cinema hover:bg-amber-cinema/25 disabled:opacity-45"
            >
              <Sparkles className="h-3 w-3" />
              与千问共创简报
            </button>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded p-1 text-muted hover:bg-elevated hover:text-ink"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-5">
          {locked && (
            <div className="rounded border border-emerald-500/35 bg-emerald-500/10 px-3 py-2 text-[11px] text-emerald-200">
              当前第 1 步已确认锁定，内容处于只读状态。若需修改，请先解锁第 1 步。
            </div>
          )}

          {/* Mode & Specs Row */}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div className="space-y-1">
              <label className="block text-muted">角色模式</label>
              <div className="flex h-8 items-center gap-1 rounded border border-hairline bg-canvas p-0.5">
                <button
                  type="button"
                  disabled={locked}
                  onClick={() => setDraft({ ...draft, no_protagonist: true })}
                  className={`flex-1 rounded py-1 text-[11px] transition disabled:opacity-50 ${
                    draft.no_protagonist
                      ? 'bg-amber-cinema font-semibold text-canvas'
                      : 'text-muted hover:text-ink'
                  }`}
                >
                  无主角群像
                </button>
                <button
                  type="button"
                  disabled={locked}
                  onClick={() => setDraft({ ...draft, no_protagonist: false })}
                  className={`flex-1 rounded py-1 text-[11px] transition disabled:opacity-50 ${
                    !draft.no_protagonist
                      ? 'bg-amber-cinema font-semibold text-canvas'
                      : 'text-muted hover:text-ink'
                  }`}
                >
                  固定主角
                </button>
              </div>
            </div>

            <div className="space-y-1">
              <label className="block text-muted">剪辑节奏偏好</label>
              <select
                disabled={locked}
                value={draft.pacing_preference}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    pacing_preference: e.target.value as BriefConfig['pacing_preference'],
                  })
                }
                className="h-8 w-full rounded border border-hairline bg-canvas px-2.5 text-ink focus:border-amber-cinema focus:outline-none disabled:opacity-50"
              >
                <option value="narrative">舒展叙事</option>
                <option value="balanced">均衡节奏</option>
                <option value="beat_driven">踩点快剪</option>
              </select>
            </div>

            <div className="space-y-1">
              <label className="block text-muted">画面比例</label>
              <select
                disabled={locked}
                value={draft.aspect_ratio}
                onChange={(e) =>
                  setDraft({ ...draft, aspect_ratio: e.target.value as '16:9' | '9:16' })
                }
                className="h-8 w-full rounded border border-hairline bg-canvas px-2.5 text-ink focus:border-amber-cinema focus:outline-none disabled:opacity-50"
              >
                <option value="16:9">16:9 横屏</option>
                <option value="9:16">9:16 竖屏</option>
              </select>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <div>
              <label className="mb-1.5 block font-medium text-ink">主题 / 故事核心</label>
              <textarea
                rows={4}
                disabled={locked}
                value={draft.theme}
                onChange={(e) => setDraft({ ...draft, theme: e.target.value })}
                className="w-full resize-y rounded-lg border border-hairline bg-canvas px-3 py-2 leading-relaxed text-ink focus:border-amber-cinema focus:outline-none disabled:opacity-55"
              />
            </div>

            <div>
              <label className="mb-1.5 block font-medium text-ink">
                视觉风格与材质肌理（优先作用于全片分镜与生图）
              </label>
              <textarea
                rows={4}
                disabled={locked}
                value={draft.visual_style}
                onChange={(e) => setDraft({ ...draft, visual_style: e.target.value })}
                className="w-full resize-y rounded-lg border border-hairline bg-canvas px-3 py-2 leading-relaxed text-ink focus:border-amber-cinema focus:outline-none disabled:opacity-55"
              />
            </div>

            <div>
              <label className="mb-1.5 block font-medium text-ink">色板基调与光影氛围</label>
              <textarea
                rows={3}
                disabled={locked}
                value={draft.color_palette}
                onChange={(e) => setDraft({ ...draft, color_palette: e.target.value })}
                className="w-full resize-y rounded-lg border border-hairline bg-canvas px-3 py-2 leading-relaxed text-ink focus:border-amber-cinema focus:outline-none disabled:opacity-55"
              />
            </div>

            {draft.no_protagonist ? (
              <div className="flex flex-col justify-center rounded-lg border border-dashed border-hairline bg-canvas p-3 text-[11px] leading-relaxed text-muted">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium text-amber-cinema">
                    无主角模式 · 自动关闭人物锚定
                  </span>
                  {draft.protagonist && !locked && (
                    <button
                      type="button"
                      onClick={() => setDraft({ ...draft, protagonist: '' })}
                      className="text-[10px] underline hover:text-ink"
                    >
                      清空旧设定
                    </button>
                  )}
                </div>
                <p className="mt-1">群像或核心装备/景物主体调度可写在「主题」或「导演补充要求」中。</p>
              </div>
            ) : (
              <div>
                <label className="mb-1.5 block font-medium text-ink">主角外观设定</label>
                <textarea
                  rows={3}
                  disabled={locked}
                  value={draft.protagonist}
                  onChange={(e) => setDraft({ ...draft, protagonist: e.target.value })}
                  className="w-full resize-y rounded-lg border border-hairline bg-canvas px-3 py-2 leading-relaxed text-ink focus:border-amber-cinema focus:outline-none disabled:opacity-55"
                />
              </div>
            )}
          </div>

          <div>
            <label className="mb-1.5 block font-medium text-ink">导演补充要求与禁忌</label>
            <textarea
              rows={3}
              disabled={locked}
              value={draft.custom_notes}
              onChange={(e) => setDraft({ ...draft, custom_notes: e.target.value })}
              className="w-full resize-y rounded-lg border border-hairline bg-canvas px-3 py-2 leading-relaxed text-ink focus:border-amber-cinema focus:outline-none disabled:opacity-55"
            />
          </div>
        </div>

        <div className="flex items-center justify-end gap-2 border-t border-hairline px-5 py-3">
          <button
            type="button"
            onClick={onClose}
            className="rounded border border-hairline bg-canvas px-4 py-1.5 text-xs text-muted hover:text-ink"
          >
            取消
          </button>
          <button
            type="button"
            disabled={locked || busyAction !== null}
            onClick={async () => {
              await onSaveBrief(draft)
              onClose()
            }}
            className="flex items-center gap-1.5 rounded bg-amber-cinema px-4 py-1.5 text-xs font-semibold text-canvas hover:brightness-110 disabled:opacity-45"
          >
            <Save className="h-3.5 w-3.5" />
            {busyAction === 'brief' ? '保存中...' : '保存导演简报'}
          </button>
        </div>
      </div>
    </div>
  )
}
