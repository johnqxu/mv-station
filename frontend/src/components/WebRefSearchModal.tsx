import { useEffect, useRef, useState } from 'react'
import { Database, Globe, Loader2, Search, Trash2, X } from 'lucide-react'
import { studioApi } from '../api/client'
import type {
  GalleryCandidate,
  GalleryStatusResponse,
  KeyframeReferenceItem,
  RefCandidateItem,
} from '../types/studio'
import { normalizeCandidatePreviewUrl } from '../utils/keyframes'

interface WebRefSearchModalProps {
  open: boolean
  shotIndex: number
  keyframeLabel: string
  keyframeId: string
  initialQuery: string
  initialQueryZh?: string
  suggestedQueries: string[]
  candidates: RefCandidateItem[]
  attachedRefs: KeyframeReferenceItem[]
  maxRefs: number
  busyAction: string | null
  toProjectMediaUrl: (path?: string | null) => string | null
  onClose: () => void
  onSearch: (query: string) => Promise<void>
  onSelectCandidate: (cand: RefCandidateItem, label: string) => Promise<void>
  onSelectGalleryCandidate?: (cand: GalleryCandidate, label: string) => Promise<void>
  onRemoveRef: (refId: string) => Promise<void>
}

export function WebRefSearchModal({
  open,
  shotIndex,
  keyframeLabel,
  keyframeId,
  initialQuery,
  initialQueryZh,
  suggestedQueries,
  candidates,
  attachedRefs,
  maxRefs,
  busyAction,
  toProjectMediaUrl,
  onClose,
  onSearch,
  onSelectCandidate,
  onSelectGalleryCandidate,
  onRemoveRef,
}: WebRefSearchModalProps) {
  const [sourceTab, setSourceTab] = useState<'gallery' | 'web'>('gallery')
  const [query, setQuery] = useState(initialQuery)
  const [galleryQuery, setGalleryQuery] = useState(initialQueryZh || initialQuery)
  const [galleryBranch, setGalleryBranch] = useState('')
  const [galleryStatus, setGalleryStatus] = useState<GalleryStatusResponse | null>(null)
  const [galleryHits, setGalleryHits] = useState<GalleryCandidate[]>([])
  const [galleryLoading, setGalleryLoading] = useState(false)
  const [galleryError, setGalleryError] = useState<string | null>(null)

  const autoSearchedKeyRef = useRef<string | null>(null)
  const onSearchRef = useRef(onSearch)
  onSearchRef.current = onSearch

  useEffect(() => {
    setQuery(initialQuery)
    setGalleryQuery(initialQueryZh || initialQuery)
  }, [keyframeId, initialQuery, initialQueryZh, open])

  useEffect(() => {
    if (!open) {
      autoSearchedKeyRef.current = null
      return
    }
    let cancelled = false
    setGalleryError(null)
    studioApi
      .getGalleryStatus()
      .then((stat) => {
        if (cancelled) return
        setGalleryStatus(stat)
        if (!stat.available || !onSelectGalleryCandidate) {
          setSourceTab('web')
        } else {
          setSourceTab('gallery')
          const gq = (initialQueryZh || initialQuery || '').trim()
          if (gq) {
            setGalleryLoading(true)
            studioApi
              .searchGallery({ query: gq, branch: galleryBranch || undefined, limit: 12 })
              .then((res) => {
                if (!cancelled) setGalleryHits(res.results)
              })
              .catch((err) => {
                if (!cancelled) setGalleryError(err instanceof Error ? err.message : String(err))
              })
              .finally(() => {
                if (!cancelled) setGalleryLoading(false)
              })
          }
        }
      })
      .catch(() => {
        if (!cancelled) setSourceTab('web')
      })

    return () => {
      cancelled = true
    }
  }, [open, keyframeId])

  useEffect(() => {
    if (!open || sourceTab !== 'web') return
    const trimmed = initialQuery.trim()
    if (!trimmed || candidates.length > 0) return
    if (autoSearchedKeyRef.current === keyframeId) return
    autoSearchedKeyRef.current = keyframeId
    onSearchRef.current(trimmed).catch(() => undefined)
  }, [open, sourceTab, keyframeId, initialQuery, candidates.length])

  if (!open) return null

  const searching = busyAction === `ref_search:${keyframeId}`
  const downloading =
    busyAction === `ref_web:${keyframeId}` || busyAction === `ref_gal:${keyframeId}`
  const anyBusy = busyAction !== null || galleryLoading

  async function runGallerySearch(qText: string, branchVal = galleryBranch) {
    const cleaned = qText.trim()
    if (!cleaned) return
    setGalleryError(null)
    setGalleryLoading(true)
    try {
      const res = await studioApi.searchGallery({
        query: cleaned,
        branch: branchVal || undefined,
        limit: 12,
      })
      setGalleryHits(res.results)
    } catch (err) {
      setGalleryError(err instanceof Error ? err.message : String(err))
    } finally {
      setGalleryLoading(false)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div className="flex max-h-[84vh] w-full max-w-4xl flex-col overflow-hidden rounded-lg border border-hairline bg-console shadow-2xl">
        {/* Header */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-hairline px-5 py-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-7 w-7 items-center justify-center rounded bg-blue-500/15 text-blue-300">
              {sourceTab === 'gallery' ? <Database className="h-4 w-4" /> : <Globe className="h-4 w-4" />}
            </div>
            <div>
              <h2 className="text-sm font-semibold text-ink">
                第 {shotIndex} 镜 · {keyframeLabel} · 查找参考图
              </h2>
              <p className="text-[11px] text-muted">
                已挂载 {attachedRefs.length}/{maxRefs} 张（点选候选图即追加挂载，低清图自动插值超分）
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            {onSelectGalleryCandidate && (
              <div className="flex items-center rounded border border-hairline bg-canvas p-0.5 text-[11px]">
                <button
                  type="button"
                  disabled={!galleryStatus?.available}
                  onClick={() => setSourceTab('gallery')}
                  className={`flex items-center gap-1 rounded px-2.5 py-1 transition disabled:opacity-40 ${
                    sourceTab === 'gallery'
                      ? 'bg-emerald-500 font-semibold text-canvas'
                      : 'text-muted hover:text-ink'
                  }`}
                >
                  <Database className="h-3 w-3" />
                  本地向量图库
                  {galleryStatus?.available ? ` (${galleryStatus.total_images})` : ''}
                </button>
                <button
                  type="button"
                  onClick={() => setSourceTab('web')}
                  className={`flex items-center gap-1 rounded px-2.5 py-1 transition ${
                    sourceTab === 'web'
                      ? 'bg-blue-500 font-semibold text-white'
                      : 'text-muted hover:text-ink'
                  }`}
                >
                  <Globe className="h-3 w-3" />
                  联网搜索
                </button>
              </div>
            )}

            <button
              type="button"
              disabled={busyAction !== null}
              onClick={onClose}
              title="关闭"
              className="rounded p-1 text-muted hover:bg-elevated hover:text-ink disabled:opacity-45"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* Search bar & attached refs strip */}
        <div className="space-y-2 border-b border-hairline bg-canvas px-5 py-3 text-xs">
          {sourceTab === 'gallery' ? (
            <form
              onSubmit={(e) => {
                e.preventDefault()
                runGallerySearch(galleryQuery, galleryBranch)
              }}
              className="flex flex-wrap items-center gap-2"
            >
              <select
                value={galleryBranch}
                onChange={(e) => {
                  const next = e.target.value
                  setGalleryBranch(next)
                  if (galleryQuery.trim()) runGallerySearch(galleryQuery, next)
                }}
                className="rounded border border-hairline bg-console px-2.5 py-2 text-xs text-ink"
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
                value={galleryQuery}
                onChange={(e) => setGalleryQuery(e.target.value)}
                placeholder="输入中文自然语言描述向量检索（如：055驱逐舰 海上破浪 / 贺兰山雪山军营）..."
                className="min-w-0 flex-1 rounded border border-hairline bg-console px-3 py-2 text-xs text-ink placeholder:text-muted/70 focus:border-emerald-400 focus:outline-none"
              />
              <button
                type="submit"
                disabled={anyBusy || !galleryQuery.trim()}
                className="flex shrink-0 items-center gap-1.5 rounded bg-emerald-500 px-4 py-2 text-xs font-semibold text-canvas transition hover:brightness-110 disabled:opacity-45"
              >
                {galleryLoading ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Search className="h-3.5 w-3.5" />
                )}
                检索图库
              </button>
            </form>
          ) : (
            <form
              onSubmit={async (e) => {
                e.preventDefault()
                const q = query.trim()
                if (!q || anyBusy) return
                await onSearch(q)
              }}
              className="flex items-center gap-2"
            >
              <input
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="输入中英文搜图关键词（如 营房 / misty ocean warship / military port）..."
                className="min-w-0 flex-1 rounded border border-hairline bg-console px-3 py-2 text-xs text-ink placeholder:text-muted/70 focus:border-blue-400 focus:outline-none"
              />
              <button
                type="submit"
                disabled={anyBusy || !query.trim()}
                className="flex shrink-0 items-center gap-1.5 rounded bg-blue-500 px-4 py-2 text-xs font-semibold text-white transition hover:brightness-110 disabled:opacity-45"
              >
                {searching ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Search className="h-3.5 w-3.5" />
                )}
                {searching ? '搜索中...' : '联网搜图'}
              </button>
            </form>
          )}

          {sourceTab === 'web' && suggestedQueries.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-[11px] text-muted">推荐词：</span>
              {suggestedQueries.slice(0, 5).map((sq) => (
                <button
                  key={sq}
                  type="button"
                  disabled={anyBusy}
                  onClick={async () => {
                    setQuery(sq)
                    await onSearch(sq)
                  }}
                  className="rounded-full border border-blue-400/35 bg-blue-500/10 px-2.5 py-0.5 text-[11px] text-blue-300 transition hover:bg-blue-500/20 disabled:opacity-45"
                >
                  {sq}
                </button>
              ))}
            </div>
          )}

          {attachedRefs.length > 0 && (
            <div className="flex flex-wrap items-center gap-2 pt-1">
              <span className="text-[11px] text-muted">当前本帧已挂：</span>
              {attachedRefs.map((ref, idx) => {
                const url = toProjectMediaUrl(ref.path)
                if (!url) return null
                return (
                  <div
                    key={ref.id}
                    className="flex items-center gap-1.5 rounded border border-blue-500/40 bg-console p-1 pr-1.5"
                  >
                    <img
                      src={url}
                      alt={ref.label || `图${idx + 1}`}
                      className="h-7 w-11 rounded object-cover"
                    />
                    <div className="leading-tight">
                      <div className="mono-num text-[10px] font-semibold text-blue-300">
                        图{idx + 1}
                      </div>
                      {ref.label && (
                        <div className="max-w-[72px] truncate text-[10px] text-muted">
                          {ref.label}
                        </div>
                      )}
                    </div>
                    <button
                      type="button"
                      disabled={busyAction !== null}
                      onClick={() => onRemoveRef(ref.id)}
                      title="移除此参考图"
                      className="rounded p-0.5 text-muted hover:bg-rose-500/20 hover:text-rose-300 disabled:opacity-40"
                    >
                      <Trash2 className="h-3 w-3" />
                    </button>
                  </div>
                )
              })}
            </div>
          )}
        </div>

        {/* Status banner */}
        {downloading && (
          <div className="flex items-center gap-2 border-b border-blue-500/30 bg-blue-500/10 px-5 py-2 text-xs text-blue-200">
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
            正在导入参考图并检测分辨率，低于高清阈值将自动插值超分...
          </div>
        )}
        {galleryError && sourceTab === 'gallery' && (
          <div className="border-b border-rose-500/40 bg-rose-950/60 px-5 py-2 text-xs text-rose-200">
            {galleryError}
          </div>
        )}

        {/* Candidate Grid */}
        <div className="min-h-0 flex-1 overflow-y-auto p-5">
          {sourceTab === 'gallery' ? (
            galleryLoading ? (
              <div className="flex h-56 flex-col items-center justify-center gap-2 text-xs text-muted">
                <Loader2 className="h-6 w-6 animate-spin text-emerald-400" />
                正在用 CN-CLIP 向量索引检索本地图库...
              </div>
            ) : galleryHits.length > 0 ? (
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
                {galleryHits.map((cand) => {
                  const fullCapacity = attachedRefs.length >= maxRefs
                  return (
                    <button
                      key={cand.path}
                      type="button"
                      disabled={anyBusy || fullCapacity}
                      onClick={() =>
                        onSelectGalleryCandidate?.(cand, galleryQuery.trim() || cand.topic || cand.name)
                      }
                      title={cand.path}
                      className="group relative aspect-video overflow-hidden rounded border border-hairline bg-black/50 text-left transition hover:border-emerald-400 disabled:opacity-45"
                    >
                      <img
                        src={cand.preview_url}
                        alt={cand.name || cand.path}
                        className="h-full w-full object-cover transition group-hover:scale-105"
                      />
                      <span className="mono-num absolute left-1.5 top-1.5 rounded bg-emerald-600/90 px-1.5 py-0.5 text-[10px] font-semibold text-white">
                        {cand.score.toFixed(3)}
                      </span>
                      <div className="pointer-events-none absolute inset-0 flex items-center justify-center bg-black/45 opacity-0 transition group-hover:opacity-100">
                        <span className="rounded bg-emerald-500 px-2 py-0.5 text-[11px] font-semibold text-canvas">
                          {fullCapacity ? '已达上限' : '+ 采纳挂载此图'}
                        </span>
                      </div>
                      <div className="pointer-events-none absolute inset-x-0 bottom-0 flex items-center justify-between gap-1 bg-black/75 px-1.5 py-0.5 text-[10px] text-ink/90">
                        <span className="truncate">
                          {cand.branch}
                          {cand.topic ? `/${cand.topic}` : ''}
                        </span>
                        {cand.width > 0 && cand.height > 0 && (
                          <span className="mono-num shrink-0">
                            {cand.width}×{cand.height}
                          </span>
                        )}
                      </div>
                    </button>
                  )
                })}
              </div>
            ) : (
              <div className="flex h-52 flex-col items-center justify-center gap-1.5 text-center text-xs text-muted">
                <Database className="h-6 w-6 text-emerald-400/60" />
                <p>输入中文关键词检索图库素材；若无理想图片可切换到「联网搜索」或从「图库匹配与缺失导出」清单统一抓取。</p>
              </div>
            )
          ) : searching && candidates.length === 0 ? (
            <div className="flex h-56 flex-col items-center justify-center gap-2 text-xs text-muted">
              <Loader2 className="h-6 w-6 animate-spin text-blue-400" />
              正在联网检索高清图片候选...
            </div>
          ) : candidates.length > 0 ? (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
              {candidates.map((cand, idx) => {
                const previewSrc = normalizeCandidatePreviewUrl(cand.thumb_url) || cand.url_or_path
                const fullCapacity = attachedRefs.length >= maxRefs
                return (
                  <button
                    key={`${cand.url_or_path}-${idx}`}
                    type="button"
                    disabled={anyBusy || fullCapacity}
                    onClick={() => onSelectCandidate(cand, query.trim())}
                    title={cand.title || cand.url_or_path}
                    className="group relative aspect-video overflow-hidden rounded border border-hairline bg-black/50 text-left transition hover:border-blue-400 disabled:opacity-45"
                  >
                    <img
                      src={previewSrc}
                      alt={cand.title || '候选参考图'}
                      referrerPolicy="no-referrer"
                      onError={(e) => {
                        const img = e.currentTarget
                        if (
                          cand.url_or_path &&
                          previewSrc !== cand.url_or_path &&
                          !img.dataset.fallbackTried
                        ) {
                          img.dataset.fallbackTried = '1'
                          img.src = cand.url_or_path
                        }
                      }}
                      className="h-full w-full object-cover transition group-hover:scale-105"
                    />
                    <div className="pointer-events-none absolute inset-0 flex items-center justify-center bg-black/45 opacity-0 transition group-hover:opacity-100">
                      <span className="rounded bg-blue-500 px-2 py-0.5 text-[11px] font-semibold text-white">
                        {fullCapacity ? '已达上限' : '+ 追加为参考图'}
                      </span>
                    </div>
                    <div className="pointer-events-none absolute inset-x-0 bottom-0 flex items-center justify-between bg-black/75 px-1.5 py-0.5 text-[10px] text-ink/90">
                      <span className="truncate">
                        {cand.source === 'wikimedia' ? 'Wiki' : 'Bing'}
                      </span>
                      {cand.width > 0 && cand.height > 0 && (
                        <span className="mono-num shrink-0">
                          {cand.width}×{cand.height}
                        </span>
                      )}
                    </div>
                  </button>
                )
              })}
            </div>
          ) : (
            <div className="flex h-52 flex-col items-center justify-center gap-1.5 text-center text-xs text-muted">
              <Globe className="h-6 w-6 text-blue-400/60" />
              <p>输入物体或场景关键词并点击「联网搜图」，点选即可挂载给当前关键帧。</p>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="flex items-center justify-between border-t border-hairline px-5 py-2.5 text-[11px] text-muted">
          <span>多个物体可切换关键词连续追加（图1、图2…）。</span>
          <button
            type="button"
            disabled={busyAction !== null}
            onClick={onClose}
            className="rounded border border-hairline bg-canvas px-3 py-1.5 text-xs text-ink hover:border-amber-cinema/60 disabled:opacity-45"
          >
            完成并关闭
          </button>
        </div>
      </div>
    </div>
  )
}
