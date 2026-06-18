import uuid
from datetime import UTC, datetime
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


def new_id() -> str:
    return str(uuid.uuid4())


def utcnow() -> datetime:
    return datetime.now(UTC)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    username: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(255))
    password_hash: Mapped[str] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    episodes: Mapped[list["Episode"]] = relationship(back_populates="owner")
    show_profile: Mapped["ShowProfile | None"] = relationship(
        back_populates="user", cascade="all, delete-orphan", uselist=False
    )


class ShowProfile(Base, TimestampMixin):
    __tablename__ = "show_profiles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True, index=True)
    show_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    show_tagline: Mapped[str | None] = mapped_column(Text, nullable=True)
    show_mission: Mapped[str | None] = mapped_column(Text, nullable=True)
    persistent_icp: Mapped[str | None] = mapped_column(Text, nullable=True)
    brand_voice: Mapped[str | None] = mapped_column(Text, nullable=True)
    content_goals: Mapped[str | None] = mapped_column(Text, nullable=True)
    content_avoid: Mapped[str | None] = mapped_column(Text, nullable=True)

    user: Mapped["User"] = relationship(back_populates="show_profile")


class Episode(Base, TimestampMixin):
    __tablename__ = "episodes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    title: Mapped[str] = mapped_column(String(255))
    recording_date: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(64), default="draft")
    media_analysis_status: Mapped[str] = mapped_column(String(64), default="none")
    transcription_status: Mapped[str] = mapped_column(String(64), default="idle", server_default="idle")

    owner: Mapped[User | None] = relationship(back_populates="episodes")
    context: Mapped["EpisodeContext | None"] = relationship(
        back_populates="episode", cascade="all, delete-orphan", uselist=False, passive_deletes=True
    )
    assets: Mapped[list["Asset"]] = relationship(back_populates="episode", cascade="all, delete-orphan", passive_deletes=True)
    transcript_segments: Mapped[list["TranscriptSegment"]] = relationship(
        back_populates="episode", cascade="all, delete-orphan", order_by="TranscriptSegment.start_seconds", passive_deletes=True
    )
    whisperx_segments: Mapped[list["WhisperxSegment"]] = relationship(
        back_populates="episode", cascade="all, delete-orphan", order_by="WhisperxSegment.start_seconds", passive_deletes=True
    )
    clips: Mapped[list["ClipCandidate"]] = relationship(
        back_populates="episode", cascade="all, delete-orphan", passive_deletes=True
    )
    exports: Mapped[list["ExportPack"]] = relationship(
        back_populates="episode", cascade="all, delete-orphan", passive_deletes=True
    )


class EpisodeContext(Base, TimestampMixin):
    __tablename__ = "episode_contexts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    episode_id: Mapped[str] = mapped_column(ForeignKey("episodes.id", ondelete="CASCADE"), unique=True)
    host_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    guest_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    guest_role: Mapped[str | None] = mapped_column(String(255), nullable=True)
    guest_company: Mapped[str | None] = mapped_column(String(255), nullable=True)
    icp: Mapped[str | None] = mapped_column(Text, nullable=True)
    hot_topic: Mapped[str | None] = mapped_column(Text, nullable=True)
    episode_plan: Mapped[str | None] = mapped_column(Text, nullable=True)

    episode: Mapped[Episode] = relationship(back_populates="context")


class Asset(Base, TimestampMixin):
    __tablename__ = "assets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    episode_id: Mapped[str] = mapped_column(ForeignKey("episodes.id", ondelete="CASCADE"))
    asset_type: Mapped[str] = mapped_column(String(64))
    filename: Mapped[str] = mapped_column(String(512))
    content_type: Mapped[str | None] = mapped_column(String(255), nullable=True)
    path: Mapped[str] = mapped_column(Text)
    extracted_text: Mapped[str | None] = mapped_column(Text, nullable=True)

    episode: Mapped[Episode] = relationship(back_populates="assets")


class WhisperxSegment(Base, TimestampMixin):
    """Sentence-level segments produced by WhisperX transcription.

    Kept separate from TranscriptSegment so that file-uploaded transcripts and
    WhisperX output can coexist for the same episode.  Analysis prefers these
    when present because they carry accurate timestamps and optional speaker labels.
    """
    __tablename__ = "whisperx_segments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    episode_id: Mapped[str] = mapped_column(
        ForeignKey("episodes.id", ondelete="CASCADE"), index=True
    )
    start_seconds: Mapped[float] = mapped_column(Float)
    end_seconds: Mapped[float] = mapped_column(Float)
    text: Mapped[str] = mapped_column(Text)
    speaker: Mapped[str | None] = mapped_column(String(255), nullable=True)

    episode: Mapped[Episode] = relationship(back_populates="whisperx_segments")
    words: Mapped[list["TranscriptWord"]] = relationship(
        back_populates="whisperx_segment", cascade="all, delete-orphan", passive_deletes=True
    )


class TranscriptSegment(Base, TimestampMixin):
    __tablename__ = "transcript_segments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    episode_id: Mapped[str] = mapped_column(ForeignKey("episodes.id", ondelete="CASCADE"))
    start_seconds: Mapped[float] = mapped_column(Float)
    end_seconds: Mapped[float] = mapped_column(Float)
    text: Mapped[str] = mapped_column(Text)
    speaker: Mapped[str | None] = mapped_column(String(255), nullable=True)

    episode: Mapped[Episode] = relationship(back_populates="transcript_segments")


class TranscriptWord(Base, TimestampMixin):
    __tablename__ = "transcript_words"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    episode_id: Mapped[str] = mapped_column(ForeignKey("episodes.id", ondelete="CASCADE"), index=True)
    whisperx_segment_id: Mapped[str | None] = mapped_column(
        ForeignKey("whisperx_segments.id", ondelete="SET NULL"), nullable=True
    )
    word: Mapped[str] = mapped_column(String(512))
    start_seconds: Mapped[float] = mapped_column(Float)
    end_seconds: Mapped[float] = mapped_column(Float)

    episode: Mapped["Episode"] = relationship()
    whisperx_segment: Mapped["WhisperxSegment | None"] = relationship(back_populates="words")


class ClipCandidate(Base, TimestampMixin):
    __tablename__ = "clip_candidates"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    episode_id: Mapped[str] = mapped_column(ForeignKey("episodes.id", ondelete="CASCADE"))
    target_platform: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(64), default="recommended")
    start_seconds: Mapped[float] = mapped_column(Float)
    end_seconds: Mapped[float] = mapped_column(Float)
    segments: Mapped[list[dict] | None] = mapped_column(JSON, nullable=True, default=None)
    excerpt: Mapped[str] = mapped_column(Text)
    reasoning: Mapped[str] = mapped_column(Text)

    episode: Mapped[Episode] = relationship(back_populates="clips")
    metadata_items: Mapped[list["ClipMetadata"]] = relationship(
        back_populates="clip", cascade="all, delete-orphan", passive_deletes=True
    )
    rendered_clips: Mapped[list["RenderedClip"]] = relationship(
        back_populates="clip", cascade="all, delete-orphan", passive_deletes=True
    )

    @property
    def duration_seconds(self) -> float:
        if self.segments and len(self.segments) >= 2:
            return round(
                sum(s["end"] - s["start"] for s in self.segments if isinstance(s, dict) and "start" in s and "end" in s),
                3,
            )
        return round(self.end_seconds - self.start_seconds, 3)


class ClipMetadata(Base, TimestampMixin):
    __tablename__ = "clip_metadata"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    clip_id: Mapped[str] = mapped_column(ForeignKey("clip_candidates.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(255))
    caption: Mapped[str] = mapped_column(Text)
    hashtags: Mapped[list[str]] = mapped_column(JSON, default=list)

    clip: Mapped[ClipCandidate] = relationship(back_populates="metadata_items")


class RenderedClip(Base, TimestampMixin):
    __tablename__ = "rendered_clips"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    clip_id: Mapped[str] = mapped_column(ForeignKey("clip_candidates.id", ondelete="CASCADE"))
    render_type: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(64), default="pending")
    path: Mapped[str | None] = mapped_column(Text, nullable=True)
    filename: Mapped[str | None] = mapped_column(String(512), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)

    clip: Mapped[ClipCandidate] = relationship(back_populates="rendered_clips")


class ExportPack(Base, TimestampMixin):
    __tablename__ = "export_packs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    episode_id: Mapped[str] = mapped_column(ForeignKey("episodes.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String(64), default="pending")
    path: Mapped[str | None] = mapped_column(Text, nullable=True)
    filename: Mapped[str | None] = mapped_column(String(512), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)

    episode: Mapped[Episode] = relationship(back_populates="exports")
