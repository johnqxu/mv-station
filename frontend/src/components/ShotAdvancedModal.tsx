import { useEffect, useState } from 'react'
import { Combine, Magnet, Save, X } from 'lucide-react'
import type { Shot, TransitionType } from '../types/studio'
import {
  CAMERA_MOVE_LABELS,
  SHOT_SIZE_LABELS,
  TRANSITION_LABELS,
  VIDEO_MODE_META,
  type VideoMode,
  formatVideoStrategyBadge,
  strategyCountForMode,
} from '../utils/labels'

interface ShotAdvancedModalProps {
  open: boolean
  shot: Shot | null
  beats: number[]
  canMergeNext: boolean
  locked?: boolean
  busyAction: string | null
  onClose: () => void
  onSaveShot: (updated: Shot) => Promise<void>
  onMergeWithNext: () => Promise<void>
}

export function ShotAdvancedModal({
  open,
  shot,
  beats,
  canMergeNext,
  locked = false,
  busyAction,
  onClose,
  onSaveShot,
  onMergeWithNext,
}: ShotAdvancedModalProps) {
  const [draft, setDraft] = useState<Shot | null>(shot)

  useEffect(() => {
    if (open && shot) setDraft(shot)
  }, [open, shot])

  useEffect(() => {
    if (!open) return
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [open, onClose])

  if (!open || !draft) return null

  const snapNearestBeat = (t: number): number => {
    if (!beats.length) return Number(t.toFixed(2))
    let best = beats[0]
    let minDiff = Math.abs(best - t)
    for (const b of beats) {
      const diff = Math.abs(b - t)
      if (diff < minDiff) {
        best = b
        minDiff = diff
      }
    }
    return Number(best.toFixed(3))
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div className="flex max-h-[86vh] w-full max-w-2xl flex-col overflow-hidden rounded-xl border border-hairline bg-console text-xs shadow-2xl">
        <div className="flex items-center justify-between border-b border-hairline px-5 py-3.5">
          <h2 className="text-sm font-semibold text-ink">
            镜头 #{String(draft.index).padStart(2, '0')} 参数、节拍与生成策略精调
          </h2>
          <button
            type="button"
            onClick={onClose}
            className="rounded p-1 text-muted hover:bg-elevated hover:text-ink"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-5">
          {/* Timing + Beat Snap */}
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-muted">开始时间 (秒)</label>
              <div className="flex gap-1.5">
                <input
                  type="number"
                  step="0.05"
                  disabled={locked}
                  value={draft.start_s}
                  onChange={(e) => setDraft({ ...draft, start_s: Number(e.target.value) })}
                  className="mono-num w-full rounded border border-hairline bg-canvas px-2.5 py-1.5 text-ink focus:border-amber-cinema focus:outline-none disabled:opacity-50"
                />
                <button
                  type="button"
                  disabled={locked}
                  title="吸附最近节拍"
                  onClick={() => setDraft({ ...draft, start_s: snapNearestBeat(draft.start_s) })}
                  className="rounded border border-hairline bg-elevated px-2.5 text-muted hover:text-amber-cinema disabled:opacity-45"
                >
                  <Magnet className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>

            <div>
              <label className="mb-1 block text-muted">结束时间 (秒)</label>
              <div className="flex gap-1.5">
                <input
                  type="number"
                  step="0.05"
                  disabled={locked}
                  value={draft.end_s}
                  onChange={(e) => setDraft({ ...draft, end_s: Number(e.target.value) })}
                  className="mono-num w-full rounded border border-hairline bg-canvas px-2.5 py-1.5 text-ink focus:border-amber-cinema focus:outline-none disabled:opacity-50"
                />
                <button
                  type="button"
                  disabled={locked}
                  title="吸附最近节拍"
                  onClick={() => setDraft({ ...draft, end_s: snapNearestBeat(draft.end_s) })}
                  className="rounded border border-hairline bg-elevated px-2.5 text-muted hover:text-amber-cinema disabled:opacity-45"
                >
                  <Magnet className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          </div>

          {/* Camera & Framing */}
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-muted">景别</label>
              <select
                disabled={locked}
                value={draft.shot_size}
                onChange={(e) => setDraft({ ...draft, shot_size: e.target.value })}
                className="w-full rounded border border-hairline bg-canvas px-2.5 py-1.5 text-ink focus:border-amber-cinema focus:outline-none disabled:opacity-50"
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
                disabled={locked}
                value={draft.camera_move}
                onChange={(e) => setDraft({ ...draft, camera_move: e.target.value })}
                className="w-full rounded border border-hairline bg-canvas px-2.5 py-1.5 text-ink focus:border-amber-cinema focus:outline-none disabled:opacity-50"
              >
                {Object.entries(CAMERA_MOVE_LABELS).map(([k, lbl]) => (
                  <option key={k} value={k}>
                    {lbl}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* Transitions */}
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-muted">入镜转场</label>
              <select
                disabled={locked}
                value={draft.transition_in.type}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    transition_in: {
                      ...draft.transition_in,
                      type: e.target.value as TransitionType,
                      duration_s: e.target.value === 'cut' ? 0 : 0.35,
                    },
                  })
                }
                className="w-full rounded border border-hairline bg-canvas px-2.5 py-1.5 text-ink focus:border-amber-cinema focus:outline-none disabled:opacity-50"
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
                disabled={locked}
                value={draft.transition_out.type}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    transition_out: {
                      ...draft.transition_out,
                      type: e.target.value as TransitionType,
                      duration_s: e.target.value === 'cut' ? 0 : 0.35,
                    },
                  })
                }
                className="w-full rounded border border-hairline bg-canvas px-2.5 py-1.5 text-ink focus:border-amber-cinema focus:outline-none disabled:opacity-50"
              >
                {Object.entries(TRANSITION_LABELS).map(([k, lbl]) => (
                  <option key={k} value={k}>
                    {lbl}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* Video Strategy */}
          <div className="space-y-2 rounded-lg border border-hairline bg-canvas p-3">
            <div className="flex items-center justify-between gap-2 font-medium text-ink">
              <span>生图与生视频驱动方式</span>
              <span className="text-amber-cinema">
                {formatVideoStrategyBadge(
                  draft.keyframe_strategy.count,
                  draft.keyframe_strategy.video_mode,
                )}
              </span>
            </div>
            <select
              disabled={locked}
              value={draft.keyframe_strategy.video_mode}
              onChange={(e) => {
                const nextMode = e.target.value as VideoMode
                setDraft({
                  ...draft,
                  keyframe_strategy: {
                    ...draft.keyframe_strategy,
                    video_mode: nextMode,
                    count: strategyCountForMode(nextMode),
                  },
                })
              }}
              className="w-full rounded border border-hairline bg-console px-2.5 py-1.5 text-ink focus:border-amber-cinema focus:outline-none disabled:opacity-50"
            >
              <option value="i2v">{VIDEO_MODE_META.i2v.selectLabel}</option>
              <option value="fl2v">{VIDEO_MODE_META.fl2v.selectLabel}</option>
              <option value="t2v">{VIDEO_MODE_META.t2v.selectLabel}</option>
            </select>
            <p className="text-[11px] leading-relaxed text-muted">
              {VIDEO_MODE_META[draft.keyframe_strategy.video_mode]?.description}
            </p>
            <div>
              <label className="mb-1 block text-[10px] text-muted">
                策略备注（AI 选型说明，不作为生图或运镜提示词）
              </label>
              <input
                type="text"
                disabled={locked}
                value={draft.keyframe_strategy.rationale}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    keyframe_strategy: { ...draft.keyframe_strategy, rationale: e.target.value },
                  })
                }
                placeholder="例如：长镜推进需首尾双帧锁定构图变化..."
                className="w-full rounded border border-hairline bg-console px-2.5 py-1.5 text-ink focus:border-amber-cinema focus:outline-none disabled:opacity-50"
              />
            </div>
          </div>
        </div>

        <div className="flex items-center justify-between gap-2 border-t border-hairline px-5 py-3">
          <div>
            {canMergeNext && (
              <button
                type="button"
                disabled={locked || busyAction !== null}
                onClick={async () => {
                  await onMergeWithNext()
                  onClose()
                }}
                className="flex items-center gap-1.5 rounded border border-hairline bg-canvas px-3 py-1.5 text-xs text-muted hover:border-amber-cinema/60 hover:text-ink disabled:opacity-45"
              >
                <Combine className="h-3.5 w-3.5" />
                与下一镜合并
              </button>
            )}
          </div>
          <div className="flex items-center gap-2">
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
                await onSaveShot(draft)
                onClose()
              }}
              className="flex items-center gap-1.5 rounded bg-amber-cinema px-4 py-1.5 text-xs font-semibold text-canvas hover:brightness-110 disabled:opacity-45"
            >
              <Save className="h-3.5 w-3.5" />
              保存并应用
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
