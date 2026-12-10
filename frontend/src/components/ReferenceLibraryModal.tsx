import { useEffect, useMemo, useState } from 'react'
import {
  Check,
  CheckCircle2,
  ClipboardCopy,
  Database,
  Download,
  FolderPlus,
  Loader2,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  Trash2,
  Undo2,
  X,
  XCircle,
} from 'lucide-react'
import { studioApi } from '../api/client'
import { ProjectAssetPanel } from './ProjectAssetPanel'
import type {
  GalleryStatusResponse,
  MissingRefWishlistResponse,
  ReferencePlanItem,
  ReferencePlanResponse,
  ReferencePlanStatus,
  RefRole,
  ResolvedShot,
  StoryboardResponse,
} from '../types/studio'

interface ReferenceLibraryModalProps {
  open: boolean
  slug: string
  shots: ResolvedShot[]
  initialShotId?: string | null
  onClose: () => void
  onStoryboardSynced: (sb: StoryboardResponse) => void
  onSelectShot?: (shotId: string) => void
}

type ViewTab = 'assets' | 'review' | 'wishlist'
type StatusFilter = 'all' | ReferencePlanStatus

const STATUS_META: Record<ReferencePlanStatus, { label: string; className: string }> = {
  pending: {
    label: '待导演确认',
    className: 'border-amber-cinema/50 bg-amber-cinema/15 text-amber-cinema',
  },
  adopted: {
    label: '已采纳',
    className: 'border-emerald-500/50 bg-emerald-500/20 text-emerald-300',
  },
  rejected: {
    label: '未被采纳',
    className: 'border-rose-500/50 bg-rose-500/15 text-rose-300',
  },
  no_match: {
    label: '库内无匹配',
    className: 'border-slate-500/40 bg-slate-500/15 text-slate-300',
  },
}

const ROLE_LABELS: Record<RefRole, string> = {
  subject: '主体物体',
  scene: '场景环境',
  style: '色调风格',
  composition: '构图视角',
  character: '人物角色',
}

function normalizeLabel(text: string): string {
  return (text || '').replace(/[\s\-_·:：/]+/g, '').toLowerCase()
}

export function ReferenceLibraryModal({
  open,
  slug,
  shots,
  initialShotId = null,
  onClose,
  onStoryboardSynced,
  onSelectShot,
}: ReferenceLibraryModalProps) {
  const [tab, setTab] = useState<ViewTab>('review')
  const [galleryStatus, setGalleryStatus] = useState<GalleryStatusResponse | null>(null)
  const [planData, setPlanData] = useState<ReferencePlanResponse | null>(null)
  const [wishlist, setWishlist] = useState<MissingRefWishlistResponse | null>(null)

  const [filter, setFilter] = useState<StatusFilter>('all')
  const [selectedItemId, setSelectedItemId] = useState<string | null>(null)
  const [threshold, setThreshold] = useState(0.46)

  const [queryDraft, setQueryDraft] = useState('')
  const [branchDraft, setBranchDraft] = useState('')
  const [rejectNoteDraft, setRejectNoteDraft] = useState('')
  const [outDirDraft, setOutDirDraft] = useState('')
  const [searchesDraft, setSearchesDraft] = useState('')
  const [keepDraft, setKeepDraft] = useState('')

  const [dedupeWishlist, setDedupeWishlist] = useState(true)
  const [includePendingWishlist, setIncludePendingWishlist] = useState(false)
  const [exportResult, setExportResult] = useState<{ json_path: string; md_path: string } | null>(
    null,
  )
  const [copiedMd, setCopiedMd] = useState(false)

  const [manualOpen, setManualOpen] = useState(false)
  const [manualShotId, setManualShotId] = useState('')
  const [manualLabel, setManualLabel] = useState('')
  const [manualQuery, setManualQuery] = useState('')
  const [manualOutDir, setManualOutDir] = useState('01-装备')

  const [loading, setLoading] = useState(false)
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const items = planData?.plan?.items ?? []
  const stats = planData?.stats ?? {
    total: 0,
    pending: 0,
    adopted: 0,
    rejected: 0,
    no_match: 0,
    missing_count: 0,
  }

  useEffect(() => {
    if (!open || !slug) return
    let cancelled = false
    setLoading(true)
    setError(null)
    setExportResult(null)

    Promise.all([studioApi.getGalleryStatus(), studioApi.getReferencePlan(slug)])
      .then(([gStat, planRes]) => {
        if (cancelled) return
        setGalleryStatus(gStat)
        setPlanData(planRes)
        if (planRes.plan?.match_threshold) {
          setThreshold(planRes.plan.match_threshold)
        }
        const list = planRes.plan?.items ?? []
        if (list.length > 0) {
          const fromInitialShot = initialShotId
            ? list.find((it) => it.shot_id === initialShotId)
            : null
          const firstPending = list.find((it) => it.status === 'pending')
          setSelectedItemId((fromInitialShot || firstPending || list[0]).id)
        } else {
          setSelectedItemId(null)
        }
        if (shots.length > 0) {
          setManualShotId(initialShotId || shots[0].id)
        }
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : String(err))
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })

    return () => {
      cancelled = true
    }
  }, [open, slug, initialShotId, shots])

  const filteredItems = useMemo(() => {
    if (filter === 'all') return items
    return items.filter((it) => it.status === filter)
  }, [items, filter])

  const activeItem: ReferencePlanItem | null = useMemo(() => {
    if (!items.length) return null
    return (
      filteredItems.find((it) => it.id === selectedItemId) ??
      items.find((it) => it.id === selectedItemId) ??
      filteredItems[0] ??
      items[0] ??
      null
    )
  }, [items, filteredItems, selectedItemId])

  useEffect(() => {
    if (!activeItem) return
    setQueryDraft(activeItem.query_zh)
    setBranchDraft(activeItem.suggested_branch)
    setRejectNoteDraft(activeItem.reject_note)
    setOutDirDraft(activeItem.suggested_out_dir)
    setSearchesDraft((activeItem.search_keywords || []).join(', '))
    setKeepDraft((activeItem.keep_keywords || []).join(', '))
  }, [activeItem?.id, activeItem?.query_zh, activeItem?.suggested_branch, activeItem?.reject_note])

  useEffect(() => {
    if (!open || !slug || tab !== 'wishlist') return
    studioApi
      .getMissingReferenceWishlist(slug, {
        dedupe: dedupeWishlist,
        includePending: includePendingWishlist,
      })
      .then(setWishlist)
      .catch((err) => setError(err instanceof Error ? err.message : String(err)))
  }, [open, slug, tab, dedupeWishlist, includePendingWishlist, planData])

  if (!open) return null

  const activeShot = activeItem ? shots.find((s) => s.id === activeItem.shot_id) ?? null : null
  const sameLabelCount = activeItem
    ? items.filter(
        (it) =>
          it.id !== activeItem.id &&
          it.status !== 'adopted' &&
          normalizeLabel(it.label) === normalizeLabel(activeItem.label),
      ).length
    : 0

  async function handleRecommend(overwrite: boolean, onlyShotId?: string) {
    if (busy) return
    setError(null)
    setBusy(overwrite ? 'recommend_all' : onlyShotId ? 'recommend_shot' : 'recommend_new')
    try {
      const res = await studioApi.recommendReferences(slug, {
        ...(onlyShotId ? { shot_ids: [onlyShotId] } : {}),
        match_threshold: threshold,
        overwrite,
      })
      setPlanData(res)
      const list = res.plan?.items ?? []
      if (list.length > 0) {
        const nextPick =
          (onlyShotId && list.find((it) => it.shot_id === onlyShotId)) ||
          list.find((it) => it.status === 'pending') ||
          list[0]
        setSelectedItemId(nextPick.id)
      }
      setTab('review')
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(null)
    }
  }

  async function handleRematchAll() {
    if (busy) return
    setError(null)
    setBusy('rematch_all')
    try {
      const res = await studioApi.rematchReferences(slug, {
        match_threshold: threshold,
        only_unresolved: true,
      })
      setPlanData(res)
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(null)
    }
  }

  async function handleRematchOne() {
    if (!activeItem || busy) return
    setError(null)
    setBusy('rematch_one')
    try {
      const res = await studioApi.rematchReferences(slug, {
        item_id: activeItem.id,
        query_zh: queryDraft.trim() || activeItem.label,
        branch: branchDraft,
        match_threshold: threshold,
      })
      setPlanData(res)
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(null)
    }
  }

  async function handleAdopt(galleryPath: string, applyToSameLabel = false) {
    if (!activeItem || busy) return
    setError(null)
    setBusy(`adopt:${galleryPath}`)
    try {
      const res = await studioApi.adoptGalleryReference(slug, activeItem.id, {
        gallery_path: galleryPath,
        keyframe_id: activeItem.keyframe_id || undefined,
        auto_upscale: true,
        apply_to_same_label: applyToSameLabel,
      })
      setPlanData({ plan: res.plan, stats: res.stats })
      if (res.storyboard) {
        onStoryboardSynced(res.storyboard)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(null)
    }
  }

  async function handleRejectCurrent() {
    if (!activeItem || busy) return
    setError(null)
    setBusy('reject')
    try {
      const res = await studioApi.updateReferencePlanItem(slug, activeItem.id, {
        status: 'rejected',
        reject_note: rejectNoteDraft.trim() || '候选图构图或主体不匹配，需补充抓取',
        suggested_out_dir: outDirDraft.trim(),
        search_keywords: searchesDraft
          .split(/[,，\n]+/)
          .map((s) => s.trim())
          .filter(Boolean),
        keep_keywords: keepDraft
          .split(/[,，\n]+/)
          .map((s) => s.trim())
          .filter(Boolean),
      })
      setPlanData({ plan: res.plan, stats: res.stats })
      // Auto advance to next pending item for smooth triage workflow
      const nextPending = (res.plan?.items ?? []).find(
        (it) => it.id !== activeItem.id && it.status === 'pending',
      )
      if (nextPending) {
        setSelectedItemId(nextPending.id)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(null)
    }
  }

  async function handleSaveMissingMeta() {
    if (!activeItem || busy) return
    setError(null)
    setBusy('save_meta')
    try {
      const res = await studioApi.updateReferencePlanItem(slug, activeItem.id, {
        reject_note: rejectNoteDraft.trim(),
        suggested_out_dir: outDirDraft.trim(),
        search_keywords: searchesDraft
          .split(/[,，\n]+/)
          .map((s) => s.trim())
          .filter(Boolean),
        keep_keywords: keepDraft
          .split(/[,，\n]+/)
          .map((s) => s.trim())
          .filter(Boolean),
      })
      setPlanData({ plan: res.plan, stats: res.stats })
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(null)
    }
  }

  async function handleUnadopt() {
    if (!activeItem || busy) return
    setError(null)
    setBusy('unadopt')
    try {
      const res = await studioApi.updateReferencePlanItem(slug, activeItem.id, {
        unadopt: true,
      })
      setPlanData({ plan: res.plan, stats: res.stats })
      if (res.storyboard) {
        onStoryboardSynced(res.storyboard)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(null)
    }
  }

  async function handleDeleteItem(itemId: string) {
    if (busy) return
    setError(null)
    setBusy(`del:${itemId}`)
    try {
      const res = await studioApi.deleteReferencePlanItem(slug, itemId)
      setPlanData(res)
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(null)
    }
  }

  async function handleAddManual() {
    if (!manualShotId || !manualLabel.trim() || busy) return
    setError(null)
    setBusy('add_manual')
    try {
      const res = await studioApi.addReferencePlanItem(slug, {
        shot_id: manualShotId,
        label: manualLabel.trim(),
        query_zh: manualQuery.trim() || manualLabel.trim(),
        suggested_out_dir: manualOutDir.trim() || '01-装备',
      })
      setPlanData(res)
      const added = (res.plan?.items ?? []).find(
        (it) => it.shot_id === manualShotId && it.label === manualLabel.trim(),
      )
      if (added) setSelectedItemId(added.id)
      setManualLabel('')
      setManualQuery('')
      setManualOpen(false)
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(null)
    }
  }

  async function handleExportToGallery() {
    if (busy) return
    setError(null)
    setBusy('export_gal')
    try {
      const res = await studioApi.exportWishlistToGallery(slug, {
        dedupe: dedupeWishlist,
        include_pending: includePendingWishlist,
      })
      setWishlist(res.wishlist)
      setExportResult({ json_path: res.json_path, md_path: res.md_path })
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(null)
    }
  }

  function handleDownloadJson() {
    if (!wishlist) return
    const blob = new Blob([JSON.stringify(wishlist, null, 2) + '\n'], {
      type: 'application/json',
    })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `${slug}_ref_wishlist.json`
    a.click()
    URL.revokeObjectURL(url)
  }

  async function handleCopyMarkdown() {
    try {
      const md = await studioApi.getMissingReferenceWishlistMarkdown(slug, {
        dedupe: dedupeWishlist,
        includePending: includePendingWishlist,
      })
      await navigator.clipboard.writeText(md)
      setCopiedMd(true)
      window.setTimeout(() => setCopiedMd(false), 1800)
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div className="flex h-[88vh] w-full max-w-6xl flex-col overflow-hidden rounded-lg border border-hairline bg-console shadow-2xl">
        {/* Top Bar */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-hairline px-5 py-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded bg-blue-500/15 text-blue-300">
              <Database className="h-4 w-4" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h2 className="text-sm font-semibold text-ink">
                  {tab === 'assets' ? '项目参考图中心 · 全项目共享资产' : '参考图智能推荐 · 本地向量图库匹配与缺失导出'}
                </h2>
                {tab !== 'assets' && (galleryStatus?.available ? (
                  <span className="mono-num rounded border border-emerald-500/40 bg-emerald-500/15 px-1.5 py-0.5 text-[10px] text-emerald-300">
                    图库已连接 · {galleryStatus.total_images} 张
                  </span>
                ) : (
                  <span className="rounded border border-rose-500/40 bg-rose-500/15 px-1.5 py-0.5 text-[10px] text-rose-300">
                    本地图库未就绪
                  </span>
                ))}
              </div>
              <p className="text-[11px] text-muted">
                {tab === 'assets'
                  ? '统一维护主角、物品与场景参考图，生成提示词和关键帧图片时自动按相关性引用'
                  : '千问分析全片分镜 → CN-CLIP 检索图库素材 → 导演确认采纳或标为缺失 → 一键导出下载清单'}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {tab !== 'assets' && (
            <button
              type="button"
              disabled={busy !== null || shots.length === 0}
              onClick={() => handleRecommend(items.length === 0)}
              className="flex items-center gap-1 rounded bg-amber-cinema px-3 py-1.5 text-xs font-semibold text-canvas hover:brightness-110 disabled:opacity-45"
            >
              {busy === 'recommend_all' || busy === 'recommend_new' ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Sparkles className="h-3.5 w-3.5" />
              )}
              {items.length > 0 ? '千问重推全片（保留已采纳）' : '千问推荐全片参考图'}
            </button>
            )}

            {tab !== 'assets' && items.length > 0 && (
              <button
                type="button"
                disabled={busy !== null || !galleryStatus?.available}
                onClick={handleRematchAll}
                title="不重跑千问，直接用最新图库向量索引重查未采纳项"
                className="flex items-center gap-1 rounded border border-hairline bg-canvas px-2.5 py-1.5 text-xs text-ink hover:border-blue-400/60 disabled:opacity-45"
              >
                {busy === 'rematch_all' ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <RefreshCw className="h-3.5 w-3.5" />
                )}
                重新检索图库
              </button>
            )}

            <button
              type="button"
              onClick={onClose}
              className="rounded p-1.5 text-muted hover:bg-elevated hover:text-ink"
              title="关闭"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* Sub-Toolbar: Tabs + Status Counts + Threshold */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-hairline bg-canvas px-5 py-2 text-xs">
          <div className="flex items-center gap-2">
            <div className="flex items-center rounded border border-hairline bg-console p-0.5">
              <button
                type="button"
                onClick={() => setTab('assets')}
                className={`rounded px-3 py-1 font-medium transition ${
                  tab === 'assets'
                    ? 'bg-blue-500 text-white'
                    : 'text-muted hover:text-ink'
                }`}
              >
                项目共享资产
              </button>
              <button
                type="button"
                onClick={() => setTab('review')}
                className={`rounded px-3 py-1 font-medium transition ${
                  tab === 'review'
                    ? 'bg-amber-cinema text-canvas'
                    : 'text-muted hover:text-ink'
                }`}
              >
                逐镜审核与采纳 ({stats.total})
              </button>
              <button
                type="button"
                onClick={() => setTab('wishlist')}
                className={`flex items-center gap-1.5 rounded px-3 py-1 font-medium transition ${
                  tab === 'wishlist'
                    ? 'bg-rose-500 text-white'
                    : 'text-muted hover:text-ink'
                }`}
              >
                导出缺失需求清单
                <span className="mono-num rounded bg-black/25 px-1.5 py-0 text-[10px]">
                  {stats.missing_count}
                </span>
              </button>
            </div>

            {tab === 'review' && (
              <div className="flex flex-wrap items-center gap-1 text-[11px]">
                {(
                  [
                    { id: 'all', label: `全部 ${stats.total}` },
                    { id: 'pending', label: `待确认 ${stats.pending}` },
                    { id: 'adopted', label: `已采纳 ${stats.adopted}` },
                    { id: 'rejected', label: `未采纳 ${stats.rejected}` },
                    { id: 'no_match', label: `无匹配 ${stats.no_match}` },
                  ] as const
                ).map((chip) => (
                  <button
                    key={chip.id}
                    type="button"
                    onClick={() => setFilter(chip.id)}
                    className={`rounded border px-2 py-0.5 transition ${
                      filter === chip.id
                        ? 'border-amber-cinema/60 bg-amber-cinema/15 text-amber-cinema'
                        : 'border-hairline bg-console text-muted hover:text-ink'
                    }`}
                  >
                    {chip.label}
                  </button>
                ))}
              </div>
            )}
          </div>

          {tab !== 'assets' && (
          <div className="flex items-center gap-3 text-[11px]">
            <label className="flex items-center gap-1.5 text-muted">
              <span>命中阈值</span>
              <input
                type="range"
                min={0.4}
                max={0.56}
                step={0.01}
                value={threshold}
                onChange={(e) => setThreshold(Number(e.target.value))}
                className="w-20 accent-amber-cinema"
              />
              <span className="mono-num font-semibold text-ink">{threshold.toFixed(2)}</span>
            </label>

            <button
              type="button"
              onClick={() => setManualOpen((v) => !v)}
              className="flex items-center gap-1 rounded border border-hairline bg-console px-2 py-1 text-[11px] text-ink hover:border-amber-cinema/60"
            >
              <Plus className="h-3 w-3" />
              手动补缺口
            </button>
          </div>
          )}
        </div>

        {/* Manual requirement bar */}
        {tab !== 'assets' && manualOpen && (
          <div className="flex flex-wrap items-center gap-2 border-b border-hairline bg-elevated/60 px-5 py-2 text-xs">
            <select
              value={manualShotId}
              onChange={(e) => setManualShotId(e.target.value)}
              className="max-w-[200px] rounded border border-hairline bg-canvas px-2 py-1 text-ink"
            >
              {shots.map((s) => (
                <option key={s.id} value={s.id}>
                  #{String(s.index).padStart(2, '0')} {s.visual_desc.slice(0, 16)}
                </option>
              ))}
            </select>
            <input
              type="text"
              value={manualLabel}
              onChange={(e) => setManualLabel(e.target.value)}
              placeholder="需求名称（如：055驱逐舰）"
              className="w-40 rounded border border-hairline bg-canvas px-2.5 py-1 text-ink focus:border-amber-cinema focus:outline-none"
            />
            <input
              type="text"
              value={manualQuery}
              onChange={(e) => setManualQuery(e.target.value)}
              placeholder="向量检索词（留空则用名称）"
              className="min-w-[180px] flex-1 rounded border border-hairline bg-canvas px-2.5 py-1 text-ink focus:border-amber-cinema focus:outline-none"
            />
            <input
              type="text"
              value={manualOutDir}
              onChange={(e) => setManualOutDir(e.target.value)}
              placeholder="入库目录（如 01-装备/海军）"
              className="w-44 rounded border border-hairline bg-canvas px-2.5 py-1 text-ink focus:border-amber-cinema focus:outline-none"
            />
            <button
              type="button"
              disabled={busy !== null || !manualLabel.trim()}
              onClick={handleAddManual}
              className="rounded bg-amber-cinema px-3 py-1 font-semibold text-canvas hover:brightness-110 disabled:opacity-45"
            >
              添加并检索
            </button>
          </div>
        )}

        {error && tab !== 'assets' && (
          <div className="flex items-center justify-between border-b border-rose-500/40 bg-rose-950/60 px-5 py-2 text-xs text-rose-200">
            <span>{error}</span>
            <button type="button" onClick={() => setError(null)} className="underline">
              关闭
            </button>
          </div>
        )}

        {/* Main Body */}
        {tab === 'assets' ? (
          <ProjectAssetPanel slug={slug} />
        ) : loading ? (
          <div className="flex flex-1 items-center justify-center gap-2 text-xs text-muted">
            <Loader2 className="h-5 w-5 animate-spin text-amber-cinema" />
            正在读取向量图库与参考图计划...
          </div>
        ) : tab === 'review' ? (
          items.length === 0 ? (
            <div className="flex flex-1 flex-col items-center justify-center gap-3 p-8 text-center text-xs">
              <Sparkles className="h-8 w-8 text-amber-cinema" />
              <div className="text-sm font-semibold text-ink">
                尚未为此分镜版本生成参考图推荐清单
              </div>
              <p className="max-w-lg leading-relaxed text-muted">
                点击右上角「千问推荐全片参考图」后，千问会先读取你现有图库的目录结构与所有分镜描写，生成需求清单并自动用 CN-CLIP 向量检索匹配已有素材；找不到的部分可在「导出缺失需求清单」直接导出给采集 Agent 下载。
              </p>
              <button
                type="button"
                disabled={busy !== null || shots.length === 0}
                onClick={() => handleRecommend(true)}
                className="flex items-center gap-1.5 rounded bg-amber-cinema px-4 py-2 text-xs font-semibold text-canvas hover:brightness-110 disabled:opacity-45"
              >
                {busy === 'recommend_all' ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Sparkles className="h-3.5 w-3.5" />
                )}
                立即用千问推荐并匹配向量图库
              </button>
            </div>
          ) : (
            <div className="grid min-h-0 flex-1 grid-cols-1 lg:grid-cols-12">
              {/* Left List: All Recommended Slots */}
              <div className="min-h-0 space-y-1.5 overflow-y-auto border-b border-hairline bg-canvas p-3 lg:col-span-5 lg:border-b-0 lg:border-r">
                {filteredItems.map((it) => {
                  const selected = activeItem?.id === it.id
                  const meta = STATUS_META[it.status]
                  const thumbUrl =
                    (it.adopted_gallery_path &&
                      it.candidates.find((c) => c.path === it.adopted_gallery_path)?.preview_url) ||
                    it.candidates[0]?.preview_url ||
                    ''
                  return (
                    <button
                      key={it.id}
                      type="button"
                      onClick={() => {
                        setSelectedItemId(it.id)
                        onSelectShot?.(it.shot_id)
                      }}
                      className={`flex w-full items-center gap-2.5 rounded border p-2 text-left text-xs transition ${
                        selected
                          ? 'border-amber-cinema bg-elevated ring-1 ring-amber-cinema/40'
                          : 'border-hairline bg-console hover:border-slate-600'
                      }`}
                    >
                      <div className="relative h-11 w-16 shrink-0 overflow-hidden rounded border border-hairline bg-black/50">
                        {thumbUrl ? (
                          <img
                            src={thumbUrl}
                            alt={it.label}
                            className="h-full w-full object-cover"
                          />
                        ) : (
                          <div className="flex h-full w-full items-center justify-center text-[10px] text-muted">
                            无图
                          </div>
                        )}
                        {it.best_score > 0 && (
                          <span className="mono-num absolute bottom-0.5 right-0.5 rounded bg-black/80 px-1 text-[9px] text-ink">
                            {it.best_score.toFixed(2)}
                          </span>
                        )}
                      </div>

                      <div className="min-w-0 flex-1 space-y-0.5">
                        <div className="flex items-center justify-between gap-1.5">
                          <div className="flex items-center gap-1.5 truncate">
                            <span className="mono-num font-semibold text-amber-cinema">
                              #{String(it.shot_index).padStart(2, '0')}
                            </span>
                            <span className="truncate font-semibold text-ink">{it.label}</span>
                            <span className="rounded bg-canvas px-1 py-0 text-[9px] text-muted">
                              {ROLE_LABELS[it.role] || it.role}
                            </span>
                          </div>
                          <span
                            className={`shrink-0 rounded border px-1.5 py-0 text-[10px] ${meta.className}`}
                          >
                            {meta.label}
                          </span>
                        </div>
                        <p className="truncate text-[11px] text-muted">{it.query_zh}</p>
                      </div>
                    </button>
                  )
                })}
              </div>

              {/* Right Stage: Review Candidates / Reject / Edit Wishlist Meta */}
              <div className="flex min-h-0 flex-col overflow-y-auto bg-console p-4 text-xs lg:col-span-7">
                {activeItem ? (
                  <div className="space-y-3">
                    {/* Item Context Header */}
                    <div className="space-y-1.5 rounded border border-hairline bg-canvas p-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span className="mono-num font-semibold text-amber-cinema">
                            第 {activeItem.shot_index} 镜
                          </span>
                          <span className="text-sm font-semibold text-ink">{activeItem.label}</span>
                          <span
                            className={`rounded border px-1.5 py-0.5 text-[10px] ${
                              STATUS_META[activeItem.status].className
                            }`}
                          >
                            {STATUS_META[activeItem.status].label}
                          </span>
                        </div>

                        <div className="flex items-center gap-1.5">
                          {activeItem.status === 'adopted' && (
                            <button
                              type="button"
                              disabled={busy !== null}
                              onClick={handleUnadopt}
                              className="flex items-center gap-1 rounded border border-hairline bg-console px-2 py-1 text-[11px] text-muted hover:text-ink disabled:opacity-45"
                            >
                              <Undo2 className="h-3 w-3" />
                              撤销采纳
                            </button>
                          )}
                          <button
                            type="button"
                            disabled={busy !== null}
                            onClick={() => handleDeleteItem(activeItem.id)}
                            title="从推荐清单删除"
                            className="rounded border border-hairline bg-console p-1 text-muted hover:border-rose-400/50 hover:text-rose-300 disabled:opacity-45"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </div>

                      {activeShot && (
                        <p className="text-[11px] leading-relaxed text-ink/90">
                          分镜：{activeShot.visual_desc}
                        </p>
                      )}
                      {activeItem.reason && (
                        <p className="text-[11px] text-muted">推荐原因：{activeItem.reason}</p>
                      )}
                    </div>

                    {/* Interactive Vector Re-Search Bar */}
                    <div className="flex flex-wrap items-center gap-1.5 rounded border border-hairline bg-canvas p-2.5">
                      <select
                        value={branchDraft}
                        onChange={(e) => setBranchDraft(e.target.value)}
                        className="rounded border border-hairline bg-console px-2 py-1.5 text-[11px] text-ink"
                      >
                        <option value="">全库分类</option>
                        {(galleryStatus?.branches ?? []).map((b) => (
                          <option key={b} value={b}>
                            {b}
                          </option>
                        ))}
                      </select>
                      <input
                        type="text"
                        value={queryDraft}
                        onChange={(e) => setQueryDraft(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') {
                            e.preventDefault()
                            handleRematchOne()
                          }
                        }}
                        placeholder="调整中文向量检索词..."
                        className="min-w-0 flex-1 rounded border border-hairline bg-console px-2.5 py-1.5 text-ink focus:border-blue-400 focus:outline-none"
                      />
                      <button
                        type="button"
                        disabled={busy !== null || !galleryStatus?.available}
                        onClick={handleRematchOne}
                        className="flex items-center gap-1 rounded bg-blue-500 px-3 py-1.5 text-[11px] font-semibold text-white hover:brightness-110 disabled:opacity-45"
                      >
                        {busy === 'rematch_one' ? (
                          <Loader2 className="h-3 w-3 animate-spin" />
                        ) : (
                          <Search className="h-3 w-3" />
                        )}
                        重搜图库
                      </button>
                    </div>

                    {/* Vector Hit Candidates */}
                    <div className="space-y-2">
                      <div className="flex items-center justify-between">
                        <span className="font-medium text-ink">
                          图库向量候选（最高匹配度 {activeItem.best_score.toFixed(3)} · 阈值{' '}
                          {threshold.toFixed(2)}）
                        </span>
                        {sameLabelCount > 0 && activeItem.status !== 'adopted' && (
                          <span className="text-[10px] text-amber-cinema">
                            全片另有 {sameLabelCount} 处同主体「{activeItem.label}」，支持一键同步采纳
                          </span>
                        )}
                      </div>

                      {activeItem.candidates.length > 0 ? (
                        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                          {activeItem.candidates.map((cand) => {
                            const isAdoptedCand =
                              activeItem.status === 'adopted' &&
                              activeItem.adopted_gallery_path === cand.path
                            const meetsThreshold = cand.score >= threshold
                            return (
                              <div
                                key={cand.path}
                                className={`flex flex-col overflow-hidden rounded border transition ${
                                  isAdoptedCand
                                    ? 'border-emerald-400 bg-emerald-500/10 ring-1 ring-emerald-400/50'
                                    : meetsThreshold
                                      ? 'border-hairline bg-canvas'
                                      : 'border-hairline/60 bg-canvas/60 opacity-85'
                                }`}
                              >
                                <div className="relative aspect-video bg-black/60">
                                  <img
                                    src={cand.preview_url}
                                    alt={cand.name || cand.path}
                                    className="h-full w-full object-cover"
                                  />
                                  <span
                                    className={`mono-num absolute left-1.5 top-1.5 rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                                      meetsThreshold
                                        ? 'bg-emerald-600/90 text-white'
                                        : 'bg-black/80 text-muted'
                                    }`}
                                  >
                                    匹配 {cand.score.toFixed(3)}
                                  </span>
                                  {cand.width > 0 && cand.height > 0 && (
                                    <span className="mono-num absolute right-1.5 top-1.5 rounded bg-black/75 px-1.5 py-0.5 text-[10px] text-ink">
                                      {cand.width}×{cand.height}
                                    </span>
                                  )}
                                  {isAdoptedCand && (
                                    <span className="absolute bottom-1.5 right-1.5 flex items-center gap-1 rounded bg-emerald-500 px-2 py-0.5 text-[10px] font-bold text-canvas">
                                      <CheckCircle2 className="h-3 w-3" />
                                      已采纳绑定
                                    </span>
                                  )}
                                </div>

                                <div className="space-y-1.5 p-2">
                                  <div className="truncate text-[10px] text-muted" title={cand.path}>
                                    {[cand.top, cand.branch, cand.topic].filter(Boolean).join(' / ')}{' '}
                                    · {cand.name}
                                  </div>
                                  <div className="flex flex-wrap gap-1.5">
                                    <button
                                      type="button"
                                      disabled={busy !== null || isAdoptedCand}
                                      onClick={() => handleAdopt(cand.path, false)}
                                      className="flex flex-1 items-center justify-center gap-1 rounded bg-emerald-500 py-1 text-[11px] font-semibold text-canvas hover:brightness-110 disabled:opacity-45"
                                    >
                                      <Check className="h-3 w-3" />
                                      {isAdoptedCand ? '已作为参考图' : '确认采纳为参考图'}
                                    </button>
                                    {sameLabelCount > 0 && !isAdoptedCand && (
                                      <button
                                        type="button"
                                        disabled={busy !== null}
                                        onClick={() => handleAdopt(cand.path, true)}
                                        className="rounded border border-amber-cinema/50 bg-amber-cinema/15 px-2 py-1 text-[10px] font-medium text-amber-cinema hover:bg-amber-cinema/25 disabled:opacity-45"
                                      >
                                        同步采纳 {sameLabelCount + 1} 镜
                                      </button>
                                    )}
                                  </div>
                                </div>
                              </div>
                            )
                          })}
                        </div>
                      ) : (
                        <div className="rounded border border-dashed border-hairline bg-canvas p-5 text-center text-muted">
                          当前检索词未命中图库照片，可修改上方中文检索词重搜，或直接保留为缺失并在清单中导出下载。
                        </div>
                      )}
                    </div>

                    {/* Reject / Wishlist Metadata Controls */}
                    {activeItem.status !== 'adopted' && (
                      <div className="space-y-2 rounded border border-rose-500/30 bg-rose-950/15 p-3">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-medium text-rose-200">
                            候选不满意或缺失时 · 补充下载要求（会写入缺失导出清单）
                          </span>
                          <button
                            type="button"
                            disabled={busy !== null}
                            onClick={handleRejectCurrent}
                            className="flex items-center gap-1 rounded border border-rose-500/50 bg-rose-500/20 px-2.5 py-1 text-[11px] font-semibold text-rose-200 hover:bg-rose-500/30 disabled:opacity-45"
                          >
                            <XCircle className="h-3.5 w-3.5" />
                            候选都不合适，标为缺失
                          </button>
                        </div>

                        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                          <div>
                            <label className="mb-0.5 block text-[10px] text-muted">
                              建议入库目录 (`out`)
                            </label>
                            <input
                              type="text"
                              value={outDirDraft}
                              onChange={(e) => setOutDirDraft(e.target.value)}
                              className="w-full rounded border border-hairline bg-canvas px-2 py-1 text-[11px] text-ink"
                            />
                          </div>
                          <div>
                            <label className="mb-0.5 block text-[10px] text-muted">
                              导演拒绝原因 / 下载指示
                            </label>
                            <input
                              type="text"
                              value={rejectNoteDraft}
                              onChange={(e) => setRejectNoteDraft(e.target.value)}
                              placeholder="例如：图太老旧，需要现役新涂装仰拍近景..."
                              className="w-full rounded border border-hairline bg-canvas px-2 py-1 text-[11px] text-ink"
                            />
                          </div>
                          <div>
                            <label className="mb-0.5 block text-[10px] text-muted">
                              批量下载搜索词（逗号分隔）
                            </label>
                            <input
                              type="text"
                              value={searchesDraft}
                              onChange={(e) => setSearchesDraft(e.target.value)}
                              className="w-full rounded border border-hairline bg-canvas px-2 py-1 text-[11px] text-ink"
                            />
                          </div>
                          <div>
                            <label className="mb-0.5 block text-[10px] text-muted">
                              文件名过滤保留词 (`keep`，逗号分隔)
                            </label>
                            <input
                              type="text"
                              value={keepDraft}
                              onChange={(e) => setKeepDraft(e.target.value)}
                              className="w-full rounded border border-hairline bg-canvas px-2 py-1 text-[11px] text-ink"
                            />
                          </div>
                        </div>

                        <div className="flex justify-end">
                          <button
                            type="button"
                            disabled={busy !== null}
                            onClick={handleSaveMissingMeta}
                            className="rounded border border-hairline bg-canvas px-2.5 py-1 text-[10px] text-muted hover:text-ink disabled:opacity-45"
                          >
                            仅保存下载备注
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                ) : (
                  <div className="flex h-full items-center justify-center text-muted">
                    请从左侧选择一条参考图需求进行审核。
                  </div>
                )}
              </div>
            </div>
          )
        ) : (
          /* Wishlist Export Tab */
          <div className="flex min-h-0 flex-1 flex-col overflow-hidden bg-console p-5 text-xs">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded border border-hairline bg-canvas p-3">
              <div className="flex flex-wrap items-center gap-4">
                <label className="flex cursor-pointer items-center gap-1.5 text-ink">
                  <input
                    type="checkbox"
                    checked={dedupeWishlist}
                    onChange={(e) => setDedupeWishlist(e.target.checked)}
                    className="accent-amber-cinema"
                  />
                  合并同名主体与相同入库目录（防重复下载）
                </label>
                <label className="flex cursor-pointer items-center gap-1.5 text-muted">
                  <input
                    type="checkbox"
                    checked={includePendingWishlist}
                    onChange={(e) => setIncludePendingWishlist(e.target.checked)}
                    className="accent-amber-cinema"
                  />
                  同时包含尚未确认的待审项
                </label>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  disabled={busy !== null || !galleryStatus?.available}
                  onClick={handleExportToGallery}
                  className="flex items-center gap-1.5 rounded bg-emerald-500 px-3 py-1.5 font-semibold text-canvas hover:brightness-110 disabled:opacity-45"
                >
                  {busy === 'export_gal' ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <FolderPlus className="h-3.5 w-3.5" />
                  )}
                  写入图库素材/requests/
                </button>
                <button
                  type="button"
                  disabled={!wishlist}
                  onClick={handleDownloadJson}
                  className="flex items-center gap-1 rounded border border-hairline bg-console px-3 py-1.5 text-ink hover:border-amber-cinema/60 disabled:opacity-45"
                >
                  <Download className="h-3.5 w-3.5" />
                  下载 JSON
                </button>
                <button
                  type="button"
                  onClick={handleCopyMarkdown}
                  className="flex items-center gap-1 rounded border border-hairline bg-console px-3 py-1.5 text-ink hover:border-amber-cinema/60"
                >
                  <ClipboardCopy className="h-3.5 w-3.5" />
                  {copiedMd ? '已复制 Markdown' : '复制 Markdown'}
                </button>
              </div>
            </div>

            {exportResult && (
              <div className="mb-3 rounded border border-emerald-500/40 bg-emerald-500/10 px-3 py-2 text-[11px] text-emerald-200">
                <div>已导出至你的图库目录，可直接让采集 Agent 读取执行批量下载：</div>
                <div className="mono-num mt-1 text-emerald-300">
                  JSON: {exportResult.json_path}
                </div>
                <div className="mono-num text-emerald-300">MD: {exportResult.md_path}</div>
              </div>
            )}

            <div className="min-h-0 flex-1 space-y-2 overflow-y-auto pr-1">
              {!wishlist || wishlist.download_tasks.length === 0 ? (
                <div className="flex h-48 flex-col items-center justify-center rounded border border-dashed border-hairline bg-canvas p-6 text-center text-muted">
                  <CheckCircle2 className="mb-2 h-6 w-6 text-emerald-400" />
                  当前没有待下载的缺失参考图（无匹配 0 · 未采纳 0）。
                </div>
              ) : (
                wishlist.download_tasks.map((task, idx) => (
                  <div
                    key={task.id}
                    className="space-y-1 rounded border border-hairline bg-canvas p-3"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="mono-num font-semibold text-amber-cinema">
                          #{idx + 1}
                        </span>
                        <span className="font-semibold text-ink">{task.label}</span>
                        <span className="mono-num rounded bg-console px-1.5 py-0.5 text-[10px] text-blue-300">
                          {task.out}
                        </span>
                        {task.status_breakdown.map((st) => (
                          <span
                            key={st}
                            className="rounded border border-rose-500/35 bg-rose-500/10 px-1.5 py-0 text-[10px] text-rose-200"
                          >
                            {STATUS_META[st as ReferencePlanStatus]?.label || st}
                          </span>
                        ))}
                      </div>
                      <span className="mono-num text-[11px] text-muted">
                        关联分镜：{task.shot_indices.map((n) => `#${n}`).join(', ') || '-'}
                      </span>
                    </div>

                    <div className="text-[11px] text-muted">
                      中文检索：<span className="text-ink/90">{task.query_zh}</span> · 搜索词：
                      <span className="mono-num text-ink/90">{task.searches.join(' | ')}</span>
                      {task.keep.length > 0 && (
                        <>
                          {' '}
                          · 过滤词：<span className="mono-num">{task.keep.join(', ')}</span>
                        </>
                      )}
                    </div>
                    {task.director_note && (
                      <div className="text-[11px] text-rose-200">
                        导演说明：{task.director_note}
                      </div>
                    )}
                  </div>
                ))
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
