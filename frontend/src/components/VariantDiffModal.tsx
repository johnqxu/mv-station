import { useEffect, useState } from 'react'
import { MessageSquarePlus, X } from 'lucide-react'
import { studioApi } from '../api/client'
import type { DiffReport, EvalLogEntry } from '../types/studio'

interface VariantDiffModalProps {
  open: boolean
  slug: string
  variants: string[]
  activeVariant: string | null
  onClose: () => void
}

export function VariantDiffModal({
  open,
  slug,
  variants,
  activeVariant,
  onClose,
}: VariantDiffModalProps) {
  const [varA, setVarA] = useState(variants[0] || '')
  const [varB, setVarB] = useState(variants[1] || variants[0] || '')
  const [diff, setDiff] = useState<DiffReport | null>(null)
  const [logs, setLogs] = useState<EvalLogEntry[]>([])
  const [critique, setCritique] = useState('')
  const [loading, setLoading] = useState(false)
  const [savingLog, setSavingLog] = useState(false)

  useEffect(() => {
    if (!open || variants.length < 2) return
    const first = activeVariant && variants.includes(activeVariant) ? activeVariant : variants[0]
    const second = variants.find((v) => v !== first) || variants[1]
    setVarA(first)
    setVarB(second)
  }, [open, variants, activeVariant])

  useEffect(() => {
    if (!open || !varA || !varB || varA === varB) return
    setLoading(true)
    Promise.all([studioApi.diffVariants(slug, varA, varB), studioApi.listEvalLogs(slug)])
      .then(([d, l]) => {
        setDiff(d)
        setLogs(l)
      })
      .finally(() => setLoading(false))
  }, [open, slug, varA, varB])

  if (!open) return null

  async function handleSaveCritique() {
    if (!critique.trim()) return
    setSavingLog(true)
    try {
      const saved = await studioApi.createEvalLog(slug, {
        variant_a: varA,
        variant_b: varB,
        critique: critique.trim(),
      })
      setLogs((prev) => [saved, ...prev])
      setCritique('')
    } finally {
      setSavingLog(false)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div className="flex max-h-[88vh] w-full max-w-4xl flex-col rounded-lg border border-hairline bg-console shadow-2xl">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-hairline px-5 py-3">
          <div>
            <h2 className="text-base font-semibold text-ink">双版本对标分析与导演复盘</h2>
            <p className="text-xs text-muted">对比 Frontier 标杆版与本机 Qwen4 版节奏指标，记录评语反哺 Skill</p>
          </div>
          <button type="button" onClick={onClose} className="text-muted hover:text-ink">
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Version pickers */}
        <div className="flex flex-wrap items-center gap-3 border-b border-hairline bg-canvas px-5 py-2.5 text-xs">
          <div className="flex items-center gap-2">
            <span className="text-muted">基准版本 A</span>
            <select
              value={varA}
              onChange={(e) => setVarA(e.target.value)}
              className="rounded border border-hairline bg-console px-2.5 py-1 text-ink"
            >
              {variants.map((v) => (
                <option key={v} value={v}>
                  {v}
                </option>
              ))}
            </select>
          </div>
          <span className="text-muted">vs</span>
          <div className="flex items-center gap-2">
            <span className="text-muted">对比版本 B</span>
            <select
              value={varB}
              onChange={(e) => setVarB(e.target.value)}
              className="rounded border border-hairline bg-console px-2.5 py-1 text-ink"
            >
              {variants.map((v) => (
                <option key={v} value={v}>
                  {v}
                </option>
              ))}
            </select>
          </div>
        </div>

        {/* Body */}
        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-5 text-xs">
          {loading && <p className="text-muted">正在计算指标与镜头差异...</p>}

          {diff && !loading && (
            <>
              {/* Metrics comparison */}
              <div className="overflow-hidden rounded border border-hairline bg-canvas">
                <table className="w-full text-left">
                  <thead className="border-b border-hairline bg-elevated text-[11px] text-muted">
                    <tr>
                      <th className="px-3 py-2">核心节奏指标</th>
                      <th className="px-3 py-2 text-right">{diff.variant_a}</th>
                      <th className="px-3 py-2 text-right">{diff.variant_b}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-hairline">
                    <tr>
                      <td className="px-3 py-2 text-muted">镜头总数</td>
                      <td className="mono-num px-3 py-2 text-right text-ink">{diff.metrics_a.shot_count}</td>
                      <td className="mono-num px-3 py-2 text-right text-ink">{diff.metrics_b.shot_count}</td>
                    </tr>
                    <tr>
                      <td className="px-3 py-2 text-muted">全曲平均镜长</td>
                      <td className="mono-num px-3 py-2 text-right text-ink">{diff.metrics_a.avg_shot_duration_s}s</td>
                      <td className="mono-num px-3 py-2 text-right text-ink">{diff.metrics_b.avg_shot_duration_s}s</td>
                    </tr>
                    <tr>
                      <td className="px-3 py-2 text-muted">副歌平均镜长</td>
                      <td className="mono-num px-3 py-2 text-right text-ink">
                        {diff.metrics_a.chorus_avg_duration_s !== null ? `${diff.metrics_a.chorus_avg_duration_s}s` : '-'}
                      </td>
                      <td className="mono-num px-3 py-2 text-right text-ink">
                        {diff.metrics_b.chorus_avg_duration_s !== null ? `${diff.metrics_b.chorus_avg_duration_s}s` : '-'}
                      </td>
                    </tr>
                    <tr>
                      <td className="px-3 py-2 text-muted">节拍对齐命中率</td>
                      <td className="mono-num px-3 py-2 text-right text-amber-cinema">
                        {(diff.metrics_a.beat_alignment_ratio * 100).toFixed(0)}%
                      </td>
                      <td className="mono-num px-3 py-2 text-right text-amber-cinema">
                        {(diff.metrics_b.beat_alignment_ratio * 100).toFixed(0)}%
                      </td>
                    </tr>
                    <tr>
                      <td className="px-3 py-2 text-muted">FL2V 双帧占比</td>
                      <td className="mono-num px-3 py-2 text-right text-ink">
                        {(diff.metrics_a.fl2v_ratio * 100).toFixed(0)}%
                      </td>
                      <td className="mono-num px-3 py-2 text-right text-ink">
                        {(diff.metrics_b.fl2v_ratio * 100).toFixed(0)}%
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>

              {/* Shot-by-shot diffs */}
              <div>
                <h3 className="mb-2 font-medium text-ink">逐镜对照（前 {diff.shot_diffs.length} 段）</h3>
                <div className="max-h-56 space-y-2 overflow-y-auto pr-1">
                  {diff.shot_diffs.map((item, idx) => (
                    <div key={idx} className="rounded border border-hairline bg-canvas p-2.5">
                      <div className="mb-1 flex items-center justify-between text-[11px]">
                        <span className="mono-num text-amber-cinema">{item.time_range}</span>
                        <span className="text-muted">{item.differences.join(' · ')}</span>
                      </div>
                      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                        <div className="rounded bg-console p-2 text-ink/90">
                          <span className="text-[10px] text-muted">[{diff.variant_a}] </span>
                          {item.shot_a_summary}
                        </div>
                        <div className="rounded bg-console p-2 text-ink/90">
                          <span className="text-[10px] text-muted">[{diff.variant_b}] </span>
                          {item.shot_b_summary}
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </>
          )}

          {/* Director Critique Log */}
          <div className="rounded border border-hairline bg-canvas p-3">
            <h3 className="mb-2 font-medium text-ink">记录导演评语（写入 eval/diff_log.jsonl 供教练迭代 Skill）</h3>
            <div className="flex gap-2">
              <textarea
                rows={2}
                placeholder="例如：千问副歌切镜还是偏长（3.5s），且第4镜写了抽象心理描写，需加强副歌踩点与具体光影词..."
                value={critique}
                onChange={(e) => setCritique(e.target.value)}
                className="flex-1 rounded border border-hairline bg-console px-2.5 py-1.5 text-ink focus:border-amber-cinema focus:outline-none"
              />
              <button
                type="button"
                disabled={savingLog || !critique.trim()}
                onClick={handleSaveCritique}
                className="flex items-center gap-1 rounded bg-amber-cinema px-3 font-semibold text-canvas hover:brightness-110 disabled:opacity-45"
              >
                <MessageSquarePlus className="h-3.5 w-3.5" />
                记入日志
              </button>
            </div>
            {logs.length > 0 && (
              <div className="mt-3 max-h-28 space-y-1.5 overflow-y-auto border-t border-hairline pt-2">
                {logs.map((entry, idx) => (
                  <div key={idx} className="text-[11px] text-muted">
                    <span className="mono-num text-amber-cinema">{entry.timestamp.slice(0, 19).replace('T', ' ')}</span>{' '}
                    [{entry.variant_a}
                    {entry.variant_b ? ` vs ${entry.variant_b}` : ''}]：{entry.critique}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
