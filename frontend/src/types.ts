export type Episode = {
  id: string;
  title: string;
  recording_date?: string | null;
  status: string;
  media_analysis_status: string;
  transcription_status: string;
  context?: EpisodeContext | null;
  clip_count: number;
  asset_count: number;
  media_asset_count: number;
  transcript_segment_count: number;
  whisperx_segment_count: number;
  whisperx_duration_seconds?: number | null;
};

export type EpisodeContext = {
  host_name?: string | null;
  guest_name?: string | null;
  guest_role?: string | null;
  guest_company?: string | null;
  icp?: string | null;
  hot_topic?: string | null;
  episode_plan?: string | null;
};

export type ShowProfile = {
  show_name?: string | null;
  show_tagline?: string | null;
  show_mission?: string | null;
  persistent_icp?: string | null;
  brand_voice?: string | null;
  content_goals?: string | null;
  content_avoid?: string | null;
};

export type ClipMetadata = {
  title: string;
  caption: string;
  hashtags: string[];
};

export type RenderedClip = {
  id: string;
  render_type: string;
  status: string;
  filename?: string | null;
  error?: string | null;
};

export type AnalysisResult = {
  episode_id: string;
  status: string;
  summary?: string | null;
  generated_clip_count: number;
};

export type AnalysisEvent = {
  id: number;
  episode_id: string;
  event_type: string;
  message: string;
  level: "info" | "success" | "warning" | "error" | string;
  progress?: number | null;
  data: Record<string, unknown>;
  created_at: string;
};

export type AuthUser = {
  id: string;
  username: string;
  display_name: string;
};

export type AuthSession = {
  access_token: string;
  token_type: "bearer" | string;
  expires_at: number;
  user: AuthUser;
};

export type AuthProfilePayload = {
  username?: string;
  display_name?: string;
  current_password?: string;
  new_password?: string;
};

export type AiProvider = "azure_openai" | "openai" | "ollama";

export type AiProviderStatus = {
  default_provider: AiProvider;
  providers: AiProvider[];
  azure_openai_configured: boolean;
  azure_openai_transcription_configured: boolean;
  openai_configured: boolean;
  ollama_configured: boolean;
};

export type ClipSegment = {
  start: number;
  end: number;
};

export type Clip = {
  id: string;
  episode_id: string;
  target_platform: string;
  status: string;
  start_seconds: number;
  end_seconds: number;
  duration_seconds: number;
  segments?: ClipSegment[] | null;
  excerpt: string;
  reasoning: string;
  metadata: ClipMetadata[];
  rendered_clips: RenderedClip[];
};

export type KeywordSuggestionItem = {
  term: string;
  score: number;
  sources: string[];
  reason: string;
};

export type KeywordSuggestionResponse = {
  clip_id: string;
  query: string;
  source: string;
  region_code: string;
  relevance_language: string;
  seo_keywords: KeywordSuggestionItem[];
  youtube_tags: string[];
  hashtags: string[];
  related_video_count: number;
  related_video_titles: string[];
  warning?: string | null;
};

export type PlatformStatusBreakdown = {
  total: number;
  approved: number;
  recommended: number;
  rejected: number;
};

export type DashboardStats = {
  total_episodes: number;
  total_clips: number;
  clips_by_platform: {
    tiktok: number;
    instagram_reels: number;
    youtube_shorts: number;
    linkedin: number;
    highlights: number;
  };
  clips_by_status: {
    draft: number;
    recommended: number;
    approved: number;
    rejected: number;
    exported: number;
  };
  platform_status: {
    tiktok: PlatformStatusBreakdown;
    instagram_reels: PlatformStatusBreakdown;
    youtube_shorts: PlatformStatusBreakdown;
    linkedin: PlatformStatusBreakdown;
    highlights: PlatformStatusBreakdown;
  };
  approved_clips: number;
  total_renders: {
    total: number;
    video: number;
    audio: number;
    pending: number;
    completed: number;
    failed: number;
  };
  total_exports: number;
  total_assets: number;
};

export type AnalysisSectionKey = "tiktok" | "instagram_reels" | "youtube_shorts" | "linkedin" | "highlights";

export type AnalysisSectionConfig = {
  enabled: boolean;
  target_count: number;
  duration_min_seconds: number | null;
  duration_max_seconds: number | null;
};

export type AnalysisPayload = {
  ai_provider: AiProvider;
  custom_instructions?: string | null;
  sections: Record<AnalysisSectionKey, AnalysisSectionConfig>;
};
