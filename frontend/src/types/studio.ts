export type MediaLevel = 'L0' | 'L1' | 'L2' | 'L3'
export type TransitionType = 'cut' | 'crossfade' | 'fade_black' | 'flash_white' | 'whip_blur'
export type PipelineStep = 1 | 2 | 3 | 4 | 5

export interface BriefConfig {
  no_protagonist: boolean
  theme: string
  visual_style: string
  color_palette: string
  protagonist: string
  pacing_preference: 'narrative' | 'balanced' | 'beat_driven'
  aspect_ratio: '16:9' | '9:16'
  custom_notes: string
}

export interface ModeConfig {
  id: string
  name: string
  description: string
  require_character_anchor: boolean
  pacing_bias: string
  section_duration_ranges: Record<string, [number, number]>
  default_video_mode_bias: Record<string, string>
  preferred_transitions: string[]
  prompt_guidance: string
}

export interface ProjectConfig {
  schema_version: string
  slug: string
  title: string
  mode: string
  created_at: string
  updated_at: string
  audio_file: string | null
  lyrics_file: string | null
  active_variant: string | null
  aspect_ratio: '16:9' | '9:16'
  archived?: boolean
  providers: Record<string, string>
}

export interface ProjectSummary {
  slug: string
  title: string
  mode: string
  created_at: string
  updated_at: string
  has_analysis: boolean
  active_variant: string | null
  shot_count: number
  duration_s: number
  bpm: number | null
  archived?: boolean
}

export interface ModelServiceStatus {
  key: string
  name: string
  endpoint: string
  online: boolean
  detail: string
  models: string[]
}

export interface EnergyPoint {
  t: number
  rms: number
}

export interface MusicSection {
  id: string
  label: string
  start_s: number
  end_s: number
  avg_energy: number
  peak_energy: number
  mood: string
}

export interface LyricLine {
  start_s: number
  end_s: number
  text: string
}

export interface MusicStructure {
  schema_version: string
  audio_path: string
  duration_s: number
  sample_rate: number
  bpm: number
  beats: number[]
  downbeats: number[]
  energy_curve: EnergyPoint[]
  peaks: number[]
  sections: MusicSection[]
  lyrics: LyricLine[]
  lyrics_alignment_source: 'lrc' | 'srt' | 'plain_estimated' | 'none'
  waveform_peaks: number[]
}

export interface TransitionSpec {
  type: TransitionType
  duration_s: number
  beat_locked: boolean
}

export interface RefCandidateItem {
  source: string
  url_or_path: string
  thumb_url: string
  width: number
  height: number
  title: string
  tags?: string[]
}

export interface UpscaleResult {
  output_path: string
  orig_width: number
  orig_height: number
  width: number
  height: number
  upscaled: boolean
  method: string
}

export type RefRole = 'subject' | 'scene' | 'style' | 'composition' | 'character'

export interface KeyframeReferenceItem {
  id: string
  path: string
  label: string
  role: RefRole
  source: string
  orig_width: number
  orig_height: number
  width: number
  height: number
  upscaled: boolean
  upscale_method: string
}

export interface KeyframeItem {
  id: string
  role: 'first_frame' | 'last_frame' | 'mid_frame'
  desc: string
  search_queries: string[]
  ref_candidates: RefCandidateItem[]
  reference_images?: KeyframeReferenceItem[]
  selected_ref_hd: string | null
  use_character_anchor: boolean
  generated_candidates: string[]
  selected_keyframe: string | null
  status: string
  image_prompt?: string
  negative_prompt?: string
  prompt_notes?: string
  desc_confirmed?: boolean
  prompt_confirmed?: boolean
  image_confirmed?: boolean
  ref_source?: string
  ref_orig_width?: number
  ref_orig_height?: number
  ref_width?: number
  ref_height?: number
  ref_upscaled?: boolean
  ref_upscale_method?: string
}

export interface KeyframeStrategy {
  count: number
  video_mode: 't2v' | 'i2v' | 'fl2v'
  rationale: string
}

export type VideoQualityPreset = 'turbo_preview' | 'standard' | 'cinema'

export interface VideoSpec {
  provider: string
  mode: string | null
  quality_preset: VideoQualityPreset | string
  prompt: string
  status: string
  raw_mp4: string | null
  aligned_mp4: string | null
  generated_candidates: string[]
  duration_s: number
  width: number
  height: number
  fps: number
  frames: number
  speed_factor: number
  seed: number | null
  error: string | null
}

export interface Shot {
  id: string
  index: number
  section_id: string
  start_s: number
  end_s: number
  lyric: string
  visual_desc: string
  shot_size: string
  camera_move: string
  energy: number
  transition_in: TransitionSpec
  transition_out: TransitionSpec
  keyframe_strategy: KeyframeStrategy
  keyframes: KeyframeItem[]
  video: VideoSpec
}

export interface ResolvedShot extends Shot {
  media_level: MediaLevel
  preview_ref_url: string | null
  preview_keyframe_urls: string[]
  history_keyframe_images?: string[]
  preview_video_url: string | null
}

export interface StoryboardDocument {
  schema_version: string
  variant_id: string
  source_model: string
  mode: string
  created_at: string
  notes: string
  approved?: boolean
  approved_at?: string | null
  shots: Shot[]
}

export interface ValidationIssue {
  severity: 'error' | 'warning'
  shot_id: string | null
  code: string
  message: string
}

export interface ValidationReport {
  valid: boolean
  error_count: number
  warning_count: number
  beat_alignment_ratio: number
  issues: ValidationIssue[]
}

export interface StoryboardResponse {
  active_variant: string | null
  variants: string[]
  storyboard: StoryboardDocument | null
  resolved_shots: ResolvedShot[]
  validation: ValidationReport | null
}

export interface SectionSnapshot {
  version_id: string
  created_at: string
  source: 'auto_analyze' | 'llm_refine' | 'manual_edit'
  note: string
  sections: MusicSection[]
}

export interface SectionReasonItem {
  id: string
  label: string
  reason: string
}

export interface RefineSectionsResponse {
  music: MusicStructure
  section_history: SectionHistory
  summary: string
  reasons: SectionReasonItem[]
  model: string
}

export interface SectionHistory {
  active_version_id: string | null
  snapshots: SectionSnapshot[]
}

export interface ProjectDetailResponse {
  project: ProjectConfig
  brief: BriefConfig
  music: MusicStructure | null
  section_history?: SectionHistory
  variants: string[]
  lyrics_text: string
}

export interface VariantMetrics {
  variant_id: string
  source_model: string
  shot_count: number
  total_duration_s: number
  avg_shot_duration_s: number
  min_shot_duration_s: number
  max_shot_duration_s: number
  chorus_avg_duration_s: number | null
  beat_alignment_ratio: number
  fl2v_ratio: number
  avg_keyframes_per_shot: number
  transition_distribution: Record<string, number>
}

export interface ShotDiffItem {
  time_range: string
  shot_a_id: string | null
  shot_b_id: string | null
  shot_a_summary: string
  shot_b_summary: string
  differences: string[]
}

export interface DiffReport {
  variant_a: string
  variant_b: string
  metrics_a: VariantMetrics
  metrics_b: VariantMetrics
  shot_diffs: ShotDiffItem[]
}

export interface BriefCoCreateMessage {
  role: 'user' | 'assistant'
  content: string
  created_at: string
  updated_fields: string[]
  quick_replies: string[]
}

export interface BriefCoCreateSession {
  messages: BriefCoCreateMessage[]
  draft_brief: BriefConfig | null
  updated_at: string
}

export interface BriefCoCreateResponse {
  session: BriefCoCreateSession
  reply: BriefCoCreateMessage
  draft_brief: BriefConfig
  updated_fields: string[]
  model: string
}

export interface PromptCoCreateMessage {
  role: 'user' | 'assistant'
  content: string
  created_at: string
  updated_fields: string[]
  quick_replies: string[]
}

export interface PromptCoCreateSession {
  shot_id: string
  keyframe_id: string
  messages: PromptCoCreateMessage[]
  draft_image_prompt: string
  draft_negative_prompt: string
  draft_prompt_notes: string
  draft_desc: string
  updated_at: string
}

export interface PromptCoCreateResponse {
  session: PromptCoCreateSession
  reply: PromptCoCreateMessage
  draft_image_prompt: string
  draft_negative_prompt: string
  draft_prompt_notes: string
  draft_desc: string
  updated_fields: string[]
  model: string
}

export interface RecommendKeyframesResponse extends StoryboardResponse {
  summary: string
  model: string
}

export interface GenerateKeyframePromptResponse extends StoryboardResponse {
  keyframe: KeyframeItem
  model: string
}

export interface GenerateAllShotPromptsResponse extends StoryboardResponse {
  generated_count: number
}

export interface GenerateKeyframeImageResponse extends StoryboardResponse {
  keyframe: KeyframeItem
  image_rel_path: string
  used_reference_count?: number
  used_prompt?: string
  auto_fused_references?: boolean
}

export interface GenerateShotImagesResponse extends StoryboardResponse {
  generated_count: number
}

export interface SearchReferencesResponse extends StoryboardResponse {
  query: string
  candidates: RefCandidateItem[]
  keyframe: KeyframeItem
}

export interface ReferenceActionResponse extends StoryboardResponse {
  keyframe: KeyframeItem
  upscale: UpscaleResult
}

export interface VideoJobState {
  job_id: string
  slug: string
  shot_id: string
  shot_index: number
  mode: string
  quality_preset: VideoQualityPreset | string
  prompt: string
  seed: number | null
  status: 'queued' | 'running' | 'completed' | 'failed' | 'cancelled'
  stage: string
  step: number
  total_steps: number
  progress_pct: number
  created_at: string
  started_at: string | null
  finished_at: string | null
  aligned_mp4: string | null
  raw_mp4: string | null
  error: string | null
}

export interface GenerateShotVideoResponse {
  job: VideoJobState
  already_active: boolean
}

export interface BatchGenerateVideosResponse {
  jobs: VideoJobState[]
  queued_count: number
  skipped: Array<{ shot_id: string; reason: string }>
}

export interface ShotVideoActionResponse extends StoryboardResponse {
  shot: Shot
}

export interface SelectKeyframeImageResponse extends StoryboardResponse {
  keyframe: KeyframeItem
}

export interface VideoPromptCoCreateSession {
  shot_id: string
  messages: PromptCoCreateMessage[]
  draft_video_prompt: string
  draft_motion_notes: string
  updated_at: string
}

export interface VideoPromptCoCreateResponse {
  session: VideoPromptCoCreateSession
  reply: PromptCoCreateMessage
  updated_fields: string[]
  draft_video_prompt: string
  draft_motion_notes: string
  model: string
}

export interface EvalLogEntry {
  timestamp: string
  variant_a: string
  variant_b: string | null
  critique: string
  tags: string[]
  metrics_snapshot: Record<string, VariantMetrics>
}
