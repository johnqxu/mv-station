import type {
  AutopilotConfig,
  AutopilotJobState,
  BatchGenerateVideosResponse,
  BriefCoCreateResponse,
  BriefCoCreateSession,
  BriefConfig,
  DiffReport,
  EvalLogEntry,
  ExportConfig,
  ExportJobState,
  ExportRecord,
  ExportWishlistResponse,
  GalleryCandidate,
  GalleryStatusResponse,
  GenerateAllShotPromptsResponse,
  GenerateKeyframeImageResponse,
  GenerateKeyframePromptResponse,
  GenerateShotImagesResponse,
  GenerateShotVideoResponse,
  KeyframeItem,
  KeyframeStrategy,
  MissingRefWishlistResponse,
  ModeConfig,
  ModelServiceStatus,
  MusicSection,
  MusicStructure,
  ProjectAssetItem,
  ProjectAssetLibraryResponse,
  ProjectDetailResponse,
  ProjectSummary,
  PromptCoCreateResponse,
  PromptCoCreateSession,
  RecommendKeyframesResponse,
  RefRole,
  ReferenceActionResponse,
  ReferencePlanResponse,
  ReferencePlanStatus,
  RefineSectionsResponse,
  SearchReferencesResponse,
  SectionHistory,
  SelectKeyframeImageResponse,
  Shot,
  ShotVideoActionResponse,
  StageLockResponse,
  StoryboardCoCreateResponse,
  StoryboardCoCreateSession,
  StoryboardResponse,
  TransitionType,
  ValidationReport,
  VideoJobState,
  VideoPromptCoCreateResponse,
  VideoPromptCoCreateSession,
  VideoQualityPreset,
} from '../types/studio'

export interface AuthStatus {
  auth_enabled: boolean
  authenticated: boolean
  username: string | null
}

let unauthorizedHandler: (() => void) | null = null

export function setUnauthorizedHandler(fn: (() => void) | null) {
  unauthorizedHandler = fn
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    ...init,
    credentials: 'same-origin',
  })
  if (!res.ok) {
    if (res.status === 401 && !url.startsWith('/api/auth/')) {
      unauthorizedHandler?.()
    }
    let msg = `请求失败 (${res.status})`
    try {
      const data = await res.json()
      if (data?.detail) msg = String(data.detail)
    } catch {
      // ignore non-json error bodies
    }
    throw new Error(msg)
  }
  return res.json() as Promise<T>
}

export const studioApi = {
  authMe: () => request<AuthStatus>('/api/auth/me'),
  login: (username: string, password: string) =>
    request<{ authenticated: boolean; username: string }>('/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username, password }),
    }),
  logout: () =>
    request<{ authenticated: boolean }>('/api/auth/logout', { method: 'POST' }),

  getModes: () => request<ModeConfig[]>('/api/modes'),
  getModelsStatus: () => request<ModelServiceStatus[]>('/api/models/status'),
  listProjects: (includeArchived = false) =>
    request<ProjectSummary[]>(`/api/projects?include_archived=${includeArchived ? 'true' : 'false'}`),
  getProject: (slug: string) => request<ProjectDetailResponse>(`/api/projects/${slug}`),

  getProjectAssets: (slug: string) =>
    request<ProjectAssetLibraryResponse>(`/api/projects/${slug}/assets`),

  uploadProjectAssets: (
    slug: string,
    filesInput: File | File[],
    options: {
      autoUpscale?: boolean
      label?: string
      role?: RefRole
      description?: string
      aliases?: string[]
      enabled?: boolean
    } = {},
  ) => {
    const form = new FormData()
    for (const file of Array.isArray(filesInput) ? filesInput : [filesInput]) {
      form.append('files', file)
    }
    form.append('auto_upscale', (options.autoUpscale ?? true) ? 'true' : 'false')
    form.append('enabled', (options.enabled ?? true) ? 'true' : 'false')
    if (options.label) form.append('label', options.label)
    if (options.role) form.append('role', options.role)
    if (options.description) form.append('description', options.description)
    if (options.aliases?.length) form.append('aliases', options.aliases.join('，'))
    return request<ProjectAssetLibraryResponse>(`/api/projects/${slug}/assets/upload`, {
      method: 'POST',
      body: form,
    })
  },

  updateProjectAsset: (
    slug: string,
    assetId: string,
    payload: Partial<Pick<ProjectAssetItem, 'label' | 'role' | 'description' | 'aliases' | 'enabled'>> & {
      move?: 'up' | 'down'
    },
  ) =>
    request<ProjectAssetLibraryResponse>(
      `/api/projects/${slug}/assets/${encodeURIComponent(assetId)}`,
      {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    ),

  deleteProjectAsset: (slug: string, assetId: string) =>
    request<ProjectAssetLibraryResponse>(
      `/api/projects/${slug}/assets/${encodeURIComponent(assetId)}`,
      { method: 'DELETE' },
    ),

  createProject: async (form: FormData) =>
    request<{ project: ProjectDetailResponse['project']; brief: BriefConfig }>('/api/projects', {
      method: 'POST',
      body: form,
    }),

  updateProject: (slug: string, patch: { archived?: boolean; title?: string }) =>
    request<{ project: ProjectDetailResponse['project'] }>(`/api/projects/${slug}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    }),

  replaceProjectMedia: (slug: string, form: FormData) =>
    request<{
      project: ProjectDetailResponse['project']
      archive: string
      requires_analysis: boolean
    }>(`/api/projects/${slug}/replace-media`, {
      method: 'POST',
      body: form,
    }),

  deleteProject: (slug: string) =>
    request<{ status: string; slug: string }>(`/api/projects/${slug}`, { method: 'DELETE' }),

  saveBrief: (slug: string, brief: BriefConfig) =>
    request<{ brief: BriefConfig; project: ProjectDetailResponse['project'] }>(
      `/api/projects/${slug}/brief`,
      {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(brief),
      },
    ),

  getBriefCoCreate: (slug: string) =>
    request<BriefCoCreateSession>(`/api/projects/${slug}/brief/cocreate`),

  cocreateBrief: (
    slug: string,
    payload: { message: string; current_brief?: BriefConfig; model?: string },
  ) =>
    request<BriefCoCreateResponse>(`/api/projects/${slug}/brief/cocreate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  clearBriefCoCreate: (slug: string) =>
    request<BriefCoCreateSession>(`/api/projects/${slug}/brief/cocreate`, {
      method: 'DELETE',
    }),

  analyzeAudio: (slug: string, lyricsText?: string) => {
    const form = new FormData()
    if (lyricsText !== undefined) {
      form.append('lyrics_text', lyricsText)
    }
    return request<MusicStructure>(`/api/projects/${slug}/analyze`, {
      method: 'POST',
      body: form,
    })
  },

  saveSections: (slug: string, sections: MusicSection[]) =>
    request<MusicStructure>(`/api/projects/${slug}/sections`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ sections }),
    }),

  getSectionHistory: (slug: string) =>
    request<SectionHistory>(`/api/projects/${slug}/sections/history`),

  rollbackSections: (slug: string, versionId?: string) =>
    request<{ music: MusicStructure; section_history: SectionHistory }>(
      `/api/projects/${slug}/sections/rollback`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(versionId ? { version_id: versionId } : {}),
      },
    ),

  deleteSectionSnapshot: (slug: string, versionId: string) =>
    request<{ music: MusicStructure | null; section_history: SectionHistory }>(
      `/api/projects/${slug}/sections/history/${encodeURIComponent(versionId)}`,
      { method: 'DELETE' },
    ),

  clearSectionHistory: (slug: string, keepActive = true) =>
    request<{ section_history: SectionHistory }>(
      `/api/projects/${slug}/sections/history?keep_active=${keepActive ? 'true' : 'false'}`,
      { method: 'DELETE' },
    ),

  refineSections: (slug: string, model?: string) =>
    request<RefineSectionsResponse>(`/api/projects/${slug}/sections/refine`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(model ? { model } : {}),
    }),

  getStoryboard: (slug: string) => request<StoryboardResponse>(`/api/projects/${slug}/storyboard`),

  saveStoryboard: (
    slug: string,
    payload: { shots: Shot[]; variant_id?: string | null; save_as_new?: boolean; notes?: string },
  ) =>
    request<StoryboardResponse>(`/api/projects/${slug}/storyboard`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  activateVariant: (slug: string, variantId: string) =>
    request<StoryboardResponse>(`/api/projects/${slug}/variants/${variantId}/activate`, {
      method: 'POST',
    }),

  generateStoryboard: (
    slug: string,
    payload: {
      variant_id?: string | null
      model?: string | null
      activate?: boolean
      snap_beats?: boolean
      director_feedback?: string
      target_section_ids?: string[]
      reference_current_storyboard?: boolean
    } = {},
  ) =>
    request<StoryboardResponse>(`/api/projects/${slug}/storyboard/generate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  getStoryboardCoCreate: (slug: string) =>
    request<StoryboardCoCreateSession>(`/api/projects/${slug}/storyboard/cocreate`),

  cocreateStoryboard: (
    slug: string,
    payload: {
      message: string
      current_director_feedback?: string
      current_scope?: 'all' | 'sections'
      current_target_section_ids?: string[]
      current_pacing_note?: string
      model?: string
    },
  ) =>
    request<StoryboardCoCreateResponse>(`/api/projects/${slug}/storyboard/cocreate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  clearStoryboardCoCreate: (slug: string) =>
    request<StoryboardCoCreateSession>(`/api/projects/${slug}/storyboard/cocreate`, {
      method: 'DELETE',
    }),

  validateStoryboard: (slug: string) =>
    request<ValidationReport>(`/api/projects/${slug}/storyboard/validate`, { method: 'POST' }),

  approveStoryboard: (slug: string, approved = true) =>
    request<StoryboardResponse>(`/api/projects/${slug}/storyboard/approve`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ approved }),
    }),

  updateShotKeyframes: (
    slug: string,
    shotId: string,
    payload: { keyframe_strategy?: KeyframeStrategy; keyframes: KeyframeItem[] },
  ) =>
    request<StoryboardResponse>(
      `/api/projects/${slug}/shots/${encodeURIComponent(shotId)}/keyframes`,
      {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    ),

  recommendShotKeyframes: (slug: string, shotId: string, model?: string) =>
    request<RecommendKeyframesResponse>(
      `/api/projects/${slug}/shots/${encodeURIComponent(shotId)}/keyframes/recommend`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(model ? { model } : {}),
      },
    ),

  generateKeyframePrompt: (
    slug: string,
    shotId: string,
    kfId: string,
    payload: { desc?: string; confirm_desc?: boolean; model?: string } = {},
  ) =>
    request<GenerateKeyframePromptResponse>(
      `/api/projects/${slug}/shots/${encodeURIComponent(shotId)}/keyframes/${encodeURIComponent(kfId)}/prompt`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    ),

  generateAllShotPrompts: (
    slug: string,
    shotId: string,
    payload: { overwrite?: boolean; model?: string } = {},
  ) =>
    request<GenerateAllShotPromptsResponse>(
      `/api/projects/${slug}/shots/${encodeURIComponent(shotId)}/keyframes/prompts/generate-all`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    ),

  getKeyframePromptCoCreate: (slug: string, shotId: string, kfId: string) =>
    request<PromptCoCreateSession>(
      `/api/projects/${slug}/shots/${encodeURIComponent(shotId)}/keyframes/${encodeURIComponent(kfId)}/prompt-cocreate`,
    ),

  cocreateKeyframePrompt: (
    slug: string,
    shotId: string,
    kfId: string,
    payload: {
      message: string
      current_image_prompt?: string
      current_negative_prompt?: string
      current_prompt_notes?: string
      current_desc?: string
      model?: string
    },
  ) =>
    request<PromptCoCreateResponse>(
      `/api/projects/${slug}/shots/${encodeURIComponent(shotId)}/keyframes/${encodeURIComponent(kfId)}/prompt-cocreate`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    ),

  clearKeyframePromptCoCreate: (slug: string, shotId: string, kfId: string) =>
    request<PromptCoCreateSession>(
      `/api/projects/${slug}/shots/${encodeURIComponent(shotId)}/keyframes/${encodeURIComponent(kfId)}/prompt-cocreate`,
      { method: 'DELETE' },
    ),

  generateKeyframeImage: (
    slug: string,
    shotId: string,
    kfId: string,
    payload: { prompt?: string; seed?: number; use_reference?: boolean } = {},
  ) =>
    request<GenerateKeyframeImageResponse>(
      `/api/projects/${slug}/shots/${encodeURIComponent(shotId)}/keyframes/${encodeURIComponent(kfId)}/generate-image`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    ),

  generateShotKeyframeImages: (
    slug: string,
    shotId: string,
    payload: { only_confirmed?: boolean; overwrite?: boolean; use_reference?: boolean } = {},
  ) =>
    request<GenerateShotImagesResponse>(
      `/api/projects/${slug}/shots/${encodeURIComponent(shotId)}/keyframes/generate-images`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    ),

  selectKeyframeImage: (
    slug: string,
    shotId: string,
    kfId: string,
    payload: { selected_keyframe?: string | null; confirm?: boolean } = {},
  ) =>
    request<SelectKeyframeImageResponse>(
      `/api/projects/${slug}/shots/${encodeURIComponent(shotId)}/keyframes/${encodeURIComponent(kfId)}/select-image`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    ),

  uploadKeyframeReference: (
    slug: string,
    shotId: string,
    kfId: string,
    filesInput: File | File[],
    options: { autoUpscale?: boolean; label?: string; role?: RefRole; replace?: boolean } | boolean = true,
  ) => {
    const opts = typeof options === 'boolean' ? { autoUpscale: options } : options
    const fileList = Array.isArray(filesInput) ? filesInput : [filesInput]
    const form = new FormData()
    for (const file of fileList) {
      form.append('files', file)
    }
    form.append('auto_upscale', (opts.autoUpscale ?? true) ? 'true' : 'false')
    if (opts.label) form.append('label', opts.label)
    if (opts.role) form.append('role', opts.role)
    if (opts.replace) form.append('replace', 'true')
    return request<ReferenceActionResponse>(
      `/api/projects/${slug}/shots/${encodeURIComponent(shotId)}/keyframes/${encodeURIComponent(kfId)}/reference/upload`,
      {
        method: 'POST',
        body: form,
      },
    )
  },

  searchKeyframeReferences: (
    slug: string,
    shotId: string,
    kfId: string,
    payload: { query?: string; limit?: number } = {},
  ) =>
    request<SearchReferencesResponse>(
      `/api/projects/${slug}/shots/${encodeURIComponent(shotId)}/keyframes/${encodeURIComponent(kfId)}/reference/search`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    ),

  selectWebReference: (
    slug: string,
    shotId: string,
    kfId: string,
    payload: {
      url: string
      thumb_url?: string
      source?: string
      auto_upscale?: boolean
      label?: string
      role?: RefRole
      replace?: boolean
    },
  ) =>
    request<ReferenceActionResponse>(
      `/api/projects/${slug}/shots/${encodeURIComponent(shotId)}/keyframes/${encodeURIComponent(kfId)}/reference/select-web`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    ),

  updateKeyframeReference: (
    slug: string,
    shotId: string,
    kfId: string,
    refId: string,
    payload: { label?: string; role?: RefRole; move?: 'up' | 'down' },
  ) =>
    request<StoryboardResponse>(
      `/api/projects/${slug}/shots/${encodeURIComponent(shotId)}/keyframes/${encodeURIComponent(kfId)}/references/${encodeURIComponent(refId)}`,
      {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    ),

  upscaleKeyframeReference: (slug: string, shotId: string, kfId: string, refId?: string) =>
    request<ReferenceActionResponse>(
      `/api/projects/${slug}/shots/${encodeURIComponent(shotId)}/keyframes/${encodeURIComponent(kfId)}/reference/upscale${
        refId ? `?ref_id=${encodeURIComponent(refId)}` : ''
      }`,
      { method: 'POST' },
    ),

  clearKeyframeReference: (slug: string, shotId: string, kfId: string, refId?: string) =>
    request<StoryboardResponse>(
      `/api/projects/${slug}/shots/${encodeURIComponent(shotId)}/keyframes/${encodeURIComponent(kfId)}/reference${
        refId ? `?ref_id=${encodeURIComponent(refId)}` : ''
      }`,
      { method: 'DELETE' },
    ),

  listVideoJobs: (slug: string) => request<{ jobs: VideoJobState[] }>(`/api/projects/${slug}/video-jobs`),

  generateShotVideo: (
    slug: string,
    shotId: string,
    payload: {
      prompt?: string
      quality_preset?: VideoQualityPreset
      seed?: number | null
      require_confirmed_keyframes?: boolean
    } = {},
  ) =>
    request<GenerateShotVideoResponse>(
      `/api/projects/${slug}/shots/${encodeURIComponent(shotId)}/video/generate`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    ),

  generateBatchVideos: (
    slug: string,
    payload: {
      shot_ids?: string[]
      quality_preset?: VideoQualityPreset
      overwrite?: boolean
      only_ready_keyframes?: boolean
      require_confirmed_keyframes?: boolean
    } = {},
  ) =>
    request<BatchGenerateVideosResponse>(`/api/projects/${slug}/videos/generate-batch`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  getVideoPromptCoCreate: (slug: string, shotId: string) =>
    request<VideoPromptCoCreateSession>(
      `/api/projects/${slug}/shots/${encodeURIComponent(shotId)}/video/prompt-cocreate`,
    ),

  cocreateVideoPrompt: (
    slug: string,
    shotId: string,
    payload: {
      message: string
      current_video_prompt?: string
      current_motion_notes?: string
      model?: string
    },
  ) =>
    request<VideoPromptCoCreateResponse>(
      `/api/projects/${slug}/shots/${encodeURIComponent(shotId)}/video/prompt-cocreate`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    ),

  clearVideoPromptCoCreate: (slug: string, shotId: string) =>
    request<VideoPromptCoCreateSession>(
      `/api/projects/${slug}/shots/${encodeURIComponent(shotId)}/video/prompt-cocreate`,
      { method: 'DELETE' },
    ),

  cancelVideoJob: (slug: string, jobId: string) =>
    request<{ job: VideoJobState }>(
      `/api/projects/${slug}/video-jobs/${encodeURIComponent(jobId)}/cancel`,
      { method: 'POST' },
    ),

  updateShotVideo: (
    slug: string,
    shotId: string,
    payload: {
      prompt?: string
      quality_preset?: VideoQualityPreset
      selected_aligned_mp4?: string
      transition_in?: TransitionType
      transition_out?: TransitionType
      transition_duration_s?: number
    },
  ) =>
    request<ShotVideoActionResponse>(`/api/projects/${slug}/shots/${encodeURIComponent(shotId)}/video`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  deleteShotVideo: (slug: string, shotId: string, purgeCandidates = false) =>
    request<ShotVideoActionResponse>(
      `/api/projects/${slug}/shots/${encodeURIComponent(shotId)}/video${purgeCandidates ? '?purge_candidates=true' : ''}`,
      { method: 'DELETE' },
    ),

  diffVariants: (slug: string, a: string, b: string) =>
    request<DiffReport>(`/api/projects/${slug}/diff?a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}`),

  listEvalLogs: (slug: string) => request<EvalLogEntry[]>(`/api/projects/${slug}/eval`),

  createEvalLog: (
    slug: string,
    payload: { variant_a: string; variant_b?: string | null; critique: string; tags?: string[] },
  ) =>
    request<EvalLogEntry>(`/api/projects/${slug}/eval`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  getGalleryStatus: () => request<GalleryStatusResponse>('/api/gallery/status'),

  searchGallery: (payload: {
    query: string
    branch?: string
    topic?: string
    limit?: number
    no_noise?: boolean
  }) =>
    request<{ query: string; results: GalleryCandidate[] }>('/api/gallery/search', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  getReferencePlan: (slug: string) =>
    request<ReferencePlanResponse>(`/api/projects/${slug}/references/plan`),

  recommendReferences: (
    slug: string,
    payload: {
      shot_ids?: string[]
      match_threshold?: number
      overwrite?: boolean
      model?: string
    } = {},
  ) =>
    request<ReferencePlanResponse>(`/api/projects/${slug}/references/recommend`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  rematchReferences: (
    slug: string,
    payload: {
      item_id?: string
      query_zh?: string
      branch?: string
      match_threshold?: number
      only_unresolved?: boolean
    } = {},
  ) =>
    request<ReferencePlanResponse>(`/api/projects/${slug}/references/rematch`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  adoptGalleryReference: (
    slug: string,
    itemId: string,
    payload: {
      gallery_path: string
      keyframe_id?: string
      auto_upscale?: boolean
      apply_to_same_label?: boolean
    },
  ) =>
    request<ReferencePlanResponse>(
      `/api/projects/${slug}/references/items/${encodeURIComponent(itemId)}/adopt`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    ),

  updateReferencePlanItem: (
    slug: string,
    itemId: string,
    payload: {
      status?: ReferencePlanStatus
      reject_note?: string
      label?: string
      query_zh?: string
      search_keywords?: string[]
      keep_keywords?: string[]
      suggested_branch?: string
      suggested_out_dir?: string
      unadopt?: boolean
    },
  ) =>
    request<ReferencePlanResponse>(
      `/api/projects/${slug}/references/items/${encodeURIComponent(itemId)}`,
      {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    ),

  addReferencePlanItem: (
    slug: string,
    payload: {
      shot_id: string
      label: string
      role?: RefRole
      query_zh?: string
      search_keywords?: string[]
      keep_keywords?: string[]
      suggested_branch?: string
      suggested_out_dir?: string
      reason?: string
    },
  ) =>
    request<ReferencePlanResponse>(`/api/projects/${slug}/references/items`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  deleteReferencePlanItem: (slug: string, itemId: string) =>
    request<ReferencePlanResponse>(
      `/api/projects/${slug}/references/items/${encodeURIComponent(itemId)}`,
      { method: 'DELETE' },
    ),

  getMissingReferenceWishlist: (
    slug: string,
    opts: { dedupe?: boolean; includePending?: boolean } = {},
  ) =>
    request<MissingRefWishlistResponse>(
      `/api/projects/${slug}/references/wishlist?format=json&dedupe=${opts.dedupe ?? true}&include_pending=${opts.includePending ?? false}`,
    ),

  getMissingReferenceWishlistMarkdown: async (
    slug: string,
    opts: { dedupe?: boolean; includePending?: boolean } = {},
  ) => {
    const resp = await fetch(
      `/api/projects/${slug}/references/wishlist?format=markdown&dedupe=${opts.dedupe ?? true}&include_pending=${opts.includePending ?? false}`,
      { credentials: 'include' },
    )
    if (!resp.ok) {
      throw new Error(`导出 Markdown 清单失败 (${resp.status})`)
    }
    return resp.text()
  },

  exportWishlistToGallery: (
    slug: string,
    payload: { dedupe?: boolean; include_pending?: boolean; filename_stem?: string } = {},
  ) =>
    request<ExportWishlistResponse>(`/api/projects/${slug}/references/wishlist/export-to-gallery`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  selectGalleryReferenceForKeyframe: (
    slug: string,
    shotId: string,
    kfId: string,
    payload: {
      gallery_path: string
      label?: string
      role?: RefRole
      auto_upscale?: boolean
      replace?: boolean
    },
  ) =>
    request<ReferenceActionResponse>(
      `/api/projects/${slug}/shots/${encodeURIComponent(shotId)}/keyframes/${encodeURIComponent(kfId)}/reference/gallery`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    ),

  setStageLock: (
    slug: string,
    step: 1 | 2 | 3 | 4,
    payload: {
      locked: boolean
      auto_confirm_keyframes?: boolean
      unlock_downstream?: boolean
    },
  ) =>
    request<StageLockResponse>(`/api/projects/${slug}/stages/${step}/lock`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  confirmAllKeyframes: (slug: string) =>
    request<StoryboardResponse & { confirmed_count: number }>(
      `/api/projects/${slug}/keyframes/confirm-all`,
      { method: 'POST' },
    ),

  startAutopilot: (slug: string, config: Partial<AutopilotConfig> = {}) =>
    request<{ job: AutopilotJobState; already_running: boolean }>(
      `/api/projects/${slug}/autopilot/start`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(config),
      },
    ),

  getAutopilotStatus: (slug: string) =>
    request<{ job: AutopilotJobState | null }>(`/api/projects/${slug}/autopilot/status`),

  cancelAutopilot: (slug: string) =>
    request<{ job: AutopilotJobState | null }>(`/api/projects/${slug}/autopilot/cancel`, {
      method: 'POST',
    }),

  listExports: (slug: string) =>
    request<{ exports: ExportRecord[]; job: ExportJobState | null }>(
      `/api/projects/${slug}/exports`,
    ),

  startExport: (slug: string, config: Partial<ExportConfig> = {}) =>
    request<{ job: ExportJobState; already_running: boolean }>(
      `/api/projects/${slug}/exports/render`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(config),
      },
    ),

  getExportStatus: (slug: string) =>
    request<{ job: ExportJobState | null; exports: ExportRecord[] }>(
      `/api/projects/${slug}/exports/status`,
    ),

  cancelExport: (slug: string) =>
    request<{ job: ExportJobState | null }>(`/api/projects/${slug}/exports/cancel`, {
      method: 'POST',
    }),

  deleteExport: (slug: string, filename: string) =>
    request<{ exports: ExportRecord[] }>(
      `/api/projects/${slug}/exports/${encodeURIComponent(filename)}`,
      {
        method: 'DELETE',
      },
    ),

  getExportDownloadUrl: (slug: string, filename: string) =>
    `/api/projects/${slug}/exports/${encodeURIComponent(filename)}/download`,
}
