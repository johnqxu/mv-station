import { useEffect, useState } from 'react'
import {
  Crosshair,
  History,
  Save,
  Scissors,
  Sparkles,
  Trash2,
  Undo2,
  X,
} from 'lucide-react'
import type { MusicSection, MusicStructure, SectionHistory } from '../types/studio'

const SECTION_BASE_OPTIONS: { value: string; label: string }[] = [
  { value: 'intro', label: '前奏' },
  { value: 'verse', label: '主歌' },
  { value: 'pre_chorus', label: '预副歌' },
  { value: 'chorus', label: '副歌' },
  { value: 'interlude', label: '间奏' },
  { value: 'bridge', label: '桥段' },
  { value: 'outro', label: '尾奏' },
]

function extractBaseRole(label: string): string {
  for (const opt of SECTION_BASE_OPTIONS) {
    if (label === opt.value || label.startsWith(`${opt.value}_`)) return opt.value
  }
  return 'verse'
}

function renumberSections(list: MusicSection[]): MusicSection[] {
  const counts: Record<string, number> = {}
  return list.map((sec, idx) => {
    const role = extractBaseRole(sec.label)
    let finalLabel = role
    if (role !== 'intro' && role !== 'outro' && role !== 'bridge') {
      counts[role] = (counts[role] || 0) + 1
      finalLabel = `${role}_${counts[role]}`
    }
    return {
      ...sec,
      id: `sec_${idx + 1}`,
      label: finalLabel,
      mood: '',
    }
  })
}

const SECTION_SOURCE_META: Record<
  'auto_analyze' | 'llm_refine' | 'manual_edit',
  { label: string; className: string }
> = {
  auto_analyze: {
    label: '自动识别',
    className: 'border-slate-500/30 bg-slate-500/10 text-muted',
  },
  llm_refine: {
    label: '千问校正',
    className: 'border-amber-cinema/40 bg-amber-cinema/15 text-amber-cinema',
  },
  manual_edit: {
    label: '手动编辑',
    className: 'border-sky-400/40 bg-sky-400/15 text-sky-300',
  },
}

function formatShortTime(iso: string): string {
  const dt = new Date(iso)
  if (Number.isNaN(dt.getTime())) return ''
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${pad(dt.getMonth() + 1)}-${pad(dt.getDate())} ${pad(dt.getHours())}:${pad(dt.getMinutes())}`
}

interface SectionEditorModalProps {
  open: boolean
  initialTab?: 'edit' | 'history'
  music: MusicStructure | null
  sectionHistory: SectionHistory | null
  currentTime: number
  locked?: boolean
  busyAction: string | null
  onClose: () => void
  onSeek: (time: number) => void
  onSaveSections: (sections: MusicSection[]) => Promise<void>
  onRefineSections: () => Promise<void>
  onRollbackSections: (versionId?: string) => Promise<void>
  onDeleteSectionSnapshot: (versionId: string) => Promise<void>
  onClearSectionHistory: (keepActive: boolean) => Promise<void>
}

export function SectionEditorModal({
  open,
  initialTab = 'edit',
  music,
  sectionHistory,
  currentTime,
  locked = false,
  busyAction,
  onClose,
  onSeek,
  onSaveSections,
  onRefineSections,
  onRollbackSections,
  onDeleteSectionSnapshot,
  onClearSectionHistory,
}: SectionEditorModalProps) {
  const [tab, setTab] = useState<'edit' | 'history'>(initialTab)
  const [draftSections, setDraftSections] = useState<MusicSection[]>(music?.sections ?? [])
  const [confirmClearAll, setConfirmClearAll] = useState(false)

  useEffect(() => {
    if (!open) return
    setTab(initialTab)
    setDraftSections(music?.sections ?? [])
    setConfirmClearAll(false)
  }, [open, initialTab, music])

  useEffect(() => {
    if (!open) return
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [open, onClose])

  if (!open || !music) return null

  const snapshots = sectionHistory?.snapshots ?? []

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div className="flex max-h-[85vh] w-full max-w-3xl flex-col overflow-hidden rounded-xl border border-hairline bg-console text-xs shadow-2xl">
        {/* Header */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-hairline px-5 py-3.5">
          <div className="flex items-center gap-3">
            <h2 className="text-sm font-semibold text-ink">乐段边界编辑与历史版本</h2>
            <div className="flex items-center rounded-md border border-hairline bg-canvas p-0.5">
              <button
                type="button"
                onClick={() => setTab('edit')}
                className={`rounded px-2.5 py-1 text-[11px] font-medium transition ${
                  tab === 'edit' ? 'bg-amber-cinema text-canvas' : 'text-muted hover:text-ink'
                }`}
              >
                编辑乐段 ({draftSections.length})
              </button>
              <button
                type="button"
                onClick={() => setTab('history')}
                className={`flex items-center gap-1 rounded px-2.5 py-1 text-[11px] font-medium transition ${
                  tab === 'history' ? 'bg-amber-cinema text-canvas' : 'text-muted hover:text-ink'
                }`}
              >
                <History className="h-3 w-3" />
                历史快照 ({snapshots.length})
              </button>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            className="rounded p-1 text-muted hover:bg-elevated hover:text-ink"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Body */}
        <div className="min-h-0 flex-1 overflow-y-auto p-5">
          {locked && (
            <div className="mb-3 rounded border border-emerald-500/35 bg-emerald-500/10 px-3 py-2 text-[11px] text-emerald-200">
              当前第 1 步已确认锁定；如需调整乐段或切换历史版本，请先在主面板点击「解锁修改」。
            </div>
          )}

          {tab === 'edit' ? (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-muted">
                <span>
                  总时长 <span className="mono-num text-ink">{music.duration_s.toFixed(2)}s</span> · 当前播放头{' '}
                  <span className="mono-num text-amber-cinema">{currentTime.toFixed(2)}s</span>
                </span>
                <button
                  type="button"
                  disabled={locked || busyAction !== null}
                  onClick={() => void onRefineSections()}
                  className="flex items-center gap-1 rounded border border-amber-cinema/45 bg-amber-cinema/15 px-2.5 py-1 text-[11px] font-medium text-amber-cinema hover:bg-amber-cinema/25 disabled:opacity-45"
                >
                  <Sparkles className={`h-3 w-3 ${busyAction === 'refine_sections' ? 'animate-pulse' : ''}`} />
                  {busyAction === 'refine_sections' ? '千问校正中...' : '千问语义校正边界'}
                </button>
              </div>

              <div className="space-y-2">
                {draftSections.map((sec, idx) => {
                  const baseRole = extractBaseRole(sec.label)
                  const isLast = idx === draftSections.length - 1
                  return (
                    <div
                      key={`${sec.id}-${idx}`}
                      className="flex flex-wrap items-center gap-2 rounded-lg border border-hairline bg-canvas p-2.5 text-xs"
                    >
                      <button
                        type="button"
                        onClick={() => onSeek(sec.start_s)}
                        title="跳转至该乐段起点试听"
                        className="mono-num w-8 shrink-0 rounded bg-console py-1 text-center text-[11px] text-amber-cinema hover:bg-elevated"
                      >
                        #{idx + 1}
                      </button>

                      <select
                        disabled={locked}
                        value={baseRole}
                        onChange={(e) => {
                          const next = [...draftSections]
                          next[idx] = { ...sec, label: e.target.value }
                          setDraftSections(next)
                        }}
                        className="rounded border border-hairline bg-console px-2 py-1 text-ink disabled:opacity-50"
                      >
                        {SECTION_BASE_OPTIONS.map((opt) => (
                          <option key={opt.value} value={opt.value}>
                            {opt.label}
                          </option>
                        ))}
                      </select>

                      <div className="flex items-center gap-1.5">
                        <input
                          type="number"
                          step="0.1"
                          disabled={locked}
                          value={Number(sec.start_s.toFixed(2))}
                          onChange={(e) => {
                            const v = Math.max(0, Number(e.target.value))
                            const next = [...draftSections]
                            next[idx] = { ...sec, start_s: v }
                            if (idx > 0 && v > next[idx - 1].start_s + 0.3) {
                              next[idx - 1] = { ...next[idx - 1], end_s: v }
                            }
                            setDraftSections(next)
                          }}
                          className="mono-num w-20 rounded border border-hairline bg-console px-2 py-1 text-ink disabled:opacity-50"
                        />
                        <span className="text-muted">至</span>
                        <input
                          type="number"
                          step="0.1"
                          disabled={locked}
                          value={Number(sec.end_s.toFixed(2))}
                          onChange={(e) => {
                            const v = Math.min(music.duration_s, Number(e.target.value))
                            const next = [...draftSections]
                            next[idx] = { ...sec, end_s: v }
                            if (idx + 1 < next.length && v < next[idx + 1].end_s - 0.3) {
                              next[idx + 1] = { ...next[idx + 1], start_s: v }
                            }
                            setDraftSections(next)
                          }}
                          className="mono-num w-20 rounded border border-hairline bg-console px-2 py-1 text-ink disabled:opacity-50"
                        />
                        <span className="mono-num text-[11px] text-muted">
                          ({Math.max(0, sec.end_s - sec.start_s).toFixed(1)}s)
                        </span>
                      </div>

                      <div className="ml-auto flex items-center gap-1">
                        {!isLast && (
                          <button
                            type="button"
                            disabled={locked}
                            title="将结束点设为当前播放头位置"
                            onClick={() => {
                              const t = Number(currentTime.toFixed(2))
                              const next = [...draftSections]
                              if (t > sec.start_s + 0.5 && t < next[idx + 1].end_s - 0.5) {
                                next[idx] = { ...sec, end_s: t }
                                next[idx + 1] = { ...next[idx + 1], start_s: t }
                                setDraftSections(next)
                              }
                            }}
                            className="flex items-center gap-1 rounded border border-hairline bg-console px-2 py-1 text-[11px] text-muted hover:text-amber-cinema disabled:opacity-45"
                          >
                            <Crosshair className="h-3 w-3" />
                            设为播放头
                          </button>
                        )}
                        <button
                          type="button"
                          disabled={locked}
                          title="在播放头或中点拆分为两段"
                          onClick={() => {
                            const mid = (sec.start_s + sec.end_s) / 2
                            const splitT = Number(
                              (currentTime > sec.start_s + 1 && currentTime < sec.end_s - 1
                                ? currentTime
                                : mid
                              ).toFixed(2),
                            )
                            if (splitT <= sec.start_s + 0.5 || splitT >= sec.end_s - 0.5) return
                            const next = [...draftSections]
                            next.splice(
                              idx,
                              1,
                              { ...sec, end_s: splitT },
                              { ...sec, id: `${sec.id}_b`, start_s: splitT },
                            )
                            setDraftSections(next)
                          }}
                          className="rounded border border-hairline bg-console p-1.5 text-muted hover:text-ink disabled:opacity-45"
                        >
                          <Scissors className="h-3.5 w-3.5" />
                        </button>
                        {draftSections.length > 1 && idx > 0 && (
                          <button
                            type="button"
                            disabled={locked}
                            title="并入上一段"
                            onClick={() => {
                              const next = [...draftSections]
                              next[idx - 1] = { ...next[idx - 1], end_s: sec.end_s }
                              next.splice(idx, 1)
                              setDraftSections(next)
                            }}
                            className="rounded border border-hairline bg-console p-1.5 text-muted hover:text-rose-300 disabled:opacity-45"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        )}
                      </div>
                    </div>
                  )
                })}
              </div>
            </div>
          ) : (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-muted">共 {snapshots.length} 个乐段历史版本</span>
                <div className="flex flex-wrap items-center gap-1.5">
                  {snapshots.length >= 2 && (
                    <>
                      <button
                        type="button"
                        disabled={
                          locked ||
                          busyAction !== null ||
                          sectionHistory?.active_version_id === snapshots[0]?.version_id
                        }
                        onClick={() => void onRollbackSections()}
                        className="flex items-center gap-1 rounded border border-hairline bg-canvas px-2.5 py-1 text-[11px] text-amber-cinema hover:border-amber-cinema/60 disabled:opacity-40"
                      >
                        <Undo2 className="h-3 w-3" />
                        回退上一版
                      </button>
                      <button
                        type="button"
                        disabled={locked || busyAction !== null}
                        onClick={async () => {
                          setConfirmClearAll(false)
                          await onClearSectionHistory(true)
                        }}
                        className="rounded border border-hairline bg-canvas px-2.5 py-1 text-[11px] text-muted hover:border-amber-cinema/60 hover:text-ink disabled:opacity-40"
                      >
                        仅留当前版
                      </button>
                    </>
                  )}
                  {snapshots.length > 0 &&
                    (confirmClearAll ? (
                      <div className="flex items-center gap-1">
                        <button
                          type="button"
                          disabled={locked || busyAction !== null}
                          onClick={async () => {
                            await onClearSectionHistory(false)
                            setConfirmClearAll(false)
                          }}
                          className="rounded border border-rose-400/50 bg-rose-500/20 px-2.5 py-1 text-[11px] font-medium text-rose-200 hover:bg-rose-500/30 disabled:opacity-40"
                        >
                          确认清空全部
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmClearAll(false)}
                          className="rounded border border-hairline px-2 py-1 text-[11px] text-muted hover:text-ink"
                        >
                          取消
                        </button>
                      </div>
                    ) : (
                      <button
                        type="button"
                        disabled={locked || busyAction !== null}
                        onClick={() => setConfirmClearAll(true)}
                        className="rounded border border-hairline bg-canvas px-2.5 py-1 text-[11px] text-rose-300/85 hover:border-rose-400/50 hover:text-rose-200 disabled:opacity-40"
                      >
                        清空全部
                      </button>
                    ))}
                </div>
              </div>

              {snapshots.length === 0 ? (
                <div className="rounded-lg border border-dashed border-hairline bg-canvas p-8 text-center text-muted">
                  暂无历史乐段快照。
                </div>
              ) : (
                <div className="space-y-2">
                  {[...snapshots].reverse().map((snap) => {
                    const isActive = snap.version_id === sectionHistory?.active_version_id
                    const sourceMeta =
                      SECTION_SOURCE_META[snap.source] ?? SECTION_SOURCE_META.auto_analyze
                    const shortTime = formatShortTime(snap.created_at)
                    return (
                      <div
                        key={snap.version_id}
                        className={`flex items-center justify-between gap-3 rounded-lg border px-3 py-2 text-xs ${
                          isActive
                            ? 'border-amber-cinema/45 bg-amber-cinema/10'
                            : 'border-hairline bg-canvas'
                        }`}
                      >
                        <div className="min-w-0 flex-1 space-y-0.5">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="mono-num font-semibold text-ink">{snap.version_id}</span>
                            <span
                              className={`rounded border px-1.5 py-0.5 text-[10px] ${sourceMeta.className}`}
                            >
                              {sourceMeta.label}
                            </span>
                            {isActive && (
                              <span className="rounded border border-emerald-400/40 bg-emerald-400/15 px-1.5 py-0.5 text-[10px] text-emerald-300">
                                当前生效
                              </span>
                            )}
                            {shortTime && (
                              <span className="mono-num text-[10px] text-muted">{shortTime}</span>
                            )}
                          </div>
                          {snap.note && (
                            <div className="truncate text-[11px] text-muted" title={snap.note}>
                              {snap.note}
                            </div>
                          )}
                        </div>
                        <div className="flex shrink-0 items-center gap-1.5">
                          {!isActive && (
                            <button
                              type="button"
                              disabled={locked || busyAction !== null}
                              onClick={() => void onRollbackSections(snap.version_id)}
                              className="rounded border border-hairline bg-console px-2.5 py-1 text-[11px] text-ink hover:border-amber-cinema/60 hover:text-amber-cinema disabled:opacity-40"
                            >
                              切换使用
                            </button>
                          )}
                          <button
                            type="button"
                            disabled={locked || busyAction !== null}
                            onClick={() => void onDeleteSectionSnapshot(snap.version_id)}
                            aria-label={`删除 ${snap.version_id}`}
                            className="rounded border border-hairline bg-console p-1.5 text-muted hover:border-rose-400/50 hover:text-rose-300 disabled:opacity-40"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </div>
                    )
                  })}
                </div>
              )}
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="flex items-center justify-end gap-2 border-t border-hairline px-5 py-3">
          <button
            type="button"
            onClick={onClose}
            className="rounded border border-hairline bg-canvas px-4 py-1.5 text-xs text-muted hover:text-ink"
          >
            关闭
          </button>
          {tab === 'edit' && (
            <button
              type="button"
              disabled={locked || busyAction !== null}
              onClick={async () => {
                await onSaveSections(renumberSections(draftSections))
                onClose()
              }}
              className="flex items-center gap-1.5 rounded bg-amber-cinema px-4 py-1.5 text-xs font-semibold text-canvas hover:brightness-110 disabled:opacity-45"
            >
              <Save className="h-3.5 w-3.5" />
              {busyAction === 'sections' ? '保存中...' : '保存乐段调整'}
            </button>
          )}
        </div>
      </div>
    </div>
  )
}
