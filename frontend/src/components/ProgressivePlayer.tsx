import { useEffect, useMemo, useRef, useState } from 'react'
import {
  Captions,
  Pause,
  Play,
  SkipBack,
  SkipForward,
} from 'lucide-react'
import type { MusicStructure, ResolvedShot } from '../types/studio'
import {
  CAMERA_MOVE_LABELS,
  MEDIA_LEVEL_META,
  SHOT_SIZE_LABELS,
  TRANSITION_LABELS,
  formatSectionLabel,
  formatTimecode,
  sectionColor,
} from '../utils/labels'

interface ProgressivePlayerProps {
  audioUrl: string | null
  aspectRatio: '16:9' | '9:16'
  music: MusicStructure | null
  shots: ResolvedShot[]
  currentTime: number
  isPlaying: boolean
  selectedShotId: string | null
  audioRef: React.RefObject<HTMLAudioElement>
  onTimeUpdate: (time: number) => void
  onPlayingChange: (playing: boolean) => void
  onSeek: (time: number) => void
  onSelectShot: (shot: ResolvedShot) => void
}

function getKenBurnsTransform(cameraMove: string, progress: number): string {
  const p = Math.min(1, Math.max(0, progress))
  switch (cameraMove) {
    case 'slow_push_in':
      return `scale(${1 + p * 0.12})`
    case 'fast_push_in':
      return `scale(${1 + p * 0.24})`
    case 'pull_out':
      return `scale(${1.14 - p * 0.14})`
    case 'pan_left':
      return `scale(1.1) translateX(${3 - p * 6}%)`
    case 'pan_right':
      return `scale(1.1) translateX(${-3 + p * 6}%)`
    case 'tilt_up':
      return `scale(1.1) translateY(${3 - p * 6}%)`
    case 'tilt_down':
      return `scale(1.1) translateY(${-3 + p * 6}%)`
    case 'orbit_around':
      return `scale(${1.06 + Math.sin(p * Math.PI) * 0.06}) translateX(${Math.sin(p * Math.PI) * 2.5}%)`
    case 'handheld_shake':
      return `scale(1.06) translate(${Math.sin(p * 25) * 0.6}%, ${Math.cos(p * 19) * 0.5}%)`
    default:
      return 'scale(1.02)'
  }
}

export function ProgressivePlayer({
  audioUrl,
  aspectRatio,
  music,
  shots,
  currentTime,
  isPlaying,
  audioRef,
  onTimeUpdate,
  onPlayingChange,
  onSeek,
  onSelectShot,
}: ProgressivePlayerProps) {
  const [showLyrics, setShowLyrics] = useState(true)
  const videoRef = useRef<HTMLVideoElement | null>(null)
  const rafRef = useRef<number | null>(null)

  // High-frequency animation clock bound to the master <audio> element
  useEffect(() => {
    const audio = audioRef.current
    if (!audio) return

    const tick = () => {
      onTimeUpdate(audio.currentTime)
      if (!audio.paused && !audio.ended) {
        rafRef.current = requestAnimationFrame(tick)
      }
    }

    if (isPlaying) {
      rafRef.current = requestAnimationFrame(tick)
    }
    return () => {
      if (rafRef.current !== null) cancelAnimationFrame(rafRef.current)
    }
  }, [isPlaying, audioRef, onTimeUpdate])

  const activeShotIndex = useMemo(() => {
    if (!shots.length) return -1
    const found = shots.findIndex((s) => currentTime >= s.start_s && currentTime < s.end_s)
    if (found !== -1) return found
    if (currentTime >= shots[shots.length - 1].end_s) return shots.length - 1
    return 0
  }, [shots, currentTime])

  const currentShot = activeShotIndex >= 0 ? shots[activeShotIndex] : null
  const prevShot = activeShotIndex > 0 ? shots[activeShotIndex - 1] : null

  const activeLyric = useMemo(() => {
    if (!music?.lyrics?.length) return currentShot?.lyric || ''
    const match = music.lyrics.find((l) => currentTime >= l.start_s && currentTime <= l.end_s)
    return match ? match.text : currentShot?.lyric || ''
  }, [music, currentShot, currentTime])

  const activeSection = useMemo(() => {
    const secs = music?.sections
    if (!secs?.length) return null
    const found = secs.find((s, idx) =>
      idx === secs.length - 1
        ? currentTime >= s.start_s && currentTime <= s.end_s
        : currentTime >= s.start_s && currentTime < s.end_s,
    )
    if (found) return found
    if (currentTime >= secs[secs.length - 1].end_s) return secs[secs.length - 1]
    return secs[0]
  }, [music, currentTime])

  // Check if currentTime sits inside a beat impulse window for subtle visual beat pulse
  const beatActive = useMemo(() => {
    if (!music?.beats?.length) return false
    return music.beats.some((b) => Math.abs(b - currentTime) < 0.08)
  }, [music, currentTime])

  // Keep L3 video element in sync with master audio clock
  useEffect(() => {
    const vid = videoRef.current
    if (!vid || !currentShot || currentShot.media_level !== 'L3') return
    const targetTime = Math.max(0, (currentTime - currentShot.start_s) * (currentShot.video.speed_factor || 1))
    if (Math.abs(vid.currentTime - targetTime) > 0.25) {
      vid.currentTime = targetTime
    }
    if (isPlaying && vid.paused) {
      vid.play().catch(() => undefined)
    } else if (!isPlaying && !vid.paused) {
      vid.pause()
    }
  }, [currentShot, currentTime, isPlaying])

  // Keyboard shortcuts: Space (play/pause), Left/Right or J/L (jump shot)
  useEffect(() => {
    const handleKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null
      if (target && ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName)) return
      if (e.code === 'Space') {
        e.preventDefault()
        const audio = audioRef.current
        if (!audio) return
        if (audio.paused) {
          audio.play().then(() => onPlayingChange(true)).catch(() => undefined)
        } else {
          audio.pause()
          onPlayingChange(false)
        }
      } else if (e.code === 'ArrowLeft' || e.key === 'j' || e.key === 'J') {
        if (!shots.length) return
        e.preventDefault()
        const prevIdx = Math.max(0, activeShotIndex - 1)
        onSeek(shots[prevIdx].start_s)
        onSelectShot(shots[prevIdx])
      } else if (e.code === 'ArrowRight' || e.key === 'l' || e.key === 'L') {
        if (!shots.length) return
        e.preventDefault()
        const nextIdx = Math.min(shots.length - 1, activeShotIndex + 1)
        onSeek(shots[nextIdx].start_s)
        onSelectShot(shots[nextIdx])
      }
    }
    window.addEventListener('keydown', handleKey)
    return () => window.removeEventListener('keydown', handleKey)
  }, [audioRef, shots, activeShotIndex, onPlayingChange, onSeek, onSelectShot])

  function togglePlay() {
    const audio = audioRef.current
    if (!audio) return
    if (audio.paused) {
      audio.play().then(() => onPlayingChange(true)).catch(() => undefined)
    } else {
      audio.pause()
      onPlayingChange(false)
    }
  }

  function jumpShot(delta: number) {
    if (!shots.length) return
    const nextIdx = Math.min(shots.length - 1, Math.max(0, activeShotIndex + delta))
    onSeek(shots[nextIdx].start_s)
    onSelectShot(shots[nextIdx])
  }

  // Transition calculation near shot entry
  const shotElapsed = currentShot ? Math.max(0, currentTime - currentShot.start_s) : 0
  const shotDuration = currentShot ? Math.max(0.1, currentShot.end_s - currentShot.start_s) : 1
  const shotProgress = Math.min(1, shotElapsed / shotDuration)
  const transType = currentShot?.transition_in?.type ?? 'cut'
  const transDur = currentShot?.transition_in?.duration_s || (transType === 'cut' ? 0 : 0.35)
  const inTransRatio = transDur > 0 && shotElapsed < transDur ? shotElapsed / transDur : 1

  let overlayOpacity = 0
  let overlayColor = '#000000'
  let stageBlurPx = 0
  let stageOpacity = 1

  if (inTransRatio < 1) {
    if (transType === 'fade_black') {
      overlayOpacity = 1 - inTransRatio
      overlayColor = '#000000'
    } else if (transType === 'flash_white') {
      overlayOpacity = (1 - inTransRatio) * 0.92
      overlayColor = '#FFFFFF'
    } else if (transType === 'whip_blur') {
      stageBlurPx = (1 - inTransRatio) * 14
    } else if (transType === 'crossfade') {
      stageOpacity = inTransRatio
    }
  }

  const levelMeta = currentShot ? MEDIA_LEVEL_META[currentShot.media_level] : MEDIA_LEVEL_META.L0
  const energyGlow = currentShot ? Math.min(0.32, 0.08 + currentShot.energy * 0.24) : 0.1

  return (
    <div className="flex h-full flex-col justify-between bg-canvas p-3">
      {/* Hidden Master Audio Element */}
      {audioUrl && (
        <audio
          ref={audioRef}
          src={audioUrl}
          onPlay={() => onPlayingChange(true)}
          onPause={() => onPlayingChange(false)}
          onEnded={() => onPlayingChange(false)}
          onTimeUpdate={(e) => onTimeUpdate(e.currentTarget.currentTime)}
        />
      )}

      {/* Stage Viewport */}
      <div className="flex min-h-0 flex-1 items-center justify-center">
        <div
          className={`relative overflow-hidden rounded-md border border-hairline bg-[#07090C] shadow-2xl ${
            aspectRatio === '9:16' ? 'h-full max-h-full aspect-[9/16]' : 'w-full max-w-[820px] aspect-video'
          }`}
        >
          {/* Ambient stage gradient keyed to energy */}
          <div
            className="pointer-events-none absolute inset-0 transition-opacity duration-300"
            style={{
              background: `radial-gradient(circle at 50% 42%, rgba(229, 160, 58, ${energyGlow}), rgba(13, 15, 18, 0.96) 72%)`,
            }}
          />

          {/* Previous shot underlayer for crossfade */}
          {inTransRatio < 1 && transType === 'crossfade' && prevShot && (
            <div className="absolute inset-0 flex items-center justify-center bg-canvas/90 px-8 text-center">
              {prevShot.preview_keyframe_urls[0] || prevShot.preview_ref_url ? (
                <img
                  src={prevShot.preview_keyframe_urls[0] || prevShot.preview_ref_url || ''}
                  alt=""
                  className="h-full w-full object-cover opacity-70"
                />
              ) : (
                <p className="max-w-lg text-base text-muted">{prevShot.visual_desc}</p>
              )}
            </div>
          )}

          {/* Active shot visual tier rendering */}
          <div
            className="absolute inset-0"
            style={{
              opacity: stageOpacity,
              filter: stageBlurPx > 0.2 ? `blur(${stageBlurPx.toFixed(1)}px)` : undefined,
            }}
          >
            {currentShot ? (
              <>
                {currentShot.media_level === 'L3' && currentShot.preview_video_url && (
                  <video
                    ref={videoRef}
                    src={currentShot.preview_video_url}
                    muted
                    playsInline
                    className="h-full w-full object-cover"
                  />
                )}

                {currentShot.media_level === 'L2' && currentShot.preview_keyframe_urls.length > 0 && (
                  <div className="relative h-full w-full overflow-hidden">
                    <img
                      src={currentShot.preview_keyframe_urls[0]}
                      alt={currentShot.visual_desc}
                      className="h-full w-full object-cover"
                      style={{
                        transform: getKenBurnsTransform(currentShot.camera_move, shotProgress),
                      }}
                    />
                    {currentShot.preview_keyframe_urls.length >= 2 && (
                      <img
                        src={currentShot.preview_keyframe_urls[1]}
                        alt=""
                        className="absolute inset-0 h-full w-full object-cover"
                        style={{
                          opacity: shotProgress,
                          transform: getKenBurnsTransform(currentShot.camera_move, shotProgress),
                        }}
                      />
                    )}
                  </div>
                )}

                {currentShot.media_level === 'L1' && currentShot.preview_ref_url && (
                  <div className="relative h-full w-full overflow-hidden">
                    <img
                      src={currentShot.preview_ref_url}
                      alt={currentShot.visual_desc}
                      className="h-full w-full object-cover opacity-45"
                    />
                    <div className="absolute inset-0 bg-gradient-to-t from-black/80 via-black/35 to-black/50" />
                  </div>
                )}

                {/* Text Storyboard Layer (full focus at L0, scrim overlay at L1) */}
                {(currentShot.media_level === 'L0' || currentShot.media_level === 'L1') && (
                  <div className="absolute inset-0 flex flex-col items-center justify-center px-8 text-center">
                    <p
                      className={`max-w-xl font-medium leading-relaxed text-ink ${
                        aspectRatio === '9:16' ? 'text-base' : 'text-lg sm:text-xl'
                      }`}
                    >
                      {currentShot.visual_desc}
                    </p>
                    <div className="mt-4 flex flex-wrap items-center justify-center gap-2 text-xs text-muted">
                      <span className="rounded border border-hairline bg-console/80 px-2 py-0.5">
                        {SHOT_SIZE_LABELS[currentShot.shot_size] || currentShot.shot_size}
                      </span>
                      <span className="rounded border border-hairline bg-console/80 px-2 py-0.5">
                        {CAMERA_MOVE_LABELS[currentShot.camera_move] || currentShot.camera_move}
                      </span>
                      <span className="rounded border border-hairline bg-console/80 px-2 py-0.5">
                        {currentShot.keyframe_strategy.count} 帧 · {currentShot.keyframe_strategy.video_mode.toUpperCase()}
                      </span>
                    </div>
                  </div>
                )}
              </>
            ) : (
              <div className="flex h-full flex-col items-center justify-center px-6 text-center">
                <p className="text-sm font-medium text-ink">
                  {music ? '尚未生成文字分镜脚本' : '请先在右侧解析音乐节奏'}
                </p>
                <p className="mt-1 text-xs text-muted">
                  点击右侧「用千问生成分镜」或让 Antigravity / Codex 写入分镜快照即可即时听歌预览
                </p>
              </div>
            )}
          </div>

          {/* Real-time transition color overlay (fade_black / flash_white) */}
          {overlayOpacity > 0.01 && (
            <div
              className="pointer-events-none absolute inset-0"
              style={{ backgroundColor: overlayColor, opacity: overlayOpacity }}
            />
          )}

          {/* Top HUD: Shot Telemetry & L0-L3 Readiness Badge */}
          {currentShot && (
            <div className="pointer-events-none absolute left-3 right-3 top-3 flex items-center justify-between text-xs">
              <div className="flex items-center gap-2 rounded border border-white/10 bg-black/60 px-2.5 py-1 backdrop-blur-sm">
                <span
                  className={`h-2 w-2 rounded-full transition-transform ${
                    beatActive ? 'scale-125 bg-amber-cinema' : 'bg-slate-500'
                  }`}
                />
                <span className="mono-num font-semibold text-amber-cinema">
                  #{String(currentShot.index).padStart(2, '0')}
                </span>
                <span className="text-ink/90">{formatSectionLabel(currentShot.section_id)}</span>
                <span className="text-muted">·</span>
                <span className="text-muted">
                  入镜 {TRANSITION_LABELS[currentShot.transition_in.type] || currentShot.transition_in.type}
                </span>
              </div>

              <span className={`rounded border px-2 py-0.5 text-[11px] font-medium backdrop-blur-sm ${levelMeta.colorClass}`}>
                {levelMeta.label}
              </span>
            </div>
          )}

          {/* Bottom Subtitle Bar */}
          {showLyrics && activeLyric && (
            <div className="pointer-events-none absolute bottom-4 left-6 right-6 flex justify-center">
              <div className="rounded bg-black/70 px-3.5 py-1.5 text-center text-sm font-medium text-ink shadow-lg backdrop-blur-sm">
                {activeLyric}
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Transport Controls */}
      <div className="mt-2.5 grid grid-cols-[1fr_auto_1fr] items-center gap-2 rounded border border-hairline bg-console px-3 py-1.5 text-xs">
        <div className="flex items-center gap-1.5 justify-self-start">
          <button
            type="button"
            onClick={() => jumpShot(-1)}
            disabled={!shots.length}
            title="上一镜 (J / ←)"
            className="rounded p-1.5 text-muted hover:bg-elevated hover:text-ink disabled:opacity-40"
          >
            <SkipBack className="h-4 w-4" />
          </button>

          <button
            type="button"
            onClick={togglePlay}
            disabled={!audioUrl}
            title="播放 / 暂停 (Space)"
            className="flex h-8 w-8 items-center justify-center rounded-full bg-amber-cinema text-canvas transition hover:brightness-110 disabled:opacity-40"
          >
            {isPlaying ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4 translate-x-[1px]" />}
          </button>

          <button
            type="button"
            onClick={() => jumpShot(1)}
            disabled={!shots.length}
            title="下一镜 (L / →)"
            className="rounded p-1.5 text-muted hover:bg-elevated hover:text-ink disabled:opacity-40"
          >
            <SkipForward className="h-4 w-4" />
          </button>
        </div>

        {/* Centered Current Section + Time Readout (single canonical HUD) */}
        <div className="flex items-center justify-center gap-2 whitespace-nowrap justify-self-center">
          {activeSection && (
            <span className="flex items-center gap-1.5 rounded-full border border-hairline bg-canvas px-2 py-0.5 text-[11px] font-medium text-ink">
              <span
                className="h-2 w-2 shrink-0 rounded-full"
                style={{ backgroundColor: sectionColor(activeSection.label) }}
              />
              {formatSectionLabel(activeSection.label)}
            </span>
          )}
          <span className="mono-num text-sm font-semibold text-amber-cinema">
            {formatTimecode(currentTime)}
          </span>
          <span className="mono-num rounded bg-canvas px-1.5 py-0.5 text-[11px] text-ink/90">
            {currentTime.toFixed(1)}s
          </span>
          <span className="mono-num hidden text-muted md:inline">
            / {formatTimecode(music?.duration_s || 0)}
          </span>
        </div>

        <div className="flex items-center gap-3 justify-self-end text-muted">
          {music && (
            <span className="mono-num hidden xl:inline">
              BPM {music.bpm.toFixed(1)} · {music.sections.length} 段
            </span>
          )}
          <button
            type="button"
            onClick={() => setShowLyrics((v) => !v)}
            className={`flex items-center gap-1 rounded px-2 py-1 transition ${
              showLyrics ? 'bg-elevated text-amber-cinema' : 'text-muted hover:text-ink'
            }`}
          >
            <Captions className="h-3.5 w-3.5" />
            歌词
          </button>
        </div>
      </div>
    </div>
  )
}
