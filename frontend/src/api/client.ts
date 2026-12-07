import type {
  BriefConfig,
  DiffReport,
  EvalLogEntry,
  ModeConfig,
  ModelServiceStatus,
  MusicSection,
  MusicStructure,
  ProjectDetailResponse,
  ProjectSummary,
  RefineSectionsResponse,
  SectionHistory,
  Shot,
  StoryboardResponse,
  ValidationReport,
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
    payload: { variant_id?: string | null; model?: string | null; activate?: boolean; snap_beats?: boolean } = {},
  ) =>
    request<StoryboardResponse>(`/api/projects/${slug}/storyboard/generate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  validateStoryboard: (slug: string) =>
    request<ValidationReport>(`/api/projects/${slug}/storyboard/validate`, { method: 'POST' }),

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
}
