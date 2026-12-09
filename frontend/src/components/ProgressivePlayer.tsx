import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  Captions,
  FileText,
  Loader2,
  Pause,
  Play,
  SkipBack,
  SkipForward,
} from 'lucide-react'
import type { MusicStructure, ResolvedShot, VideoJobState } from '../types/studio'
import {
  CAMERA_MOVE_LABELS,
  MEDIA_LEVEL_META,
  SHOT_SIZE_LABELS,
  TRANSITION_LABELS,
  formatSectionLabel,
  formatTimecode,
  formatVideoStrategyBadge,
  formatVideoStrategyTooltip,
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
  activeVideoJob?: VideoJobState | null
  compact?: boolean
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
  activeVideoJob = null,
  compact = false,
  audioRef,
  onTimeUpdate,
  onPlayingChange,
  onSeek,
  onSelectShot,
}: ProgressivePlayerProps) {
  const [showLyrics, setShowLyrics] = useState(true)
  const [showShotText, setShowShotText] = useState(true)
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

  const syncVideoElement = useCallback(
    (vid: HTMLVideoElement, shot: ResolvedShot) => {
      if (shot.media_level !== 'L3') return
      // Aligned clips already match exact shot duration via FFmpeg setpts; do NOT compound speed_factor.
      const isAligned = Boolean(shot.video.aligned_mp4)
      const rate = isAligned ? 1 : shot.video.speed_factor || 1
      if (Math.abs(vid.playbackRate - rate) > 0.01) {
        vid.playbackRate = rate
      }
      const rawTarget = Math.max(0, (currentTime - shot.start_s) * rate)
      const clampedTarget =
        Number.isFinite(vid.duration) && vid.duration > 0
          ? Math.min(rawTarget, Math.max(0, vid.duration - 0.04))
          : rawTarget
      if (Math.abs(vid.currentTime - clampedTarget) > 0.2) {
        vid.currentTime = clampedTarget
      }
      if (isPlaying && vid.paused) {
        vid.play().catch(() => undefined)
      } else if (!isPlaying && !vid.paused) {
        vid.pause()
      }
    },
    [currentTime, isPlaying],
  )

  // Keep L3 video element in sync with master audio clock
  useEffect(() => {
    const vid = videoRef.current
    if (!vid || !currentShot || currentShot.media_level !== 'L3') return
    syncVideoElement(vid, currentShot)
  }, [currentShot, syncVideoElement])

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

  // Build ordered display keyframes:
  // - I2V or single image: show 1 image across entire shot duration
  // - FL2V with 2+ images: pick first & last frames and split duration evenly 50% / 50%
  const displayKeyframes = useMemo(() => {
    if (!currentShot || currentShot.media_level !== 'L2' || !currentShot.preview_keyframe_urls.length) {
      return []
    }
    const urls = currentShot.preview_keyframe_urls
    if (currentShot.keyframe_strategy.video_mode === 'i2v' || urls.length === 1) {
      return [urls[0]]
    }
    if (currentShot.keyframe_strategy.video_mode === 'fl2v' && urls.length >= 2) {
      return [urls[0], urls[urls.length - 1]]
    }
    return urls
  }, [currentShot])

  const frameCount = displayKeyframes.length
  const activeFrameIdx =
    frameCount <= 1 ? 0 : Math.min(frameCount - 1, Math.floor(shotProgress * frameCount))
  const segmentProgress =
    frameCount <= 1
      ? shotProgress
      : Math.min(1, Math.max(0, shotProgress * frameCount - activeFrameIdx))
  const frameSegmentLabel =
    currentShot?.media_level === 'L2' && frameCount >= 2
      ? currentShot.keyframe_strategy.video_mode === 'fl2v' && frameCount === 2
        ? activeFrameIdx === 0
          ? '首帧 1/2'
          : '尾帧 2/2'
        : `第 ${activeFrameIdx + 1}/${frameCount} 帧`
      : null

  return (
    <div className={`flex h-full flex-col justify-between bg-canvas ${compact ? 'p-2.5' : 'p-3'}`}>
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
            aspectRatio === '9:16'
              ? 'h-full max-h-full aspect-[9/16]'
              : compact
                ? 'w-full max-w-full aspect-video'
                : 'w-full max-w-[820px] aspect-video'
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
                    key={currentShot.preview_video_url}
                    ref={videoRef}
                    src={currentShot.preview_video_url}
                    muted
                    playsInline
                    onLoadedMetadata={(e) => syncVideoElement(e.currentTarget, currentShot)}
                    className="h-full w-full object-cover"
                  />
                )}

                {currentShot.media_level === 'L2' && displayKeyframes.length > 0 && (
                  <div className="relative h-full w-full overflow-hidden">
                    {displayKeyframes.map((kfUrl, idx) => {
                      const isActiveFrame = idx === activeFrameIdx
                      return (
                        <img
                          key={`${currentShot.id}-kf-${idx}-${kfUrl}`}
                          src={kfUrl}
                          alt={idx === 0 ? currentShot.visual_desc : ''}
                          className={`absolute inset-0 h-full w-full object-cover transition-opacity duration-150 ${
                            isActiveFrame ? 'opacity-100' : 'opacity-0'
                          }`}
                          style={{
                            transform: getKenBurnsTransform(
                              currentShot.camera_move,
                              isActiveFrame ? segmentProgress : idx < activeFrameIdx ? 1 : 0,
                            ),
                          }}
                        />
                      )
                    })}
                    <div className="pointer-events-none absolute inset-0 bg-gradient-to-t from-black/75 via-transparent to-black/30" />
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
                  <div
                    className={`absolute inset-0 flex flex-col items-center justify-center text-center ${
                      compact ? 'px-4' : 'px-8'
                    }`}
                  >
                    <p
                      className={`max-w-xl font-medium leading-relaxed text-ink ${
                        compact || aspectRatio === '9:16'
                          ? 'text-sm sm:text-base'
                          : 'text-lg sm:text-xl'
                      }`}
                    >
                      {currentShot.visual_desc}
                    </p>
                    <div className="mt-4 flex flex-wrap items-center justify-center gap-2 text-xs text-muted">
                      <span title="景别" className="rounded border border-hairline bg-console/80 px-2 py-0.5">
                        {SHOT_SIZE_LABELS[currentShot.shot_size] || currentShot.shot_size}
                      </span>
                      <span title="运镜方式" className="rounded border border-hairline bg-console/80 px-2 py-0.5">
                        {CAMERA_MOVE_LABELS[currentShot.camera_move] || currentShot.camera_move}
                      </span>
                      <span
                        title={formatVideoStrategyTooltip(
                          currentShot.keyframe_strategy.count,
                          currentShot.keyframe_strategy.video_mode,
                        )}
                        className="cursor-help rounded border border-hairline bg-console/80 px-2 py-0.5 text-ink/85"
                      >
                        {formatVideoStrategyBadge(
                          currentShot.keyframe_strategy.count,
                          currentShot.keyframe_strategy.video_mode,
                        )}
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
            <div
              className={`pointer-events-none absolute flex items-center justify-between ${
                compact ? 'left-2 right-2 top-2 text-[11px]' : 'left-3 right-3 top-3 text-xs'
              }`}
            >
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
                {!compact && (
                  <>
                    <span className="text-muted">·</span>
                    <span className="text-muted">
                      入镜 {TRANSITION_LABELS[currentShot.transition_in.type] || currentShot.transition_in.type}
                    </span>
                  </>
                )}
              </div>

              <div className="flex items-center gap-2">
                {activeVideoJob &&
                  activeVideoJob.shot_id === currentShot.id &&
                  (activeVideoJob.status === 'queued' || activeVideoJob.status === 'running') && (
                    <span className="mono-num flex items-center gap-1 rounded border border-amber-cinema/50 bg-black/75 px-2 py-0.5 text-[11px] font-medium text-amber-cinema backdrop-blur-sm">
                      <Loader2 className="h-3 w-3 animate-spin" />
                      视频渲染中 {activeVideoJob.progress_pct}%
                    </span>
                  )}
                {frameSegmentLabel && (
                  <span className="mono-num rounded border border-amber-cinema/45 bg-black/65 px-2 py-0.5 text-[11px] font-medium text-amber-cinema backdrop-blur-sm">
                    {frameSegmentLabel}
                  </span>
                )}
                <span className={`rounded border px-2 py-0.5 text-[11px] font-medium backdrop-blur-sm ${levelMeta.colorClass}`}>
                  {levelMeta.label}
                </span>
              </div>
            </div>
          )}

          {/* Bottom Overlay Stack: Storyboard Text (on L2/L3 media) + Lyric Bar */}
          {((showShotText &&
            currentShot &&
            (currentShot.media_level === 'L2' || currentShot.media_level === 'L3')) ||
            (showLyrics && activeLyric)) && (
            <div
              className={`pointer-events-none absolute flex flex-col items-center gap-1.5 ${
                compact ? 'inset-x-2 bottom-2' : 'inset-x-4 bottom-3'
              }`}
            >
              {showShotText &&
                currentShot &&
                (currentShot.media_level === 'L2' || currentShot.media_level === 'L3') && (
                  <div className="max-w-[94%] rounded border border-white/10 bg-black/70 px-3 py-1.5 text-left shadow-lg backdrop-blur-sm">
                    <div className="flex flex-wrap items-center gap-1.5 text-[10px] text-amber-cinema">
                      <span>{SHOT_SIZE_LABELS[currentShot.shot_size] || currentShot.shot_size}</span>
                      <span className="text-muted">·</span>
                      <span>
                        {CAMERA_MOVE_LABELS[currentShot.camera_move] || currentShot.camera_move}
                      </span>
                      <span className="text-muted">·</span>
                      <span className="text-ink/80">
                        {formatVideoStrategyBadge(
                          currentShot.keyframe_strategy.count,
                          currentShot.keyframe_strategy.video_mode,
                        )}
                      </span>
                      {frameSegmentLabel && (
                        <span className="rounded bg-amber-cinema/20 px-1 py-0 text-[10px] text-amber-cinema">
                          {frameSegmentLabel}
                        </span>
                      )}
                    </div>
                    <p
                      className={`mt-0.5 line-clamp-2 leading-snug text-ink/95 ${
                        compact ? 'text-[11px]' : 'text-xs sm:text-[13px]'
                      }`}
                    >
                      {currentShot.visual_desc}
                    </p>
                  </div>
                )}

              {showLyrics && activeLyric && (
                <div
                  className={`rounded bg-black/75 px-3 py-1 text-center font-medium text-ink shadow-lg backdrop-blur-sm ${
                    compact ? 'text-xs' : 'text-sm'
                  }`}
                >
                  {activeLyric}
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Transport Controls */}
      <div
        className={`rounded border border-hairline bg-console text-xs ${
          compact
            ? 'mt-2 flex flex-wrap items-center justify-between gap-1.5 px-2 py-1.5'
            : 'mt-2.5 grid grid-cols-[1fr_auto_1fr] items-center gap-2 px-3 py-1.5'
        }`}
      >
        <div className="flex items-center gap-1 justify-self-start">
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
        <div className="flex items-center justify-center gap-1.5 whitespace-nowrap justify-self-center">
          {activeSection && (
            <span className="flex items-center gap-1 rounded-full border border-hairline bg-canvas px-2 py-0.5 text-[11px] font-medium text-ink">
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
          {!compact && (
            <>
              <span className="mono-num rounded bg-canvas px-1.5 py-0.5 text-[11px] text-ink/90">
                {currentTime.toFixed(1)}s
              </span>
              <span className="mono-num hidden text-muted md:inline">
                / {formatTimecode(music?.duration_s || 0)}
              </span>
            </>
          )}
        </div>

        <div className="flex items-center gap-1 justify-self-end text-muted">
          {!compact && music && (
            <span className="mono-num hidden xl:inline">
              BPM {music.bpm.toFixed(1)} · {music.sections.length} 段
            </span>
          )}
          <button
            type="button"
            onClick={() => setShowShotText((v) => !v)}
            title="在关键帧/视频画面下方显示文字分镜描述"
            className={`flex items-center gap-1 rounded px-2 py-1 transition ${
              showShotText ? 'bg-elevated text-amber-cinema' : 'text-muted hover:text-ink'
            }`}
          >
            <FileText className="h-3.5 w-3.5" />
            {compact ? '文案' : '分镜文案'}
          </button>
          <button
            type="button"
            onClick={() => setShowLyrics((v) => !v)}
            title="显示歌词字幕"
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
