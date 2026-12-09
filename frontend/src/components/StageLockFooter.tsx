import { useState } from 'react'
import { ArrowRight, Bot, CheckCircle2, Loader2, Lock, Unlock } from 'lucide-react'
import type { PipelineStep, StageLockInfo, StageLocks } from '../types/studio'

interface StageLockFooterProps {
  step: 1 | 2 | 3 | 4
  nextStepLabel: string
  lockInfo?: StageLockInfo
  stageLocks?: StageLocks
  readinessSummary: string
  canLock: boolean
  blockReason?: string | null
  busyAction: string | null
  secondaryAction?: {
    label: string
    disabled?: boolean
    loading?: boolean
    onClick: () => void | Promise<void>
  }
  onToggleLock: (locked: boolean) => Promise<void>
  onGoToStep: (step: PipelineStep) => void
  onOpenAutopilot: () => void
}

export function StageLockFooter({
  step,
  nextStepLabel,
  lockInfo,
  stageLocks,
  readinessSummary,
  canLock,
  blockReason,
  busyAction,
  secondaryAction,
  onToggleLock,
  onGoToStep,
  onOpenAutopilot,
}: StageLockFooterProps) {
  const [confirmUnlock, setConfirmUnlock] = useState(false)
  const isLocked = Boolean(lockInfo?.locked)
  const isBusyLocking = busyAction === `stage_lock:${step}`
  const hasDownstreamLocks = Boolean(
    stageLocks &&
      ((step < 2 && stageLocks.step2.locked) ||
        (step < 3 && stageLocks.step3.locked) ||
        (step < 4 && stageLocks.step4.locked)),
  )

  return (
    <div className="shrink-0 border-t border-hairline bg-canvas/95 px-3.5 py-2.5 text-xs">
      {isLocked ? (
        <div className="space-y-2">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 font-medium text-emerald-300">
              <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
              <span>第 {step} 步已确认锁定</span>
              {lockInfo?.locked_by === 'autopilot' && (
                <span className="inline-flex items-center gap-0.5 rounded bg-emerald-500/20 px-1.5 py-0.5 text-[10px] text-emerald-200">
                  <Bot className="h-2.5 w-2.5" />
                  AI 自动锁定
                </span>
              )}
            </div>
            <span className="truncate text-[11px] text-muted">{readinessSummary}</span>
          </div>

          {confirmUnlock ? (
            <div className="flex items-center justify-between gap-2 rounded border border-amber-cinema/45 bg-amber-cinema/10 px-2.5 py-1.5 text-[11px] text-amber-100">
              <span>
                {hasDownstreamLocks
                  ? '解锁后将同步解除后续已确认步骤的锁定，确定继续修改吗？'
                  : '确认解锁第 ' + step + ' 步并继续修改？'}
              </span>
              <div className="flex shrink-0 items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => setConfirmUnlock(false)}
                  className="rounded border border-hairline bg-console px-2 py-0.5 text-muted hover:text-ink"
                >
                  取消
                </button>
                <button
                  type="button"
                  disabled={busyAction !== null}
                  onClick={async () => {
                    setConfirmUnlock(false)
                    await onToggleLock(false)
                  }}
                  className="rounded bg-amber-cinema px-2.5 py-0.5 font-semibold text-canvas hover:brightness-110 disabled:opacity-45"
                >
                  确认解锁
                </button>
              </div>
            </div>
          ) : (
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => onGoToStep((step + 1) as PipelineStep)}
                className="flex flex-1 items-center justify-center gap-1.5 rounded bg-emerald-500 py-2 font-semibold text-canvas transition hover:brightness-110"
              >
                <span>进入{nextStepLabel}</span>
                <ArrowRight className="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                disabled={busyAction !== null}
                onClick={() => {
                  if (hasDownstreamLocks) {
                    setConfirmUnlock(true)
                  } else {
                    void onToggleLock(false)
                  }
                }}
                className="flex h-8 items-center gap-1 rounded border border-hairline bg-console px-2.5 text-[11px] text-muted transition hover:border-amber-cinema/60 hover:text-ink disabled:opacity-45"
              >
                <Unlock className="h-3 w-3" />
                解锁修改
              </button>
              <button
                type="button"
                onClick={onOpenAutopilot}
                title="委托 AI 全自动完成后续步骤"
                className="flex h-8 items-center gap-1 rounded border border-amber-cinema/45 bg-amber-cinema/10 px-2.5 text-[11px] font-medium text-amber-cinema transition hover:bg-amber-cinema/20"
              >
                <Bot className="h-3.5 w-3.5" />
                AI 委托
              </button>
            </div>
          )}
        </div>
      ) : (
        <div className="space-y-2">
          <div className="flex items-center justify-between gap-2 text-[11px]">
            <span className="truncate text-muted">{readinessSummary}</span>
            {blockReason && (
              <span className="shrink-0 text-amber-cinema" title={blockReason}>
                {blockReason}
              </span>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {secondaryAction && (
              <button
                type="button"
                disabled={secondaryAction.disabled || busyAction !== null}
                onClick={() => void secondaryAction.onClick()}
                className="flex h-8 items-center gap-1 rounded border border-amber-cinema/50 bg-amber-cinema/15 px-2.5 text-[11px] font-medium text-amber-cinema transition hover:bg-amber-cinema/25 disabled:opacity-45"
              >
                {secondaryAction.loading && <Loader2 className="h-3 w-3 animate-spin" />}
                {secondaryAction.label}
              </button>
            )}
            <button
              type="button"
              disabled={!canLock || busyAction !== null}
              onClick={() => void onToggleLock(true)}
              className="flex h-8 flex-1 items-center justify-center gap-1.5 rounded bg-emerald-500 px-3 text-xs font-semibold text-canvas transition hover:brightness-110 disabled:opacity-45"
            >
              {isBusyLocking ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Lock className="h-3.5 w-3.5" />
              )}
              {isBusyLocking ? '正在锁定...' : `确认锁定第 ${step} 步，进入${nextStepLabel}`}
            </button>
            <button
              type="button"
              onClick={onOpenAutopilot}
              title="一键委托 AI 全自动完成剩余流水线"
              className="flex h-8 items-center gap-1 rounded border border-amber-cinema/45 bg-amber-cinema/10 px-2.5 text-[11px] font-medium text-amber-cinema transition hover:bg-amber-cinema/20"
            >
              <Bot className="h-3.5 w-3.5" />
              AI 委托
            </button>
          </div>
        </div>
      )}
    </div>
  )
}
