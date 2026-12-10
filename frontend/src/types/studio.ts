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

export interface StageLockInfo {
  locked: boolean
  locked_at: string | null
  locked_by: 'director' | 'autopilot' | null
}

export interface StageLocks {
  step1: StageLockInfo
  step2: StageLockInfo
  step3: StageLockInfo
  step4: StageLockInfo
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
  stage_locks?: StageLocks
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
  description?: string
  aliases?: string[]
  orig_width: number
  orig_height: number
  width: number
  height: number
  upscaled: boolean
  upscale_method: string
}

export interface ProjectAssetItem extends KeyframeReferenceItem {
  enabled: boolean
  created_at: string
  updated_at: string
}

export interface ProjectAssetLibraryResponse {
  assets: ProjectAssetItem[]
  total: number
  enabled_count: number
  max_assets: number
  added?: ProjectAssetItem[]
  added_count?: number
  asset?: ProjectAssetItem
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
  project?: ProjectConfig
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

export interface StoryboardCoCreateSession {
  messages: PromptCoCreateMessage[]
  draft_director_feedback: string
  draft_scope: 'all' | 'sections'
  draft_target_section_ids: string[]
  draft_pacing_note: string
  updated_at: string
  brief_updated_at?: string
  storyboard_updated_at?: string
  brief_newer_than_session?: boolean
  brief_newer_than_storyboard?: boolean
}

export interface StoryboardCoCreateResponse {
  session: StoryboardCoCreateSession
  reply: PromptCoCreateMessage
  updated_fields: string[]
  draft_director_feedback: string
  draft_scope: 'all' | 'sections'
  draft_target_section_ids: string[]
  draft_pacing_note: string
  model: string
}

export interface GalleryTopicInfo {
  top: string
  branch: string
  topic: string
  count: number
  dir_hint: string
}

export interface GalleryStatusResponse {
  available: boolean
  gallery_dir: string
  total_images: number
  branches: string[]
  topics: GalleryTopicInfo[]
  error?: string
}

export interface GalleryCandidate {
  path: string
  score: number
  top: string
  branch: string
  topic: string
  name: string
  width: number
  height: number
  preview_url: string
  noise?: boolean
}

export type ReferencePlanStatus = 'pending' | 'adopted' | 'rejected' | 'no_match'

export interface ReferencePlanItem {
  id: string
  shot_id: string
  shot_index: number
  keyframe_id: string
  label: string
  role: RefRole
  reason: string
  query_zh: string
  search_keywords: string[]
  keep_keywords: string[]
  suggested_branch: string
  suggested_out_dir: string
  candidates: GalleryCandidate[]
  best_score: number
  status: ReferencePlanStatus
  adopted_gallery_path: string | null
  adopted_ref_id: string | null
  adopted_project_path: string | null
  reject_note: string
}

export interface ReferencePlanDocument {
  schema_version: string
  project_slug: string
  variant_id: string
  match_threshold: number
  summary: string
  source_model: string
  gallery_dir: string
  gallery_count: number
  updated_at: string
  items: ReferencePlanItem[]
}

export interface ReferencePlanStats {
  total: number
  pending: number
  adopted: number
  rejected: number
  no_match: number
  missing_count: number
}

export interface ReferencePlanResponse {
  plan: ReferencePlanDocument | null
  stats: ReferencePlanStats
  storyboard?: StoryboardResponse
}

export interface MissingRefWishlistTask {
  id: string
  label: string
  out: string
  branch: string
  role: RefRole
  status_breakdown: string[]
  query_zh: string
  searches: string[]
  keep: string[]
  per_cat: number
  min_short_edge: number
  aspect_ratio: string
  reason: string
  director_note: string
  visual_style_hint: string
  shot_indices: number[]
  shot_ids: string[]
  plan_item_ids: string[]
}

export interface MissingRefWishlistResponse {
  schema_version: string
  project_slug: string
  project_title: string
  generated_at: string
  match_threshold: number
  gallery_dir: string
  deduped: boolean
  summary: {
    total_plan_items: number
    adopted_count: number
    no_match_count: number
    rejected_count: number
    pending_count: number
    task_count: number
  }
  download_tasks: MissingRefWishlistTask[]
}

export interface ExportWishlistResponse {
  wishlist: MissingRefWishlistResponse
  requests_dir: string
  json_path: string
  md_path: string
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

export type AutopilotStageKey =
  | 'step1_music'
  | 'step2_storyboard'
  | 'step2_5_refs'
  | 'step3_keyframes'
  | 'step4_videos'
  | 'step5_export'

export type ExportResolutionPreset = 'source' | '720p' | '1080p'

export interface ExportConfig {
  resolution: ExportResolutionPreset
  fps: number
  apply_transitions: boolean
  allow_rough_cut: boolean
  export_srt: boolean
  audio_bitrate?: string
  crf?: number
  filename_stem?: string | null
}

export interface ExportRecord {
  export_id: string
  filename: string
  rel_path: string
  abs_path: string
  srt_rel_path: string | null
  created_at: string
  duration_s: number
  width: number
  height: number
  fps: number
  file_size_bytes: number
  resolution: string
  shot_count: number
  l3_count: number
  fallback_count: number
  apply_transitions: boolean
  variant_id: string
}

export interface ExportJobState {
  job_id: string
  slug: string
  status: 'running' | 'completed' | 'failed' | 'cancelled'
  stage: string
  progress_pct: number
  done_steps: number
  total_steps: number
  config: ExportConfig
  created_at: string
  finished_at: string | null
  record: ExportRecord | null
  error: string | null
}

export interface AutopilotConfig {
  stop_after_step: 2 | 3 | 4 | 5
  refine_sections: boolean
  use_ref_gallery: boolean
  ref_match_threshold: number
  auto_export_missing_wishlist: boolean
  video_quality_preset: VideoQualityPreset
  export_resolution?: ExportResolutionPreset
  overwrite_existing: boolean
  model?: string | null
}

export interface AutopilotStageItem {
  key: AutopilotStageKey
  label: string
  status: 'pending' | 'running' | 'completed' | 'skipped' | 'failed' | 'cancelled'
  detail: string
  done_count: number
  total_count: number
}

export interface AutopilotLogEntry {
  at: string
  level: 'info' | 'success' | 'warn' | 'error'
  message: string
}

export interface AutopilotJobState {
  job_id: string
  slug: string
  status: 'running' | 'completed' | 'failed' | 'cancelled'
  current_stage: AutopilotStageKey | null
  progress_pct: number
  config: AutopilotConfig
  stages: AutopilotStageItem[]
  logs: AutopilotLogEntry[]
  created_at: string
  finished_at: string | null
  error: string | null
  wishlist_path: string | null
  export_rel_path?: string | null
  summary: Record<string, number>
}

export interface StageLockResponse {
  project: ProjectConfig
  storyboard: StoryboardResponse
}
