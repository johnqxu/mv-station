import { useEffect, useRef, useState } from 'react'
import {
  Activity,
  Bot,
  Check,
  CheckCircle2,
  ChevronDown,
  FolderOpen,
  FolderPlus,
  GitCompare,
  Layers,
  Loader2,
  Lock,
  LogOut,
  Radio,
  Search,
  SlidersHorizontal,
  Table2,
} from 'lucide-react'
import type {
  AutopilotJobState,
  ModelServiceStatus,
  PipelineStep,
  ProjectSummary,
  ResolvedShot,
  StageLocks,
} from '../types/studio'

interface TopPipelineBarProps {
  projects: ProjectSummary[]
  activeSlug: string | null
  activeStep: PipelineStep
  activeVariant: string | null
  storyboardApproved?: boolean
  stageLocks?: StageLocks
  autopilotJob?: AutopilotJobState | null
  variants: string[]
  shots: ResolvedShot[]
  modelsStatus: ModelServiceStatus[]
  wsConnected: boolean
  lastExternalSyncAt: number | null
  batchView: boolean
  activeVideoJobCount?: number
  authEnabled: boolean
  authUsername: string | null
  onSelectProject: (slug: string) => void
  onOpenCreate: () => void
  onOpenManage: () => void
  onSelectStep: (step: PipelineStep) => void
  onActivateVariant: (variantId: string) => void
  onOpenDiff: () => void
  onToggleBatchView: () => void
  onOpenAutopilot: () => void
  onLogout: () => void
}

const STEPS: { id: PipelineStep; label: string }[] = [
  { id: 1, label: '1. 导歌解析' },
  { id: 2, label: '2. 文字分镜' },
  { id: 3, label: '3. 关键帧' },
  { id: 4, label: '4. 视频与转场' },
  { id: 5, label: '5. 导出成片' },
]

export function TopPipelineBar({
  projects,
  activeSlug,
  activeStep,
  activeVariant,
  storyboardApproved = false,
  stageLocks,
  autopilotJob = null,
  variants,
  shots,
  modelsStatus,
  wsConnected,
  lastExternalSyncAt,
  batchView,
  activeVideoJobCount = 0,
  authEnabled,
  authUsername,
  onSelectProject,
  onOpenCreate,
  onOpenManage,
  onSelectStep,
  onActivateVariant,
  onOpenDiff,
  onToggleBatchView,
  onOpenAutopilot,
  onLogout,
}: TopPipelineBarProps) {
  const [showModels, setShowModels] = useState(false)
  const [showProjectMenu, setShowProjectMenu] = useState(false)
  const [projectQuery, setProjectQuery] = useState('')
  const projectMenuRef = useRef<HTMLDivElement | null>(null)
  const modelsMenuRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    if (!showProjectMenu && !showModels) return
    const handleMouseDown = (e: MouseEvent) => {
      const target = e.target as Node
      if (projectMenuRef.current && !projectMenuRef.current.contains(target)) {
        setShowProjectMenu(false)
        setProjectQuery('')
      }
      if (modelsMenuRef.current && !modelsMenuRef.current.contains(target)) {
        setShowModels(false)
      }
    }
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setShowProjectMenu(false)
        setProjectQuery('')
        setShowModels(false)
      }
    }
    document.addEventListener('mousedown', handleMouseDown)
    window.addEventListener('keydown', handleKeyDown)
    return () => {
      document.removeEventListener('mousedown', handleMouseDown)
      window.removeEventListener('keydown', handleKeyDown)
    }
  }, [showProjectMenu, showModels])

  const activeProject = projects.find((p) => p.slug === activeSlug) ?? null
  const normalizedQuery = projectQuery.trim().toLowerCase()
  const filteredProjects = normalizedQuery
    ? projects.filter(
        (p) =>
          p.title.toLowerCase().includes(normalizedQuery) ||
          p.slug.toLowerCase().includes(normalizedQuery),
      )
    : projects

  const l1Plus = shots.filter((s) => s.media_level !== 'L0').length
  const l2Plus = shots.filter((s) => s.media_level === 'L2' || s.media_level === 'L3').length
  const promptedShots = shots.filter((s) => s.keyframes?.some((kf) => Boolean(kf.image_prompt?.trim()))).length
  const l3Count = shots.filter((s) => s.media_level === 'L3').length
  const onlineCount = modelsStatus.filter((m) => m.online).length
  const justSynced = lastExternalSyncAt !== null && Date.now() - lastExternalSyncAt < 3500
  const autopilotRunning = autopilotJob?.status === 'running'

  function isStepLocked(step: PipelineStep): boolean {
    if (!stageLocks) return step === 2 ? storyboardApproved : false
    if (step === 1) return Boolean(stageLocks.step1.locked)
    if (step === 2) return Boolean(stageLocks.step2.locked) || storyboardApproved
    if (step === 3) return Boolean(stageLocks.step3.locked)
    if (step === 4) return Boolean(stageLocks.step4.locked)
    return false
  }

  function isGateBlocked(step: PipelineStep): boolean {
    if (!stageLocks || step === 1) return false
    if (step === 2) return !stageLocks.step1.locked
    if (step === 3) return !stageLocks.step2.locked && !storyboardApproved
    if (step === 4) return !stageLocks.step3.locked
    if (step === 5) return !stageLocks.step4.locked
    return false
  }

  function stepBadge(step: PipelineStep): string | null {
    if (!shots.length) return null
    if (step === 2) return isStepLocked(2) ? `已锁定 · ${shots.length} 镜` : `${shots.length} 镜`
    if (step === 3) {
      if (l2Plus > 0) return `L2 ${l2Plus}/${shots.length}`
      if (promptedShots > 0) return `词 ${promptedShots}/${shots.length}`
      return `0/${shots.length}`
    }
    if (step === 4) return `${l3Count}/${shots.length}`
    if (step === 1 && l1Plus > 0) return `L1+ ${l1Plus}`
    return null
  }

  return (
    <header className="relative z-30 flex h-12 shrink-0 items-center justify-between gap-2 border-b border-hairline bg-console px-3 text-sm">
      {/* Left: Brand & Unified Project Entry */}
      <div className="flex items-center gap-2.5">
        <div className="flex items-center gap-2 pr-1">
          <div className="flex h-6 w-6 items-center justify-center rounded bg-amber-cinema/15 text-amber-cinema">
            <Layers className="h-3.5 w-3.5" />
          </div>
          <span className="font-semibold tracking-tight text-ink">MV 导演台</span>
        </div>

        <div className="relative" ref={projectMenuRef}>
          <button
            type="button"
            aria-label="项目清单与管理"
            aria-expanded={showProjectMenu}
            aria-haspopup="menu"
            title={
              activeProject
                ? `${activeProject.title} (${activeProject.slug}) — 点击切换、新建或管理项目`
                : '切换、新建或管理项目'
            }
            onClick={() => {
              setShowModels(false)
              setShowProjectMenu((prev) => {
                if (prev) setProjectQuery('')
                return !prev
              })
            }}
            className={`flex h-8 max-w-[220px] items-center gap-1.5 rounded border px-2.5 text-xs transition ${
              showProjectMenu
                ? 'border-amber-cinema bg-elevated text-ink'
                : 'border-hairline bg-canvas text-ink hover:border-amber-cinema/60'
            }`}
          >
            <FolderOpen className="h-3.5 w-3.5 shrink-0 text-amber-cinema" />
            <span className="max-w-[180px] truncate font-medium">
              {activeProject ? activeProject.title : '暂无项目'}
            </span>
            <ChevronDown
              className={`h-3.5 w-3.5 shrink-0 text-muted transition-transform ${
                showProjectMenu ? 'rotate-180 text-ink' : ''
              }`}
            />
          </button>

          {showProjectMenu && (
            <div
              role="menu"
              aria-label="项目操作菜单"
              className="absolute left-0 top-10 z-50 w-72 overflow-hidden rounded-lg border border-hairline bg-console shadow-2xl"
            >
              <div className="flex items-center justify-between border-b border-hairline px-3 py-2 text-xs">
                <span className="font-medium text-ink">切换项目</span>
                <span className="mono-num text-[11px] text-muted">{projects.length} 个</span>
              </div>

              {projects.length >= 6 && (
                <div className="border-b border-hairline px-2.5 py-2">
                  <div className="flex items-center gap-1.5 rounded border border-hairline bg-canvas px-2 py-1">
                    <Search className="h-3.5 w-3.5 shrink-0 text-muted" />
                    <input
                      type="text"
                      value={projectQuery}
                      onChange={(e) => setProjectQuery(e.target.value)}
                      placeholder="按项目名称或编号筛选..."
                      className="w-full bg-transparent text-xs text-ink placeholder:text-muted/70 focus:outline-none"
                    />
                  </div>
                </div>
              )}

              <div className="max-h-64 space-y-0.5 overflow-y-auto p-1.5">
                {filteredProjects.length === 0 ? (
                  <div className="px-2 py-4 text-center text-xs text-muted">
                    {projects.length === 0 ? '暂无项目，点击下方新建' : '暂无匹配项目'}
                  </div>
                ) : (
                  filteredProjects.map((p) => {
                    const isCurrent = p.slug === activeSlug
                    return (
                      <button
                        key={p.slug}
                        type="button"
                        role="menuitem"
                        onClick={() => {
                          onSelectProject(p.slug)
                          setShowProjectMenu(false)
                          setProjectQuery('')
                        }}
                        className={`flex w-full items-center justify-between gap-2 rounded border px-2.5 py-1.5 text-left transition ${
                          isCurrent
                            ? 'border-amber-cinema/50 bg-amber-cinema/10 text-ink'
                            : 'border-transparent text-ink hover:bg-elevated'
                        }`}
                      >
                        <div className="min-w-0 flex-1">
                          <div className="truncate text-xs font-medium text-ink">{p.title}</div>
                          <div className="mono-num truncate text-[10px] text-muted">
                            {p.shot_count} 镜 ·{' '}
                            {p.duration_s > 0 ? `${p.duration_s.toFixed(0)}s` : '未解析'} ·{' '}
                            {p.slug}
                          </div>
                        </div>
                        {isCurrent && <Check className="h-3.5 w-3.5 shrink-0 text-amber-cinema" />}
                      </button>
                    )
                  })
                )}
              </div>

              <div className="space-y-1 border-t border-hairline bg-canvas/60 p-1.5">
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setShowProjectMenu(false)
                    setProjectQuery('')
                    onOpenCreate()
                  }}
                  className="flex w-full items-center gap-2 rounded px-2.5 py-1.5 text-left text-xs font-medium text-ink transition hover:bg-elevated hover:text-amber-cinema"
                >
                  <FolderPlus className="h-3.5 w-3.5 shrink-0 text-amber-cinema" />
                  <span>新建项目</span>
                </button>
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setShowProjectMenu(false)
                    setProjectQuery('')
                    onOpenManage()
                  }}
                  className="flex w-full items-center justify-between rounded px-2.5 py-1.5 text-left text-xs text-muted transition hover:bg-elevated hover:text-ink"
                >
                  <span className="flex items-center gap-2">
                    <SlidersHorizontal className="h-3.5 w-3.5 shrink-0" />
                    <span>管理项目</span>
                  </span>
                  <span className="text-[10px] text-muted/80">隐藏 / 删除</span>
                </button>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Center: 5-step pipeline navigation */}
      <nav className="hidden items-center gap-1 lg:flex" aria-label="MV 制作流程">
        {STEPS.map((step) => {
          const active = activeStep === step.id
          const badge = stepBadge(step.id)
          const locked = isStepLocked(step.id)
          const gateBlocked = isGateBlocked(step.id)
          return (
            <button
              key={step.id}
              type="button"
              onClick={() => onSelectStep(step.id)}
              title={
                gateBlocked
                  ? `前置步骤第 ${step.id - 1} 步尚未确认锁定`
                  : locked
                    ? `第 ${step.id} 步已确认锁定`
                    : step.label
              }
              className={`flex h-8 items-center gap-1.5 rounded px-2.5 text-xs font-medium transition ${
                active
                  ? 'bg-amber-cinema text-canvas shadow-sm'
                  : locked
                    ? 'border border-emerald-500/30 bg-emerald-500/10 text-emerald-200 hover:bg-emerald-500/20'
                    : gateBlocked
                      ? 'text-muted/60 hover:bg-elevated hover:text-muted'
                      : 'text-muted hover:bg-elevated hover:text-ink'
              }`}
            >
              {locked && !active && <CheckCircle2 className="h-3 w-3 text-emerald-400" />}
              {gateBlocked && !active && <Lock className="h-2.5 w-2.5 opacity-60" />}
              <span>{step.label}</span>
              {step.id === 4 && activeVideoJobCount > 0 && (
                <Loader2 className={`h-3 w-3 animate-spin ${active ? 'text-canvas' : 'text-amber-cinema'}`} />
              )}
              {badge && (
                <span
                  className={`mono-num rounded px-1.5 py-0.5 text-[10px] leading-none ${
                    active
                      ? 'bg-canvas/20 text-canvas'
                      : step.id === 4 && activeVideoJobCount > 0
                        ? 'bg-amber-cinema/20 text-amber-cinema'
                        : locked
                          ? 'bg-emerald-500/20 text-emerald-300'
                          : 'bg-canvas text-muted'
                  }`}
                >
                  {step.id === 4 && activeVideoJobCount > 0 ? `${badge} · 渲染中` : badge}
                </span>
              )}
            </button>
          )
        })}
      </nav>

      {/* Right: Autopilot, Variant switcher, Diff, Batch View, File Sync & Models */}
      <div className="flex items-center gap-2">
        {activeSlug && (
          <>
            <button
              type="button"
              onClick={onOpenAutopilot}
              title="一键委托 AI 全自动完成剩余步骤"
              className={`flex h-8 items-center gap-1.5 rounded border px-2.5 text-xs font-medium transition ${
                autopilotRunning
                  ? 'border-amber-cinema bg-amber-cinema/20 text-amber-cinema'
                  : 'border-amber-cinema/45 bg-amber-cinema/10 text-amber-cinema hover:bg-amber-cinema/20'
              }`}
            >
              {autopilotRunning ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Bot className="h-3.5 w-3.5" />
              )}
              <span className="mono-num">
                {autopilotRunning ? `AI 执行中 ${autopilotJob?.progress_pct ?? 0}%` : 'AI 全自动委托'}
              </span>
            </button>

            <button
              type="button"
              onClick={onToggleBatchView}
              title="切换批量表格视图"
              className={`flex h-8 items-center gap-1.5 rounded border px-2.5 text-xs transition ${
                batchView
                  ? 'border-amber-cinema/70 bg-amber-cinema/15 text-amber-cinema'
                  : 'border-hairline bg-elevated text-muted hover:text-ink'
              }`}
            >
              <Table2 className="h-3.5 w-3.5" />
              批量表
            </button>

            <div className="flex items-center gap-1 rounded border border-hairline bg-canvas p-0.5">
              <select
                aria-label="切换分镜版本"
                className="h-7 bg-transparent px-2 text-xs text-ink focus:outline-none"
                value={activeVariant ?? ''}
                disabled={variants.length === 0}
                onChange={(e) => {
                  if (e.target.value) onActivateVariant(e.target.value)
                }}
              >
                {variants.length === 0 && <option value="">无分镜版本</option>}
                {variants.map((v) => (
                  <option key={v} value={v}>
                    版本: {v}
                  </option>
                ))}
              </select>

              <button
                type="button"
                disabled={variants.length < 2}
                onClick={onOpenDiff}
                title="对比双版本与记录导演评语"
                className="flex h-7 items-center gap-1 rounded bg-elevated px-2 text-xs text-ink transition hover:text-amber-cinema disabled:opacity-40"
              >
                <GitCompare className="h-3.5 w-3.5" />
                对比
              </button>
            </div>
          </>
        )}

        {/* Watchfiles sync status */}
        <div
          title={wsConnected ? '文件热监听已连接（Agent 修改自动同步）' : '实时监听未连接'}
          className={`flex h-8 items-center gap-1 rounded border px-2 text-xs transition ${
            justSynced
              ? 'border-emerald-400/60 bg-emerald-500/15 text-emerald-300'
              : 'border-hairline bg-canvas text-muted'
          }`}
        >
          <Radio className={`h-3.5 w-3.5 ${wsConnected ? 'text-emerald-400' : 'text-slate-500'}`} />
          <span className="hidden xl:inline">{justSynced ? '已同步' : '监听中'}</span>
        </div>

        {/* Local models popover trigger */}
        <div className="relative" ref={modelsMenuRef}>
          <button
            type="button"
            onClick={() => {
              setShowProjectMenu(false)
              setProjectQuery('')
              setShowModels((v) => !v)
            }}
            className="flex h-8 items-center gap-1.5 rounded border border-hairline bg-canvas px-2.5 text-xs text-ink hover:border-amber-cinema/50"
          >
            <Activity
              className={`h-3.5 w-3.5 ${onlineCount >= 1 ? 'text-emerald-400' : 'text-amber-cinema'}`}
            />
            <span className="mono-num">
              服务 {onlineCount}/{modelsStatus.length || 4}
            </span>
          </button>

          {showModels && (
            <div className="absolute right-0 top-10 z-50 w-80 rounded-md border border-hairline bg-console p-3 shadow-2xl">
              <div className="mb-2 flex items-center justify-between text-xs font-medium text-ink">
                <span>本机模型与工具探测</span>
                <button
                  type="button"
                  onClick={() => setShowModels(false)}
                  className="text-muted hover:text-ink"
                >
                  关闭
                </button>
              </div>
              <div className="space-y-2">
                {modelsStatus.map((m) => (
                  <div
                    key={m.key}
                    className="rounded border border-hairline bg-canvas p-2 text-xs"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-medium text-ink">{m.name}</span>
                      <span
                        className={`rounded px-1.5 py-0.5 text-[10px] ${
                          m.online
                            ? 'bg-emerald-500/15 text-emerald-300'
                            : 'bg-rose-500/15 text-rose-300'
                        }`}
                      >
                        {m.online ? '在线' : '离线'}
                      </span>
                    </div>
                    <div className="mono-num mt-1 truncate text-[11px] text-muted">{m.endpoint}</div>
                    <div className="mt-0.5 truncate text-[11px] text-muted">
                      {m.models.length > 0 ? m.models.join(', ') : m.detail}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>

        {authEnabled && (
          <button
            type="button"
            onClick={onLogout}
            title={`退出登录 (${authUsername || ''})`}
            className="flex h-8 items-center gap-1 rounded border border-hairline bg-canvas px-2 text-xs text-muted transition hover:border-rose-500/50 hover:text-rose-300"
          >
            <LogOut className="h-3.5 w-3.5" />
            <span className="hidden xl:inline">{authUsername || '退出'}</span>
          </button>
        )}
      </div>
    </header>
  )
}
