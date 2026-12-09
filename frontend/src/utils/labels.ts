import type { MediaLevel, TransitionType } from '../types/studio'

export const SHOT_SIZE_LABELS: Record<string, string> = {
  extreme_wide: '大远景',
  wide: '全景',
  medium_wide: '中全景',
  medium: '中景',
  medium_close: '中近景',
  close_up: '特写',
  extreme_close: '大特写',
}

export const CAMERA_MOVE_LABELS: Record<string, string> = {
  static: '固定机位',
  slow_push_in: '缓慢推进',
  fast_push_in: '快速突进',
  pull_out: '缓慢拉远',
  pan_left: '向左横摇',
  pan_right: '向右横摇',
  tilt_up: '向上仰摇',
  tilt_down: '向下俯摇',
  tracking_follow: '侧面跟拍',
  orbit_around: '环绕推拍',
  handheld_shake: '手持微震',
}

export const TRANSITION_LABELS: Record<TransitionType, string> = {
  cut: '踩点硬切',
  crossfade: '柔光叠化',
  fade_black: '渐黑转场',
  flash_white: '闪白冲击',
  whip_blur: '甩镜模糊',
}

export const SECTION_LABELS: Record<string, string> = {
  intro: '前奏',
  verse: '主歌',
  pre_chorus: '预副歌',
  chorus: '副歌',
  interlude: '间奏',
  bridge: '桥段',
  outro: '尾奏',
  main: '主体',
}

export function formatSectionLabel(raw: string): string {
  for (const [prefix, label] of Object.entries(SECTION_LABELS)) {
    if (raw === prefix) return label
    if (raw.startsWith(`${prefix}_`)) {
      const suffix = raw.slice(prefix.length + 1)
      return `${label} ${suffix}`
    }
  }
  return raw
}

export function sectionColor(raw: string): string {
  if (raw.startsWith('intro')) return '#475569'
  if (raw.startsWith('pre_chorus')) return '#D97706'
  if (raw.startsWith('chorus')) return '#E5A03A'
  if (raw.startsWith('interlude')) return '#0EA5E9'
  if (raw.startsWith('bridge')) return '#7C3AED'
  if (raw.startsWith('outro')) return '#334155'
  return '#2563EB'
}

export const MEDIA_LEVEL_META: Record<MediaLevel, { label: string; colorClass: string; borderHex: string }> = {
  L0: { label: 'L0 文字分镜', colorClass: 'bg-slate-600/30 text-slate-200 border-slate-500/40', borderHex: '#64748B' },
  L1: { label: 'L1 参考图', colorClass: 'bg-blue-500/20 text-blue-300 border-blue-400/40', borderHex: '#3B82F6' },
  L2: { label: 'L2 关键帧动效', colorClass: 'bg-violet-500/20 text-violet-300 border-violet-400/40', borderHex: '#A78BFA' },
  L3: { label: 'L3 成片视频', colorClass: 'bg-emerald-500/20 text-emerald-300 border-emerald-400/40', borderHex: '#22C55E' },
}

export type VideoMode = 't2v' | 'i2v' | 'fl2v'

export const VIDEO_MODE_META: Record<
  VideoMode,
  {
    shortLabel: string
    selectLabel: string
    description: string
  }
> = {
  i2v: {
    shortLabel: '首帧生视频',
    selectLabel: '单图驱动视频（画 1 张首帧 · I2V）',
    description: '先生成 1 张开头画面（首帧），再让视频模型基于这张图动起来，适合大多数常规镜头。',
  },
  fl2v: {
    shortLabel: '首尾帧过渡',
    selectLabel: '首尾双帧过渡（画首尾 2 张 · FL2V）',
    description: '先生成开头与结尾共 2 张关键帧，视频模型在两张图之间平滑演变，适合大运镜或构图巨变。',
  },
  t2v: {
    shortLabel: '纯文字生视频',
    selectLabel: '纯文字生视频（无需画关键帧 · T2V）',
    description: '不先画关键帧，直接根据画面文字生成视频，适合抽象光影、氛围粒子等镜头。',
  },
}

export function strategyCountForMode(mode: VideoMode): number {
  return mode === 'fl2v' ? 2 : 1
}

export const KEYFRAME_ROLE_LABELS: Record<'first_frame' | 'mid_frame' | 'last_frame', string> = {
  first_frame: '开头首帧',
  mid_frame: '中间过渡帧',
  last_frame: '结尾尾帧',
}

export function formatVideoStrategyBadge(count: number, mode: string): string {
  const key = (mode in VIDEO_MODE_META ? mode : 'i2v') as VideoMode
  if (key === 't2v') return '纯文字生视频'
  return `${count}张关键帧 · ${VIDEO_MODE_META[key].shortLabel}`
}

export function formatVideoStrategyTooltip(count: number, mode: string): string {
  const key = (mode in VIDEO_MODE_META ? mode : 'i2v') as VideoMode
  const meta = VIDEO_MODE_META[key]
  if (key === 't2v') return `生成方式：${meta.shortLabel}。${meta.description}`
  return `生成方式：计划画 ${count} 张关键帧，采用「${meta.shortLabel}」。${meta.description}`
}

export function formatTimecode(seconds: number): string {
  const s = Math.max(0, seconds)
  const mins = Math.floor(s / 60)
  const secs = Math.floor(s % 60)
  const tenths = Math.floor((s % 1) * 10)
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}.${tenths}`
}
