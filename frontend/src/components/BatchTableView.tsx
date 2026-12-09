import { useEffect, useState } from 'react'
import { ArrowRight, CheckCircle2, Crosshair, Save, Trash2 } from 'lucide-react'
import type { PipelineStep, ResolvedShot, Shot, TransitionType } from '../types/studio'
import {
  CAMERA_MOVE_LABELS,
  MEDIA_LEVEL_META,
  SHOT_SIZE_LABELS,
  TRANSITION_LABELS,
  formatVideoStrategyBadge,
  formatVideoStrategyTooltip,
} from '../utils/labels'

interface BatchTableViewProps {
  shots: ResolvedShot[]
  selectedShotId: string | null
  storyboardApproved: boolean
  busyAction: string | null
  onSelectShot: (shot: ResolvedShot) => void
  onSaveShots: (shots: Shot[], saveAsNew?: boolean) => Promise<void>
  onApproveStoryboard: (approved: boolean, advanceToStep3?: boolean) => Promise<void>
  onGoToStep: (step: PipelineStep) => void
}

export function BatchTableView({
  shots,
  selectedShotId,
  storyboardApproved,
  busyAction,
  onSelectShot,
  onSaveShots,
  onApproveStoryboard,
  onGoToStep,
}: BatchTableViewProps) {
  const [rows, setRows] = useState<ResolvedShot[]>(shots)

  useEffect(() => {
    setRows(shots)
  }, [shots])

  function updateRow(id: string, patch: Partial<ResolvedShot>) {
    setRows((prev) => prev.map((r) => (r.id === id ? { ...r, ...patch } : r)))
  }

  async function handleSaveAll(overrideRows?: ResolvedShot[]) {
    const src = overrideRows ?? rows
    const clean: Shot[] = src.map(
      (
        {
          media_level: _m,
          preview_ref_url: _r,
          preview_keyframe_urls: _k,
          history_keyframe_images: _h,
          preview_video_url: _v,
          ...rest
        },
        idx,
      ) => ({
        ...rest,
        index: idx + 1,
      }),
    )
    await onSaveShots(clean, false)
  }

  async function handleDeleteRow(shotId: string) {
    if (rows.length <= 1) return
    const nextRows = rows.filter((r) => r.id !== shotId)
    setRows(nextRows)
    await handleSaveAll(nextRows)
  }

  return (
    <div className="flex h-full flex-col bg-canvas p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold text-ink">批量分镜工作表（{rows.length} 镜）</h2>
          <p className="text-xs text-muted">快速通览与批量修改整首歌的画面文案、景别、运镜与转场</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={busyAction !== null}
            onClick={() => handleSaveAll()}
            className="flex items-center gap-1.5 rounded border border-hairline bg-elevated px-3 py-1.5 text-xs font-medium text-ink hover:border-amber-cinema/60 disabled:opacity-45"
          >
            <Save className="h-3.5 w-3.5" />
            保存全部分镜修改
          </button>

          {storyboardApproved ? (
            <>
              <span className="flex items-center gap-1 rounded border border-emerald-500/40 bg-emerald-500/15 px-2.5 py-1.5 text-xs font-medium text-emerald-300">
                <CheckCircle2 className="h-3.5 w-3.5" />
                文字分镜已定稿
              </span>
              <button
                type="button"
                onClick={() => onGoToStep(3)}
                className="flex items-center gap-1 rounded bg-emerald-500 px-3 py-1.5 text-xs font-semibold text-canvas hover:brightness-110"
              >
                进入第 3 步：关键帧
                <ArrowRight className="h-3.5 w-3.5" />
              </button>
            </>
          ) : (
            rows.length > 0 && (
              <button
                type="button"
                disabled={busyAction !== null}
                onClick={async () => {
                  await handleSaveAll()
                  await onApproveStoryboard(true, true)
                }}
                className="flex items-center gap-1.5 rounded bg-emerald-500 px-3 py-1.5 text-xs font-semibold text-canvas hover:brightness-110 disabled:opacity-45"
              >
                <CheckCircle2 className="h-3.5 w-3.5" />
                {busyAction === 'approve_storyboard' ? '定稿中...' : '确认文字分镜，进入关键帧'}
              </button>
            )
          )}
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-auto rounded border border-hairline bg-console">
        <table className="w-full border-collapse text-left text-xs">
          <thead className="sticky top-0 z-10 border-b border-hairline bg-elevated text-[11px] text-muted">
            <tr>
              <th className="px-3 py-2">#</th>
              <th className="px-3 py-2">时间</th>
              <th className="px-3 py-2">层级</th>
              <th className="px-3 py-2">歌词</th>
              <th className="min-w-[280px] px-3 py-2">画面分镜描写</th>
              <th className="px-3 py-2">景别</th>
              <th className="px-3 py-2">运镜</th>
              <th className="px-3 py-2">出镜转场</th>
              <th className="px-3 py-2">生成方式</th>
              <th className="px-3 py-2">操作</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-hairline">
            {rows.map((row) => {
              const meta = MEDIA_LEVEL_META[row.media_level]
              return (
                <tr
                  key={row.id}
                  onClick={() => onSelectShot(row)}
                  className={`transition ${
                    row.id === selectedShotId ? 'bg-amber-cinema/10' : 'hover:bg-elevated/60'
                  }`}
                >
                  <td className="mono-num px-3 py-2 font-semibold text-amber-cinema">
                    {String(row.index).padStart(2, '0')}
                  </td>
                  <td className="mono-num whitespace-nowrap px-3 py-2 text-muted">
                    {row.start_s.toFixed(1)}–{row.end_s.toFixed(1)}s
                  </td>
                  <td className="px-3 py-2">
                    <span className={`rounded border px-1.5 py-0.5 text-[10px] ${meta.colorClass}`}>
                      {row.media_level}
                    </span>
                  </td>
                  <td className="max-w-[160px] truncate px-3 py-2 text-muted">{row.lyric || '-'}</td>
                  <td className="px-3 py-2">
                    <input
                      type="text"
                      value={row.visual_desc}
                      onChange={(e) => updateRow(row.id, { visual_desc: e.target.value })}
                      className="w-full rounded border border-transparent bg-transparent px-1.5 py-1 text-ink focus:border-amber-cinema focus:bg-canvas focus:outline-none"
                    />
                  </td>
                  <td className="px-3 py-2">
                    <select
                      value={row.shot_size}
                      onChange={(e) => updateRow(row.id, { shot_size: e.target.value })}
                      className="rounded border border-hairline bg-canvas px-1.5 py-1 text-ink"
                    >
                      {Object.entries(SHOT_SIZE_LABELS).map(([k, lbl]) => (
                        <option key={k} value={k}>
                          {lbl}
                        </option>
                      ))}
                    </select>
                  </td>
                  <td className="px-3 py-2">
                    <select
                      value={row.camera_move}
                      onChange={(e) => updateRow(row.id, { camera_move: e.target.value })}
                      className="rounded border border-hairline bg-canvas px-1.5 py-1 text-ink"
                    >
                      {Object.entries(CAMERA_MOVE_LABELS).map(([k, lbl]) => (
                        <option key={k} value={k}>
                          {lbl}
                        </option>
                      ))}
                    </select>
                  </td>
                  <td className="px-3 py-2">
                    <select
                      value={row.transition_out.type}
                      onChange={(e) =>
                        updateRow(row.id, {
                          transition_out: {
                            ...row.transition_out,
                            type: e.target.value as TransitionType,
                          },
                        })
                      }
                      className="rounded border border-hairline bg-canvas px-1.5 py-1 text-ink"
                    >
                      {Object.entries(TRANSITION_LABELS).map(([k, lbl]) => (
                        <option key={k} value={k}>
                          {lbl}
                        </option>
                      ))}
                    </select>
                  </td>
                  <td
                    title={formatVideoStrategyTooltip(
                      row.keyframe_strategy.count,
                      row.keyframe_strategy.video_mode,
                    )}
                    className="cursor-help whitespace-nowrap px-3 py-2 text-muted"
                  >
                    {formatVideoStrategyBadge(
                      row.keyframe_strategy.count,
                      row.keyframe_strategy.video_mode,
                    )}
                  </td>
                  <td className="whitespace-nowrap px-3 py-2">
                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation()
                          onSelectShot(row)
                          onGoToStep(2)
                        }}
                        title="定位到第 2 步精修该镜"
                        className="rounded border border-hairline bg-canvas p-1 text-muted hover:border-amber-cinema hover:text-amber-cinema"
                      >
                        <Crosshair className="h-3.5 w-3.5" />
                      </button>
                      <button
                        type="button"
                        disabled={busyAction !== null || rows.length <= 1}
                        onClick={(e) => {
                          e.stopPropagation()
                          handleDeleteRow(row.id)
                        }}
                        title="删除该分镜"
                        className="rounded border border-hairline bg-canvas p-1 text-muted hover:border-rose-500/60 hover:text-rose-300 disabled:opacity-35"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </div>
  )
}
