from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from loguru import logger
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import (
    Asset,
    ClipCandidate,
    ClipMetadata,
    Episode,
    EpisodeContext,
    ShowProfile,
    TranscriptSegment,
    WhisperxSegment,
)
from app.schemas.api import AnalysisRequest
from app.services.analysis_events import publish_analysis_event
from app.services.llm import suggest_episode_title
from app.services.media_analysis import run_media_analysis_async, silences_from_analysis, refine_clip_timing
from app.services.observability import observation, safe_update
from app.services.transcripts import map_speakers_from_named_transcript


PLATFORM_LABELS = {
    "youtube_shorts": "YouTube Shorts",
    "linkedin": "LinkedIn",
    "instagram_reels": "Instagram/Reels",
    "tiktok": "TikTok",
    "highlights": "Highlights",
}

LLM_PROMPT_VERSION = "clip-selection-json-v1"
LLM_TEMPERATURE = 0.2
LLM_MAX_TOKENS = 12000
SUPPORTING_DOCUMENT_ASSET_TYPES = {"guest_document", "brand_reference", "document", "supporting_document"}
SUPPORTING_DOCUMENT_LIMIT = 5
SUPPORTING_DOCUMENT_CHAR_LIMIT = 2400


@dataclass
class PlatformMetadataDraft:
    title: str
    caption: str
    hashtags: list[str]


@dataclass
class DraftClip:
    start_seconds: float
    end_seconds: float
    excerpt: str
    reasoning: str
    target_platform: str
    segments: list[dict] | None = field(default=None)
    metadata_by_platform: dict[str, PlatformMetadataDraft] = field(default_factory=dict)

    @property
    def duration_seconds(self) -> float:
        if self.segments and len(self.segments) >= 2:
            return round(sum(s["end"] - s["start"] for s in self.segments), 3)
        return round(self.end_seconds - self.start_seconds, 3)


@dataclass
class AnalysisResult:
    episode_id: str
    status: str
    summary: str | None
    generated_clip_count: int
    analysis_source: str


async def analyze_episode(
    session: AsyncSession, episode_id: str, request: AnalysisRequest, *, user_id: str | None = None
) -> AnalysisResult:
    logger.info(
        "Starting section analysis episode_id={} provider={} sections={}",
        episode_id,
        request.ai_provider,
        {key: config.target_count for key, config in request.enabled_sections()},
    )
    with observation(
        "analyze_episode",
        as_type="span",
        input={
            "episode_id": episode_id,
            "sections": {key: config.target_count for key, config in request.enabled_sections()},
            "ai_provider": request.ai_provider,
        },
        metadata={"operation": "analysis"},
    ) as span:
        episode = await session.get(Episode, episode_id)
        if episode is None:
            logger.warning("Analysis failed, episode not found episode_id={}", episode_id)
            raise ValueError("Episode not found")
        await publish_analysis_event(
            episode_id,
            "analysis.started",
            "Preparing transcript and context",
            progress=5,
            data={"provider": request.ai_provider},
        )

        context = await _get_context(session, episode_id)
        show_profile = await _get_show_profile(session, user_id) if user_id else None
        whisperx_segments = await _get_whisperx_segments(session, episode_id)
        transcript_segments = await _get_segments(session, episode_id)
        transcript_source_asset = await _get_transcript_source_asset(session, episode_id)

        has_whisperx = bool(whisperx_segments)
        has_transcript_segments = bool(transcript_segments)
        has_transcript_file = transcript_source_asset is not None

        if not has_whisperx and not has_transcript_segments and not has_transcript_file:
            logger.warning("Analysis failed, no transcript available episode_id={}", episode_id)
            raise ValueError(
                "A transcript is required before analysis. "
                "Upload an audio or video file — transcription runs automatically on upload."
            )

        # ── Speaker mapping ───────────────────────────────────────────────────
        # If WhisperX segments exist AND named transcript segments exist (e.g.
        # Riverside format with "Speaker Name (timestamp)" lines), map real names
        # onto WhisperX segments using time-window overlap.  Runs every analysis
        # so it works regardless of upload order (audio-first or transcript-first).
        if has_whisperx and has_transcript_segments:
            # Check if transcript has real speaker names (not SPEAKER_XX generic labels)
            real_speakers = [
                s for s in transcript_segments
                if s.speaker and not s.speaker.upper().startswith("SPEAKER")
            ]
            if real_speakers:
                from app.services.transcripts import ParsedSegment as _PS
                named_parsed = [
                    _PS(
                        start_seconds=s.start_seconds,
                        end_seconds=s.end_seconds,
                        text=s.text,
                        speaker=s.speaker,
                    )
                    for s in real_speakers
                ]
                speaker_map = map_speakers_from_named_transcript(whisperx_segments, named_parsed)
                updated = 0
                for seg in whisperx_segments:
                    name = speaker_map.get(seg.id)
                    if name and name != seg.speaker:
                        seg.speaker = name
                        updated += 1
                if updated:
                    await session.flush()
                    logger.info(
                        "Speaker names mapped at analysis time episode_id={} updated={}",
                        episode_id, updated,
                    )

        supporting_documents = await _get_supporting_documents(session, episode_id)
        await publish_analysis_event(
            episode_id,
            "analysis.inputs_loaded",
            "Transcript and context loaded — running section specialists",
            progress=15,
            data={
                "whisperx_segment_count": len(whisperx_segments),
                "transcript_segment_count": len(transcript_segments),
                "has_transcript_file": has_transcript_file,
                "has_context": context is not None,
                "supporting_document_count": len(supporting_documents),
            },
        )
        try:
            from app.services.analysis_graph import run_section_analysis

            enabled_sections = [key for key, _ in request.enabled_sections()]
            drafts, analysis_source = await run_section_analysis(
                episode,
                context,
                whisperx_segments,
                transcript_segments,
                transcript_source_asset,
                request,
                supporting_documents,
                show_profile=show_profile,
                episode_id=episode_id,
                enabled_sections=enabled_sections,
            )
        except Exception as exc:
            await session.rollback()
            safe_update(
                span,
                metadata={"error": type(exc).__name__, "message": str(exc)},
            )
            logger.exception("Analysis failed episode_id={} error={}", episode_id, exc)
            raise ValueError(f"Analysis failed: {exc}") from exc

        logger.info(
            "Draft clips generated episode_id={} draft_count={} source={}",
            episode_id,
            len(drafts),
            analysis_source,
        )
        generated_title = None
        if _should_auto_title_episode(episode):
            await publish_analysis_event(
                episode_id,
                "analysis.title_generation",
                "Generating episode title",
                progress=82,
                data={"provider": request.ai_provider},
            )
            original_title = episode.title
            # Use WhisperX segments for title if available, else fall back to transcript segments
            title_segments = whisperx_segments if whisperx_segments else transcript_segments
            episode.title = await suggest_episode_title(
                episode,
                context,
                title_segments,
                request.ai_provider,
                supporting_documents,
            )
            if episode.title != original_title:
                generated_title = episode.title
                logger.info(
                    "Analysis generated episode title episode_id={} title={}",
                    episode_id,
                    generated_title,
                )

        await publish_analysis_event(
            episode_id,
            "analysis.saving",
            f"Saving {len(drafts)} recommended outputs",
            progress=88,
            data={"draft_count": len(drafts), "analysis_source": analysis_source},
        )

        for draft in drafts:
            clip = ClipCandidate(
                episode_id=episode_id,
                target_platform=draft.target_platform,
                status="recommended",
                start_seconds=draft.start_seconds,
                end_seconds=draft.end_seconds,
                segments=draft.segments,
                excerpt=draft.excerpt,
                reasoning=draft.reasoning,
            )
            session.add(clip)
            await session.flush()
            session.add(_metadata_for_clip(clip.id, draft.target_platform, context, draft, show_profile))

        episode.status = "analyzed"
        summary = (
            f"Generated {len(drafts)} section outputs across "
            f"{', '.join(key for key, _ in request.enabled_sections())} using {analysis_source}."
        )
        await session.commit()
        logger.info(
            "Analysis completed episode_id={} generated_clip_count={}",
            episode_id,
            len(drafts),
        )
        safe_update(
            span,
            output={
                "generated_clip_count": len(drafts),
                "analysis_source": analysis_source,
                "generated_title": generated_title,
            },
        )

        # Kick off boundary refinement in the background; SSE stream completes immediately.
        source_asset = await _get_video_or_audio_asset(session, episode_id)
        if source_asset:
            import asyncio
            asyncio.create_task(
                _apply_media_refinement(episode_id, source_asset.path)
            )
        else:
            logger.debug(
                "Skipping media boundary refinement — no video/audio asset episode_id={}",
                episode_id,
            )

        return AnalysisResult(
            episode_id=episode_id,
            status="completed",
            summary=summary,
            generated_clip_count=len(drafts),
            analysis_source=analysis_source,
        )


def _should_auto_title_episode(episode: Episode) -> bool:
    return episode.title.strip().lower() == "untitled episode"


def _supporting_document_payloads(documents: list[Asset]) -> list[dict[str, Any]]:
    payloads: list[dict[str, Any]] = []
    for asset in documents[:SUPPORTING_DOCUMENT_LIMIT]:
        text = (asset.extracted_text or "").strip()
        if not text:
            continue
        payloads.append(
            {
                "filename": asset.filename,
                "asset_type": asset.asset_type,
                "content_type": asset.content_type,
                "text_excerpt": _clip_text(text, SUPPORTING_DOCUMENT_CHAR_LIMIT),
            }
        )
    return payloads


def _load_json_response(content: str) -> dict[str, Any]:
    try:
        parsed = json.loads(content)
    except json.JSONDecodeError as exc:
        logger.warning(
            "LLM response JSON parse failed, trying tolerant recovery error={} content_length={}",
            exc,
            len(content),
        )
        parsed = _loads_json_lenient(content)
        if parsed is None:
            recovered = _recover_llm_json_response(content)
            if recovered is not None:
                return recovered
            match = re.search(r"\{.*\}", content, flags=re.DOTALL)
            if not match:
                raise ValueError("LLM response did not contain JSON")
            parsed = _loads_json_lenient(match.group(0))
            if parsed is None:
                raise ValueError(f"LLM response JSON was malformed: {exc}") from exc
    if isinstance(parsed, str):
        nested = _loads_json_lenient(parsed)
        if nested is not None:
            parsed = nested
    if not isinstance(parsed, dict):
        raise ValueError("LLM JSON response must be an object")
    return parsed


def _loads_json_lenient(content: str) -> Any | None:
    try:
        return json.loads(content, strict=False)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", content, flags=re.DOTALL)
        if not match:
            return None
        try:
            return json.loads(match.group(0), strict=False)
        except json.JSONDecodeError:
            return None


def _recover_llm_json_response(content: str) -> dict[str, Any] | None:
    clips_section = _extract_array_section(content, "clips")
    if not clips_section:
        return None

    clips = _recover_json_objects(clips_section)
    if not clips:
        logger.warning("Tolerant LLM JSON recovery found no complete clip objects")
        return None

    summary = _recover_json_string(content, "summary")
    logger.warning("Recovered malformed LLM response clip_count={}", len(clips))
    return {"clips": clips, "summary": summary or "Recovered from malformed LLM JSON response."}


def _extract_array_section(content: str, key: str) -> str | None:
    key_match = re.search(rf'"{re.escape(key)}"\s*:', content)
    if not key_match:
        return None
    start = content.find("[", key_match.end())
    if start == -1:
        return None

    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(content)):
        char = content[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "[":
            depth += 1
        elif char == "]":
            depth -= 1
            if depth == 0:
                return content[start + 1 : index]

    return content[start + 1 :]


def _recover_json_objects(content: str) -> list[dict[str, Any]]:
    objects: list[dict[str, Any]] = []
    start: int | None = None
    depth = 0
    in_string = False
    escaped = False

    for index, char in enumerate(content):
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            if depth == 0:
                start = index
            depth += 1
        elif char == "}":
            if depth == 0:
                continue
            depth -= 1
            if depth == 0 and start is not None:
                raw_object = content[start : index + 1]
                try:
                    parsed = json.loads(raw_object, strict=False)
                except json.JSONDecodeError as exc:
                    logger.warning("Skipping malformed recovered LLM clip object error={}", exc)
                else:
                    if isinstance(parsed, dict):
                        objects.append(parsed)
                start = None

    return objects


def _recover_json_string(content: str, key: str) -> str | None:
    match = re.search(rf'"{re.escape(key)}"\s*:\s*"((?:\\.|[^"\\])*)"', content, flags=re.DOTALL)
    if not match:
        return None
    try:
        return json.loads(f'"{match.group(1)}"', strict=False)
    except json.JSONDecodeError:
        return match.group(1)


def _metadata_for_clip(
    clip_id: str,
    target_platform: str,
    context: EpisodeContext | None,
    draft: DraftClip,
    show_profile: ShowProfile | None = None,
) -> ClipMetadata:
    llm_metadata = draft.metadata_by_platform.get(target_platform)
    if llm_metadata is not None:
        return ClipMetadata(
            clip_id=clip_id,
            title=llm_metadata.title,
            caption=llm_metadata.caption,
            hashtags=llm_metadata.hashtags,
        )

    show_name = (show_profile.show_name if show_profile and show_profile.show_name else None)
    platform_label = PLATFORM_LABELS.get(target_platform, target_platform.replace("_", " ").title())
    topic = context.hot_topic if context and context.hot_topic else "tech strategy"
    title = _title_for(draft, topic, show_name=show_name)
    caption = (
        f"{title}\n\n{_clip_text(draft.excerpt, 280)}\n\n"
        f"Built for {platform_label} with a focus on {topic}."
    )
    return ClipMetadata(
        clip_id=clip_id,
        title=title,
        caption=caption,
        hashtags=_hashtags(topic, target_platform, show_name=show_name),
    )


async def _get_show_profile(session: AsyncSession, user_id: str) -> ShowProfile | None:
    result = await session.execute(select(ShowProfile).where(ShowProfile.user_id == user_id))
    return result.scalar_one_or_none()


async def _get_context(session: AsyncSession, episode_id: str) -> EpisodeContext | None:
    result = await session.execute(select(EpisodeContext).where(EpisodeContext.episode_id == episode_id))
    context = result.scalar_one_or_none()
    logger.debug("Loaded episode context episode_id={} found={}", episode_id, context is not None)
    return context


async def _get_segments(session: AsyncSession, episode_id: str) -> list[TranscriptSegment]:
    result = await session.execute(
        select(TranscriptSegment)
        .where(TranscriptSegment.episode_id == episode_id)
        .order_by(TranscriptSegment.start_seconds)
    )
    segments = list(result.scalars())
    logger.debug("Loaded transcript segments episode_id={} count={}", episode_id, len(segments))
    return segments


async def _get_whisperx_segments(session: AsyncSession, episode_id: str) -> list[WhisperxSegment]:
    result = await session.execute(
        select(WhisperxSegment)
        .where(WhisperxSegment.episode_id == episode_id)
        .order_by(WhisperxSegment.start_seconds)
    )
    segments = list(result.scalars())
    logger.debug("Loaded WhisperX segments episode_id={} count={}", episode_id, len(segments))
    return segments


async def _get_transcript_source_asset(session: AsyncSession, episode_id: str) -> Asset | None:
    result = await session.execute(
        select(Asset)
        .where(Asset.episode_id == episode_id, Asset.asset_type == "transcript_source")
        .order_by(Asset.created_at.desc())
        .limit(1)
    )
    asset = result.scalar_one_or_none()
    logger.debug(
        "Loaded transcript_source asset episode_id={} found={}", episode_id, asset is not None
    )
    return asset


async def _get_supporting_documents(session: AsyncSession, episode_id: str) -> list[Asset]:
    result = await session.execute(
        select(Asset)
        .where(
            Asset.episode_id == episode_id,
            Asset.asset_type.in_(SUPPORTING_DOCUMENT_ASSET_TYPES),
        )
        .order_by(Asset.created_at.desc())
    )
    documents = list(result.scalars())
    logger.debug("Loaded supporting documents episode_id={} count={}", episode_id, len(documents))
    return documents


def _intervals_overlap(
    intervals_a: list[dict],
    intervals_b: list[dict],
) -> float:
    total = 0.0
    for a in intervals_a:
        for b in intervals_b:
            total += max(0.0, min(a["end"], b["end"]) - max(a["start"], b["start"]))
    return total


def _is_duplicate_window(
    drafts: list[DraftClip],
    start: float,
    end: float,
    segments: list[dict] | None = None,
) -> bool:
    candidate_intervals = segments if (segments and len(segments) >= 2) else [{"start": start, "end": end}]
    candidate_total = sum(iv["end"] - iv["start"] for iv in candidate_intervals)
    for draft in drafts:
        existing_intervals = (
            draft.segments if (draft.segments and len(draft.segments) >= 2)
            else [{"start": draft.start_seconds, "end": draft.end_seconds}]
        )
        existing_total = sum(iv["end"] - iv["start"] for iv in existing_intervals)
        overlap = _intervals_overlap(candidate_intervals, existing_intervals)
        if overlap / max(1.0, min(candidate_total, existing_total)) > 0.55:
            return True
    return False


def _title_for(draft: DraftClip, topic: str, *, show_name: str | None = None) -> str:
    label = show_name or "this podcast"
    if draft.target_platform == "highlights":
        return f"The deeper {label} take on {topic}"[:95]
    return f"A sharp {label} insight on {topic}"[:95]


def _hashtags(topic: str, platform: str, *, show_name: str | None = None) -> list[str]:
    words = [word.title() for word in re.findall(r"[A-Za-z][A-Za-z0-9]+", topic)[:3]]
    show_tag = re.sub(r"\s+", "", show_name or "Podcast").title()
    base = [show_tag, "AI", "TechLeadership"]
    if platform == "linkedin":
        base.append("DigitalTransformation")
    if platform in {"tiktok", "instagram_reels", "youtube_shorts"}:
        base.append("PodcastClips")
    return [f"#{word}" for word in dict.fromkeys(base + words)]


def _clip_text(text: str, limit: int = 900) -> str:
    cleaned = re.sub(r"\s+", " ", text).strip()
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 1].rsplit(" ", 1)[0] + "..."


async def _get_video_or_audio_asset(session: AsyncSession, episode_id: str) -> Asset | None:
    result = await session.execute(
        select(Asset)
        .where(Asset.episode_id == episode_id, Asset.asset_type.in_({"video", "audio"}))
        .order_by(Asset.created_at.desc())
    )
    return result.scalars().first()


async def _get_video_asset(session: AsyncSession, episode_id: str) -> Asset | None:
    result = await session.execute(
        select(Asset)
        .where(Asset.episode_id == episode_id, Asset.asset_type == "video")
        .order_by(Asset.created_at.desc())
    )
    return result.scalars().first()


async def _auto_extract_and_transcribe(
    session: AsyncSession,
    episode_id: str,
    video_asset: Asset,
) -> list[WhisperxSegment]:
    """Extract audio from video with FFmpeg, run WhisperX, persist segments, return them."""
    import asyncio
    from pathlib import Path
    from sqlalchemy import delete as sa_delete
    from app.models import TranscriptWord
    from app.services.rendering import extract_audio_from_video
    from app.services.audio_transcription import transcribe_audio_file, AudioTranscriptionUnavailable

    settings = get_settings()
    video_path = Path(video_asset.path)
    stem = video_path.stem
    audio_dir = settings.uploads_dir / episode_id / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    audio_path = audio_dir / f"{stem}_extracted.m4a"

    await publish_analysis_event(
        episode_id,
        "analysis.extracting_audio",
        "Extracting audio from video — preparing for transcription",
        progress=6,
    )
    logger.info("Auto-extracting audio episode_id={} video={} audio={}", episode_id, video_path, audio_path)

    try:
        extract_audio_from_video(video_path, audio_path)
    except Exception as exc:
        logger.exception("Auto audio extraction failed episode_id={} error={}", episode_id, exc)
        raise ValueError(f"Could not extract audio from video: {exc}") from exc

    # Save extracted audio as an Asset so it's available for rendering
    from app.models import Asset as AssetModel
    audio_asset = AssetModel(
        episode_id=episode_id,
        asset_type="audio",
        filename=audio_path.name,
        content_type="audio/mp4",
        path=str(audio_path),
    )
    session.add(audio_asset)
    await session.flush()

    await publish_analysis_event(
        episode_id,
        "analysis.transcribing",
        "Audio extracted — running WhisperX transcription",
        progress=8,
    )

    loop = asyncio.get_event_loop()

    def _progress_cb(step: str, pct: int) -> None:
        # Map WhisperX 10–90% into analysis 8–30% range
        mapped = 8 + int((pct / 100) * 22)
        asyncio.run_coroutine_threadsafe(
            publish_analysis_event(episode_id, "analysis.transcribing", step, progress=mapped),
            loop,
        )

    try:
        parsed, parsed_words = await transcribe_audio_file(audio_path, "audio/mp4", progress_cb=_progress_cb)
    except AudioTranscriptionUnavailable as exc:
        raise ValueError(f"WhisperX unavailable: {exc}") from exc
    except Exception as exc:
        logger.exception("Auto transcription failed episode_id={} error={}", episode_id, exc)
        raise ValueError(f"Transcription failed: {exc}") from exc

    if not parsed:
        raise ValueError("WhisperX produced no segments from extracted audio.")

    await publish_analysis_event(
        episode_id,
        "analysis.transcribing",
        f"Transcription complete — {len(parsed)} segments, saving…",
        progress=30,
    )

    # Clear any stale segments, persist fresh ones
    await session.execute(sa_delete(TranscriptWord).where(TranscriptWord.episode_id == episode_id))
    await session.execute(sa_delete(WhisperxSegment).where(WhisperxSegment.episode_id == episode_id))

    segment_records: list[WhisperxSegment] = []
    for seg in parsed:
        record = WhisperxSegment(
            episode_id=episode_id,
            start_seconds=seg.start_seconds,
            end_seconds=seg.end_seconds,
            text=seg.text,
            speaker=seg.speaker,
        )
        session.add(record)
        segment_records.append(record)
    await session.flush()

    if parsed_words:
        for pw in parsed_words:
            seg_id = segment_records[pw.segment_index].id if pw.segment_index < len(segment_records) else None
            session.add(TranscriptWord(
                episode_id=episode_id,
                whisperx_segment_id=seg_id,
                word=pw.word,
                start_seconds=pw.start_seconds,
                end_seconds=pw.end_seconds,
            ))
    await session.commit()

    logger.info(
        "Auto-transcription saved episode_id={} segments={} words={}",
        episode_id, len(segment_records), len(parsed_words) if parsed_words else 0,
    )
    return segment_records


async def _apply_media_refinement(episode_id: str, source_path_str: str) -> None:
    from pathlib import Path
    from app.db.session import AsyncSessionLocal

    logger.info("Media boundary refinement starting episode_id={}", episode_id)
    # Use a fresh DB session — the original session is committed/closed by the time this runs.
    async with AsyncSessionLocal() as db:
        try:
            episode = await db.get(Episode, episode_id)
            if episode is None:
                return
            episode.media_analysis_status = "running"
            await db.commit()

            analysis = await run_media_analysis_async(
                episode_id,
                Path(source_path_str),
                get_settings().storage_root,
            )
            silences = silences_from_analysis(analysis)

            clip_result = await db.execute(
                select(ClipCandidate).where(ClipCandidate.episode_id == episode_id)
            )
            clips = list(clip_result.scalars())
            refined_count = 0
            for clip in clips:
                if clip.segments and len(clip.segments) > 1:
                    continue
                timing = refine_clip_timing(clip.start_seconds, clip.end_seconds, silences)
                if timing.start != clip.start_seconds or timing.end != clip.end_seconds:
                    clip.start_seconds = timing.start
                    clip.end_seconds = timing.end
                    refined_count += 1

            episode.media_analysis_status = "completed"
            await db.commit()
            logger.info(
                "Media boundary refinement completed episode_id={} refined_clips={}",
                episode_id,
                refined_count,
            )
        except Exception as exc:
            logger.exception(
                "Media boundary refinement failed episode_id={} error={}", episode_id, exc
            )
            try:
                episode = await db.get(Episode, episode_id)
                if episode:
                    episode.media_analysis_status = "failed"
                    await db.commit()
            except Exception:
                pass
