import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { setUnauthorizedHandler, studioApi } from './api/client'
import { BatchTableView } from './components/BatchTableView'
import { InspectorPanel } from './components/InspectorPanel'
import { LoginScreen } from './components/LoginScreen'
import { ProgressivePlayer } from './components/ProgressivePlayer'
import { ProjectLauncher } from './components/ProjectLauncher'
import { ProjectManagerModal } from './components/ProjectManagerModal'
import { TimelineTrack } from './components/TimelineTrack'
import { TopPipelineBar } from './components/TopPipelineBar'
import { VariantDiffModal } from './components/VariantDiffModal'
import type {
  BriefConfig,
  ModeConfig,
  ModelServiceStatus,
  MusicSection,
  PipelineStep,
  ProjectDetailResponse,
  ProjectSummary,
  ResolvedShot,
  Shot,
  StoryboardResponse,
} from './types/studio'

export function App() {
  const [modes, setModes] = useState<ModeConfig[]>([])
  const [modelsStatus, setModelsStatus] = useState<ModelServiceStatus[]>([])
  const [projects, setProjects] = useState<ProjectSummary[]>([])
  const [allProjects, setAllProjects] = useState<ProjectSummary[]>([])
  const [activeSlug, setActiveSlug] = useState<string | null>(null)
  const [projectDetail, setProjectDetail] = useState<ProjectDetailResponse | null>(null)
  const [storyboardData, setStoryboardData] = useState<StoryboardResponse | null>(null)

  const [activeStep, setActiveStep] = useState<PipelineStep>(2)
  const [selectedShotId, setSelectedShotId] = useState<string | null>(null)
  const [currentTime, setCurrentTime] = useState(0)
  const [isPlaying, setIsPlaying] = useState(false)

  const [createOpen, setCreateOpen] = useState(false)
  const [manageOpen, setManageOpen] = useState(false)
  const [managingSlug, setManagingSlug] = useState<string | null>(null)
  const [diffOpen, setDiffOpen] = useState(false)
  const [batchView, setBatchView] = useState(false)
  const [busyAction, setBusyAction] = useState<string | null>(null)
  const [bannerError, setBannerError] = useState<string | null>(null)
  const [sectionRefineInfo, setSectionRefineInfo] = useState<{
    slug: string
    summary: string
    reasons: Record<string, string>
    model: string
  } | null>(null)
  const [wsConnected, setWsConnected] = useState(false)
  const [lastExternalSyncAt, setLastExternalSyncAt] = useState<number | null>(null)
  const [authReady, setAuthReady] = useState(false)
  const [authEnabled, setAuthEnabled] = useState(false)
  const [authenticated, setAuthenticated] = useState(false)
  const [authUsername, setAuthUsername] = useState<string | null>(null)

  const audioRef = useRef<HTMLAudioElement>(null)

  const loadBootstrap = useCallback(async () => {
    try {
      const [m, p, ms] = await Promise.all([
        studioApi.getModes(),
        studioApi.listProjects(),
        studioApi.getModelsStatus(),
      ])
      setModes(m)
      setProjects(p)
      setModelsStatus(ms)
      setActiveSlug((prev) => prev || (p[0]?.slug ?? null))
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    }
  }, [])

  const loadProjectData = useCallback(async (slug: string) => {
    try {
      const [detail, sb] = await Promise.all([
        studioApi.getProject(slug),
        studioApi.getStoryboard(slug),
      ])
      setProjectDetail(detail)
      setStoryboardData(sb)
      setSelectedShotId((prev) => {
        if (prev && sb.resolved_shots.some((s) => s.id === prev)) return prev
        return sb.resolved_shots[0]?.id ?? null
      })
      if (!detail.music) {
        setActiveStep(1)
      } else if (!sb.resolved_shots.length) {
        setActiveStep(1)
      }
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    }
  }, [])

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setAuthenticated(false)
      setAuthUsername(null)
    })
    studioApi
      .authMe()
      .then((status) => {
        setAuthEnabled(status.auth_enabled)
        setAuthenticated(status.authenticated)
        setAuthUsername(status.username)
      })
      .catch((err) => {
        setBannerError(err instanceof Error ? err.message : String(err))
      })
      .finally(() => setAuthReady(true))
    return () => setUnauthorizedHandler(null)
  }, [])

  useEffect(() => {
    if (!authReady || !authenticated) return
    loadBootstrap()
    const timer = window.setInterval(() => {
      studioApi.getModelsStatus().then(setModelsStatus).catch(() => undefined)
    }, 15000)
    return () => window.clearInterval(timer)
  }, [authReady, authenticated, loadBootstrap])

  useEffect(() => {
    if (!authReady || !authenticated || !activeSlug) {
      setProjectDetail(null)
      setStoryboardData(null)
      return
    }
    setCurrentTime(0)
    setIsPlaying(false)
    setSectionRefineInfo(null)
    loadProjectData(activeSlug)
  }, [authReady, authenticated, activeSlug, loadProjectData])

  // WebSocket hot reload when Antigravity / Codex edits project files on disk
  useEffect(() => {
    if (!authReady || !authenticated || !activeSlug) {
      setWsConnected(false)
      return
    }
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    const ws = new WebSocket(`${proto}//${window.location.host}/ws/projects/${activeSlug}`)
    ws.onopen = () => setWsConnected(true)
    ws.onclose = () => setWsConnected(false)
    ws.onerror = () => setWsConnected(false)
    ws.onmessage = (evt) => {
      try {
        const msg = JSON.parse(evt.data)
        if (msg.type === 'project_changed' && msg.slug === activeSlug) {
          setLastExternalSyncAt(Date.now())
          loadProjectData(activeSlug)
          studioApi.listProjects().then(setProjects).catch(() => undefined)
        }
      } catch {
        // ignore invalid frames
      }
    }
    return () => ws.close()
  }, [authReady, authenticated, activeSlug, loadProjectData])

  const handleSeek = useCallback((time: number) => {
    const audio = audioRef.current
    if (audio) {
      audio.currentTime = Math.max(0, time)
    }
    setCurrentTime(Math.max(0, time))
  }, [])

  const handleSelectShot = useCallback((shot: ResolvedShot) => {
    setSelectedShotId(shot.id)
  }, [])

  const refreshProjectLists = useCallback(async () => {
    const [visible, all] = await Promise.all([
      studioApi.listProjects(false),
      studioApi.listProjects(true),
    ])
    setProjects(visible)
    setAllProjects(all)
    return { visible, all }
  }, [])

  async function handleCreateProject(form: FormData) {
    setBannerError(null)
    setBusyAction('create')
    let createdSlug: string | null = null
    try {
      const created = await studioApi.createProject(form)
      createdSlug = created.project.slug
      await studioApi.analyzeAudio(createdSlug)
      const { visible } = await refreshProjectLists()
      setProjects(visible)
      setActiveSlug(createdSlug)
      setCreateOpen(false)
      setActiveStep(1)
    } catch (err) {
      if (createdSlug) {
        await refreshProjectLists().catch(() => undefined)
        setActiveSlug(createdSlug)
      }
      setBannerError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusyAction(null)
    }
  }

  async function handleOpenManage() {
    setBannerError(null)
    try {
      await refreshProjectLists()
      setManageOpen(true)
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    }
  }

  async function handleToggleArchive(slug: string, archived: boolean) {
    setBannerError(null)
    setManagingSlug(slug)
    try {
      await studioApi.updateProject(slug, { archived })
      const { visible } = await refreshProjectLists()
      if (archived && activeSlug === slug) {
        setActiveSlug(visible[0]?.slug ?? null)
      } else if (!archived && !activeSlug) {
        setActiveSlug(slug)
      }
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    } finally {
      setManagingSlug(null)
    }
  }

  async function handleDeleteProject(slug: string) {
    setBannerError(null)
    setManagingSlug(slug)
    try {
      await studioApi.deleteProject(slug)
      const { visible } = await refreshProjectLists()
      if (activeSlug === slug) {
        setActiveSlug(visible[0]?.slug ?? null)
      }
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    } finally {
      setManagingSlug(null)
    }
  }

  async function handleSaveBrief(brief: BriefConfig) {
    if (!activeSlug) return
    setBannerError(null)
    setBusyAction('brief')
    try {
      const res = await studioApi.saveBrief(activeSlug, brief)
      setProjectDetail((prev) => (prev ? { ...prev, brief: res.brief, project: res.project } : prev))
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusyAction(null)
    }
  }

  async function handleSaveSections(sections: MusicSection[]) {
    if (!activeSlug) return
    setBannerError(null)
    setBusyAction('sections')
    try {
      const updated = await studioApi.saveSections(activeSlug, sections)
      const history = await studioApi.getSectionHistory(activeSlug)
      setSectionRefineInfo(null)
      setProjectDetail((prev) =>
        prev ? { ...prev, music: updated, section_history: history } : prev,
      )
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusyAction(null)
    }
  }

  async function handleRollbackSections(versionId?: string) {
    if (!activeSlug) return
    setBannerError(null)
    setBusyAction('rollback')
    try {
      const res = await studioApi.rollbackSections(activeSlug, versionId)
      setSectionRefineInfo(null)
      setProjectDetail((prev) =>
        prev ? { ...prev, music: res.music, section_history: res.section_history } : prev,
      )
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusyAction(null)
    }
  }

  async function handleRefineSections() {
    if (!activeSlug) return
    setBannerError(null)
    setBusyAction('refine_sections')
    try {
      const res = await studioApi.refineSections(activeSlug)
      const reasonsMap: Record<string, string> = {}
      for (const item of res.reasons) {
        if (item.reason) reasonsMap[item.id] = item.reason
      }
      setProjectDetail((prev) =>
        prev ? { ...prev, music: res.music, section_history: res.section_history } : prev,
      )
      setSectionRefineInfo({
        slug: activeSlug,
        summary: res.summary,
        reasons: reasonsMap,
        model: res.model,
      })
      setProjects(await studioApi.listProjects())
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusyAction(null)
    }
  }

  async function handleAnalyzeAudio() {
    if (!activeSlug) return
    setBannerError(null)
    setBusyAction('analyze')
    try {
      await studioApi.analyzeAudio(activeSlug)
      setSectionRefineInfo(null)
      await loadProjectData(activeSlug)
      setProjects(await studioApi.listProjects())
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusyAction(null)
    }
  }

  async function handleGenerateStoryboard() {
    if (!activeSlug) return
    setBannerError(null)
    setBusyAction('generate')
    try {
      const sb = await studioApi.generateStoryboard(activeSlug, { activate: true, snap_beats: true })
      setStoryboardData(sb)
      if (sb.resolved_shots.length) {
        setSelectedShotId(sb.resolved_shots[0].id)
      }
      setActiveStep(2)
      setProjects(await studioApi.listProjects())
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusyAction(null)
    }
  }

  async function handleSaveShots(shots: Shot[], saveAsNew = false) {
    if (!activeSlug) return
    setBannerError(null)
    setBusyAction('save')
    try {
      const sb = await studioApi.saveStoryboard(activeSlug, { shots, save_as_new: saveAsNew })
      setStoryboardData(sb)
      setProjects(await studioApi.listProjects())
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusyAction(null)
    }
  }

  async function handleActivateVariant(variantId: string) {
    if (!activeSlug) return
    setBannerError(null)
    try {
      const sb = await studioApi.activateVariant(activeSlug, variantId)
      setStoryboardData(sb)
      if (sb.resolved_shots.length) {
        setSelectedShotId(sb.resolved_shots[0].id)
      }
      setProjects(await studioApi.listProjects())
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    }
  }

  async function handleLogin(username: string, password: string) {
    const res = await studioApi.login(username, password)
    setBannerError(null)
    setAuthenticated(res.authenticated)
    setAuthUsername(res.username)
  }

  async function handleLogout() {
    await studioApi.logout().catch(() => undefined)
    setAuthenticated(false)
    setAuthUsername(null)
    setProjects([])
    setActiveSlug(null)
    setProjectDetail(null)
    setStoryboardData(null)
  }

  const shots = storyboardData?.resolved_shots ?? []
  const selectedShot = useMemo(
    () => shots.find((s) => s.id === selectedShotId) ?? shots[0] ?? null,
    [shots, selectedShotId],
  )
  const activeMode = useMemo(
    () => modes.find((m) => m.id === projectDetail?.project.mode),
    [modes, projectDetail?.project.mode],
  )
  const audioUrl = useMemo(() => {
    if (!activeSlug || !projectDetail?.project.audio_file) return null
    return `/api/projects/${activeSlug}/media/${projectDetail.project.audio_file}`
  }, [activeSlug, projectDetail?.project.audio_file])

  if (!authReady) {
    return (
      <div className="flex h-screen items-center justify-center bg-canvas text-xs text-muted">
        正在初始化 MV 导演台...
      </div>
    )
  }

  if (authEnabled && !authenticated) {
    return <LoginScreen onLogin={handleLogin} />
  }

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-canvas text-ink">
      <TopPipelineBar
        projects={projects}
        activeSlug={activeSlug}
        activeStep={activeStep}
        activeVariant={storyboardData?.active_variant ?? null}
        variants={storyboardData?.variants ?? []}
        shots={shots}
        modelsStatus={modelsStatus}
        wsConnected={wsConnected}
        lastExternalSyncAt={lastExternalSyncAt}
        batchView={batchView}
        authEnabled={authEnabled}
        authUsername={authUsername}
        onSelectProject={(slug) => setActiveSlug(slug)}
        onOpenCreate={() => {
          setBannerError(null)
          setCreateOpen(true)
        }}
        onOpenManage={handleOpenManage}
        onSelectStep={setActiveStep}
        onActivateVariant={handleActivateVariant}
        onOpenDiff={() => setDiffOpen(true)}
        onToggleBatchView={() => setBatchView((v) => !v)}
        onLogout={handleLogout}
      />

      {bannerError && (
        <div className="flex items-center justify-between border-b border-rose-500/40 bg-rose-500/10 px-4 py-1.5 text-xs text-rose-300">
          <span>{bannerError}</span>
          <button type="button" onClick={() => setBannerError(null)} className="underline">
            忽略
          </button>
        </div>
      )}

      {/* Main Content */}
      {!activeSlug || !projectDetail ? (
        <ProjectLauncher
          open={createOpen}
          isEmptyState={projects.length === 0}
          modes={modes}
          submitting={busyAction === 'create'}
          error={bannerError}
          onClose={() => setCreateOpen(false)}
          onCreate={handleCreateProject}
        />
      ) : batchView ? (
        <main className="min-h-0 flex-1 overflow-hidden">
          <BatchTableView
            shots={shots}
            selectedShotId={selectedShotId}
            busyAction={busyAction}
            onSelectShot={handleSelectShot}
            onSaveShots={handleSaveShots}
          />
        </main>
      ) : (
        <main className="flex min-h-0 flex-1 flex-col overflow-hidden">
          {/* Upper Viewport: Left Progressive Player + Right Inspector */}
          <div className="grid min-h-0 flex-1 grid-cols-1 lg:grid-cols-12">
            <div className="min-h-0 lg:col-span-7 xl:col-span-8">
              <ProgressivePlayer
                audioUrl={audioUrl}
                aspectRatio={projectDetail.project.aspect_ratio}
                music={projectDetail.music}
                shots={shots}
                currentTime={currentTime}
                isPlaying={isPlaying}
                selectedShotId={selectedShotId}
                audioRef={audioRef}
                onTimeUpdate={setCurrentTime}
                onPlayingChange={setIsPlaying}
                onSeek={handleSeek}
                onSelectShot={handleSelectShot}
              />
            </div>

            <div className="min-h-0 lg:col-span-5 xl:col-span-4">
              <InspectorPanel
                step={activeStep}
                project={projectDetail.project}
                brief={projectDetail.brief}
                mode={activeMode}
                music={projectDetail.music}
                sectionHistory={projectDetail.section_history ?? null}
                shots={shots}
                selectedShot={selectedShot}
                validation={storyboardData?.validation ?? null}
                currentTime={currentTime}
                busyAction={busyAction}
                onSeek={handleSeek}
                onSaveBrief={handleSaveBrief}
                onSaveSections={handleSaveSections}
                onRollbackSections={handleRollbackSections}
                onRefineSections={handleRefineSections}
                onAnalyzeAudio={handleAnalyzeAudio}
                sectionRefineInfo={
                  sectionRefineInfo?.slug === activeSlug ? sectionRefineInfo : null
                }
                onDismissRefineInfo={() => setSectionRefineInfo(null)}
                onGenerateStoryboard={handleGenerateStoryboard}
                onSaveShots={handleSaveShots}
                onSelectShotId={(id) => setSelectedShotId(id)}
              />
            </div>
          </div>

          {/* Lower Timeline: Waveform + Section Ribbon + Shot Cards */}
          <TimelineTrack
            audioUrl={audioUrl}
            audioRef={audioRef}
            music={projectDetail.music}
            shots={shots}
            currentTime={currentTime}
            selectedShotId={selectedShotId}
            onSeek={handleSeek}
            onSelectShot={handleSelectShot}
          />
        </main>
      )}

      {createOpen && activeSlug && (
        <ProjectLauncher
          open={createOpen}
          isEmptyState={false}
          modes={modes}
          submitting={busyAction === 'create'}
          error={bannerError}
          onClose={() => setCreateOpen(false)}
          onCreate={handleCreateProject}
        />
      )}

      {activeSlug && (
        <VariantDiffModal
          open={diffOpen}
          slug={activeSlug}
          variants={storyboardData?.variants ?? []}
          activeVariant={storyboardData?.active_variant ?? null}
          onClose={() => setDiffOpen(false)}
        />
      )}

      <ProjectManagerModal
        open={manageOpen}
        projects={allProjects}
        activeSlug={activeSlug}
        busySlug={managingSlug}
        onClose={() => setManageOpen(false)}
        onSelectProject={(slug) => setActiveSlug(slug)}
        onToggleArchive={handleToggleArchive}
        onDeleteProject={handleDeleteProject}
      />
    </div>
  )
}

export default App
