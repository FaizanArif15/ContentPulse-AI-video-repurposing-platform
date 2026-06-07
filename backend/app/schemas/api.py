from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class EpisodeCreate(BaseModel):
    title: str = Field(default="Untitled episode", min_length=1, max_length=255)
    recording_date: str | None = None


class EpisodeUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    recording_date: str | None = None


class EpisodeAutoTitleRequest(BaseModel):
    ai_provider: Literal["azure_openai", "openai", "ollama"] = "azure_openai"


class EpisodeContextUpdate(BaseModel):
    host_name: str | None = None
    guest_name: str | None = None
    guest_role: str | None = None
    guest_company: str | None = None
    icp: str | None = None
    hot_topic: str | None = None
    episode_plan: str | None = None


class ShowProfileUpdate(BaseModel):
    show_name: str | None = Field(default=None, max_length=255)
    show_tagline: str | None = None
    show_mission: str | None = None
    persistent_icp: str | None = None
    brand_voice: str | None = None
    content_goals: str | None = None
    content_avoid: str | None = None


class ShowProfileRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    show_name: str | None = None
    show_tagline: str | None = None
    show_mission: str | None = None
    persistent_icp: str | None = None
    brand_voice: str | None = None
    content_goals: str | None = None
    content_avoid: str | None = None


class AuthLoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=1, max_length=255)


class AuthSignupRequest(BaseModel):
    username: str = Field(min_length=3, max_length=255)
    display_name: str | None = Field(default=None, max_length=255)
    password: str = Field(min_length=8, max_length=255)


class AuthProfileUpdate(BaseModel):
    username: str | None = Field(default=None, min_length=3, max_length=255)
    display_name: str | None = Field(default=None, max_length=255)
    current_password: str | None = Field(default=None, min_length=1, max_length=255)
    new_password: str | None = Field(default=None, min_length=8, max_length=255)


class AuthUserRead(BaseModel):
    id: str
    username: str
    display_name: str


class AuthSessionRead(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: int
    user: AuthUserRead


ANALYSIS_SECTION_KEYS = ("tiktok", "instagram_reels", "youtube_shorts", "linkedin", "highlights")
CLIP_STATUSES = ("draft", "recommended", "approved", "rejected", "exported")
ANALYSIS_SECTION_DURATION_DEFAULTS = {
    "tiktok": (30, 60),
    "instagram_reels": (30, 75),
    "youtube_shorts": (30, 90),
    "linkedin": (45, 120),
    "highlights": (180, 360),
}


class AnalysisSectionConfig(BaseModel):
    enabled: bool = True
    target_count: int = Field(default=3, ge=1, le=10)
    duration_min_seconds: int | None = Field(default=None, ge=1, le=1800)
    duration_max_seconds: int | None = Field(default=None, ge=1, le=1800)

    @model_validator(mode="after")
    def validate_duration_range(self) -> "AnalysisSectionConfig":
        if (
            self.duration_min_seconds is not None
            and self.duration_max_seconds is not None
            and self.duration_min_seconds > self.duration_max_seconds
        ):
            raise ValueError("duration_min_seconds must be less than or equal to duration_max_seconds")
        return self


def default_analysis_sections() -> dict[str, AnalysisSectionConfig]:
    return {
        "tiktok": AnalysisSectionConfig(enabled=True, target_count=3),
        "instagram_reels": AnalysisSectionConfig(enabled=True, target_count=3),
        "youtube_shorts": AnalysisSectionConfig(enabled=True, target_count=3),
        "linkedin": AnalysisSectionConfig(enabled=True, target_count=3),
        "highlights": AnalysisSectionConfig(enabled=False, target_count=3),
    }


class AnalysisRequest(BaseModel):
    ai_provider: Literal["azure_openai", "openai", "ollama"] = "azure_openai"
    custom_instructions: str | None = None
    sections: dict[str, AnalysisSectionConfig] = Field(default_factory=default_analysis_sections)

    @model_validator(mode="after")
    def normalize_sections(self) -> "AnalysisRequest":
        defaults = default_analysis_sections()
        normalized: dict[str, AnalysisSectionConfig] = {}
        for key in ANALYSIS_SECTION_KEYS:
            normalized[key] = self.sections.get(key, defaults[key])
        self.sections = normalized
        if not any(config.enabled for config in self.sections.values()):
            raise ValueError("At least one output section must be enabled")
        return self

    def enabled_sections(self) -> list[tuple[str, AnalysisSectionConfig]]:
        return [(key, config) for key, config in self.sections.items() if config.enabled]


class ClipStatusUpdate(BaseModel):
    status: Literal["draft", "recommended", "approved", "rejected", "exported"]


class RenderRequest(BaseModel):
    render_types: list[Literal["video", "audio"]] = Field(default_factory=list)


class KeywordSuggestionRequest(BaseModel):
    query: str | None = Field(default=None, max_length=200)
    max_keywords: int = Field(default=12, ge=3, le=30)
    max_videos: int = Field(default=8, ge=1, le=25)


class KeywordSuggestionItem(BaseModel):
    term: str
    score: float
    sources: list[str]
    reason: str


class KeywordSuggestionResponse(BaseModel):
    clip_id: str
    query: str
    source: str
    region_code: str
    relevance_language: str
    seo_keywords: list[KeywordSuggestionItem]
    youtube_tags: list[str]
    hashtags: list[str]
    related_video_count: int
    related_video_titles: list[str]
    warning: str | None = None


class MetadataRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    title: str
    caption: str
    hashtags: list[str]


class RenderedClipRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    render_type: str
    status: str
    filename: str | None
    error: str | None


class ClipRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    episode_id: str
    target_platform: str
    status: str
    start_seconds: float
    end_seconds: float
    duration_seconds: float
    segments: list[dict] | None = None
    excerpt: str
    reasoning: str
    metadata: list[MetadataRead]
    rendered_clips: list[RenderedClipRead]


class EpisodeContextRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    host_name: str | None = None
    guest_name: str | None = None
    guest_role: str | None = None
    guest_company: str | None = None
    icp: str | None = None
    hot_topic: str | None = None
    episode_plan: str | None = None


class EpisodeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    recording_date: str | None
    status: str
    media_analysis_status: str = "none"
    transcription_status: str = "idle"
    context: EpisodeContextRead | None = None
    clip_count: int = 0
    asset_count: int = 0
    media_asset_count: int = 0
    transcript_segment_count: int = 0
    whisperx_segment_count: int = 0
    whisperx_duration_seconds: float | None = None


class AssetRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    asset_type: str
    filename: str
    content_type: str | None
    has_extracted_text: bool


class TranscriptUploadResult(BaseModel):
    segment_count: int
    first_timestamp: float | None
    last_timestamp: float | None


class TranscriptSegmentRead(BaseModel):
    id: str
    speaker: str | None
    start: float
    end: float
    text: str


class TranscriptSegmentsResponse(BaseModel):
    podcast_id: str
    segments: list[TranscriptSegmentRead]


class TranscriptWordRead(BaseModel):
    word: str
    start: float
    end: float


class TranscriptWordsResponse(BaseModel):
    segment_id: str
    words: list[TranscriptWordRead]


class AnalysisResultRead(BaseModel):
    episode_id: str
    status: str
    summary: str | None
    generated_clip_count: int


class ExportPackRead(BaseModel):
    id: str
    status: str
    filename: str | None
    error: str | None


class AiProviderRead(BaseModel):
    default_provider: Literal["azure_openai", "openai", "ollama"]
    providers: list[Literal["azure_openai", "openai", "ollama"]]
    azure_openai_configured: bool
    azure_openai_transcription_configured: bool
    openai_configured: bool
    ollama_configured: bool = False


class PlatformClipStats(BaseModel):
    tiktok: int = 0
    instagram_reels: int = 0
    youtube_shorts: int = 0
    linkedin: int = 0
    highlights: int = 0


class ClipStatusStats(BaseModel):
    draft: int = 0
    recommended: int = 0
    approved: int = 0
    rejected: int = 0
    exported: int = 0


class RenderStats(BaseModel):
    total: int = 0
    video: int = 0
    audio: int = 0
    pending: int = 0
    completed: int = 0
    failed: int = 0


class PlatformStatusBreakdown(BaseModel):
    total: int = 0
    approved: int = 0
    recommended: int = 0
    rejected: int = 0


class PlatformStatusStats(BaseModel):
    tiktok: PlatformStatusBreakdown = PlatformStatusBreakdown()
    instagram_reels: PlatformStatusBreakdown = PlatformStatusBreakdown()
    youtube_shorts: PlatformStatusBreakdown = PlatformStatusBreakdown()
    linkedin: PlatformStatusBreakdown = PlatformStatusBreakdown()
    highlights: PlatformStatusBreakdown = PlatformStatusBreakdown()


class DashboardStatsRead(BaseModel):
    total_episodes: int
    total_clips: int
    clips_by_platform: PlatformClipStats
    clips_by_status: ClipStatusStats
    platform_status: PlatformStatusStats
    approved_clips: int
    total_renders: RenderStats
    total_exports: int
    total_assets: int
