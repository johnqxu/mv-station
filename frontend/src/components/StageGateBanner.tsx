import { ArrowLeft, Bot, Lock, ShieldAlert } from 'lucide-react'
import type { PipelineStep } from '../types/studio'

interface StageGateBannerProps {
  currentStep: PipelineStep
  requiredStep: 1 | 2 | 3 | 4
  requiredTitle: string
  reason: string
  canQuickLockPrev?: boolean
  busyAction: string | null
  onGoToRequired: () => void
  onQuickLockPrev?: () => Promise<void>
  onOpenAutopilot: () => void
}

export function StageGateBanner({
  currentStep,
  requiredStep,
  requiredTitle,
  reason,
  canQuickLockPrev = false,
  busyAction,
  onGoToRequired,
  onQuickLockPrev,
  onOpenAutopilot,
}: StageGateBannerProps) {
  const lockingPrev = busyAction === `stage_lock:${requiredStep}`

  return (
    <div className="flex h-full flex-col items-center justify-center border-l border-hairline bg-console p-6 text-xs">
      <div className="w-full max-w-md space-y-4 rounded-xl border border-hairline bg-canvas p-5">
        <div className="flex items-start gap-3">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-amber-cinema/40 bg-amber-cinema/15 text-amber-cinema">
            <ShieldAlert className="h-4.5 w-4.5" />
          </div>
          <div className="space-y-1">
            <h3 className="text-sm font-semibold text-ink">
              进入第 {currentStep} 步前，请先确认锁定「{requiredTitle}」
            </h3>
            <p className="leading-relaxed text-muted">{reason}</p>
          </div>
        </div>

        <div className="flex flex-col gap-2 pt-1">
          <button
            type="button"
            onClick={onGoToRequired}
            className="flex h-9 w-full items-center justify-center gap-1.5 rounded border border-hairline bg-elevated font-medium text-ink transition hover:border-amber-cinema/60"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            返回第 {requiredStep} 步核对并修改
          </button>

          {canQuickLockPrev && onQuickLockPrev && (
            <button
              type="button"
              disabled={busyAction !== null}
              onClick={() => void onQuickLockPrev()}
              className="flex h-9 w-full items-center justify-center gap-1.5 rounded bg-emerald-500 font-semibold text-canvas transition hover:brightness-110 disabled:opacity-45"
            >
              <Lock className="h-3.5 w-3.5" />
              {lockingPrev ? '锁定中...' : `已确认无误，直接锁定第 ${requiredStep} 步并继续`}
            </button>
          )}

          <button
            type="button"
            onClick={onOpenAutopilot}
            className="flex h-9 w-full items-center justify-center gap-1.5 rounded border border-amber-cinema/45 bg-amber-cinema/15 font-semibold text-amber-cinema transition hover:bg-amber-cinema/25"
          >
            <Bot className="h-3.5 w-3.5" />
            一键委托 AI 全自动依次完成后续步骤
          </button>
        </div>
      </div>
    </div>
  )
}
