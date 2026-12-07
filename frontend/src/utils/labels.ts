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

export function formatTimecode(seconds: number): string {
  const s = Math.max(0, seconds)
  const mins = Math.floor(s / 60)
  const secs = Math.floor(s % 60)
  const tenths = Math.floor((s % 1) * 10)
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}.${tenths}`
}
