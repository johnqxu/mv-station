import { useEffect } from 'react'
import { Check, Layers, X } from 'lucide-react'
import { toProjectMediaUrl } from '../utils/keyframes'

interface KeyframeHistoryPickerModalProps {
  open: boolean
  projectSlug: string
  frameLabel: string
  options: string[]
  selectedRel: string | null
  confirmed: boolean
  disabled?: boolean
  onClose: () => void
  onPickAndConfirm: (relPath: string) => Promise<void>
}

export function KeyframeHistoryPickerModal({
  open,
  projectSlug,
  frameLabel,
  options,
  selectedRel,
  confirmed,
  disabled = false,
  onClose,
  onPickAndConfirm,
}: KeyframeHistoryPickerModalProps) {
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
      <div className="flex max-h-[82vh] w-full max-w-3xl flex-col overflow-hidden rounded-xl border border-hairline bg-console text-xs shadow-2xl">
        <div className="flex items-center justify-between border-b border-hairline px-5 py-3.5">
          <div className="flex items-center gap-2">
            <Layers className="h-4 w-4 text-amber-cinema" />
            <h2 className="text-sm font-semibold text-ink">
              选择并确认锁定「{frameLabel}」历史图片（共 {options.length} 张）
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

        <div className="min-h-0 flex-1 overflow-y-auto p-5">
          {options.length === 0 ? (
            <div className="rounded-lg border border-dashed border-hairline bg-canvas p-8 text-center text-muted">
              暂无历史图片记录。
            </div>
          ) : (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
              {options.map((relPath, idx) => {
                const url = toProjectMediaUrl(projectSlug, relPath)
                if (!url) return null
                const isCurrent = relPath === selectedRel && confirmed
                const fname = relPath.split('/').pop() || relPath
                return (
                  <button
                    key={relPath}
                    type="button"
                    disabled={disabled}
                    onClick={async () => {
                      await onPickAndConfirm(relPath)
                      onClose()
                    }}
                    className={`group overflow-hidden rounded-lg border bg-canvas text-left transition ${
                      isCurrent
                        ? 'border-emerald-400 ring-1 ring-emerald-400/60'
                        : 'border-hairline hover:border-amber-cinema'
                    }`}
                  >
                    <div className="relative aspect-video bg-black/60">
                      <img src={url} alt={fname} className="h-full w-full object-cover" />
                      <span className="mono-num absolute left-2 top-2 rounded bg-black/75 px-1.5 py-0.5 text-[10px] text-ink">
                        #{idx + 1}
                      </span>
                      {isCurrent && (
                        <span className="absolute bottom-2 right-2 flex items-center gap-1 rounded bg-emerald-500 px-1.5 py-0.5 text-[10px] font-semibold text-canvas">
                          <Check className="h-3 w-3" />
                          当前已锁
                        </span>
                      )}
                    </div>
                    <div className="truncate px-2.5 py-2 text-[11px] text-muted group-hover:text-ink">
                      {fname}
                    </div>
                  </button>
                )
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
