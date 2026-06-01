import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, JSON, String, Text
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


class Episode(Base, TimestampMixin):
    __tablename__ = "episodes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    title: Mapped[str] = mapped_column(String(255))
    recording_date: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(64), default="draft")

    owner: Mapped[User | None] = relationship(back_populates="episodes")
    context: Mapped["EpisodeContext | None"] = relationship(
        back_populates="episode", cascade="all, delete-orphan", uselist=False
    )
    assets: Mapped[list["Asset"]] = relationship(back_populates="episode", cascade="all, delete-orphan")
    transcript_segments: Mapped[list["TranscriptSegment"]] = relationship(
        back_populates="episode", cascade="all, delete-orphan", order_by="TranscriptSegment.start_seconds"
    )
    clips: Mapped[list["ClipCandidate"]] = relationship(
        back_populates="episode", cascade="all, delete-orphan"
    )
    exports: Mapped[list["ExportPack"]] = relationship(
        back_populates="episode", cascade="all, delete-orphan"
    )


class EpisodeContext(Base, TimestampMixin):
    __tablename__ = "episode_contexts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    episode_id: Mapped[str] = mapped_column(ForeignKey("episodes.id", ondelete="CASCADE"), unique=True)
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
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)

    episode: Mapped[Episode] = relationship(back_populates="assets")


class TranscriptSegment(Base, TimestampMixin):
    __tablename__ = "transcript_segments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    episode_id: Mapped[str] = mapped_column(ForeignKey("episodes.id", ondelete="CASCADE"))
    speaker: Mapped[str | None] = mapped_column(String(255), nullable=True)
    start_seconds: Mapped[float] = mapped_column(Float)
    end_seconds: Mapped[float] = mapped_column(Float)
    text: Mapped[str] = mapped_column(Text)

    episode: Mapped[Episode] = relationship(back_populates="transcript_segments")


class ClipCandidate(Base, TimestampMixin):
    __tablename__ = "clip_candidates"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    episode_id: Mapped[str] = mapped_column(ForeignKey("episodes.id", ondelete="CASCADE"))
    clip_type: Mapped[str] = mapped_column(String(64))
    target_platform: Mapped[str] = mapped_column(String(64), default="generic")
    purpose: Mapped[str] = mapped_column(String(128), default="Generic")
    moment_type: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(64), default="recommended")
    start_seconds: Mapped[float] = mapped_column(Float)
    end_seconds: Mapped[float] = mapped_column(Float)
    excerpt: Mapped[str] = mapped_column(Text)
    reasoning: Mapped[str] = mapped_column(Text)
    rank: Mapped[int] = mapped_column(Integer, default=0)

    episode: Mapped[Episode] = relationship(back_populates="clips")
    metadata_items: Mapped[list["ClipMetadata"]] = relationship(
        back_populates="clip", cascade="all, delete-orphan"
    )
    approvals: Mapped[list["ApprovalEvent"]] = relationship(
        back_populates="clip", cascade="all, delete-orphan"
    )
    rendered_clips: Mapped[list["RenderedClip"]] = relationship(
        back_populates="clip", cascade="all, delete-orphan"
    )

    @property
    def duration_seconds(self) -> float:
        return round(self.end_seconds - self.start_seconds, 3)


class ClipMetadata(Base, TimestampMixin):
    __tablename__ = "clip_metadata"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    clip_id: Mapped[str] = mapped_column(ForeignKey("clip_candidates.id", ondelete="CASCADE"))
    platform: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(255))
    hook: Mapped[str] = mapped_column(Text)
    caption: Mapped[str] = mapped_column(Text)
    soft_cta: Mapped[str] = mapped_column(Text)
    business_cta: Mapped[str] = mapped_column(Text)
    hashtags: Mapped[list[str]] = mapped_column(JSON, default=list)
    pinned_comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    thumbnail_concepts: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    risk_flags: Mapped[list[str]] = mapped_column(JSON, default=list)

    clip: Mapped[ClipCandidate] = relationship(back_populates="metadata_items")


class ApprovalEvent(Base, TimestampMixin):
    __tablename__ = "approval_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    clip_id: Mapped[str] = mapped_column(ForeignKey("clip_candidates.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String(64))
    user_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    comments: Mapped[str | None] = mapped_column(Text, nullable=True)

    clip: Mapped[ClipCandidate] = relationship(back_populates="approvals")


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
    manifest: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)

    episode: Mapped[Episode] = relationship(back_populates="exports")
