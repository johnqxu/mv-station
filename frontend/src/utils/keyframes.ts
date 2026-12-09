import type {
  KeyframeItem,
  KeyframeReferenceItem,
  RefRole,
  ResolvedShot,
} from '../types/studio'

export const MAX_KEYFRAME_REFS = 8

export const REF_ROLE_OPTIONS: { value: RefRole; label: string }[] = [
  { value: 'subject', label: '主体物体' },
  { value: 'scene', label: '场景环境' },
  { value: 'style', label: '色调风格' },
  { value: 'composition', label: '构图视角' },
  { value: 'character', label: '人物角色' },
]

export const KEYFRAME_ROLE_ORDER: Record<KeyframeItem['role'], number> = {
  first_frame: 0,
  mid_frame: 1,
  last_frame: 2,
}

export function toProjectMediaUrl(slug: string, relPath: string | null | undefined): string | null {
  if (!relPath) return null
  return `/api/projects/${slug}/media/${relPath.replace(/^\/+/, '')}`
}

export function normalizeCandidatePreviewUrl(url: string | undefined): string {
  if (!url) return ''
  return url.replace(/^https?:\/\/ts(\d+)\.mm\.bing\.net\//i, 'https://tse$1-mm.cn.bing.net/')
}

export function resolveKeyframeReferences(kf: KeyframeItem): KeyframeReferenceItem[] {
  if (kf.reference_images && kf.reference_images.length > 0) {
    return kf.reference_images
  }
  if (kf.selected_ref_hd) {
    return [
      {
        id: 'ref_1',
        path: kf.selected_ref_hd,
        label: '',
        role: 'subject',
        source: kf.ref_source || 'upload',
        orig_width: kf.ref_orig_width || 0,
        orig_height: kf.ref_orig_height || 0,
        width: kf.ref_width || 0,
        height: kf.ref_height || 0,
        upscaled: Boolean(kf.ref_upscaled),
        upscale_method: kf.ref_upscale_method || '',
      },
    ]
  }
  return []
}

export function resolveShotSharedReferences(keyframes: KeyframeItem[]): KeyframeReferenceItem[] {
  const ordered = [...keyframes]
    .map((kf, idx) => ({ kf, idx }))
    .sort(
      (a, b) =>
        (KEYFRAME_ROLE_ORDER[a.kf.role] ?? 1) - (KEYFRAME_ROLE_ORDER[b.kf.role] ?? 1) ||
        a.idx - b.idx,
    )
  const seenPaths = new Set<string>()
  const out: KeyframeReferenceItem[] = []
  for (const { kf } of ordered) {
    for (const ref of resolveKeyframeReferences(kf)) {
      if (!ref.path || seenPaths.has(ref.path)) continue
      seenPaths.add(ref.path)
      out.push(ref)
      if (out.length >= MAX_KEYFRAME_REFS) return out
    }
  }
  return out
}

export function keyframeStatusBadge(kf: KeyframeItem): {
  label: string
  shortLabel: string
  className: string
  isLocked: boolean
} {
  if (kf.selected_keyframe && kf.image_confirmed) {
    return {
      label: '已确认图片',
      shortLabel: '已锁定',
      className: 'border-emerald-500/50 bg-emerald-500/20 text-emerald-300',
      isLocked: true,
    }
  }
  if (kf.selected_keyframe) {
    return {
      label: '待确认图片',
      shortLabel: '待确认图',
      className: 'border-amber-cinema/50 bg-amber-cinema/15 text-amber-cinema',
      isLocked: false,
    }
  }
  if (kf.prompt_confirmed) {
    return {
      label: '提示词已定稿',
      shortLabel: '词已定稿',
      className: 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300',
      isLocked: false,
    }
  }
  if (kf.image_prompt?.trim()) {
    return {
      label: '已生成提示词',
      shortLabel: '有提示词',
      className: 'border-amber-cinema/45 bg-amber-cinema/15 text-amber-cinema',
      isLocked: false,
    }
  }
  if (kf.desc_confirmed) {
    return {
      label: '描述已确认',
      shortLabel: '已定描述',
      className: 'border-sky-400/40 bg-sky-400/15 text-sky-300',
      isLocked: false,
    }
  }
  return {
    label: '待完善描述',
    shortLabel: '待完善',
    className: 'border-hairline bg-console text-muted',
    isLocked: false,
  }
}

export function shotOptionStatusTag(shot: ResolvedShot): string {
  const kfs = shot.keyframes || []
  if (!kfs.length) return '待规划'
  if (kfs.every((kf) => Boolean(kf.selected_keyframe && kf.image_confirmed))) return '已锁图'
  if (kfs.every((kf) => Boolean(kf.prompt_confirmed))) return '已定稿'
  if (kfs.some((kf) => Boolean(kf.image_prompt?.trim()))) return '有提示词'
  return `${kfs.length}帧`
}

export function defaultKeyframeTemplate(shot: ResolvedShot, index: number): KeyframeItem {
  const role: KeyframeItem['role'] =
    index === 0 ? 'first_frame' : index === 1 ? 'last_frame' : 'mid_frame'
  return {
    id: `${shot.id}_kf_${index + 1}`,
    role,
    desc: index === 0 ? shot.visual_desc : '',
    search_queries: [],
    ref_candidates: [],
    selected_ref_hd: null,
    use_character_anchor: false,
    generated_candidates: [],
    selected_keyframe: null,
    status: 'planned',
    image_prompt: '',
    negative_prompt: '',
    prompt_notes: '',
    desc_confirmed: false,
    prompt_confirmed: false,
    image_confirmed: false,
  }
}
