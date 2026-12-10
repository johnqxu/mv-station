import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import {
  ArrowDown,
  ArrowUp,
  Check,
  ExternalLink,
  Images,
  Info,
  Loader2,
  Power,
  Save,
  Trash2,
  Upload,
} from 'lucide-react'
import { studioApi } from '../api/client'
import type {
  ProjectAssetItem,
  ProjectAssetLibraryResponse,
  RefRole,
} from '../types/studio'
import { REF_ROLE_OPTIONS, toProjectMediaUrl } from '../utils/keyframes'

interface ProjectAssetPanelProps {
  slug: string
}

interface AssetCardProps {
  slug: string
  item: ProjectAssetItem
  index: number
  total: number
  busy: boolean
  onSave: (assetId: string, payload: Parameters<typeof studioApi.updateProjectAsset>[2]) => Promise<void>
  onDelete: (item: ProjectAssetItem) => Promise<void>
}

const inputClass =
  'w-full rounded border border-hairline bg-canvas px-2.5 py-1.5 text-xs text-ink outline-none transition placeholder:text-muted/70 focus:border-amber-cinema focus:ring-1 focus:ring-amber-cinema/30'

function AssetCard({ slug, item, index, total, busy, onSave, onDelete }: AssetCardProps) {
  const [label, setLabel] = useState(item.label)
  const [description, setDescription] = useState(item.description || '')
  const [aliasesText, setAliasesText] = useState((item.aliases || []).join('，'))

  useEffect(() => {
    setLabel(item.label)
    setDescription(item.description || '')
    setAliasesText((item.aliases || []).join('，'))
  }, [item.updated_at, item.label, item.description, item.aliases])

  const aliases = aliasesText.split(/[,，\n]+/).map((part) => part.trim()).filter(Boolean)
  const dirty =
    label.trim() !== item.label ||
    description.trim() !== (item.description || '') ||
    JSON.stringify(aliases) !== JSON.stringify(item.aliases || [])
  const mediaUrl = toProjectMediaUrl(slug, item.path)
  const roleLabel = REF_ROLE_OPTIONS.find((option) => option.value === item.role)?.label || item.role

  return (
    <article
      className={`grid min-w-0 grid-cols-1 gap-3 rounded-md border p-3 transition sm:grid-cols-[150px_minmax(0,1fr)] ${
        item.enabled
          ? 'border-hairline bg-console'
          : 'border-hairline/60 bg-console/50 opacity-70'
      }`}
    >
      <div className="space-y-2">
        <a
          href={mediaUrl || undefined}
          target="_blank"
          rel="noreferrer"
          className="group relative block h-36 overflow-hidden rounded border border-hairline bg-black/40 focus:outline-none focus:ring-2 focus:ring-amber-cinema sm:h-full sm:min-h-[176px]"
          title="查看原图"
        >
          {mediaUrl && (
            <img
              src={mediaUrl}
              alt={item.label}
              className="h-full w-full object-cover transition group-hover:scale-[1.02]"
            />
          )}
          <span className="absolute bottom-1.5 right-1.5 rounded bg-black/75 p-1 text-white opacity-0 transition group-hover:opacity-100 group-focus:opacity-100">
            <ExternalLink className="h-3 w-3" />
          </span>
        </a>
        <div className="flex items-center justify-between gap-1 text-[10px] text-muted">
          <span className="mono-num">#{String(index + 1).padStart(2, '0')} · {item.width}×{item.height}</span>
          <span>{item.upscaled ? '已高清化' : '原始尺寸'}</span>
        </div>
      </div>

      <div className="min-w-0 space-y-2.5">
        <div className="flex flex-wrap items-start gap-2">
          <div className="min-w-[160px] flex-1">
            <label className="mb-1 block text-[10px] text-muted" htmlFor={`asset-label-${item.id}`}>
              资产名称
            </label>
            <input
              id={`asset-label-${item.id}`}
              value={label}
              maxLength={48}
              onChange={(event) => setLabel(event.target.value)}
              className={inputClass}
              placeholder="例如：主角林夏、红色摩托车"
            />
          </div>
          <span className="mt-5 rounded border border-hairline bg-canvas px-2 py-1 text-[10px] text-muted">
            {roleLabel}
          </span>
        </div>

        <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
          <div>
            <label className="mb-1 block text-[10px] text-muted" htmlFor={`asset-role-${item.id}`}>
              类型
            </label>
            <select
              id={`asset-role-${item.id}`}
              value={item.role}
              disabled={busy}
              onChange={(event) => void onSave(item.id, { role: event.target.value as RefRole })}
              className={inputClass}
            >
              {REF_ROLE_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>{option.label}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="mb-1 block text-[10px] text-muted" htmlFor={`asset-aliases-${item.id}`}>
              匹配别名（用逗号分隔）
            </label>
            <input
              id={`asset-aliases-${item.id}`}
              value={aliasesText}
              onChange={(event) => setAliasesText(event.target.value)}
              className={inputClass}
              placeholder="例如：林夏，小夏，女主角"
            />
          </div>
        </div>

        <div>
          <label className="mb-1 block text-[10px] text-muted" htmlFor={`asset-description-${item.id}`}>
            内容描述（帮助千问判断何时引用）
          </label>
          <textarea
            id={`asset-description-${item.id}`}
            value={description}
            maxLength={1200}
            rows={2}
            onChange={(event) => setDescription(event.target.value)}
            className={`${inputClass} resize-y leading-relaxed`}
            placeholder="描述人物外观、服装，或物品、场景的关键特征与适用画面"
          />
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-hairline pt-2">
          <div className="flex items-center gap-1">
            <button
              type="button"
              disabled={busy || index === 0}
              onClick={() => void onSave(item.id, { move: 'up' })}
              className="rounded border border-hairline p-1.5 text-muted transition hover:border-amber-cinema/60 hover:text-ink disabled:opacity-30"
              title="向前移动"
              aria-label={`向前移动 ${item.label}`}
            >
              <ArrowUp className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              disabled={busy || index === total - 1}
              onClick={() => void onSave(item.id, { move: 'down' })}
              className="rounded border border-hairline p-1.5 text-muted transition hover:border-amber-cinema/60 hover:text-ink disabled:opacity-30"
              title="向后移动"
              aria-label={`向后移动 ${item.label}`}
            >
              <ArrowDown className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              disabled={busy}
              aria-pressed={item.enabled}
              onClick={() => void onSave(item.id, { enabled: !item.enabled })}
              className={`ml-1 flex items-center gap-1 rounded border px-2 py-1 text-[10px] transition disabled:opacity-40 ${
                item.enabled
                  ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300'
                  : 'border-hairline text-muted hover:text-ink'
              }`}
            >
              <Power className="h-3 w-3" />
              {item.enabled ? '已启用' : '已停用'}
            </button>
          </div>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              disabled={busy}
              onClick={() => void onDelete(item)}
              className="flex items-center gap-1 rounded border border-rose-500/30 px-2 py-1 text-[10px] text-rose-300 transition hover:bg-rose-500/10 disabled:opacity-40"
            >
              <Trash2 className="h-3 w-3" />
              删除
            </button>
            <button
              type="button"
              disabled={busy || !dirty || !label.trim()}
              onClick={() => void onSave(item.id, { label: label.trim(), description: description.trim(), aliases })}
              className="flex items-center gap-1 rounded bg-amber-cinema px-2.5 py-1 text-[10px] font-semibold text-canvas transition hover:brightness-110 disabled:opacity-35"
            >
              {busy ? <Loader2 className="h-3 w-3 animate-spin" /> : <Save className="h-3 w-3" />}
              保存修改
            </button>
          </div>
        </div>
      </div>
    </article>
  )
}

export function ProjectAssetPanel({ slug }: ProjectAssetPanelProps) {
  const [data, setData] = useState<ProjectAssetLibraryResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [files, setFiles] = useState<File[]>([])
  const [role, setRole] = useState<RefRole>('character')
  const [label, setLabel] = useState('')
  const [description, setDescription] = useState('')
  const [aliases, setAliases] = useState('')
  const [autoUpscale, setAutoUpscale] = useState(true)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    studioApi.getProjectAssets(slug)
      .then((response) => {
        if (!cancelled) setData(response)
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
  }, [slug])

  async function runAction(key: string, action: () => Promise<ProjectAssetLibraryResponse>, success?: string) {
    setBusy(key)
    setError(null)
    setNotice(null)
    try {
      const response = await action()
      setData(response)
      if (success) setNotice(success)
      return true
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
      return false
    } finally {
      setBusy(null)
    }
  }

  async function handleUpload(event: FormEvent) {
    event.preventDefault()
    if (files.length === 0) {
      setError('请先选择至少 1 张参考图。')
      return
    }
    const uploaded = await runAction(
      'upload',
      () => studioApi.uploadProjectAssets(slug, files, {
        autoUpscale,
        role,
        label: files.length === 1 ? label.trim() : '',
        description: files.length === 1 ? description.trim() : '',
        aliases: files.length === 1
          ? aliases.split(/[,，\n]+/).map((part) => part.trim()).filter(Boolean)
          : [],
      }),
      `已上传 ${files.length} 张项目共享资产。`,
    )
    if (uploaded) {
      setFiles([])
      setLabel('')
      setDescription('')
      setAliases('')
    }
  }

  async function handleSave(assetId: string, payload: Parameters<typeof studioApi.updateProjectAsset>[2]) {
    await runAction(assetId, () => studioApi.updateProjectAsset(slug, assetId, payload), '资产设置已保存。')
  }

  async function handleDelete(item: ProjectAssetItem) {
    if (!window.confirm(`确定删除“${item.label}”吗？图片文件也会从本项目中移除。`)) return
    await runAction(item.id, () => studioApi.deleteProjectAsset(slug, item.id), '资产已删除。')
  }

  const assets = data?.assets || []
  const maxAssets = data?.max_assets || 32

  return (
    <div className="min-h-0 flex-1 overflow-y-auto bg-canvas">
      <div className="mx-auto max-w-5xl space-y-4 p-5">
        <div className="flex items-start gap-2 rounded border border-blue-400/25 bg-blue-500/5 px-3 py-2.5 text-[11px] leading-relaxed text-blue-100">
          <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-blue-300" />
          <p>
            主角、主要物品、场景等图片上传一次即可全项目复用。千问会查看启用的资产并只引用与当前帧相关的图片；
            单帧或同镜参考图始终优先，每轮最多携带 8 张。别名用于提示词缺少图片标记时的兜底匹配。
          </p>
        </div>

        <form onSubmit={handleUpload} className="space-y-3 rounded-md border border-dashed border-hairline bg-console p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="flex items-center gap-1.5 text-xs font-semibold text-ink">
                <Upload className="h-3.5 w-3.5 text-amber-cinema" />
                上传共享参考图
              </h3>
              <p className="mt-1 text-[10px] text-muted">PNG / JPEG / WebP / BMP，单张不超过 25MB，可批量选择</p>
            </div>
            <span className="mono-num text-[10px] text-muted">{data?.total || 0} / {maxAssets}</span>
          </div>

          <label className="flex min-h-16 cursor-pointer items-center justify-center gap-2 rounded border border-hairline bg-canvas px-3 py-3 text-xs text-muted transition hover:border-amber-cinema/60 hover:text-ink">
            <Images className="h-4 w-4" />
            <span>{files.length ? `已选择 ${files.length} 张：${files.map((file) => file.name).join('、')}` : '点击选择图片'}</span>
            <input
              type="file"
              accept="image/png,image/jpeg,image/webp,image/bmp"
              multiple
              className="hidden"
              onChange={(event) => {
                setFiles(Array.from(event.target.files || []))
                event.target.value = ''
              }}
            />
          </label>

          {files.length > 0 && (
            <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
              <div>
                <label className="mb-1 block text-[10px] text-muted">资产类型</label>
                <select value={role} onChange={(event) => setRole(event.target.value as RefRole)} className={inputClass}>
                  {REF_ROLE_OPTIONS.map((option) => (
                    <option key={option.value} value={option.value}>{option.label}</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="mb-1 block text-[10px] text-muted">名称{files.length > 1 ? '（批量上传后可逐张修改）' : ''}</label>
                <input value={label} onChange={(event) => setLabel(event.target.value)} disabled={files.length > 1} className={inputClass} placeholder="留空则使用文件名" />
              </div>
              {files.length === 1 && (
                <>
                  <div>
                    <label className="mb-1 block text-[10px] text-muted">匹配别名</label>
                    <input value={aliases} onChange={(event) => setAliases(event.target.value)} className={inputClass} placeholder="可选，用逗号分隔" />
                  </div>
                  <div>
                    <label className="mb-1 block text-[10px] text-muted">内容描述</label>
                    <input value={description} onChange={(event) => setDescription(event.target.value)} className={inputClass} placeholder="可选，说明关键视觉特征" />
                  </div>
                </>
              )}
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-2">
            <label className="flex cursor-pointer items-center gap-2 text-[11px] text-muted">
              <input type="checkbox" checked={autoUpscale} onChange={(event) => setAutoUpscale(event.target.checked)} className="accent-amber-cinema" />
              自动高清化低分辨率图片
            </label>
            <button
              type="submit"
              disabled={busy !== null || files.length === 0 || (data?.total || 0) >= maxAssets}
              className="flex items-center gap-1.5 rounded bg-amber-cinema px-3 py-1.5 text-xs font-semibold text-canvas transition hover:brightness-110 disabled:opacity-40"
            >
              {busy === 'upload' ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Upload className="h-3.5 w-3.5" />}
              上传到当前项目
            </button>
          </div>
        </form>

        {error && <div className="rounded border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-200">{error}</div>}
        {notice && (
          <div className="flex items-center gap-1.5 rounded border border-emerald-500/35 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-200">
            <Check className="h-3.5 w-3.5" />
            {notice}
          </div>
        )}

        {loading ? (
          <div className="flex h-40 items-center justify-center gap-2 text-xs text-muted">
            <Loader2 className="h-4 w-4 animate-spin text-amber-cinema" />
            正在读取项目共享资产...
          </div>
        ) : assets.length === 0 ? (
          <div className="flex h-44 flex-col items-center justify-center gap-2 rounded border border-dashed border-hairline text-center">
            <Images className="h-7 w-7 text-muted" />
            <div className="text-xs font-medium text-ink">还没有项目共享资产</div>
            <p className="max-w-md text-[11px] leading-relaxed text-muted">建议先上传一张清晰的主角参考图，并填写主角名称与常用称呼。</p>
          </div>
        ) : (
          <div className="space-y-3 pb-2">
            {assets.map((item, index) => (
              <AssetCard
                key={item.id}
                slug={slug}
                item={item}
                index={index}
                total={assets.length}
                busy={busy !== null}
                onSave={handleSave}
                onDelete={handleDelete}
              />
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
