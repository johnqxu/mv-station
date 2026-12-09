import { useState } from 'react'
import {
  Activity,
  Bot,
  CheckCircle2,
  FolderPlus,
  GitCompare,
  Layers,
  Loader2,
  Lock,
  LogOut,
  Radio,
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
    <header className="relative z-30 flex h-12 shrink-0 items-center justify-between border-b border-hairline bg-console px-3 text-sm">
      {/* Left: Brand & Project Selector */}
      <div className="flex items-center gap-2.5">
        <div className="flex items-center gap-2 pr-1">
          <div className="flex h-6 w-6 items-center justify-center rounded bg-amber-cinema/15 text-amber-cinema">
            <Layers className="h-3.5 w-3.5" />
          </div>
          <span className="font-semibold tracking-tight text-ink">MV 导演台</span>
        </div>

        <select
          aria-label="切换项目"
          className="h-8 max-w-[190px] rounded border border-hairline bg-canvas px-2.5 text-xs text-ink focus:border-amber-cinema focus:outline-none"
          value={activeSlug ?? ''}
          onChange={(e) => {
            if (e.target.value) onSelectProject(e.target.value)
          }}
        >
          {projects.length === 0 && <option value="">暂无项目</option>}
          {projects.map((p) => (
            <option key={p.slug} value={p.slug}>
              {p.title} ({p.slug})
            </option>
          ))}
        </select>

        <button
          type="button"
          onClick={onOpenCreate}
          className="flex h-8 items-center gap-1.5 rounded border border-hairline bg-elevated px-2.5 text-xs font-medium text-ink transition hover:border-amber-cinema/60 hover:text-amber-cinema"
        >
          <FolderPlus className="h-3.5 w-3.5" />
          新建项目
        </button>

        <button
          type="button"
          onClick={onOpenManage}
          title="隐藏或删除项目"
          className="flex h-8 items-center gap-1.5 rounded border border-hairline bg-canvas px-2.5 text-xs text-muted transition hover:border-amber-cinema/60 hover:text-ink"
        >
          <SlidersHorizontal className="h-3.5 w-3.5" />
          管理
        </button>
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
        <div className="relative">
          <button
            type="button"
            onClick={() => setShowModels((v) => !v)}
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
