from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from loguru import logger
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Asset,
    ClipCandidate,
    ClipMetadata,
    Episode,
    EpisodeContext,
    TranscriptSegment,
)
from app.schemas.api import AnalysisRequest
from app.services.analysis_events import publish_analysis_event
from app.services.llm import suggest_episode_title
from app.services.observability import observation, safe_update


PLATFORM_LABELS = {
    "youtube_shorts": "YouTube Shorts",
    "linkedin": "LinkedIn",
    "instagram_reels": "Instagram/Reels",
    "tiktok": "TikTok",
    "generic": "Highlight",
}

MOMENT_TYPES = [
    ("hot_take", {"wrong", "myth", "problem", "risk", "danger", "colonialism", "bias"}),
    ("expert_insight", {"because", "means", "architecture", "model", "data", "strategy"}),
    ("future_prediction", {"future", "next", "will", "trend", "years", "coming"}),
    ("business_value", {"cost", "revenue", "growth", "customer", "business", "market"}),
    ("practical_advice", {"should", "need", "how", "focus", "approach", "build"}),
    ("story", {"when", "started", "company", "career", "customer", "example"}),
]

LLM_PROMPT_VERSION = "clip-selection-json-v1"
LLM_TEMPERATURE = 0.2
LLM_MAX_TOKENS = 12000
SUPPORTING_DOCUMENT_ASSET_TYPES = {"guest_document", "brand_reference", "document", "supporting_document"}
SUPPORTING_DOCUMENT_LIMIT = 5
SUPPORTING_DOCUMENT_CHAR_LIMIT = 2400


@dataclass
class PlatformMetadataDraft:
    title: str
    hook: str
    caption: str
    soft_cta: str
    business_cta: str
    hashtags: list[str]
    pinned_comment: str | None = None
    thumbnail_concepts: list[dict[str, Any]] = field(default_factory=list)
    risk_flags: list[str] = field(default_factory=list)


@dataclass
class DraftClip:
    clip_type: str
    moment_type: str
    start_seconds: float
    end_seconds: float
    excerpt: str
    reasoning: str
    target_platform: str = "generic"
    purpose: str = "Generic"
    metadata_by_platform: dict[str, PlatformMetadataDraft] = field(default_factory=dict)

    @property
    def duration_seconds(self) -> float:
        return round(self.end_seconds - self.start_seconds, 3)


@dataclass
class AnalysisResult:
    episode_id: str
    status: str
    summary: str | None
    generated_clip_count: int
    analysis_source: str


async def analyze_episode(
    session: AsyncSession, episode_id: str, request: AnalysisRequest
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
            progress=10,
            data={"provider": request.ai_provider},
        )

        context = await _get_context(session, episode_id)
        segments = await _get_segments(session, episode_id)
        if not segments:
            logger.warning("Analysis failed, transcript missing episode_id={}", episode_id)
            raise ValueError("Transcript is required before analysis")
        supporting_documents = await _get_supporting_documents(session, episode_id)
        logger.debug(
            "Analysis input loaded episode_id={} has_context={} transcript_segments={} supporting_documents={}",
            episode_id,
            context is not None,
            len(segments),
            len(supporting_documents),
        )
        await publish_analysis_event(
            episode_id,
            "analysis.inputs_loaded",
            "Transcript and context loaded",
            progress=20,
            data={
                "segment_count": len(segments),
                "has_context": context is not None,
                "supporting_document_count": len(supporting_documents),
            },
        )

        await publish_analysis_event(
            episode_id,
            "analysis.section_inputs",
            "Transcript and context ready for section specialists",
            progress=35,
            data={
                "segment_count": len(segments),
                "supporting_document_count": len(supporting_documents),
            },
        )
        try:
            from app.services.analysis_graph import run_section_analysis

            await publish_analysis_event(
                episode_id,
                "analysis.section_specialists",
                "Running section specialists",
                progress=55,
                data={"sections": [key for key, _ in request.enabled_sections()]},
            )
            drafts, analysis_source = await run_section_analysis(
                episode,
                context,
                segments,
                request,
                supporting_documents,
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
                progress=75,
                data={"provider": request.ai_provider},
            )
            original_title = episode.title
            episode.title = await suggest_episode_title(
                episode,
                context,
                segments[:8],
                request.ai_provider,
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
            "Saving recommended outputs",
            progress=85,
            data={"draft_count": len(drafts), "analysis_source": analysis_source},
        )

        rank_offsets = await _section_rank_offsets(session, episode_id)
        for rank, draft in enumerate(drafts, start=1):
            purpose_rank = 1 + sum(
                1 for item in drafts[: rank - 1] if item.target_platform == draft.target_platform
            )
            purpose_rank += rank_offsets.get(draft.target_platform, 0)
            clip = ClipCandidate(
                episode_id=episode_id,
                clip_type=draft.clip_type,
                target_platform=draft.target_platform,
                purpose=draft.purpose,
                moment_type=draft.moment_type,
                status="recommended",
                start_seconds=draft.start_seconds,
                end_seconds=draft.end_seconds,
                excerpt=draft.excerpt,
                reasoning=draft.reasoning,
                rank=purpose_rank,
            )
            session.add(clip)
            await session.flush()
            metadata_platforms = list(draft.metadata_by_platform) or [draft.target_platform]
            for platform in metadata_platforms:
                session.add(_metadata_for_clip(clip.id, platform, episode, context, draft))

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
        return AnalysisResult(
            episode_id=episode_id,
            status="completed",
            summary=summary,
            generated_clip_count=len(drafts),
            analysis_source=analysis_source,
        )


def _should_auto_title_episode(episode: Episode) -> bool:
    return episode.title.strip().lower() == "untitled episode"


async def _section_rank_offsets(session: AsyncSession, episode_id: str) -> dict[str, int]:
    result = await session.execute(
        select(ClipCandidate.target_platform, func.max(ClipCandidate.rank))
        .where(ClipCandidate.episode_id == episode_id)
        .group_by(ClipCandidate.target_platform)
    )
    return {
        str(target_platform): int(max_rank or 0)
        for target_platform, max_rank in result.all()
    }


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
        recovered = _recover_llm_json_response(content)
        if recovered is not None:
            return recovered
        match = re.search(r"\{.*\}", content, flags=re.DOTALL)
        if not match:
            raise ValueError("LLM response did not contain JSON")
        try:
            parsed = json.loads(match.group(0))
        except json.JSONDecodeError as nested_exc:
            raise ValueError(f"LLM response JSON was malformed: {nested_exc}") from nested_exc
    if not isinstance(parsed, dict):
        raise ValueError("LLM JSON response must be an object")
    return parsed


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
                    parsed = json.loads(raw_object)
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
        return json.loads(f'"{match.group(1)}"')
    except json.JSONDecodeError:
        return match.group(1)


def _safe_moment_type(value: str) -> str:
    normalized = value.strip().lower().replace("-", "_").replace(" ", "_")
    allowed = {moment_type for moment_type, _ in MOMENT_TYPES}
    return normalized if normalized in allowed else "expert_insight"


def _metadata_for_clip(
    clip_id: str,
    platform: str,
    episode: Episode,
    context: EpisodeContext | None,
    draft: DraftClip,
) -> ClipMetadata:
    llm_metadata = draft.metadata_by_platform.get(platform)
    if llm_metadata is not None:
        return ClipMetadata(
            clip_id=clip_id,
            platform=platform,
            title=llm_metadata.title,
            hook=llm_metadata.hook,
            caption=llm_metadata.caption,
            soft_cta=llm_metadata.soft_cta,
            business_cta=llm_metadata.business_cta,
            hashtags=llm_metadata.hashtags,
            pinned_comment=llm_metadata.pinned_comment,
            thumbnail_concepts=llm_metadata.thumbnail_concepts,
            risk_flags=llm_metadata.risk_flags,
        )

    platform_label = PLATFORM_LABELS.get(platform, platform.replace("_", " ").title())
    topic = context.hot_topic if context and context.hot_topic else "AI strategy"
    title = _title_for(draft, topic)
    hook = f"What if the strongest moment in this conversation is the part most teams overlook?"
    if draft.clip_type == "highlight":
        guest_name = context.guest_name if context and context.guest_name else "the guest"
        hook = f"A deeper cut from {guest_name} on {topic}."
    caption = (
        f"{title}\n\n{_clip_text(draft.excerpt, 280)}\n\n"
        f"Built for {platform_label} with a focus on {topic}."
    )
    return ClipMetadata(
        clip_id=clip_id,
        platform=platform,
        title=title,
        hook=hook,
        caption=caption,
        soft_cta="Watch the full BetterTech conversation for the broader context.",
        business_cta="Talk to TKXEL about turning AI strategy into practical product outcomes.",
        hashtags=_hashtags(topic, platform),
        pinned_comment="Which part of this take should technology leaders debate next?",
        thumbnail_concepts=[
            {
                "headline": title[:58],
                "supporting_text": "Expert take from BetterTech",
                "layout": "Guest headshot left, bold quote/right, BetterTech mark in corner.",
                "tone": "sharp, credible, executive-friendly",
                "risk": "Low if the title stays specific and avoids exaggerated claims.",
            }
        ],
        risk_flags=[] if "guarantee" not in draft.excerpt.lower() else ["claims_review"],
    )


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


async def _get_supporting_documents(session: AsyncSession, episode_id: str) -> list[Asset]:
    result = await session.execute(
        select(Asset)
        .where(
            Asset.episode_id == episode_id,
            Asset.asset_type.in_(SUPPORTING_DOCUMENT_ASSET_TYPES),
            Asset.extracted_text.is_not(None),
            Asset.extracted_text != "",
        )
        .order_by(Asset.created_at.desc())
        .limit(SUPPORTING_DOCUMENT_LIMIT)
    )
    documents = list(result.scalars())
    logger.debug("Loaded supporting documents episode_id={} count={}", episode_id, len(documents))
    return documents


def _is_duplicate_window(drafts: list[DraftClip], clip_type: str, start: float, end: float) -> bool:
    for draft in drafts:
        if draft.clip_type != clip_type:
            continue
        overlap = max(0, min(end, draft.end_seconds) - max(start, draft.start_seconds))
        if overlap / max(1, min(end - start, draft.duration_seconds)) > 0.55:
            return True
    return False


def _title_for(draft: DraftClip, topic: str) -> str:
    if draft.clip_type == "highlight":
        return f"The deeper BetterTech take on {topic}"[:95]
    if draft.moment_type == "hot_take":
        return f"The uncomfortable truth about {topic}"[:95]
    if draft.moment_type == "future_prediction":
        return f"What happens next in {topic}"[:95]
    return f"A sharp BetterTech insight on {topic}"[:95]


def _hashtags(topic: str, platform: str) -> list[str]:
    words = [word.title() for word in re.findall(r"[A-Za-z][A-Za-z0-9]+", topic)[:3]]
    base = ["BetterTech", "AI", "TechLeadership"]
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
