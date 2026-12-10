import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { setUnauthorizedHandler, studioApi } from './api/client'
import { AutopilotModal } from './components/AutopilotModal'
import { BatchTableView } from './components/BatchTableView'
import { BriefCoCreateModal } from './components/BriefCoCreateModal'
import { InspectorPanel } from './components/InspectorPanel'
import { KeyframePromptCoCreateModal } from './components/KeyframePromptCoCreateModal'
import { LoginScreen } from './components/LoginScreen'
import { ProgressivePlayer } from './components/ProgressivePlayer'
import { ProjectLauncher } from './components/ProjectLauncher'
import { ProjectManagerModal } from './components/ProjectManagerModal'
import { ReferenceLibraryModal } from './components/ReferenceLibraryModal'
import { ReplaceMediaModal } from './components/ReplaceMediaModal'
import { StoryboardRegenModal } from './components/StoryboardRegenModal'
import { TimelineTrack } from './components/TimelineTrack'
import { TopPipelineBar } from './components/TopPipelineBar'
import { VariantDiffModal } from './components/VariantDiffModal'
import { VideoPromptCoCreateModal } from './components/VideoPromptCoCreateModal'
import type {
  AutopilotConfig,
  AutopilotJobState,
  BriefConfig,
  KeyframeItem,
  KeyframeStrategy,
  ModeConfig,
  ModelServiceStatus,
  MusicSection,
  PipelineStep,
  ProjectDetailResponse,
  ProjectSummary,
  RefCandidateItem,
  RefRole,
  ResolvedShot,
  Shot,
  StoryboardResponse,
  TransitionType,
  VideoJobState,
  VideoQualityPreset,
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
  const [replaceMediaOpen, setReplaceMediaOpen] = useState(false)
  const [manageOpen, setManageOpen] = useState(false)
  const [managingSlug, setManagingSlug] = useState<string | null>(null)
  const [diffOpen, setDiffOpen] = useState(false)
  const [briefCoCreateOpen, setBriefCoCreateOpen] = useState(false)
  const [coCreateSeedBrief, setCoCreateSeedBrief] = useState<BriefConfig | null>(null)
  const [storyboardRegenOpen, setStoryboardRegenOpen] = useState(false)
  const [refPlanOpen, setRefPlanOpen] = useState(false)
  const [promptCoCreateTarget, setPromptCoCreateTarget] = useState<{
    shotId: string
    keyframeId: string
  } | null>(null)
  const [videoPromptCoCreateShotId, setVideoPromptCoCreateShotId] = useState<string | null>(null)
  const [keyframeRecommendInfo, setKeyframeRecommendInfo] = useState<{
    slug: string
    shotId: string
    summary: string
    model: string
  } | null>(null)
  const [lastGenInfoByKf, setLastGenInfoByKf] = useState<
    Record<string, { usedReferenceCount: number; autoFusedReferences: boolean }>
  >({})
  const [videoJobs, setVideoJobs] = useState<VideoJobState[]>([])
  const [autopilotJob, setAutopilotJob] = useState<AutopilotJobState | null>(null)
  const [autopilotOpen, setAutopilotOpen] = useState(false)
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
  const completedJobIdsRef = useRef<Set<string>>(new Set())
  const lastAutopilotSigRef = useRef<string>('')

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
      const [detail, sb, jobsRes, autoRes] = await Promise.all([
        studioApi.getProject(slug),
        studioApi.getStoryboard(slug),
        studioApi.listVideoJobs(slug).catch(() => ({ jobs: [] as VideoJobState[] })),
        studioApi.getAutopilotStatus(slug).catch(() => ({ job: null as AutopilotJobState | null })),
      ])
      setProjectDetail(detail)
      setStoryboardData(sb)
      setVideoJobs(jobsRes.jobs)
      setAutopilotJob(autoRes.job)
      for (const j of jobsRes.jobs) {
        if (j.status === 'completed') {
          completedJobIdsRef.current.add(j.job_id)
        }
      }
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
    setBriefCoCreateOpen(false)
    setPromptCoCreateTarget(null)
    setVideoPromptCoCreateShotId(null)
    setStoryboardRegenOpen(false)
    setReplaceMediaOpen(false)
    setRefPlanOpen(false)
    setKeyframeRecommendInfo(null)
    setVideoJobs([])
    setAutopilotJob(null)
    setAutopilotOpen(false)
    completedJobIdsRef.current.clear()
    lastAutopilotSigRef.current = ''
    loadProjectData(activeSlug)
  }, [authReady, authenticated, activeSlug, loadProjectData])

  const autopilotRunning = autopilotJob?.status === 'running'

  useEffect(() => {
    if (!authReady || !authenticated || !activeSlug || !autopilotRunning) return
    let cancelled = false
    const poll = async () => {
      try {
        const { job } = await studioApi.getAutopilotStatus(activeSlug)
        if (cancelled || !job) return
        setAutopilotJob(job)
        const sig = `${job.status}:${job.progress_pct}:${job.stages
          .map((s) => `${s.status}-${s.done_count}`)
          .join(',')}`
        if (sig !== lastAutopilotSigRef.current) {
          lastAutopilotSigRef.current = sig
          const [detail, sb, jobsRes] = await Promise.all([
            studioApi.getProject(activeSlug),
            studioApi.getStoryboard(activeSlug),
            studioApi.listVideoJobs(activeSlug).catch(() => ({ jobs: [] as VideoJobState[] })),
          ])
          if (!cancelled) {
            setProjectDetail(detail)
            setStoryboardData(sb)
            setVideoJobs(jobsRes.jobs)
            studioApi.listProjects().then(setProjects).catch(() => undefined)
          }
        }
      } catch {
        // silent retry on next poll tick
      }
    }
    const timer = window.setInterval(poll, 2000)
    return () => {
      cancelled = true
      window.clearInterval(timer)
    }
  }, [authReady, authenticated, activeSlug, autopilotRunning])

  const hasActiveVideoJobs = useMemo(
    () => videoJobs.some((j) => j.status === 'queued' || j.status === 'running'),
    [videoJobs],
  )

  useEffect(() => {
    if (!authReady || !authenticated || !activeSlug || !hasActiveVideoJobs) return
    let cancelled = false
    const poll = async () => {
      try {
        const { jobs } = await studioApi.listVideoJobs(activeSlug)
        if (cancelled) return
        setVideoJobs(jobs)
        let shouldRefreshStoryboard = false
        for (const j of jobs) {
          if (j.status === 'completed' && !completedJobIdsRef.current.has(j.job_id)) {
            completedJobIdsRef.current.add(j.job_id)
            shouldRefreshStoryboard = true
          }
        }
        if (shouldRefreshStoryboard) {
          const sb = await studioApi.getStoryboard(activeSlug)
          if (!cancelled) {
            setStoryboardData(sb)
            studioApi.listProjects().then(setProjects).catch(() => undefined)
          }
        }
      } catch {
        // silent retry on next poll interval
      }
    }
    const timer = window.setInterval(poll, 2500)
    return () => {
      cancelled = true
      window.clearInterval(timer)
    }
  }, [authReady, authenticated, activeSlug, hasActiveVideoJobs])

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

  async function handleDeleteSectionSnapshot(versionId: string) {
    if (!activeSlug) return
    setBannerError(null)
    setBusyAction('delete_section_history')
    try {
      const res = await studioApi.deleteSectionSnapshot(activeSlug, versionId)
      setSectionRefineInfo(null)
      setProjectDetail((prev) =>
        prev
          ? {
              ...prev,
              music: res.music ?? prev.music,
              section_history: res.section_history,
            }
          : prev,
      )
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusyAction(null)
    }
  }

  async function handleClearSectionHistory(keepActive: boolean) {
    if (!activeSlug) return
    setBannerError(null)
    setBusyAction('clear_section_history')
    try {
      const res = await studioApi.clearSectionHistory(activeSlug, keepActive)
      setProjectDetail((prev) =>
        prev ? { ...prev, section_history: res.section_history } : prev,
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

  async function handleReplaceMedia(form: FormData) {
    if (!activeSlug) return
    setBannerError(null)
    setBusyAction('replace_media')
    let replaced = false
    try {
      await studioApi.replaceProjectMedia(activeSlug, form)
      replaced = true
      setReplaceMediaOpen(false)
      setCurrentTime(0)
      setIsPlaying(false)
      setSelectedShotId(null)
      setSectionRefineInfo(null)
      setActiveStep(1)
      await loadProjectData(activeSlug)
      await studioApi.analyzeAudio(activeSlug)
      await loadProjectData(activeSlug)
      await refreshProjectLists()
    } catch (err) {
      if (replaced) {
        await loadProjectData(activeSlug)
        await refreshProjectLists().catch(() => undefined)
      }
      setBannerError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusyAction(null)
    }
  }

  async function handleGenerateStoryboard(opts?: {
    directorFeedback?: string
    targetSectionIds?: string[]
    referenceCurrentStoryboard?: boolean
    snapBeats?: boolean
  }) {
    if (!activeSlug) return
    setBannerError(null)
    setBusyAction('generate')
    try {
      const sb = await studioApi.generateStoryboard(activeSlug, {
        activate: true,
        snap_beats: opts?.snapBeats ?? true,
        ...(opts?.directorFeedback ? { director_feedback: opts.directorFeedback } : {}),
        ...(opts?.targetSectionIds?.length ? { target_section_ids: opts.targetSectionIds } : {}),
        ...(opts?.referenceCurrentStoryboard !== undefined
          ? { reference_current_storyboard: opts.referenceCurrentStoryboard }
          : {}),
      })
      setStoryboardData(sb)
      const freshDetail = await studioApi.getProject(activeSlug).catch(() => null)
      if (freshDetail) setProjectDetail(freshDetail)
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
      const freshDetail = await studioApi.getProject(activeSlug).catch(() => null)
      if (freshDetail) setProjectDetail(freshDetail)
      setProjects(await studioApi.listProjects())
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusyAction(null)
    }
  }

  async function handleApproveStoryboard(approved: boolean, advanceToStep3 = false) {
    if (!activeSlug) return
    setBannerError(null)
    setBusyAction('approve_storyboard')
    try {
      const sb = await studioApi.approveStoryboard(activeSlug, approved)
      setStoryboardData(sb)
      if (sb.project) {
        setProjectDetail((prev) => (prev ? { ...prev, project: sb.project! } : prev))
      }
      if (approved && advanceToStep3) {
        setBatchView(false)
        setActiveStep(3)
      }
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusyAction(null)
    }
  }

  async function handleSetStageLock(step: 1 | 2 | 3 | 4, locked: boolean) {
    if (!activeSlug) return
    setBannerError(null)
    setBusyAction(`stage_lock:${step}`)
    try {
      const res = await studioApi.setStageLock(activeSlug, step, {
        locked,
        unlock_downstream: true,
      })
      setProjectDetail((prev) => (prev ? { ...prev, project: res.project } : prev))
      setStoryboardData(res.storyboard)
      if (locked && step < 5) {
        setBatchView(false)
        setActiveStep((step + 1) as PipelineStep)
      }
      studioApi.listProjects().then(setProjects).catch(() => undefined)
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusyAction(null)
    }
  }

  async function handleConfirmAllKeyframes() {
    if (!activeSlug) return
    setBannerError(null)
    setBusyAction('confirm_all_kfs')
    try {
      const res = await studioApi.confirmAllKeyframes(activeSlug)
      setStoryboardData(res)
      studioApi.listProjects().then(setProjects).catch(() => undefined)
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusyAction(null)
    }
  }

  async function handleStartAutopilot(config: AutopilotConfig) {
    if (!activeSlug) return
    setBannerError(null)
    setBusyAction('autopilot_start')
    try {
      const res = await studioApi.startAutopilot(activeSlug, config)
      lastAutopilotSigRef.current = ''
      setAutopilotJob(res.job)
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusyAction(null)
    }
  }

  async function handleCancelAutopilot() {
    if (!activeSlug) return
    setBannerError(null)
    try {
      const res = await studioApi.cancelAutopilot(activeSlug)
      if (res.job) setAutopilotJob(res.job)
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    }
  }

  async function handleUpdateShotKeyframes(
    shotId: string,
    payload: { keyframe_strategy?: KeyframeStrategy; keyframes: KeyframeItem[] },
  ) {
    if (!activeSlug) return
    setBannerError(null)
    setBusyAction('save_keyframes')
    try {
      const sb = await studioApi.updateShotKeyframes(activeSlug, shotId, payload)
      setStoryboardData(sb)
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusyAction(null)
    }
  }

  async function handleRecommendShotKeyframes(shotId: string) {
    if (!activeSlug) return
    setBannerError(null)
    setBusyAction('recommend_keyframes')
    try {
      const res = await studioApi.recommendShotKeyframes(activeSlug, shotId)
      setStoryboardData(res)
      setKeyframeRecommendInfo({
        slug: activeSlug,
        shotId,
        summary: res.summary,
        model: res.model,
      })
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusyAction(null)
    }
  }

  async function handleGenerateKeyframePrompt(shotId: string, kfId: string, desc: string) {
    if (!activeSlug) return
    setBannerError(null)
    setBusyAction(`prompt:${kfId}`)
    try {
      const res = await studioApi.generateKeyframePrompt(activeSlug, shotId, kfId, {
        desc,
        confirm_desc: true,
      })
      setStoryboardData(res)
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusyAction(null)
    }
  }

  async function handleGenerateAllShotPrompts(shotId: string, overwrite = false) {
    if (!activeSlug) return
    setBannerError(null)
    setBusyAction('generate_all_prompts')
    try {
      const res = await studioApi.generateAllShotPrompts(activeSlug, shotId, { overwrite })
      setStoryboardData(res)
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusyAction(null)
    }
  }

  async function handleGenerateKeyframeImage(
    shotId: string,
    kfId: string,
    prompt?: string,
    useReference = true,
  ) {
    if (!activeSlug) return
    setBannerError(null)
    setBusyAction(`gen_img:${kfId}`)
    try {
      const res = await studioApi.generateKeyframeImage(activeSlug, shotId, kfId, {
        ...(prompt ? { prompt } : {}),
        use_reference: useReference,
      })
      setStoryboardData(res)
      setLastGenInfoByKf((prev) => ({
        ...prev,
        [kfId]: {
          usedReferenceCount: res.used_reference_count ?? 0,
          autoFusedReferences: Boolean(res.auto_fused_references),
        },
      }))
      studioApi.listProjects().then(setProjects).catch(() => undefined)
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusyAction(null)
    }
  }

  async function handleGenerateShotKeyframeImages(shotId: string, overwrite = false) {
    if (!activeSlug) return
    setBannerError(null)
    setBusyAction('gen_shot_imgs')
    try {
      const res = await studioApi.generateShotKeyframeImages(activeSlug, shotId, {
        only_confirmed: true,
        overwrite,
        use_reference: true,
      })
      setStoryboardData(res)
      studioApi.listProjects().then(setProjects).catch(() => undefined)
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusyAction(null)
    }
  }

  async function handleUploadKeyframeReference(shotId: string, kfId: string, files: File[]) {
    if (!activeSlug || files.length === 0) return
    setBannerError(null)
    setBusyAction(`ref_up:${kfId}`)
    try {
      const res = await studioApi.uploadKeyframeReference(activeSlug, shotId, kfId, files, {
        autoUpscale: true,
      })
      setStoryboardData(res)
      studioApi.listProjects().then(setProjects).catch(() => undefined)
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusyAction(null)
    }
  }

  async function handleSearchKeyframeReferences(
    shotId: string,
    kfId: string,
    query?: string,
  ): Promise<RefCandidateItem[]> {
    if (!activeSlug) return []
    setBannerError(null)
    setBusyAction(`ref_search:${kfId}`)
    try {
      const res = await studioApi.searchKeyframeReferences(activeSlug, shotId, kfId, {
        query,
        limit: 12,
      })
      setStoryboardData(res)
      return res.candidates
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
      return []
    } finally {
      setBusyAction(null)
    }
  }

  async function handleSelectWebReference(
    shotId: string,
    kfId: string,
    candidate: RefCandidateItem,
    label?: string,
  ) {
    if (!activeSlug) return
    setBannerError(null)
    setBusyAction(`ref_web:${kfId}`)
    try {
      const res = await studioApi.selectWebReference(activeSlug, shotId, kfId, {
        url: candidate.url_or_path,
        thumb_url: candidate.thumb_url,
        source: candidate.source,
        auto_upscale: true,
        ...(label?.trim() ? { label: label.trim() } : {}),
      })
      setStoryboardData(res)
      studioApi.listProjects().then(setProjects).catch(() => undefined)
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusyAction(null)
    }
  }

  async function handleSelectGalleryReference(
    shotId: string,
    kfId: string,
    galleryPath: string,
    label?: string,
  ) {
    if (!activeSlug) return
    setBannerError(null)
    setBusyAction(`ref_gal:${kfId}`)
    try {
      const res = await studioApi.selectGalleryReferenceForKeyframe(activeSlug, shotId, kfId, {
        gallery_path: galleryPath,
        auto_upscale: true,
        ...(label?.trim() ? { label: label.trim() } : {}),
      })
      setStoryboardData(res)
      studioApi.listProjects().then(setProjects).catch(() => undefined)
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusyAction(null)
    }
  }

  async function handleUpdateKeyframeReference(
    shotId: string,
    kfId: string,
    refId: string,
    payload: { label?: string; role?: RefRole; move?: 'up' | 'down' },
  ) {
    if (!activeSlug) return
    setBannerError(null)
    setBusyAction(`ref_patch:${kfId}:${refId}`)
    try {
      const res = await studioApi.updateKeyframeReference(activeSlug, shotId, kfId, refId, payload)
      setStoryboardData(res)
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusyAction(null)
    }
  }

  async function handleUpscaleKeyframeReference(shotId: string, kfId: string, refId?: string) {
    if (!activeSlug) return
    setBannerError(null)
    setBusyAction(`ref_upscale:${kfId}`)
    try {
      const res = await studioApi.upscaleKeyframeReference(activeSlug, shotId, kfId, refId)
      setStoryboardData(res)
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusyAction(null)
    }
  }

  async function handleClearKeyframeReference(shotId: string, kfId: string, refId?: string) {
    if (!activeSlug) return
    setBannerError(null)
    setBusyAction(`ref_del:${kfId}`)
    try {
      const res = await studioApi.clearKeyframeReference(activeSlug, shotId, kfId, refId)
      setStoryboardData(res)
      studioApi.listProjects().then(setProjects).catch(() => undefined)
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusyAction(null)
    }
  }

  async function handleSelectKeyframeImage(
    shotId: string,
    kfId: string,
    selectedKeyframe: string | null,
    confirm: boolean,
  ) {
    if (!activeSlug) return
    setBannerError(null)
    setBusyAction(`kf_img_sel:${kfId}`)
    try {
      const res = await studioApi.selectKeyframeImage(activeSlug, shotId, kfId, {
        selected_keyframe: selectedKeyframe,
        confirm,
      })
      setStoryboardData(res)
      studioApi.listProjects().then(setProjects).catch(() => undefined)
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusyAction(null)
    }
  }

  async function handleGenerateShotVideo(
    shotId: string,
    payload: {
      prompt?: string
      quality_preset?: VideoQualityPreset
      require_confirmed_keyframes?: boolean
    } = {},
  ) {
    if (!activeSlug) return
    setBannerError(null)
    setBusyAction(`video_gen:${shotId}`)
    try {
      await studioApi.generateShotVideo(activeSlug, shotId, {
        ...payload,
        require_confirmed_keyframes: payload.require_confirmed_keyframes ?? true,
      })
      const { jobs } = await studioApi.listVideoJobs(activeSlug)
      setVideoJobs(jobs)
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusyAction(null)
    }
  }

  async function handleBatchGenerateVideos(
    payload: {
      shot_ids?: string[]
      quality_preset?: VideoQualityPreset
      overwrite?: boolean
      require_confirmed_keyframes?: boolean
    } = {},
  ) {
    if (!activeSlug) return
    setBannerError(null)
    setBusyAction('video_batch')
    try {
      const res = await studioApi.generateBatchVideos(activeSlug, {
        ...payload,
        require_confirmed_keyframes: payload.require_confirmed_keyframes ?? true,
      })
      const { jobs } = await studioApi.listVideoJobs(activeSlug)
      setVideoJobs(jobs)
      if (res.queued_count === 0 && res.skipped.length > 0) {
        setBannerError(`暂无可排队的镜头：${res.skipped[0]?.reason || '请先在第 3 步生成并确认关键帧图片'}`)
      }
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusyAction(null)
    }
  }

  async function handleCancelVideoJob(jobId: string) {
    if (!activeSlug) return
    setBannerError(null)
    try {
      await studioApi.cancelVideoJob(activeSlug, jobId)
      const [{ jobs }, sb] = await Promise.all([
        studioApi.listVideoJobs(activeSlug),
        studioApi.getStoryboard(activeSlug),
      ])
      setVideoJobs(jobs)
      setStoryboardData(sb)
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    }
  }

  async function handleUpdateShotVideo(
    shotId: string,
    payload: {
      prompt?: string
      quality_preset?: VideoQualityPreset
      selected_aligned_mp4?: string
      transition_in?: TransitionType
      transition_out?: TransitionType
      transition_duration_s?: number
    },
  ) {
    if (!activeSlug) return
    setBannerError(null)
    setBusyAction(`video_upd:${shotId}`)
    try {
      const res = await studioApi.updateShotVideo(activeSlug, shotId, payload)
      setStoryboardData(res)
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusyAction(null)
    }
  }

  async function handleDeleteShotVideo(shotId: string) {
    if (!activeSlug) return
    setBannerError(null)
    setBusyAction(`video_del:${shotId}`)
    try {
      const res = await studioApi.deleteShotVideo(activeSlug, shotId)
      setStoryboardData(res)
      studioApi.listProjects().then(setProjects).catch(() => undefined)
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusyAction(null)
    }
  }

  const handlePreviewShotInPlayer = useCallback((shot: ResolvedShot) => {
    setSelectedShotId(shot.id)
    const target = Math.max(0, shot.start_s + 0.01)
    const audio = audioRef.current
    if (audio) {
      audio.currentTime = target
      audio.play().catch(() => undefined)
    }
    setCurrentTime(target)
    setIsPlaying(true)
  }, [])

  async function handleActivateVariant(variantId: string) {
    if (!activeSlug) return
    setBannerError(null)
    try {
      const sb = await studioApi.activateVariant(activeSlug, variantId)
      setStoryboardData(sb)
      const freshDetail = await studioApi.getProject(activeSlug).catch(() => null)
      if (freshDetail) setProjectDetail(freshDetail)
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
    return `/api/projects/${activeSlug}/media/${projectDetail.project.audio_file}?v=${encodeURIComponent(projectDetail.project.updated_at)}`
  }, [activeSlug, projectDetail?.project.audio_file, projectDetail?.project.updated_at])

  const activeVideoJobCount = useMemo(
    () => videoJobs.filter((j) => j.status === 'queued' || j.status === 'running').length,
    [videoJobs],
  )
  const playerCurrentShotJob = useMemo(() => {
    if (!shots.length) return null
    const cur =
      shots.find((s) => currentTime >= s.start_s && currentTime < s.end_s) ?? shots[0] ?? null
    if (!cur) return null
    return (
      videoJobs.find(
        (j) => j.shot_id === cur.id && (j.status === 'queued' || j.status === 'running'),
      ) ?? null
    )
  }, [shots, currentTime, videoJobs])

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
        storyboardApproved={Boolean(storyboardData?.storyboard?.approved)}
        stageLocks={projectDetail?.project.stage_locks}
        autopilotJob={autopilotJob}
        variants={storyboardData?.variants ?? []}
        shots={shots}
        modelsStatus={modelsStatus}
        wsConnected={wsConnected}
        lastExternalSyncAt={lastExternalSyncAt}
        batchView={batchView}
        activeVideoJobCount={activeVideoJobCount}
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
        onOpenAutopilot={() => setAutopilotOpen(true)}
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
            storyboardApproved={Boolean(storyboardData?.storyboard?.approved)}
            busyAction={busyAction}
            onSelectShot={handleSelectShot}
            onSaveShots={handleSaveShots}
            onApproveStoryboard={handleApproveStoryboard}
            onGoToStep={(s) => {
              setBatchView(false)
              setActiveStep(s)
            }}
          />
        </main>
      ) : (
        <main className="flex min-h-0 flex-1 flex-col overflow-hidden">
          {/* Upper Viewport: Left Progressive Player + Right Inspector (3 columns in Step 3) */}
          <div
            className={
              activeStep === 3
                ? 'grid min-h-0 flex-1 grid-cols-1 lg:grid-cols-[minmax(300px,3.8fr)_minmax(660px,8.2fr)]'
                : 'grid min-h-0 flex-1 grid-cols-1 lg:grid-cols-12'
            }
          >
            <div
              className={
                activeStep === 3
                  ? 'min-h-0 overflow-hidden'
                  : 'min-h-0 lg:col-span-7 xl:col-span-8'
              }
            >
              <ProgressivePlayer
                audioUrl={audioUrl}
                aspectRatio={projectDetail.project.aspect_ratio}
                music={projectDetail.music}
                shots={shots}
                currentTime={currentTime}
                isPlaying={isPlaying}
                selectedShotId={selectedShotId}
                activeVideoJob={playerCurrentShotJob}
                compact={activeStep === 3}
                audioRef={audioRef}
                onTimeUpdate={setCurrentTime}
                onPlayingChange={setIsPlaying}
                onSeek={handleSeek}
                onSelectShot={handleSelectShot}
              />
            </div>

            <div
              className={
                activeStep === 3
                  ? 'min-h-0 overflow-hidden'
                  : 'min-h-0 lg:col-span-5 xl:col-span-4'
              }
            >
              <InspectorPanel
                step={activeStep}
                project={projectDetail.project}
                brief={projectDetail.brief}
                mode={activeMode}
                music={projectDetail.music}
                sectionHistory={projectDetail.section_history ?? null}
                storyboard={storyboardData?.storyboard ?? null}
                stageLocks={projectDetail.project.stage_locks}
                shots={shots}
                selectedShot={selectedShot}
                validation={storyboardData?.validation ?? null}
                currentTime={currentTime}
                busyAction={busyAction}
                onSeek={handleSeek}
                onSaveBrief={handleSaveBrief}
                onOpenBriefCoCreate={(currentDraft) => {
                  setCoCreateSeedBrief(currentDraft)
                  setBriefCoCreateOpen(true)
                }}
                onSaveSections={handleSaveSections}
                onRollbackSections={handleRollbackSections}
                onDeleteSectionSnapshot={handleDeleteSectionSnapshot}
                onClearSectionHistory={handleClearSectionHistory}
                onRefineSections={handleRefineSections}
                onAnalyzeAudio={handleAnalyzeAudio}
                onOpenReplaceMedia={() => {
                  setBannerError(null)
                  if (autopilotRunning || hasActiveVideoJobs) {
                    setBannerError('当前有视频或全自动制作任务正在运行，请完成或取消后再更换歌曲与歌词。')
                    return
                  }
                  setReplaceMediaOpen(true)
                }}
                sectionRefineInfo={
                  sectionRefineInfo?.slug === activeSlug ? sectionRefineInfo : null
                }
                onDismissRefineInfo={() => setSectionRefineInfo(null)}
                onGenerateStoryboard={() => handleGenerateStoryboard()}
                onOpenStoryboardRegen={() => setStoryboardRegenOpen(true)}
                onSaveShots={handleSaveShots}
                onApproveStoryboard={handleApproveStoryboard}
                keyframeRecommendInfo={
                  keyframeRecommendInfo?.slug === activeSlug
                    ? {
                        shotId: keyframeRecommendInfo.shotId,
                        summary: keyframeRecommendInfo.summary,
                        model: keyframeRecommendInfo.model,
                      }
                    : null
                }
                onDismissKeyframeRecommendInfo={() => setKeyframeRecommendInfo(null)}
                onRecommendShotKeyframes={handleRecommendShotKeyframes}
                onUpdateShotKeyframes={handleUpdateShotKeyframes}
                onGenerateKeyframePrompt={handleGenerateKeyframePrompt}
                onGenerateAllShotPrompts={handleGenerateAllShotPrompts}
                onGenerateKeyframeImage={handleGenerateKeyframeImage}
                onGenerateShotKeyframeImages={handleGenerateShotKeyframeImages}
                onUploadKeyframeReference={handleUploadKeyframeReference}
                onSearchKeyframeReferences={handleSearchKeyframeReferences}
                onSelectWebReference={handleSelectWebReference}
                onSelectGalleryReference={handleSelectGalleryReference}
                onOpenRefLibrary={() => setRefPlanOpen(true)}
                onUpdateKeyframeReference={handleUpdateKeyframeReference}
                onUpscaleKeyframeReference={handleUpscaleKeyframeReference}
                onClearKeyframeReference={handleClearKeyframeReference}
                keyframeGenInfoById={lastGenInfoByKf}
                onOpenPromptCoCreate={(shotId, keyframeId) =>
                  setPromptCoCreateTarget({ shotId, keyframeId })
                }
                onSelectKeyframeImage={handleSelectKeyframeImage}
                onGoToStep={setActiveStep}
                onSelectShotId={(id) => setSelectedShotId(id)}
                videoJobs={videoJobs}
                onPreviewShotInPlayer={handlePreviewShotInPlayer}
                onGenerateShotVideo={handleGenerateShotVideo}
                onBatchGenerateVideos={handleBatchGenerateVideos}
                onCancelVideoJob={handleCancelVideoJob}
                onUpdateShotVideo={handleUpdateShotVideo}
                onDeleteShotVideo={handleDeleteShotVideo}
                onOpenVideoPromptCoCreate={(shotId) => setVideoPromptCoCreateShotId(shotId)}
                onToggleStageLock={handleSetStageLock}
                onConfirmAllKeyframes={handleConfirmAllKeyframes}
                onOpenAutopilot={() => setAutopilotOpen(true)}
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

      {activeSlug && projectDetail && replaceMediaOpen && (
        <ReplaceMediaModal
          open={replaceMediaOpen}
          project={projectDetail.project}
          currentLyricsText={projectDetail.lyrics_text}
          submitting={busyAction === 'replace_media'}
          error={bannerError}
          onClose={() => {
            setReplaceMediaOpen(false)
            setBannerError(null)
          }}
          onReplace={handleReplaceMedia}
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

      {activeSlug && projectDetail && (
        <BriefCoCreateModal
          open={briefCoCreateOpen}
          slug={activeSlug}
          projectTitle={projectDetail.project.title}
          modeName={activeMode?.name || projectDetail.project.mode}
          music={projectDetail.music}
          initialBrief={coCreateSeedBrief ?? projectDetail.brief}
          onClose={() => setBriefCoCreateOpen(false)}
          onApplyBrief={async (updatedBrief) => {
            await handleSaveBrief(updatedBrief)
          }}
        />
      )}

      {activeSlug && projectDetail && promptCoCreateTarget && (() => {
        const targetShot = shots.find((s) => s.id === promptCoCreateTarget.shotId) ?? null
        const targetKf =
          targetShot?.keyframes.find((k) => k.id === promptCoCreateTarget.keyframeId) ?? null
        return (
          <KeyframePromptCoCreateModal
            open={true}
            slug={activeSlug}
            shot={targetShot}
            keyframe={targetKf}
            aspectRatio={projectDetail.brief.aspect_ratio || projectDetail.project.aspect_ratio}
            noProtagonist={projectDetail.brief.no_protagonist}
            onClose={() => setPromptCoCreateTarget(null)}
            onApplyPrompt={async (updates) => {
              if (!targetShot || !targetKf) return
              const nextKeyframes = targetShot.keyframes.map((k) =>
                k.id === targetKf.id
                  ? {
                      ...k,
                      desc: updates.desc.trim() ? updates.desc : k.desc,
                      image_prompt: updates.image_prompt,
                      negative_prompt: updates.negative_prompt,
                      prompt_notes: updates.prompt_notes,
                      desc_confirmed: true,
                      prompt_confirmed: true,
                    }
                  : k,
              )
              await handleUpdateShotKeyframes(targetShot.id, {
                keyframe_strategy: targetShot.keyframe_strategy,
                keyframes: nextKeyframes,
              })
            }}
          />
        )
      })()}

      {activeSlug && projectDetail && videoPromptCoCreateShotId && (() => {
        const targetShot = shots.find((s) => s.id === videoPromptCoCreateShotId) ?? null
        return (
          <VideoPromptCoCreateModal
            open={true}
            slug={activeSlug}
            shot={targetShot}
            aspectRatio={projectDetail.brief.aspect_ratio || projectDetail.project.aspect_ratio}
            noProtagonist={projectDetail.brief.no_protagonist}
            currentPrompt={targetShot?.video.prompt ?? ''}
            onClose={() => setVideoPromptCoCreateShotId(null)}
            onApplyPrompt={async (videoPrompt) => {
              if (!targetShot) return
              await handleUpdateShotVideo(targetShot.id, { prompt: videoPrompt })
            }}
          />
        )
      })()}

      {activeSlug && projectDetail && storyboardRegenOpen ? (
        <StoryboardRegenModal
          open={storyboardRegenOpen}
          slug={activeSlug}
          music={projectDetail.music}
          shots={shots}
          validation={storyboardData?.validation ?? null}
          running={busyAction === 'generate'}
          onClose={() => setStoryboardRegenOpen(false)}
          onConfirmGenerate={async (opts) => {
            await handleGenerateStoryboard(opts)
          }}
        />
      ) : null}

      {activeSlug && projectDetail && refPlanOpen ? (
        <ReferenceLibraryModal
          open={refPlanOpen}
          slug={activeSlug}
          shots={shots}
          initialShotId={selectedShotId}
          onClose={() => setRefPlanOpen(false)}
          onStoryboardSynced={(sb) => setStoryboardData(sb)}
          onSelectShot={(shotId) => setSelectedShotId(shotId)}
        />
      ) : null}

      {activeSlug && projectDetail && (
        <AutopilotModal
          open={autopilotOpen}
          projectTitle={projectDetail.project.title}
          hasAudio={Boolean(projectDetail.project.audio_file)}
          stageLocks={projectDetail.project.stage_locks}
          job={autopilotJob}
          starting={busyAction === 'autopilot_start'}
          onClose={() => setAutopilotOpen(false)}
          onStart={handleStartAutopilot}
          onCancel={handleCancelAutopilot}
          onGoToStep={(step) => {
            setAutopilotOpen(false)
            setBatchView(false)
            setActiveStep(step)
          }}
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
        onOpenCreate={() => {
          setManageOpen(false)
          setBannerError(null)
          setCreateOpen(true)
        }}
      />
    </div>
  )
}

export default App
