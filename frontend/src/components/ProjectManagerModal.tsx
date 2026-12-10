import { useEffect, useState } from 'react'
import { Eye, EyeOff, FolderOpen, FolderPlus, Trash2, X } from 'lucide-react'
import type { ProjectSummary } from '../types/studio'

interface ProjectManagerModalProps {
  open: boolean
  projects: ProjectSummary[]
  activeSlug: string | null
  busySlug: string | null
  onClose: () => void
  onSelectProject: (slug: string) => void
  onToggleArchive: (slug: string, archived: boolean) => Promise<void>
  onDeleteProject: (slug: string) => Promise<void>
  onOpenCreate?: () => void
}

export function ProjectManagerModal({
  open,
  projects,
  activeSlug,
  busySlug,
  onClose,
  onSelectProject,
  onToggleArchive,
  onDeleteProject,
  onOpenCreate,
}: ProjectManagerModalProps) {
  const [showArchived, setShowArchived] = useState(true)
  const [confirmDeleteSlug, setConfirmDeleteSlug] = useState<string | null>(null)

  useEffect(() => {
    if (!open) return
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [open, onClose])

  if (!open) return null

  const archivedCount = projects.filter((p) => p.archived).length
  const visibleRows = showArchived ? projects : projects.filter((p) => !p.archived)

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div className="flex max-h-[85vh] w-full max-w-3xl flex-col rounded-lg border border-hairline bg-console shadow-2xl">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-hairline px-5 py-3">
          <div>
            <h2 className="text-base font-semibold text-ink">项目管理</h2>
            <p className="text-xs text-muted">
              隐藏的项目会从项目清单移除但保留磁盘文件，随时可恢复；永久删除会清除整个项目目录。
            </p>
          </div>
          <div className="flex items-center gap-2">
            {onOpenCreate && (
              <button
                type="button"
                onClick={() => {
                  onClose()
                  onOpenCreate()
                }}
                className="flex items-center gap-1.5 rounded border border-hairline bg-elevated px-2.5 py-1.5 text-xs font-medium text-ink transition hover:border-amber-cinema/60 hover:text-amber-cinema"
              >
                <FolderPlus className="h-3.5 w-3.5 text-amber-cinema" />
                新建项目
              </button>
            )}
            <button type="button" onClick={onClose} className="text-muted hover:text-ink">
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* Filter Bar */}
        <div className="flex items-center justify-between border-b border-hairline bg-canvas px-5 py-2.5 text-xs">
          <span className="text-muted">
            共 <span className="mono-num text-ink">{projects.length}</span> 个项目（其中已隐藏{' '}
            <span className="mono-num text-amber-cinema">{archivedCount}</span> 个）
          </span>
          <label className="flex cursor-pointer items-center gap-2 text-ink">
            <input
              type="checkbox"
              checked={showArchived}
              onChange={(e) => setShowArchived(e.target.checked)}
              className="accent-amber-cinema"
            />
            显示已隐藏项目 ({archivedCount})
          </label>
        </div>

        {/* Project List */}
        <div className="min-h-0 flex-1 space-y-2 overflow-y-auto p-5 text-xs">
          {visibleRows.length === 0 ? (
            <div className="rounded border border-dashed border-hairline bg-canvas p-8 text-center text-muted">
              暂无匹配项目
            </div>
          ) : (
            visibleRows.map((p) => {
              const isCurrent = p.slug === activeSlug
              const isBusy = busySlug === p.slug
              const confirmingDelete = confirmDeleteSlug === p.slug
              return (
                <div
                  key={p.slug}
                  className={`flex flex-wrap items-center justify-between gap-3 rounded-md border p-3 transition ${
                    p.archived
                      ? 'border-hairline/60 bg-canvas/55 opacity-75'
                      : isCurrent
                        ? 'border-amber-cinema/60 bg-elevated/70'
                        : 'border-hairline bg-canvas'
                  }`}
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="truncate text-sm font-medium text-ink">{p.title}</span>
                      <span className="mono-num rounded bg-console px-1.5 py-0.5 text-[11px] text-muted">
                        {p.slug}
                      </span>
                      {isCurrent && (
                        <span className="rounded bg-amber-cinema/20 px-1.5 py-0.5 text-[10px] font-medium text-amber-cinema">
                          当前打开
                        </span>
                      )}
                      {p.archived && (
                        <span className="rounded bg-slate-700/60 px-1.5 py-0.5 text-[10px] text-slate-300">
                          已隐藏
                        </span>
                      )}
                    </div>
                    <div className="mono-num mt-1 flex flex-wrap items-center gap-3 text-[11px] text-muted">
                      <span>模式：{p.mode === 'visual_impact' ? '视觉奇观' : '人物叙事'}</span>
                      <span>{p.duration_s > 0 ? `${p.duration_s.toFixed(1)}s` : '未解析'}</span>
                      {p.bpm ? <span>BPM {p.bpm.toFixed(1)}</span> : null}
                      <span>{p.shot_count} 镜</span>
                    </div>
                  </div>

                  <div className="flex shrink-0 items-center gap-2">
                    {!p.archived && (
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => {
                          onSelectProject(p.slug)
                          onClose()
                        }}
                        className="flex items-center gap-1 rounded border border-hairline bg-elevated px-2.5 py-1.5 text-ink hover:border-amber-cinema/60 hover:text-amber-cinema disabled:opacity-45"
                      >
                        <FolderOpen className="h-3.5 w-3.5" />
                        打开
                      </button>
                    )}

                    <button
                      type="button"
                      disabled={isBusy}
                      onClick={() => {
                        setConfirmDeleteSlug(null)
                        onToggleArchive(p.slug, !p.archived)
                      }}
                      className="flex items-center gap-1 rounded border border-hairline bg-elevated px-2.5 py-1.5 text-ink hover:border-amber-cinema/60 disabled:opacity-45"
                    >
                      {p.archived ? (
                        <>
                          <Eye className="h-3.5 w-3.5 text-emerald-400" />
                          恢复显示
                        </>
                      ) : (
                        <>
                          <EyeOff className="h-3.5 w-3.5 text-muted" />
                          隐藏
                        </>
                      )}
                    </button>

                    {confirmingDelete ? (
                      <div className="flex items-center gap-1">
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={async () => {
                            await onDeleteProject(p.slug)
                            setConfirmDeleteSlug(null)
                          }}
                          className="rounded bg-rose-600 px-2.5 py-1.5 font-medium text-white hover:bg-rose-500 disabled:opacity-45"
                        >
                          {isBusy ? '删除中...' : '确认永久删除'}
                        </button>
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => setConfirmDeleteSlug(null)}
                          className="rounded border border-hairline px-2 py-1.5 text-muted hover:text-ink"
                        >
                          取消
                        </button>
                      </div>
                    ) : (
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => setConfirmDeleteSlug(p.slug)}
                        className="flex items-center gap-1 rounded border border-hairline bg-elevated px-2.5 py-1.5 text-rose-300 hover:border-rose-500/60 hover:bg-rose-500/10 disabled:opacity-45"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                        删除
                      </button>
                    )}
                  </div>
                </div>
              )
            })
          )}
        </div>
      </div>
    </div>
  )
}
