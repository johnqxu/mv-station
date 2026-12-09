import { useEffect, useMemo, useRef } from 'react'
import WaveSurfer from 'wavesurfer.js'
import type { MusicStructure, ResolvedShot } from '../types/studio'
import {
  MEDIA_LEVEL_META,
  SHOT_SIZE_LABELS,
  TRANSITION_LABELS,
  formatSectionLabel,
  formatTimecode,
  sectionColor,
} from '../utils/labels'

interface TimelineTrackProps {
  audioUrl: string | null
  audioRef: React.RefObject<HTMLAudioElement>
  music: MusicStructure | null
  shots: ResolvedShot[]
  currentTime: number
  selectedShotId: string | null
  onSeek: (time: number) => void
  onSelectShot: (shot: ResolvedShot) => void
}

export function TimelineTrack({
  audioUrl,
  audioRef,
  music,
  shots,
  currentTime,
  selectedShotId,
  onSeek,
  onSelectShot,
}: TimelineTrackProps) {
  const waveContainerRef = useRef<HTMLDivElement | null>(null)
  const wsRef = useRef<WaveSurfer | null>(null)
  const cardRefs = useRef<Record<string, HTMLButtonElement | null>>({})

  useEffect(() => {
    if (!selectedShotId) return
    cardRefs.current[selectedShotId]?.scrollIntoView({
      behavior: 'smooth',
      block: 'nearest',
      inline: 'nearest',
    })
  }, [selectedShotId, shots.length])

  useEffect(() => {
    const container = waveContainerRef.current
    const mediaEl = audioRef.current
    if (!container || !mediaEl || !audioUrl) return

    const ws = WaveSurfer.create({
      container,
      media: mediaEl,
      peaks: music?.waveform_peaks?.length ? [music.waveform_peaks] : undefined,
      duration: music?.duration_s || undefined,
      height: 54,
      waveColor: '#3B4252',
      progressColor: '#E5A03A',
      cursorColor: '#ECEFF4',
      cursorWidth: 2,
      barWidth: 2,
      barGap: 1,
      barRadius: 2,
      normalize: true,
      interact: true,
    })

    ws.on('interaction', (newTime) => {
      onSeek(newTime)
    })

    wsRef.current = ws
    return () => {
      ws.destroy()
      wsRef.current = null
    }
  }, [audioUrl, audioRef, music?.duration_s, music?.waveform_peaks, onSeek])

  const duration = music?.duration_s || (shots.length ? shots[shots.length - 1].end_s : 1)
  const playheadPct = Math.min(100, Math.max(0, (currentTime / Math.max(0.1, duration)) * 100))

  // Build normalized SVG polyline for RMS energy curve
  const energyPath = useMemo(() => {
    if (!music?.energy_curve?.length || duration <= 0) return ''
    const pts = music.energy_curve.map((pt) => {
      const x = ((pt.t / duration) * 100).toFixed(2)
      const y = (100 - pt.rms * 85 - 5).toFixed(2)
      return `${x},${y}`
    })
    return pts.join(' ')
  }, [music, duration])

  const activeByTimeId = useMemo(() => {
    const match = shots.find((s) => currentTime >= s.start_s && currentTime < s.end_s)
    return match?.id ?? null
  }, [shots, currentTime])

  return (
    <section className="flex h-[225px] shrink-0 flex-col border-t border-hairline bg-console">
      {/* Section Ribbon */}
      <div className="relative h-6 w-full border-b border-hairline bg-canvas text-[11px]">
        {music?.sections.map((sec, idx) => {
          const left = (sec.start_s / Math.max(0.1, duration)) * 100
          const width = ((sec.end_s - sec.start_s) / Math.max(0.1, duration)) * 100
          const isLast = idx === music.sections.length - 1
          const isActive =
            currentTime >= sec.start_s && (isLast ? currentTime <= sec.end_s : currentTime < sec.end_s)
          return (
            <button
              key={sec.id}
              type="button"
              onClick={() => onSeek(sec.start_s)}
              title={`${formatSectionLabel(sec.label)} (${formatTimecode(sec.start_s)} - ${formatTimecode(sec.end_s)})`}
              style={{
                left: `${left}%`,
                width: `${width}%`,
                borderBottomColor: sectionColor(sec.label),
              }}
              className={`absolute top-0 flex h-full items-center overflow-hidden border-b-2 border-r border-r-hairline px-2 text-left transition ${
                isActive
                  ? 'bg-elevated/80 text-ink'
                  : 'text-muted hover:bg-elevated hover:text-ink'
              }`}
            >
              <span className="truncate font-medium">{formatSectionLabel(sec.label)}</span>
            </button>
          )
        })}
        <div
          className="pointer-events-none absolute top-0 bottom-0 w-0.5 bg-amber-cinema"
          style={{ left: `${playheadPct}%` }}
        />
      </div>

      {/* Waveform + RMS Energy Curve + Downbeat Ticks */}
      <div className="relative h-[60px] w-full border-b border-hairline bg-canvas px-1 py-0.5">
        <div ref={waveContainerRef} className="h-[54px] w-full" />

        {/* RMS Curve overlay */}
        {energyPath && (
          <svg
            viewBox="0 0 100 100"
            preserveAspectRatio="none"
            className="pointer-events-none absolute inset-0 h-full w-full opacity-55"
          >
            <polyline
              fill="none"
              stroke="#E5A03A"
              strokeWidth="0.9"
              vectorEffect="non-scaling-stroke"
              points={energyPath}
            />
          </svg>
        )}

        {/* Downbeat vertical ticks */}
        <div className="pointer-events-none absolute inset-0">
          {music?.downbeats?.slice(0, 200).map((db, idx) => (
            <div
              key={`${db}-${idx}`}
              style={{ left: `${(db / Math.max(0.1, duration)) * 100}%` }}
              className="absolute top-0 h-2 w-px bg-amber-cinema/45"
            />
          ))}
        </div>
      </div>

      {/* Shot Card Rail */}
      <div className="flex min-h-0 flex-1 items-stretch gap-1.5 overflow-x-auto px-3 py-2">
        {shots.length === 0 ? (
          <div className="flex w-full items-center justify-center rounded border border-dashed border-hairline text-xs text-muted">
            暂无分镜卡片 — 完成左侧音乐解析后，可在右上方点击「用千问生成分镜」或手动新增镜头
          </div>
        ) : (
          shots.map((shot, sIdx) => {
            const selected = shot.id === selectedShotId
            const playingNow = shot.id === activeByTimeId
            const meta = MEDIA_LEVEL_META[shot.media_level]
            const prevEnd = sIdx > 0 ? shots[sIdx - 1].end_s : 0
            const hasOverlap = sIdx > 0 && shot.start_s < prevEnd - 0.05
            const exceedsAudio = Boolean(music && shot.end_s > music.duration_s + 0.5)
            const hasTimelineIssue = hasOverlap || exceedsAudio
            const dur = Math.max(0.1, shot.end_s - shot.start_s)
            const cardWidth = Math.max(152, Math.min(270, Math.round(dur * 42)))
            const thumbUrls =
              shot.preview_keyframe_urls.length > 0
                ? shot.keyframe_strategy.video_mode === 'i2v' ||
                  shot.preview_keyframe_urls.length === 1
                  ? [shot.preview_keyframe_urls[0]]
                  : [
                      shot.preview_keyframe_urls[0],
                      shot.preview_keyframe_urls[shot.preview_keyframe_urls.length - 1],
                    ]
                : shot.preview_ref_url
                  ? [shot.preview_ref_url]
                  : []
            const hasThumb = thumbUrls.length > 0

            return (
              <button
                key={shot.id}
                ref={(el) => {
                  cardRefs.current[shot.id] = el
                }}
                type="button"
                onClick={() => {
                  onSelectShot(shot)
                  onSeek(shot.start_s)
                }}
                style={{
                  width: `${cardWidth}px`,
                  borderTopColor: hasTimelineIssue ? '#F43F5E' : meta.borderHex,
                }}
                className={`group relative flex shrink-0 flex-col justify-between overflow-hidden rounded border border-t-[3px] p-2 text-left transition ${
                  selected
                    ? hasTimelineIssue
                      ? 'border-rose-400 bg-rose-950/35 shadow-md'
                      : 'border-amber-cinema bg-elevated shadow-md'
                    : hasTimelineIssue
                      ? 'border-rose-500/60 bg-rose-950/20 hover:border-rose-400'
                      : playingNow
                        ? 'border-amber-cinema/50 bg-elevated/70'
                        : 'border-hairline bg-canvas hover:border-slate-600'
                }`}
              >
                {hasThumb && (
                  <div className="pointer-events-none absolute inset-0">
                    {thumbUrls.length >= 2 && shot.keyframe_strategy.video_mode === 'fl2v' ? (
                      <div className="grid h-full w-full grid-cols-2">
                        <img
                          src={thumbUrls[0]}
                          alt=""
                          className="h-full w-full border-r border-black/40 object-cover opacity-55"
                        />
                        <img
                          src={thumbUrls[1]}
                          alt=""
                          className="h-full w-full object-cover opacity-55"
                        />
                      </div>
                    ) : (
                      <img
                        src={thumbUrls[0]}
                        alt=""
                        className="h-full w-full object-cover opacity-55"
                      />
                    )}
                    <div className="absolute inset-0 bg-gradient-to-b from-black/75 via-black/45 to-black/85" />
                  </div>
                )}

                <div className="relative z-10 flex w-full items-center justify-between gap-1 text-[11px]">
                  <span className="mono-num font-semibold text-amber-cinema">
                    #{String(shot.index).padStart(2, '0')}
                    {hasTimelineIssue && (
                      <span className="ml-1 rounded bg-rose-500/25 px-1 text-[9px] text-rose-200">
                        {hasOverlap ? '重叠' : '越界'}
                      </span>
                    )}
                  </span>
                  <span className="mono-num text-ink/80">
                    {shot.start_s.toFixed(1)}–{shot.end_s.toFixed(1)}s
                  </span>
                </div>

                <p className="relative z-10 my-1 line-clamp-2 text-xs leading-snug text-ink drop-shadow-sm">
                  {shot.visual_desc}
                </p>

                <div className="relative z-10 flex w-full items-center justify-between text-[10px] text-ink/80">
                  <span className="truncate">
                    {SHOT_SIZE_LABELS[shot.shot_size] || shot.shot_size} ·{' '}
                    {TRANSITION_LABELS[shot.transition_out.type] || shot.transition_out.type}
                  </span>
                  <span className="mono-num shrink-0 rounded bg-console/85 px-1 py-0.5 text-[10px] text-ink">
                    {shot.media_level}
                  </span>
                </div>
              </button>
            )
          })
        )}
      </div>
    </section>
  )
}
