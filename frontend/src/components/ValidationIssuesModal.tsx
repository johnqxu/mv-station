import { useEffect } from 'react'
import { AlertTriangle, CheckCircle2, Crosshair, Trash2, X } from 'lucide-react'
import type { ResolvedShot, ValidationReport } from '../types/studio'

interface ValidationIssuesModalProps {
  open: boolean
  validation: ValidationReport | null
  shots: ResolvedShot[]
  busyAction: string | null
  onClose: () => void
  onLocateShot: (shot: ResolvedShot) => void
  onDeleteShot: (shotId: string) => Promise<void>
}

export function ValidationIssuesModal({
  open,
  validation,
  shots,
  busyAction,
  onClose,
  onLocateShot,
  onDeleteShot,
}: ValidationIssuesModalProps) {
  useEffect(() => {
    if (!open) return
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [open, onClose])

  if (!open || !validation) return null

  const errors = validation.issues.filter((i) => i.severity === 'error')
  const warnings = validation.issues.filter((i) => i.severity !== 'error')

  const renderIssue = (iss: ValidationReport['issues'][number], idx: number) => {
    const targetShot = iss.shot_id ? shots.find((s) => s.id === iss.shot_id) ?? null : null
    const canDelete =
      Boolean(targetShot) &&
      shots.length > 1 &&
      (iss.code === 'EXCEEDS_AUDIO_DURATION' ||
        iss.code === 'SHOT_OVERLAP' ||
        iss.severity === 'error')
    const isErr = iss.severity === 'error'
    return (
      <div
        key={`${iss.code}-${iss.shot_id || idx}-${idx}`}
        className={`flex items-start justify-between gap-3 rounded-lg border px-3 py-2 text-xs ${
          isErr
            ? 'border-rose-500/35 bg-rose-500/10 text-rose-100'
            : 'border-amber-cinema/30 bg-amber-cinema/10 text-amber-100'
        }`}
      >
        <div className="min-w-0 space-y-0.5">
          <div className="flex items-center gap-1.5 font-medium">
            <span>{iss.message}</span>
          </div>
          <div className="mono-num text-[10px] opacity-75">规则码：{iss.code}</div>
        </div>
        <div className="flex shrink-0 items-center gap-1.5">
          {targetShot && (
            <button
              type="button"
              onClick={() => {
                onLocateShot(targetShot)
                onClose()
              }}
              className="flex items-center gap-1 rounded border border-hairline bg-console px-2 py-1 text-[11px] text-amber-cinema hover:border-amber-cinema"
            >
              <Crosshair className="h-3 w-3" />
              定位
            </button>
          )}
          {canDelete && targetShot && (
            <button
              type="button"
              disabled={busyAction !== null}
              onClick={() => void onDeleteShot(targetShot.id)}
              className="flex items-center gap-1 rounded border border-rose-500/40 bg-rose-500/15 px-2 py-1 text-[11px] text-rose-200 hover:bg-rose-500/25 disabled:opacity-45"
            >
              <Trash2 className="h-3 w-3" />
              删除
            </button>
          )}
        </div>
      </div>
    )
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div className="flex max-h-[82vh] w-full max-w-2xl flex-col overflow-hidden rounded-xl border border-hairline bg-console text-xs shadow-2xl">
        <div className="flex items-center justify-between border-b border-hairline px-5 py-3.5">
          <div className="flex items-center gap-2">
            {validation.error_count === 0 ? (
              <CheckCircle2 className="h-4.5 w-4.5 text-emerald-400" />
            ) : (
              <AlertTriangle className="h-4.5 w-4.5 text-rose-400" />
            )}
            <h2 className="text-sm font-semibold text-ink">
              分镜校验详情（{errors.length} 错误 · {warnings.length} 提醒 · 踩拍率{' '}
              {(validation.beat_alignment_ratio * 100).toFixed(0)}%）
            </h2>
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
          {validation.issues.length === 0 ? (
            <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-6 text-center text-emerald-300">
              当前分镜时间轴与规范校验全部通过，无错误或提醒。
            </div>
          ) : (
            <>
              {errors.length > 0 && (
                <section className="space-y-2">
                  <h3 className="text-xs font-semibold text-rose-300">
                    阻断错误（必须修复后才能锁定第 2 步）
                  </h3>
                  <div className="space-y-1.5">{errors.map(renderIssue)}</div>
                </section>
              )}
              {warnings.length > 0 && (
                <section className="space-y-2">
                  <h3 className="text-xs font-semibold text-amber-cinema">
                    导演建议与提醒（不影响锁定）
                  </h3>
                  <div className="space-y-1.5">{warnings.map(renderIssue)}</div>
                </section>
              )}
            </>
          )}
        </div>

        <div className="flex justify-end border-t border-hairline px-5 py-3">
          <button
            type="button"
            onClick={onClose}
            className="rounded border border-hairline bg-canvas px-4 py-1.5 text-xs text-ink hover:border-amber-cinema"
          >
            关闭
          </button>
        </div>
      </div>
    </div>
  )
}
