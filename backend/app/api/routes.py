from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from loguru import logger
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.session import get_session
from app.models import (
    Asset,
    ClipCandidate,
    ClipMetadata,
    Episode,
    EpisodeContext,
    ExportPack,
    RenderedClip,
    ShowProfile,
    TranscriptSegment,
    TranscriptWord,
    WhisperxSegment,
    User,
)
from app.models.entities import utcnow
from app.schemas.api import (
    AiProviderRead,
    AnalysisRequest,
    AnalysisResultRead,
    AssetRead,
    AuthLoginRequest,
    AuthProfileUpdate,
    AuthSessionRead,
    AuthSignupRequest,
    AuthUserRead,
    CLIP_STATUSES,
    ClipRead,
    ClipStatusUpdate,
    DashboardStatsRead,
    PlatformStatusBreakdown,
    PlatformStatusStats,
    EpisodeAutoTitleRequest,
    EpisodeContextRead,
    EpisodeContextUpdate,
    EpisodeCreate,
    EpisodeRead,
    EpisodeUpdate,
    ExportPackRead,
    KeywordSuggestionRequest,
    KeywordSuggestionResponse,
    RenderRequest,
    ShowProfileRead,
    ShowProfileUpdate,
    TranscriptSegmentRead,
    TranscriptSegmentsResponse,
    TranscriptUploadResult,
    TranscriptWordRead,
    TranscriptWordsResponse,
)
from app.core.config import get_settings
from app.services.ai_clients import effective_chat_provider, provider_status
from app.services.analysis import SUPPORTING_DOCUMENT_ASSET_TYPES, analyze_episode
from app.services.analysis_events import (
    analysis_event_stream,
    publish_analysis_event,
    publish_transcription_event,
)
from app.services.audio_transcription import (
    AudioTranscriptionUnavailable,
    is_transcribable_upload,
    transcribe_audio_file,
)
from app.services.auth import (
    AuthUser,
    authenticate_credentials,
    configured_user,
    hash_password,
    issue_access_token,
    normalize_username,
    request_token,
    revoke_access_token,
    verify_password,
)
from app.services.assets import save_upload
from app.services.exports import create_export_pack
from app.services.llm import suggest_episode_title
from app.services.llm_files import (
    is_openai_input_file_supported,
    supported_openai_input_file_extensions_text,
)
from app.services.observability import langfuse_status
from app.services.rendering import RenderPreconditionError, extract_audio_from_video, render_clip
from app.services.transcripts import parse_transcript
from app.services.youtube_keywords import suggest_keywords_for_clip

router = APIRouter()

# Per-episode transcription lock — prevents double-transcription when audio and
# video are uploaded concurrently or in quick succession while WhisperX is running.
# Keys are episode_ids; values are asyncio.Lock instances.
_transcription_locks: dict[str, asyncio.Lock] = {}
_transcription_locks_meta: dict[str, bool] = {}  # True = transcription in flight


def _transcription_lock(episode_id: str) -> asyncio.Lock:
    if episode_id not in _transcription_locks:
        _transcription_locks[episode_id] = asyncio.Lock()
    return _transcription_locks[episode_id]


def _transcription_in_flight(episode_id: str) -> bool:
    return _transcription_locks_meta.get(episode_id, False)


def _set_transcription_in_flight(episode_id: str, value: bool) -> None:
    _transcription_locks_meta[episode_id] = value


def _effective_chat_provider(requested_provider: str) -> str:
    # Always resolve from .env — ignore what the frontend sends.
    return effective_chat_provider(get_settings(), None)


@router.get("/health")
async def health() -> dict[str, str]:
    logger.debug("Health check requested")
    return {"status": "ok"}


@router.get("/stats", response_model=DashboardStatsRead)
async def dashboard_stats(
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> DashboardStatsRead:
    user_id = _current_owner_user_id(request)

    # Episode count
    total_episodes = await _count(session, Episode, Episode.owner_user_id == user_id)

    # Episode ids owned by this user (subquery for downstream filters)
    episode_ids_subq = select(Episode.id).where(Episode.owner_user_id == user_id).scalar_subquery()

    # Total clips
    total_clips = await _count(session, ClipCandidate, ClipCandidate.episode_id.in_(episode_ids_subq))

    # Clips by platform
    platform_rows = await session.execute(
        select(ClipCandidate.target_platform, func.count(ClipCandidate.id))
        .where(ClipCandidate.episode_id.in_(episode_ids_subq))
        .group_by(ClipCandidate.target_platform)
    )
    platform_counts: dict[str, int] = {row[0]: row[1] for row in platform_rows}

    # Clips by status
    status_rows = await session.execute(
        select(ClipCandidate.status, func.count(ClipCandidate.id))
        .where(ClipCandidate.episode_id.in_(episode_ids_subq))
        .group_by(ClipCandidate.status)
    )
    status_counts: dict[str, int] = {row[0]: row[1] for row in status_rows}

    # Clip ids owned by this user (for render queries)
    clip_ids_subq = select(ClipCandidate.id).where(
        ClipCandidate.episode_id.in_(episode_ids_subq)
    ).scalar_subquery()

    # Render stats
    render_rows = await session.execute(
        select(RenderedClip.render_type, RenderedClip.status, func.count(RenderedClip.id))
        .where(RenderedClip.clip_id.in_(clip_ids_subq))
        .group_by(RenderedClip.render_type, RenderedClip.status)
    )
    render_video = render_audio = render_pending = render_completed = render_failed = 0
    for rtype, rstatus, cnt in render_rows:
        if rtype == "video":
            render_video += cnt
        elif rtype == "audio":
            render_audio += cnt
        if rstatus == "pending":
            render_pending += cnt
        elif rstatus == "completed":
            render_completed += cnt
        elif rstatus == "failed":
            render_failed += cnt

    render_total = render_video + render_audio

    # Per-platform status breakdown (single query: platform × status → count)
    platform_status_rows = await session.execute(
        select(ClipCandidate.target_platform, ClipCandidate.status, func.count(ClipCandidate.id))
        .where(ClipCandidate.episode_id.in_(episode_ids_subq))
        .group_by(ClipCandidate.target_platform, ClipCandidate.status)
    )
    # accumulate into nested dict
    ps: dict[str, dict[str, int]] = {}
    for platform, status, cnt in platform_status_rows:
        ps.setdefault(platform, {})[status] = cnt

    def _ps(key: str) -> PlatformStatusBreakdown:
        d = ps.get(key, {})
        total = sum(d.values())
        return PlatformStatusBreakdown(
            total=total,
            approved=d.get("approved", 0),
            recommended=d.get("recommended", 0),
            rejected=d.get("rejected", 0),
        )

    # Export packs
    total_exports = await _count(session, ExportPack, ExportPack.episode_id.in_(episode_ids_subq))

    # Assets
    total_assets = await _count(session, Asset, Asset.episode_id.in_(episode_ids_subq))

    return DashboardStatsRead(
        total_episodes=total_episodes,
        total_clips=total_clips,
        clips_by_platform=dict(
            tiktok=platform_counts.get("tiktok", 0),
            instagram_reels=platform_counts.get("instagram_reels", 0),
            youtube_shorts=platform_counts.get("youtube_shorts", 0),
            linkedin=platform_counts.get("linkedin", 0),
            highlights=platform_counts.get("highlights", 0),
        ),
        clips_by_status=dict(
            draft=status_counts.get("draft", 0),
            recommended=status_counts.get("recommended", 0),
            approved=status_counts.get("approved", 0),
            rejected=status_counts.get("rejected", 0),
            exported=status_counts.get("exported", 0),
        ),
        platform_status=PlatformStatusStats(
            tiktok=_ps("tiktok"),
            instagram_reels=_ps("instagram_reels"),
            youtube_shorts=_ps("youtube_shorts"),
            linkedin=_ps("linkedin"),
            highlights=_ps("highlights"),
        ),
        approved_clips=status_counts.get("approved", 0),
        total_renders=dict(
            total=render_total,
            video=render_video,
            audio=render_audio,
            pending=render_pending,
            completed=render_completed,
            failed=render_failed,
        ),
        total_exports=total_exports,
        total_assets=total_assets,
    )


@router.post("/auth/login", response_model=AuthSessionRead)
async def login(
    payload: AuthLoginRequest, session: AsyncSession = Depends(get_session)
) -> AuthSessionRead:
    settings = get_settings()
    user_record = await _user_by_username(session, payload.username)
    if user_record is None:
        configured = authenticate_credentials(payload.username, payload.password, settings)
        if configured is not None and await _count(session, User) == 0:
            user_record = User(
                username=normalize_username(configured.username),
                display_name=configured.display_name,
                password_hash=hash_password(payload.password),
            )
            session.add(user_record)
            await session.commit()
            await session.refresh(user_record)
            logger.info("Bootstrapped configured admin user username={}", user_record.username)

    if (
        user_record is None
        or not user_record.is_active
        or not verify_password(payload.password, user_record.password_hash)
    ):
        logger.warning("Login failed username={}", payload.username)
        raise HTTPException(status_code=401, detail="Invalid username or password")

    user_record.last_login_at = utcnow()
    await session.commit()
    user = _auth_user_from_record(user_record)
    token, expires_at = issue_access_token(user, settings)
    logger.info("Login succeeded username={}", user.username)
    return AuthSessionRead(
        access_token=token,
        expires_at=expires_at,
        user=_auth_user_read(user),
    )


@router.post("/auth/signup", response_model=AuthSessionRead, status_code=201)
async def signup(
    payload: AuthSignupRequest, session: AsyncSession = Depends(get_session)
) -> AuthSessionRead:
    username = normalize_username(payload.username)
    display_name = (payload.display_name or username).strip() or username
    if await _user_by_username(session, username) is not None:
        logger.warning("Signup rejected, username exists username={}", username)
        raise HTTPException(status_code=409, detail="Username already exists")

    user_record = User(
        username=username,
        display_name=display_name,
        password_hash=hash_password(payload.password),
        last_login_at=utcnow(),
    )
    session.add(user_record)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        logger.warning("Signup conflict username={}", username)
        raise HTTPException(status_code=409, detail="Username already exists") from exc
    await session.refresh(user_record)

    user = _auth_user_from_record(user_record)
    token, expires_at = issue_access_token(user, get_settings())
    logger.info("Signup succeeded username={}", user.username)
    return AuthSessionRead(
        access_token=token,
        expires_at=expires_at,
        user=_auth_user_read(user),
    )


@router.get("/auth/me", response_model=AuthUserRead)
async def current_user(
    request: Request, session: AsyncSession = Depends(get_session)
) -> AuthUserRead:
    user = getattr(request.state, "auth_user", None) or configured_user(get_settings())
    user_record = await _user_by_id(session, user.id)
    if user_record is not None:
        user = _auth_user_from_record(user_record)
    return _auth_user_read(user)


@router.patch("/auth/me", response_model=AuthSessionRead)
async def update_current_user(
    payload: AuthProfileUpdate,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> AuthSessionRead:
    auth_user = getattr(request.state, "auth_user", None)
    if auth_user is None:
        raise HTTPException(status_code=401, detail="Missing authentication token")

    user_record = await _user_by_id(session, auth_user.id)
    if user_record is None or not user_record.is_active:
        logger.warning("Profile update rejected, user not found user_id={}", auth_user.id)
        raise HTTPException(status_code=404, detail="User not found")

    username = normalize_username(payload.username) if payload.username is not None else user_record.username
    display_name = (
        payload.display_name.strip()
        if payload.display_name is not None
        else user_record.display_name
    ) or username

    if username != user_record.username:
        existing = await _user_by_username(session, username)
        if existing is not None and existing.id != user_record.id:
            logger.warning("Profile update rejected, username exists username={}", username)
            raise HTTPException(status_code=409, detail="Username already exists")
        user_record.username = username

    user_record.display_name = display_name

    if payload.new_password is not None:
        if not payload.current_password:
            raise HTTPException(status_code=400, detail="Current password is required")
        if not verify_password(payload.current_password, user_record.password_hash):
            logger.warning("Password update rejected username={}", user_record.username)
            raise HTTPException(status_code=400, detail="Current password is incorrect")
        user_record.password_hash = hash_password(payload.new_password)

    await session.commit()
    await session.refresh(user_record)
    user = _auth_user_from_record(user_record)
    settings = get_settings()
    token, expires_at = issue_access_token(user, settings)
    old_token = request_token(request)
    if old_token:
        revoke_access_token(old_token, settings)
    logger.info("Profile updated username={}", user.username)
    return AuthSessionRead(
        access_token=token,
        expires_at=expires_at,
        user=_auth_user_read(user),
    )


@router.post("/auth/logout")
async def logout(request: Request) -> dict[str, str]:
    user = getattr(request.state, "auth_user", None)
    token = request_token(request)
    if token:
        revoke_access_token(token, get_settings())
    logger.info("Logout requested username={}", user.username if user else "unknown")
    return {"status": "ok"}


DEFAULT_SHOW_PROFILE = ShowProfileUpdate(
    show_name="BetterTech",
    show_tagline="Real conversations with the builders and leaders shaping B2B technology",
    show_mission=(
        "Help B2B tech founders, CTOs, and engineering leaders make better decisions "
        "by sharing honest, experience-driven insights from operators who've been there."
    ),
    persistent_icp=(
        "CTOs, VPs of Engineering, and B2B SaaS founders at companies with 50-500 employees "
        "focused on growth, product-led strategies, and scaling their engineering teams."
    ),
    brand_voice=(
        "Direct, technically credible, and no-hype. Avoid buzzwords like 'synergy', 'disruptive', "
        "or 'revolutionary'. Speak plainly to practitioners, not to investors."
    ),
    content_goals=(
        "Drive newsletter signups, grow a community of B2B tech leaders, and position "
        "BetterTech as the trusted resource for hands-on engineering and product strategy."
    ),
    content_avoid=(
        "Avoid competitor name-drops, politically sensitive topics, unverified claims, "
        "and anything that sounds like a sales pitch rather than genuine insight."
    ),
)


async def _get_or_create_show_profile(session: AsyncSession, user_id: str) -> ShowProfile:
    result = await session.execute(select(ShowProfile).where(ShowProfile.user_id == user_id))
    profile = result.scalar_one_or_none()
    if profile is None:
        profile = ShowProfile(user_id=user_id, **DEFAULT_SHOW_PROFILE.model_dump())
        session.add(profile)
        await session.commit()
        await session.refresh(profile)
        logger.info("Created default show profile for user_id={}", user_id)
    return profile


@router.get("/show-profile", response_model=ShowProfileRead)
async def get_show_profile(
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> ShowProfile:
    user_id = _current_owner_user_id(request)
    return await _get_or_create_show_profile(session, user_id)


@router.patch("/show-profile", response_model=ShowProfileRead)
async def update_show_profile(
    payload: ShowProfileUpdate,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> ShowProfile:
    user_id = _current_owner_user_id(request)
    profile = await _get_or_create_show_profile(session, user_id)
    for key, value in payload.model_dump().items():
        setattr(profile, key, value)
    await session.commit()
    await session.refresh(profile)
    logger.info("Updated show profile for user_id={}", user_id)
    return profile


@router.get("/ai/providers", response_model=AiProviderRead)
async def ai_providers() -> dict:
    status = provider_status(get_settings())
    logger.debug(
        "AI provider status requested default_provider={} azure_configured={} transcription_configured={} openai_configured={}",
        status["default_provider"],
        status["azure_openai_configured"],
        status["azure_openai_transcription_configured"],
        status["openai_configured"],
    )
    return status


@router.get("/observability/langfuse")
async def langfuse_observability() -> dict:
    status = langfuse_status(get_settings())
    logger.debug(
        "Langfuse observability status requested enabled={} configured={}",
        status["enabled"],
        status["configured"],
    )
    return status


@router.get("/episodes", response_model=list[EpisodeRead])
async def list_episodes(
    request: Request, session: AsyncSession = Depends(get_session)
) -> list[EpisodeRead]:
    owner_user_id = _current_owner_user_id(request)
    statement = select(Episode).order_by(Episode.created_at.desc())
    if owner_user_id is not None:
        statement = statement.where(Episode.owner_user_id == owner_user_id)
    result = await session.execute(statement)
    episodes = list(result.scalars())
    response = [await _episode_read(session, episode) for episode in episodes]
    logger.info("Listed episodes owner_user_id={} count={}", owner_user_id, len(response))
    return response


@router.post("/episodes", response_model=EpisodeRead)
async def create_episode(
    payload: EpisodeCreate,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> EpisodeRead:
    owner_user_id = _current_owner_user_id(request)
    values = _clean_episode_values(payload.model_dump())
    episode = Episode(**values, status="draft", owner_user_id=owner_user_id)
    session.add(episode)
    await session.commit()
    await session.refresh(episode)
    logger.info(
        "Created episode episode_id={} owner_user_id={} title={}",
        episode.id,
        owner_user_id,
        episode.title,
    )
    return await _episode_read(session, episode)


@router.get("/episodes/{episode_id}", response_model=EpisodeRead)
async def get_episode(
    episode_id: str, request: Request, session: AsyncSession = Depends(get_session)
) -> EpisodeRead:
    episode = await _get_owned_episode(session, episode_id, _current_owner_user_id(request))
    if episode is None:
        logger.warning("Episode not found episode_id={}", episode_id)
        raise HTTPException(status_code=404, detail="Episode not found")
    logger.debug("Fetched episode episode_id={}", episode_id)
    return await _episode_read(session, episode)


@router.delete("/episodes/{episode_id}")
async def delete_episode(
    episode_id: str, request: Request, session: AsyncSession = Depends(get_session)
) -> dict[str, str]:
    episode = await _get_owned_episode(session, episode_id, _current_owner_user_id(request))
    if episode is None:
        logger.warning("Cannot delete episode, episode not found episode_id={}", episode_id)
        raise HTTPException(status_code=404, detail="Episode not found")

    title = episode.title
    await session.delete(episode)
    await session.commit()
    logger.info("Deleted episode episode_id={} title={}", episode_id, title)
    return {"status": "deleted", "episode_id": episode_id}


@router.patch("/episodes/{episode_id}", response_model=EpisodeRead)
async def update_episode(
    episode_id: str,
    payload: EpisodeUpdate,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> EpisodeRead:
    episode = await _get_owned_episode(session, episode_id, _current_owner_user_id(request))
    if episode is None:
        logger.warning("Cannot update episode, episode not found episode_id={}", episode_id)
        raise HTTPException(status_code=404, detail="Episode not found")

    for key, value in _clean_episode_values(payload.model_dump(exclude_unset=True)).items():
        setattr(episode, key, value)
    await session.commit()
    await session.refresh(episode)
    logger.info("Episode updated episode_id={} title={}", episode.id, episode.title)
    return await _episode_read(session, episode)


@router.post("/episodes/{episode_id}/auto-title", response_model=EpisodeRead)
async def auto_title_episode(
    episode_id: str,
    payload: EpisodeAutoTitleRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> EpisodeRead:
    episode = await _get_owned_episode(session, episode_id, _current_owner_user_id(request))
    if episode is None:
        logger.warning("Cannot auto-title episode, episode not found episode_id={}", episode_id)
        raise HTTPException(status_code=404, detail="Episode not found")

    provider = _effective_chat_provider(payload.ai_provider)
    context = await _episode_context(session, episode_id)
    transcript_result = await session.execute(
        select(TranscriptSegment)
        .where(TranscriptSegment.episode_id == episode.id)
        .order_by(TranscriptSegment.start_seconds)
        .limit(8)
    )
    title = await suggest_episode_title(
        episode,
        context,
        transcript_result.scalars().all(),
        provider,
    )
    episode.title = title
    await session.commit()
    await session.refresh(episode)
    logger.info("Episode auto-title applied episode_id={} title={}", episode_id, title)
    return await _episode_read(session, episode)


@router.patch("/episodes/{episode_id}/context")
async def upsert_context(
    episode_id: str,
    payload: EpisodeContextUpdate,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict:
    episode = await _get_owned_episode(session, episode_id, _current_owner_user_id(request))
    if episode is None:
        logger.warning("Cannot save context, episode not found episode_id={}", episode_id)
        raise HTTPException(status_code=404, detail="Episode not found")
    result = await session.execute(select(EpisodeContext).where(EpisodeContext.episode_id == episode_id))
    context = result.scalar_one_or_none()
    values = _clean_episode_values(payload.model_dump())
    created = context is None
    if context is None:
        context = EpisodeContext(episode_id=episode_id, **values)
        session.add(context)
    else:
        for key, value in values.items():
            setattr(context, key, value)
    await session.commit()
    logger.info("Saved episode context episode_id={} created={}", episode_id, created)
    return {"status": "saved", "episode_id": episode_id}


@router.post("/episodes/{episode_id}/assets", response_model=AssetRead)
async def upload_asset(
    episode_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
    asset_type: str = Form(...),
    file: UploadFile = File(...),
    session: AsyncSession = Depends(get_session),
) -> AssetRead:
    if await _get_owned_episode(session, episode_id, _current_owner_user_id(request)) is None:
        logger.warning("Cannot upload asset, episode not found episode_id={}", episode_id)
        raise HTTPException(status_code=404, detail="Episode not found")
    asset_type = asset_type.strip().lower()
    if (
        asset_type in SUPPORTING_DOCUMENT_ASSET_TYPES
        and not is_openai_input_file_supported(file.filename)
    ):
        raise HTTPException(
            status_code=400,
            detail=(
                "Unsupported document extension for OpenAI file input. "
                f"Supported extensions: {supported_openai_input_file_extensions_text()}"
            ),
        )
    path, extracted_text = await save_upload(episode_id, file, asset_type)
    asset = Asset(
        episode_id=episode_id,
        asset_type=asset_type,
        filename=file.filename or path.name,
        content_type=file.content_type,
        path=str(path),
        extracted_text=extracted_text,
    )
    session.add(asset)
    await session.commit()
    await session.refresh(asset)
    logger.info(
        "Uploaded asset asset_id={} episode_id={} asset_type={} filename={} extracted_text={}",
        asset.id,
        episode_id,
        asset_type,
        asset.filename,
        bool(extracted_text),
    )

    # Kick off WhisperX transcription in the background for audio uploads,
    # but only if no whisperx_segments already exist AND no transcription is in flight.
    if asset_type == "audio" and is_transcribable_upload(file.filename, file.content_type):
        existing_count = await session.scalar(
            select(func.count()).select_from(WhisperxSegment).where(WhisperxSegment.episode_id == episode_id)
        )
        if existing_count:
            logger.info(
                "Skipping WhisperX — episode already has {} whisperx segments episode_id={}",
                existing_count,
                episode_id,
            )
        elif _transcription_in_flight(episode_id):
            logger.info(
                "Skipping WhisperX — transcription already in flight episode_id={}",
                episode_id,
            )
        else:
            logger.info(
                "Scheduling background WhisperX transcription episode_id={} path={}",
                episode_id,
                path,
            )
            _set_transcription_in_flight(episode_id, True)
            background_tasks.add_task(
                _transcribe_audio_background,
                episode_id=episode_id,
                path=path,
                content_type=file.content_type,
            )
            ep = await _get_owned_episode(session, episode_id, _current_owner_user_id(request))
            if ep:
                ep.transcription_status = "processing"
                await session.commit()
            await publish_transcription_event(
                episode_id,
                "transcription.scheduled",
                "Processing queued — transcription will start shortly",
                progress=1,
                data={"filename": file.filename},
            )

    # Video upload — extract audio and transcribe, unless audio/segments exist or transcription running.
    if asset_type == "video" and is_transcribable_upload(file.filename, file.content_type):
        existing_audio = await session.scalar(
            select(func.count()).select_from(Asset).where(
                Asset.episode_id == episode_id, Asset.asset_type == "audio"
            )
        )
        existing_segments = await session.scalar(
            select(func.count()).select_from(WhisperxSegment).where(
                WhisperxSegment.episode_id == episode_id
            )
        )
        if existing_audio:
            logger.info(
                "Skipping video transcription — audio asset already exists episode_id={}", episode_id
            )
        elif existing_segments:
            logger.info(
                "Skipping video transcription — {} whisperx segments already exist episode_id={}",
                existing_segments, episode_id,
            )
        elif _transcription_in_flight(episode_id):
            logger.info(
                "Skipping video transcription — transcription already in flight episode_id={}", episode_id
            )
        else:
            logger.info(
                "Scheduling background audio extraction + transcription for video episode_id={}", episode_id
            )
            _set_transcription_in_flight(episode_id, True)
            background_tasks.add_task(
                _extract_video_audio_background,
                episode_id=episode_id,
                video_path=path,
                video_filename=file.filename or path.name,
            )
            ep = await _get_owned_episode(session, episode_id, _current_owner_user_id(request))
            if ep:
                ep.transcription_status = "processing"
                await session.commit()
            await publish_transcription_event(
                episode_id,
                "transcription.scheduled",
                "Processing queued — extracting audio from video…",
                progress=1,
                data={"filename": file.filename},
            )

    return _asset_read(asset)


async def _transcribe_audio_background(
    episode_id: str, path: Path, content_type: str | None
) -> None:
    """Background task: run WhisperX on an uploaded audio asset and save segments + words to DB."""
    from app.db.session import AsyncSessionLocal

    logger.info("Background transcription started episode_id={} path={}", episode_id, path)
    await publish_transcription_event(
        episode_id,
        "transcription.started",
        "Audio transcription started",
        progress=5,
        data={"filename": path.name},
    )

    loop = asyncio.get_event_loop()

    def _progress_cb(step: str, pct: int) -> None:
        asyncio.run_coroutine_threadsafe(
            publish_transcription_event(
                episode_id,
                "transcription.step",
                step,
                progress=pct,
                data={"step": step},
            ),
            loop,
        )

    try:
        parsed, parsed_words = await transcribe_audio_file(path, content_type, progress_cb=_progress_cb)
    except AudioTranscriptionUnavailable as exc:
        _set_transcription_in_flight(episode_id, False)
        logger.warning("Background transcription unavailable episode_id={} reason={}", episode_id, exc)
        async with AsyncSessionLocal() as _s:
            ep = await _s.get(Episode, episode_id)
            if ep:
                ep.transcription_status = "error"
                await _s.commit()
        await publish_transcription_event(
            episode_id, "transcription.error",
            f"Transcription unavailable: {exc}", level="error", progress=0,
        )
        return
    except Exception as exc:
        _set_transcription_in_flight(episode_id, False)
        logger.exception("Background transcription failed episode_id={} error={}", episode_id, exc)
        async with AsyncSessionLocal() as _s:
            ep = await _s.get(Episode, episode_id)
            if ep:
                ep.transcription_status = "error"
                await _s.commit()
        await publish_transcription_event(
            episode_id, "transcription.error",
            f"Transcription failed: {exc}", level="error", progress=0,
        )
        return

    if not parsed:
        _set_transcription_in_flight(episode_id, False)
        logger.warning("Background transcription produced no segments episode_id={}", episode_id)
        async with AsyncSessionLocal() as _s:
            ep = await _s.get(Episode, episode_id)
            if ep:
                ep.transcription_status = "error"
                await _s.commit()
        await publish_transcription_event(
            episode_id, "transcription.error",
            "Transcription produced no text", level="error", progress=0,
        )
        return

    await publish_transcription_event(
        episode_id,
        "transcription.processing",
        f"Transcription complete — saving {len(parsed)} segments",
        progress=85,
        data={"segment_count": len(parsed), "word_count": len(parsed_words) if parsed_words else 0},
    )

    # Persist WhisperX segments and words in their dedicated tables
    async with AsyncSessionLocal() as session:
        await session.execute(delete(TranscriptWord).where(TranscriptWord.episode_id == episode_id))
        await session.execute(delete(WhisperxSegment).where(WhisperxSegment.episode_id == episode_id))

        speakers_found = [s.speaker for s in parsed if s.speaker]
        logger.info(
            "Saving WhisperX segments episode_id={} count={} with_speaker={} unique_speakers={}",
            episode_id,
            len(parsed),
            len(speakers_found),
            list(set(speakers_found)),
        )
        segment_records: list[WhisperxSegment] = []
        for segment in parsed:
            record = WhisperxSegment(
                episode_id=episode_id,
                start_seconds=segment.start_seconds,
                end_seconds=segment.end_seconds,
                text=segment.text,
                speaker=segment.speaker,
            )
            session.add(record)
            segment_records.append(record)
        await session.flush()

        if parsed_words:
            for pw in parsed_words:
                seg_id = segment_records[pw.segment_index].id if pw.segment_index < len(segment_records) else None
                session.add(
                    TranscriptWord(
                        episode_id=episode_id,
                        whisperx_segment_id=seg_id,
                        word=pw.word,
                        start_seconds=pw.start_seconds,
                        end_seconds=pw.end_seconds,
                    )
                )
        ep = await session.get(Episode, episode_id)
        if ep:
            ep.transcription_status = "completed"
        await session.commit()

    _set_transcription_in_flight(episode_id, False)
    logger.info(
        "Background transcription saved episode_id={} segments={} words={}",
        episode_id,
        len(parsed),
        len(parsed_words) if parsed_words else 0,
    )
    await publish_transcription_event(
        episode_id,
        "transcription.completed",
        f"Transcription saved — {len(parsed)} segments, {len(parsed_words) if parsed_words else 0} words",
        progress=100,
        data={
            "segment_count": len(parsed),
            "word_count": len(parsed_words) if parsed_words else 0,
            "first_timestamp": parsed[0].start_seconds if parsed else None,
            "last_timestamp": parsed[-1].end_seconds if parsed else None,
        },
    )


async def _extract_video_audio_background(
    episode_id: str, video_path: Path, video_filename: str
) -> None:
    """Background task: extract audio from a video asset, save it as an audio Asset, then run WhisperX."""
    from app.db.session import AsyncSessionLocal

    stem = Path(video_filename).stem
    audio_filename = f"{stem}_audio.m4a"
    settings = get_settings()
    audio_dir = settings.uploads_dir / episode_id / "audio"
    audio_path = audio_dir / audio_filename

    logger.info(
        "Background audio extraction started episode_id={} video_path={} audio_path={}",
        episode_id,
        video_path,
        audio_path,
    )
    await publish_transcription_event(
        episode_id,
        "transcription.started",
        "Extracting audio from video…",
        progress=2,
        data={"filename": video_filename},
    )

    try:
        extract_audio_from_video(video_path, audio_path)
    except Exception as exc:
        logger.exception(
            "Audio extraction failed episode_id={} error={}", episode_id, exc
        )
        _set_transcription_in_flight(episode_id, False)
        async with AsyncSessionLocal() as _s:
            ep = await _s.get(Episode, episode_id)
            if ep:
                ep.transcription_status = "error"
                await _s.commit()
        await publish_transcription_event(
            episode_id,
            "transcription.error",
            f"Audio extraction failed: {exc}",
            progress=0,
            data={"error": str(exc)},
        )
        return

    async with AsyncSessionLocal() as session:
        audio_asset = Asset(
            episode_id=episode_id,
            asset_type="audio",
            filename=audio_filename,
            content_type="audio/mp4",
            path=str(audio_path),
        )
        session.add(audio_asset)
        await session.commit()
        logger.info(
            "Audio asset saved episode_id={} asset_id={} path={}",
            episode_id,
            audio_asset.id,
            audio_path,
        )

    await _transcribe_audio_background(
        episode_id=episode_id,
        path=audio_path,
        content_type="audio/mp4",
    )


@router.get("/episodes/{episode_id}/assets", response_model=list[AssetRead])
async def list_assets(
    episode_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> list[AssetRead]:
    if await _get_owned_episode(session, episode_id, _current_owner_user_id(request)) is None:
        raise HTTPException(status_code=404, detail="Episode not found")
    result = await session.execute(
        select(Asset).where(Asset.episode_id == episode_id).order_by(Asset.created_at)
    )
    assets = result.scalars().all()
    return [
        AssetRead(
            id=a.id,
            asset_type=a.asset_type,
            filename=a.filename,
            content_type=a.content_type,
            has_extracted_text=bool(a.extracted_text),
        )
        for a in assets
    ]


@router.delete("/assets/{asset_id}")
async def delete_asset(
    asset_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict[str, str]:
    result = await session.execute(
        select(Asset).where(Asset.id == asset_id).options(selectinload(Asset.episode))
    )
    asset = result.scalar_one_or_none()
    if asset is None:
        raise HTTPException(status_code=404, detail="Asset not found")
    if asset.episode.owner_user_id != _current_owner_user_id(request):
        raise HTTPException(status_code=403, detail="Not authorised")
    # Remove file from disk
    try:
        from pathlib import Path as _Path
        p = _Path(asset.path)
        if p.exists():
            p.unlink()
            logger.info("Deleted asset file path={}", p)
    except Exception as exc:
        logger.warning("Could not delete asset file path={} error={}", asset.path, exc)
    await session.delete(asset)
    await session.commit()
    logger.info("Deleted asset asset_id={} episode_id={}", asset_id, asset.episode_id)
    return {"status": "deleted", "asset_id": asset_id}


@router.post("/episodes/{episode_id}/transcript", response_model=TranscriptUploadResult)
async def upload_transcript(
    episode_id: str,
    request: Request,
    content: str | None = Form(None),
    source_format: str = Form("txt"),
    file: UploadFile | None = File(None),
    session: AsyncSession = Depends(get_session),
) -> TranscriptUploadResult:
    if await _get_owned_episode(session, episode_id, _current_owner_user_id(request)) is None:
        logger.warning("Cannot upload transcript, episode not found episode_id={}", episode_id)
        raise HTTPException(status_code=404, detail="Episode not found")
    if file is not None:
        file_suffix = Path(file.filename or "").suffix.lower()
        if is_transcribable_upload(file.filename, file.content_type):
            raise HTTPException(
                status_code=400,
                detail="Audio and video files are not accepted here. Upload audio via the Assets section to transcribe it.",
            )
        elif file_suffix in {".pdf", ".docx"}:
            raise HTTPException(
                status_code=400,
                detail="PDF and DOCX files are not accepted here. Upload documents via the Documents section.",
            )
        else:
            raw = (await file.read()).decode("utf-8", errors="ignore")
            source_format = Path(file.filename or "transcript.txt").suffix.lstrip(".") or source_format
            logger.info(
                "Transcript file received episode_id={} filename={} source_format={}",
                episode_id,
                file.filename,
                source_format,
            )
            parsed = parse_transcript(raw, source_format)
            parsed_words = None

            # Save the raw file to disk as a transcript_source asset so it persists
            # and the analysis pipeline can send it to the LLM as a file input.
            import io as _io
            from starlette.datastructures import Headers as _Headers
            from fastapi import UploadFile as _UF
            raw_bytes = raw.encode("utf-8")
            _ct = file.content_type or "text/plain"
            pseudo_upload = _UF(
                filename=file.filename or "transcript.txt",
                file=_io.BytesIO(raw_bytes),
                headers=_Headers({"content-type": _ct}),
            )
            # Remove any existing transcript_source asset before saving a new one
            existing_transcript_assets = await session.execute(
                select(Asset).where(
                    Asset.episode_id == episode_id,
                    Asset.asset_type == "transcript_source",
                )
            )
            for old_asset in existing_transcript_assets.scalars().all():
                try:
                    Path(old_asset.path).unlink(missing_ok=True)
                except Exception:
                    pass
                await session.delete(old_asset)
            saved_path, extracted = await save_upload(episode_id, pseudo_upload, "transcript_source")
            transcript_asset = Asset(
                episode_id=episode_id,
                asset_type="transcript_source",
                filename=file.filename or "transcript.txt",
                content_type=file.content_type or "text/plain",
                path=str(saved_path),
                extracted_text=raw,
            )
            session.add(transcript_asset)
            logger.info(
                "Transcript source asset saved episode_id={} filename={} path={}",
                episode_id,
                file.filename,
                saved_path,
            )
    elif content:
        raw = content
        logger.info("Transcript content received episode_id={} source_format={}", episode_id, source_format)
        parsed = parse_transcript(raw, source_format)
        parsed_words = None
    else:
        logger.warning("Transcript upload missing content episode_id={}", episode_id)
        raise HTTPException(status_code=400, detail="Provide transcript content or file")

    # Clear old segments and words
    logger.info("Clearing old transcript data episode_id={}", episode_id)
    await session.execute(delete(TranscriptWord).where(TranscriptWord.episode_id == episode_id))
    await session.execute(delete(TranscriptSegment).where(TranscriptSegment.episode_id == episode_id))

    # Save segments and capture their DB ids for word association
    segment_records: list[TranscriptSegment] = []
    for segment in parsed:
        record = TranscriptSegment(
            episode_id=episode_id,
            start_seconds=segment.start_seconds,
            end_seconds=segment.end_seconds,
            text=segment.text,
            speaker=getattr(segment, "speaker", None),
        )
        session.add(record)
        segment_records.append(record)
    await session.flush()  # populate record.id before linking words
    logger.info(
        "Transcript segments flushed episode_id={} count={} first_id={} last_id={}",
        episode_id,
        len(segment_records),
        segment_records[0].id if segment_records else None,
        segment_records[-1].id if segment_records else None,
    )

    # Save word-level data when available (WhisperX path)
    word_count = 0
    orphan_word_count = 0
    if parsed_words:
        logger.info(
            "Saving word-level transcript episode_id={} word_count={}",
            episode_id,
            len(parsed_words),
        )
        for pw in parsed_words:
            if pw.segment_index < len(segment_records):
                seg_id = segment_records[pw.segment_index].id
            else:
                seg_id = None
                orphan_word_count += 1
                logger.warning(
                    "Word has out-of-range segment_index={} max_index={} word={!r} — saving without segment link",
                    pw.segment_index,
                    len(segment_records) - 1,
                    pw.word,
                )
            session.add(
                TranscriptWord(
                    episode_id=episode_id,
                    whisperx_segment_id=None,  # FK points to whisperx_segments; this path writes transcript_segments
                    word=pw.word,
                    start_seconds=pw.start_seconds,
                    end_seconds=pw.end_seconds,
                )
            )
            word_count += 1
    else:
        logger.info(
            "No word-level data for this transcript episode_id={} source_format={}",
            episode_id,
            source_format,
        )

    await session.commit()
    logger.info(
        "Transcript saved episode_id={} segment_count={} word_count={} orphan_words={} "
        "first_timestamp={} last_timestamp={}",
        episode_id,
        len(parsed),
        word_count,
        orphan_word_count,
        parsed[0].start_seconds if parsed else None,
        parsed[-1].end_seconds if parsed else None,
    )
    return TranscriptUploadResult(
        segment_count=len(parsed),
        first_timestamp=parsed[0].start_seconds if parsed else None,
        last_timestamp=parsed[-1].end_seconds if parsed else None,
    )


@router.get("/episodes/{episode_id}/transcripts", response_model=TranscriptSegmentsResponse)
async def get_transcripts(
    episode_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> TranscriptSegmentsResponse:
    if await _get_owned_episode(session, episode_id, _current_owner_user_id(request)) is None:
        raise HTTPException(status_code=404, detail="Episode not found")
    result = await session.execute(
        select(TranscriptSegment)
        .where(TranscriptSegment.episode_id == episode_id)
        .order_by(TranscriptSegment.start_seconds)
    )
    segments = list(result.scalars())
    return TranscriptSegmentsResponse(
        podcast_id=episode_id,
        segments=[
            TranscriptSegmentRead(
                id=seg.id,
                speaker=seg.speaker,
                start=seg.start_seconds,
                end=seg.end_seconds,
                text=seg.text,
            )
            for seg in segments
        ],
    )


@router.get("/episodes/{episode_id}/transcripts/words", response_model=list[TranscriptWordsResponse])
async def get_transcript_words(
    episode_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> list[TranscriptWordsResponse]:
    if await _get_owned_episode(session, episode_id, _current_owner_user_id(request)) is None:
        raise HTTPException(status_code=404, detail="Episode not found")

    # Words are produced exclusively by WhisperX and linked to whisperx_segments
    seg_result = await session.execute(
        select(WhisperxSegment)
        .where(WhisperxSegment.episode_id == episode_id)
        .options(selectinload(WhisperxSegment.words))
        .order_by(WhisperxSegment.start_seconds)
    )
    segments = list(seg_result.scalars())

    responses: list[TranscriptWordsResponse] = []
    for seg in segments:
        ordered_words = sorted(seg.words, key=lambda w: w.start_seconds)
        if not ordered_words:
            continue
        responses.append(
            TranscriptWordsResponse(
                segment_id=seg.id,
                words=[
                    TranscriptWordRead(
                        word=w.word,
                        start=w.start_seconds,
                        end=w.end_seconds,
                    )
                    for w in ordered_words
                ],
            )
        )
    return responses


@router.post("/episodes/{episode_id}/analyze", response_model=AnalysisResultRead)
async def analyze(
    episode_id: str,
    payload: AnalysisRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> AnalysisResultRead:
    if await _get_owned_episode(session, episode_id, _current_owner_user_id(request)) is None:
        logger.warning("Analysis rejected, episode not found episode_id={}", episode_id)
        raise HTTPException(status_code=404, detail="Episode not found")
    provider = _effective_chat_provider(payload.ai_provider)
    if provider != payload.ai_provider:
        payload = payload.model_copy(update={"ai_provider": provider})
    logger.info(
        "Analysis requested episode_id={} provider={} sections={}",
        episode_id,
        payload.ai_provider,
        {key: config.target_count for key, config in payload.enabled_sections()},
    )
    await publish_analysis_event(
        episode_id,
        "analysis.requested",
        "Analysis request received",
        progress=5,
        data={
            "provider": payload.ai_provider,
            "sections": {key: config.target_count for key, config in payload.enabled_sections()},
        },
    )
    try:
        result = await analyze_episode(session, episode_id, payload, user_id=_current_owner_user_id(request))
    except ValueError as exc:
        logger.warning("Analysis rejected episode_id={} error={}", episode_id, exc)
        await publish_analysis_event(
            episode_id,
            "analysis.failed",
            str(exc),
            level="error",
            progress=100,
        )
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    count = result.generated_clip_count
    logger.info(
        "Analysis completed episode_id={} generated_clip_count={}",
        episode_id,
        count,
    )
    await publish_analysis_event(
        episode_id,
        "analysis.completed",
        f"Analysis completed with {count} outputs",
        level="success",
        progress=100,
        data={"generated_clip_count": count},
    )
    return AnalysisResultRead(
        episode_id=result.episode_id,
        status=result.status,
        summary=result.summary,
        generated_clip_count=count,
    )


@router.get("/episodes/{episode_id}/analysis-events")
async def stream_analysis_events(
    episode_id: str,
    request: Request,
    since: str | None = None,
    session: AsyncSession = Depends(get_session),
) -> StreamingResponse:
    if await _get_owned_episode(session, episode_id, _current_owner_user_id(request)) is None:
        logger.warning("Analysis SSE stream rejected, episode not found episode_id={}", episode_id)
        raise HTTPException(status_code=404, detail="Episode not found")
    logger.info("Analysis SSE stream requested episode_id={}", episode_id)
    return StreamingResponse(
        analysis_event_stream(episode_id, request, since),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/episodes/{episode_id}/clips", response_model=list[ClipRead])
async def list_clips(
    episode_id: str,
    request: Request,
    target_platform: str | None = None,
    status: str | None = None,
    session: AsyncSession = Depends(get_session),
) -> list[ClipRead]:
    if await _get_owned_episode(session, episode_id, _current_owner_user_id(request)) is None:
        logger.warning("Cannot list clips, episode not found episode_id={}", episode_id)
        raise HTTPException(status_code=404, detail="Episode not found")
    statement = (
        select(ClipCandidate)
        .where(ClipCandidate.episode_id == episode_id)
        .options(
            selectinload(ClipCandidate.metadata_items),
            selectinload(ClipCandidate.rendered_clips),
        )
        .order_by(ClipCandidate.target_platform, ClipCandidate.start_seconds)
    )
    if target_platform:
        statement = statement.where(ClipCandidate.target_platform == target_platform)
    if status:
        if status not in CLIP_STATUSES:
            raise HTTPException(status_code=400, detail="Invalid clip status")
        statement = statement.where(ClipCandidate.status == status)
    result = await session.execute(statement)
    clips = [_clip_read(clip) for clip in result.scalars()]
    logger.info(
        "Listed clips episode_id={} target_platform={} status={} count={}",
        episode_id,
        target_platform,
        status,
        len(clips),
    )
    return clips


@router.get("/clips/{clip_id}", response_model=ClipRead)
async def get_clip(
    clip_id: str, request: Request, session: AsyncSession = Depends(get_session)
) -> ClipRead:
    clip = await _get_owned_clip(
        session,
        clip_id,
        _current_owner_user_id(request),
        include_details=True,
    )
    if clip is None:
        logger.warning("Clip not found clip_id={}", clip_id)
        raise HTTPException(status_code=404, detail="Clip not found")
    logger.debug("Fetched clip clip_id={}", clip_id)
    return _clip_read(clip)


@router.post("/clips/{clip_id}/keyword-suggestions", response_model=KeywordSuggestionResponse)
async def suggest_clip_keywords(
    clip_id: str,
    payload: KeywordSuggestionRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> KeywordSuggestionResponse:
    clip = await _get_owned_clip(
        session,
        clip_id,
        _current_owner_user_id(request),
        include_details=True,
    )
    if clip is None:
        logger.warning("Keyword suggestions rejected, clip not found clip_id={}", clip_id)
        raise HTTPException(status_code=404, detail="Clip not found")
    context = await _episode_context(session, clip.episode_id)
    suggestions = await suggest_keywords_for_clip(clip, context, payload)
    logger.info(
        "Keyword suggestions generated clip_id={} source={} keyword_count={}",
        clip_id,
        suggestions.source,
        len(suggestions.seo_keywords),
    )
    return suggestions


@router.patch("/clips/{clip_id}/status", response_model=ClipRead)
async def update_clip_status(
    clip_id: str,
    payload: ClipStatusUpdate,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> ClipRead:
    owner_user_id = _current_owner_user_id(request)
    clip = await _get_owned_clip(session, clip_id, owner_user_id)
    if clip is None:
        logger.warning("Cannot update clip status, clip not found clip_id={}", clip_id)
        raise HTTPException(status_code=404, detail="Clip not found")
    clip.status = payload.status
    await session.commit()
    logger.info("Clip status updated clip_id={} status={}", clip_id, payload.status)
    refreshed = await _get_owned_clip(session, clip_id, owner_user_id, include_details=True)
    if refreshed is None:
        raise HTTPException(status_code=404, detail="Clip not found")
    return _clip_read(refreshed)


@router.delete("/clips/{clip_id}")
async def delete_clip(
    clip_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict[str, str]:
    owner_user_id = _current_owner_user_id(request)
    clip = await _get_owned_clip(session, clip_id, owner_user_id)
    if clip is None:
        logger.warning("Cannot delete clip, clip not found clip_id={}", clip_id)
        raise HTTPException(status_code=404, detail="Clip not found")

    episode_id = clip.episode_id
    await session.execute(delete(RenderedClip).where(RenderedClip.clip_id == clip_id))
    await session.execute(delete(ClipMetadata).where(ClipMetadata.clip_id == clip_id))
    await session.delete(clip)
    await session.commit()
    logger.info("Deleted clip clip_id={} episode_id={}", clip_id, episode_id)
    return {"status": "deleted", "clip_id": clip_id}


@router.post("/clips/{clip_id}/render", response_model=list[dict])
async def render(
    clip_id: str,
    payload: RenderRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> list[dict]:
    logger.info("Render requested clip_id={} render_types={}", clip_id, payload.render_types)
    clip = await _get_owned_clip(session, clip_id, _current_owner_user_id(request))
    if clip is None:
        logger.warning("Render rejected, clip not found clip_id={}", clip_id)
        raise HTTPException(status_code=404, detail="Clip not found")

    # Wait for media boundary refinement to finish before cutting, so FFmpeg
    # gets the snapped timestamps instead of raw LLM values.
    await _wait_for_media_refinement(session, clip.episode_id, timeout_seconds=60)

    try:
        rendered = await render_clip(session, clip_id, payload)
    except RenderPreconditionError as exc:
        logger.warning("Render precondition failed clip_id={} error={}", clip_id, exc)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ValueError as exc:
        logger.warning("Render rejected clip_id={} error={}", clip_id, exc)
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    logger.info(
        "Render request finished clip_id={} results={}",
        clip_id,
        [{"id": item.id, "type": item.render_type, "status": item.status} for item in rendered],
    )
    return [
        {
            "id": item.id,
            "render_type": item.render_type,
            "status": item.status,
            "filename": item.filename,
            "error": item.error,
        }
        for item in rendered
    ]


@router.post("/episodes/{episode_id}/exports", response_model=ExportPackRead)
async def export_episode(
    episode_id: str, request: Request, session: AsyncSession = Depends(get_session)
) -> ExportPackRead:
    logger.info("Export requested episode_id={}", episode_id)
    if await _get_owned_episode(session, episode_id, _current_owner_user_id(request)) is None:
        logger.warning("Export rejected, episode not found episode_id={}", episode_id)
        raise HTTPException(status_code=404, detail="Episode not found")
    try:
        pack = await create_export_pack(session, episode_id)
    except ValueError as exc:
        logger.warning("Export rejected episode_id={} error={}", episode_id, exc)
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    logger.info(
        "Export request finished episode_id={} export_pack_id={} status={} filename={}",
        episode_id,
        pack.id,
        pack.status,
        pack.filename,
    )
    return ExportPackRead(
        id=pack.id,
        status=pack.status,
        filename=pack.filename,
        error=pack.error,
    )


@router.get("/renders/{render_id}/download")
async def download_render(
    render_id: str, request: Request, session: AsyncSession = Depends(get_session)
) -> FileResponse:
    rendered = await _get_owned_render(session, render_id, _current_owner_user_id(request))
    if rendered is None or not rendered.path or not Path(rendered.path).exists():
        logger.warning("Rendered clip download not found render_id={}", render_id)
        raise HTTPException(status_code=404, detail="Rendered clip not found")
    logger.info("Rendered clip download render_id={} filename={}", render_id, rendered.filename)
    return FileResponse(rendered.path, filename=rendered.filename)


@router.get("/renders/{render_id}/stream")
async def stream_render(
    render_id: str, request: Request, session: AsyncSession = Depends(get_session)
) -> FileResponse:
    """Streaming endpoint for browser inline playback. FileResponse handles Range requests natively."""
    rendered = await _get_owned_render(session, render_id, _current_owner_user_id(request))
    if rendered is None or not rendered.path or not Path(rendered.path).exists():
        logger.warning("Rendered clip stream not found render_id={}", render_id)
        raise HTTPException(status_code=404, detail="Rendered clip not found")
    content_type = "audio/mp4" if rendered.render_type == "audio" else "video/mp4"
    return FileResponse(rendered.path, media_type=content_type)


@router.get("/exports/{export_id}/download")
async def download_export(
    export_id: str, request: Request, session: AsyncSession = Depends(get_session)
) -> FileResponse:
    pack = await _get_owned_export(session, export_id, _current_owner_user_id(request))
    if pack is None or not pack.path or not Path(pack.path).exists():
        logger.warning("Export download not found export_id={}", export_id)
        raise HTTPException(status_code=404, detail="Export pack not found")
    logger.info("Export download export_id={} filename={}", export_id, pack.filename)
    return FileResponse(pack.path, filename=pack.filename)


def _current_owner_user_id(request: Request) -> str | None:
    user = getattr(request.state, "auth_user", None)
    if user is not None:
        return user.id
    if get_settings().auth_enabled:
        logger.warning("Authenticated route missing request.state.auth_user path={}", request.url.path)
        raise HTTPException(status_code=401, detail="Missing authentication token")
    return None


def _clean_episode_values(values: dict) -> dict:
    cleaned = {}
    for key, value in values.items():
        if isinstance(value, str):
            value = value.strip()
            if key == "title" and not value:
                value = "Untitled episode"
            elif key != "title" and not value:
                value = None
        cleaned[key] = value
    return cleaned


async def _get_owned_episode(
    session: AsyncSession, episode_id: str, owner_user_id: str | None
) -> Episode | None:
    if owner_user_id is None:
        return await session.get(Episode, episode_id)
    result = await session.execute(
        select(Episode).where(Episode.id == episode_id, Episode.owner_user_id == owner_user_id)
    )
    return result.scalar_one_or_none()


async def _get_owned_clip(
    session: AsyncSession,
    clip_id: str,
    owner_user_id: str | None,
    *,
    include_details: bool = False,
) -> ClipCandidate | None:
    statement = select(ClipCandidate).where(ClipCandidate.id == clip_id)
    if owner_user_id is not None:
        statement = statement.join(Episode, ClipCandidate.episode_id == Episode.id).where(
            Episode.owner_user_id == owner_user_id
        )
    if include_details:
        statement = statement.options(
            selectinload(ClipCandidate.metadata_items),
            selectinload(ClipCandidate.rendered_clips),
        )
    result = await session.execute(statement)
    return result.scalar_one_or_none()


async def _get_owned_render(
    session: AsyncSession, render_id: str, owner_user_id: str | None
) -> RenderedClip | None:
    statement = select(RenderedClip).where(RenderedClip.id == render_id)
    if owner_user_id is not None:
        statement = (
            statement.join(ClipCandidate, RenderedClip.clip_id == ClipCandidate.id)
            .join(Episode, ClipCandidate.episode_id == Episode.id)
            .where(Episode.owner_user_id == owner_user_id)
        )
    result = await session.execute(statement)
    return result.scalar_one_or_none()


async def _get_owned_export(
    session: AsyncSession, export_id: str, owner_user_id: str | None
) -> ExportPack | None:
    statement = select(ExportPack).where(ExportPack.id == export_id)
    if owner_user_id is not None:
        statement = statement.join(Episode, ExportPack.episode_id == Episode.id).where(
            Episode.owner_user_id == owner_user_id
        )
    result = await session.execute(statement)
    return result.scalar_one_or_none()


async def _episode_context(session: AsyncSession, episode_id: str) -> EpisodeContext | None:
    result = await session.execute(select(EpisodeContext).where(EpisodeContext.episode_id == episode_id))
    return result.scalar_one_or_none()


async def _episode_read(session: AsyncSession, episode: Episode) -> EpisodeRead:
    context = await _episode_context(session, episode.id)
    wx_bounds = await session.execute(
        select(
            func.min(WhisperxSegment.start_seconds),
            func.max(WhisperxSegment.end_seconds),
        ).where(WhisperxSegment.episode_id == episode.id)
    )
    wx_row = wx_bounds.one()
    whisperx_duration = (
        round(wx_row[1] - wx_row[0], 1)
        if wx_row[0] is not None and wx_row[1] is not None
        else None
    )
    return EpisodeRead(
        id=episode.id,
        title=episode.title,
        recording_date=episode.recording_date,
        status=episode.status,
        media_analysis_status=episode.media_analysis_status,
        context=_context_read(context) if context else None,
        clip_count=await _count(session, ClipCandidate, ClipCandidate.episode_id == episode.id),
        asset_count=await _count(session, Asset, Asset.episode_id == episode.id),
        media_asset_count=await _count(
            session,
            Asset,
            Asset.episode_id == episode.id,
            Asset.asset_type.in_(["audio", "video"]),
        ),
        transcript_segment_count=await _count(
            session, TranscriptSegment, TranscriptSegment.episode_id == episode.id
        ),
        whisperx_segment_count=await _count(
            session, WhisperxSegment, WhisperxSegment.episode_id == episode.id
        ),
        whisperx_duration_seconds=whisperx_duration,
    )


def _context_read(context: EpisodeContext) -> EpisodeContextRead:
    return EpisodeContextRead(
        host_name=context.host_name,
        guest_name=context.guest_name,
        guest_role=context.guest_role,
        guest_company=context.guest_company,
        icp=context.icp,
        hot_topic=context.hot_topic,
        episode_plan=context.episode_plan,
    )


async def _count(session: AsyncSession, model, *criteria) -> int:
    result = await session.execute(select(func.count()).select_from(model).where(*criteria))
    count = int(result.scalar_one())
    logger.debug("Counted model={} count={}", getattr(model, "__name__", str(model)), count)
    return count


async def _user_by_username(session: AsyncSession, username: str) -> User | None:
    result = await session.execute(select(User).where(User.username == normalize_username(username)))
    return result.scalar_one_or_none()


async def _user_by_id(session: AsyncSession, user_id: str) -> User | None:
    return await session.get(User, user_id)


def _auth_user_from_record(user: User) -> AuthUser:
    return AuthUser(
        id=user.id,
        username=user.username,
        display_name=user.display_name,
    )


def _auth_user_read(user: AuthUser) -> AuthUserRead:
    return AuthUserRead(
        id=user.id,
        username=user.username,
        display_name=user.display_name,
    )


def _asset_read(asset: Asset) -> AssetRead:
    return AssetRead(
        id=asset.id,
        asset_type=asset.asset_type,
        filename=asset.filename,
        content_type=asset.content_type,
        has_extracted_text=bool(asset.extracted_text),
    )


def _clip_read(clip: ClipCandidate) -> ClipRead:
    return ClipRead(
        id=clip.id,
        episode_id=clip.episode_id,
        target_platform=clip.target_platform,
        status=clip.status,
        start_seconds=clip.start_seconds,
        end_seconds=clip.end_seconds,
        duration_seconds=clip.duration_seconds,
        segments=clip.segments,
        excerpt=clip.excerpt,
        reasoning=clip.reasoning,
        metadata=clip.metadata_items,
        rendered_clips=clip.rendered_clips,
    )


async def _wait_for_media_refinement(
    session: AsyncSession,
    episode_id: str,
    timeout_seconds: float = 60.0,
    poll_interval: float = 1.5,
) -> None:
    """Block until media_analysis_status is no longer 'running', or timeout elapses.

    Uses a scalar query each iteration so SQLAlchemy's identity map doesn't
    return a stale cached value.
    """
    from sqlalchemy import text

    deadline = asyncio.get_event_loop().time() + timeout_seconds
    while asyncio.get_event_loop().time() < deadline:
        result = await session.execute(
            text("SELECT media_analysis_status FROM episodes WHERE id = :id"),
            {"id": episode_id},
        )
        row = result.first()
        if row is None or row[0] != "running":
            return
        logger.debug(
            "Render waiting for media refinement episode_id={} remaining={:.1f}s",
            episode_id,
            deadline - asyncio.get_event_loop().time(),
        )
        await asyncio.sleep(poll_interval)
    logger.warning(
        "Render timed out waiting for media refinement episode_id={}, proceeding with current boundaries",
        episode_id,
    )
