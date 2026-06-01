from __future__ import annotations

import operator
from dataclasses import dataclass, replace
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send
from loguru import logger

from app.core.config import get_settings
from app.models import Asset, Episode, EpisodeContext, TranscriptSegment
from app.schemas.api import ANALYSIS_SECTION_DURATION_DEFAULTS, AnalysisRequest
from app.services.analysis import (
    LLM_MAX_TOKENS,
    LLM_PROMPT_VERSION,
    LLM_TEMPERATURE,
    DraftClip,
    PlatformMetadataDraft,
    _clip_text,
    _is_duplicate_window,
    _load_json_response,
    _safe_moment_type,
    _supporting_document_payloads,
)
from app.services.llm import (
    SECTION_PROMPT_VERSION,
    call_langchain_chat,
    section_system_prompt,
    section_user_prompt,
)


SECTION_ORDER = ("tiktok", "instagram_reels", "youtube_shorts", "linkedin", "highlights")
TRANSCRIPT_SEGMENT_TEXT_LIMIT = 700


@dataclass(frozen=True)
class SectionSpec:
    key: str
    purpose: str
    target_platform: str
    clip_type: str
    min_seconds: int
    max_seconds: int
    focus: str


@dataclass(frozen=True)
class SectionJob:
    spec: SectionSpec
    target_count: int


@dataclass
class SectionResult:
    key: str
    drafts: list[DraftClip]
    source: str
    error: str | None = None


class SectionAnalysisError(RuntimeError):
    """Raised when a section specialist cannot produce provider-backed outputs."""


class SectionGraphState(TypedDict, total=False):
    episode: Episode
    context: EpisodeContext | None
    segments: list[TranscriptSegment]
    request: AnalysisRequest
    supporting_documents: list[Asset]
    section_jobs: list[SectionJob]
    section_job: SectionJob
    section_results: Annotated[list[SectionResult], operator.add]
    final_drafts: list[DraftClip]
    analysis_source: str


SECTION_SPECS: dict[str, SectionSpec] = {
    "tiktok": SectionSpec(
        key="tiktok",
        purpose="TikTok",
        target_platform="tiktok",
        clip_type="short",
        min_seconds=30,
        max_seconds=60,
        focus="fast hook, trend-native pacing, high retention, and a strong first line",
    ),
    "instagram_reels": SectionSpec(
        key="instagram_reels",
        purpose="Reels",
        target_platform="instagram_reels",
        clip_type="short",
        min_seconds=30,
        max_seconds=75,
        focus="visual/social shareability, concise insight, and a clean standalone takeaway",
    ),
    "youtube_shorts": SectionSpec(
        key="youtube_shorts",
        purpose="YouTube Shorts",
        target_platform="youtube_shorts",
        clip_type="short",
        min_seconds=30,
        max_seconds=90,
        focus="searchable standalone idea, clear retention arc, and strong replay value",
    ),
    "linkedin": SectionSpec(
        key="linkedin",
        purpose="LinkedIn",
        target_platform="linkedin",
        clip_type="short",
        min_seconds=45,
        max_seconds=120,
        focus="executive relevance, business clarity, and practical B2B insight",
    ),
    "highlights": SectionSpec(
        key="highlights",
        purpose="Highlight",
        target_platform="generic",
        clip_type="highlight",
        min_seconds=180,
        max_seconds=360,
        focus="deeper narrative, strategic value, and a complete 3-6 minute segment",
    ),
}


async def run_section_analysis(
    episode: Episode,
    context: EpisodeContext | None,
    segments: list[TranscriptSegment],
    request: AnalysisRequest,
    supporting_documents: list[Asset],
) -> tuple[list[DraftClip], str]:
    graph = _build_section_graph()
    settings = get_settings()
    state = await graph.ainvoke(
        {
            "episode": episode,
            "context": context,
            "segments": segments,
            "request": request,
            "supporting_documents": supporting_documents,
            "section_results": [],
        },
        {
            "max_concurrency": settings.llm_analysis_parallelism,
            "configurable": {"max_concurrency": settings.llm_analysis_parallelism},
        },
    )
    return state.get("final_drafts", []), state.get("analysis_source", "section_graph")


def plan_section_jobs(request: AnalysisRequest) -> list[SectionJob]:
    jobs: list[SectionJob] = []
    for key in SECTION_ORDER:
        config = request.sections.get(key)
        if not config or not config.enabled:
            continue
        spec = SECTION_SPECS[key]
        min_seconds, max_seconds = ANALYSIS_SECTION_DURATION_DEFAULTS[key]
        if config.duration_min_seconds is not None:
            min_seconds = config.duration_min_seconds
        if config.duration_max_seconds is not None:
            max_seconds = config.duration_max_seconds
        spec = replace(
            spec,
            min_seconds=min_seconds,
            max_seconds=max_seconds,
        )
        jobs.append(SectionJob(spec=spec, target_count=config.target_count))
    return jobs


def _build_section_graph():
    builder = StateGraph(SectionGraphState)
    builder.add_node("load_inputs", _load_inputs)
    builder.add_node("plan_sections", _plan_sections)
    builder.add_node("section_specialist", _section_specialist)
    builder.add_node("merge_results", _merge_results)
    builder.add_edge(START, "load_inputs")
    builder.add_edge("load_inputs", "plan_sections")
    builder.add_conditional_edges("plan_sections", _fan_out_sections, ["section_specialist"])
    builder.add_edge("section_specialist", "merge_results")
    builder.add_edge("merge_results", END)
    return builder.compile()


def _load_inputs(state: SectionGraphState) -> dict[str, Any]:
    return {}


def _plan_sections(state: SectionGraphState) -> dict[str, Any]:
    jobs = plan_section_jobs(state["request"])
    logger.info("Planned section analysis jobs count={} sections={}", len(jobs), [job.spec.key for job in jobs])
    return {"section_jobs": jobs}


def _fan_out_sections(state: SectionGraphState) -> list[Send]:
    return [Send("section_specialist", {**state, "section_job": job}) for job in state["section_jobs"]]


async def _section_specialist(state: SectionGraphState) -> dict[str, Any]:
    job = state["section_job"]
    try:
        drafts = await _call_section_llm(state, job)
    except Exception as exc:
        logger.exception(
            "Section LLM failed episode_id={} section={} error={}",
            state["episode"].id,
            job.spec.key,
            exc,
        )
        raise SectionAnalysisError(f"{job.spec.purpose} section LLM failed: {exc}") from exc

    if not drafts:
        message = f"{job.spec.purpose} section LLM returned no usable clips."
        logger.error(
            "Section analysis failed episode_id={} section={} transcript_segments={} error={}",
            state["episode"].id,
            job.spec.key,
            len(state["segments"]),
            message,
        )
        raise SectionAnalysisError(message)

    return {
        "section_results": [
            SectionResult(key=job.spec.key, drafts=drafts, source="llm_transcript")
        ]
    }


async def _call_section_llm(
    state: SectionGraphState,
    job: SectionJob,
) -> list[DraftClip]:
    settings = get_settings()
    payload = _section_payload(state, job)
    system_text = section_system_prompt(purpose=job.spec.purpose, focus=job.spec.focus)
    user_text = section_user_prompt(payload)
    messages = [
        {"role": "system", "content": system_text},
        {"role": "user", "content": user_text},
    ]
    trace_metadata = {
        "episode_id": state["episode"].id,
        "episode_title": state["episode"].title,
        "operation": "section_analysis_llm",
        "section": job.spec.key,
        "purpose": job.spec.purpose,
        "provider": state["request"].ai_provider,
        "prompt_version": SECTION_PROMPT_VERSION,
        "target_count": job.target_count,
        "transcript_segment_count": len(state["segments"]),
        "capture_llm_io": settings.langfuse_capture_llm_io,
    }

    logger.info(
        "Calling section LLM episode_id={} section={} transcript_segments={}",
        state["episode"].id,
        job.spec.key,
        len(state["segments"]),
    )
    result = await call_langchain_chat(
        operation="section_analysis_llm",
        name="llm_section_analysis",
        provider=state["request"].ai_provider,
        settings=settings,
        messages=messages,
        payload=payload,
        metadata=trace_metadata,
        temperature=LLM_TEMPERATURE,
        max_tokens=LLM_MAX_TOKENS,
        prompt_version=f"{LLM_PROMPT_VERSION}:{SECTION_PROMPT_VERSION}",
    )
    parsed = _load_json_response(result.content)
    drafts = _section_drafts_from_response(parsed, job, state["segments"])
    logger.info(
        "Section LLM response parsed episode_id={} section={} valid_output_count={}",
        state["episode"].id,
        job.spec.key,
        len(drafts),
    )
    return drafts[: job.target_count]


def _merge_results(state: SectionGraphState) -> dict[str, Any]:
    results = sorted(
        state.get("section_results", []),
        key=lambda item: SECTION_ORDER.index(item.key) if item.key in SECTION_ORDER else len(SECTION_ORDER),
    )
    final_drafts = [draft for result in results for draft in result.drafts]
    source_parts = [f"{result.key}:{result.source}" for result in results]
    return {
        "final_drafts": final_drafts,
        "analysis_source": f"langgraph_{state['request'].ai_provider}({', '.join(source_parts)})",
    }


def _section_payload(state: SectionGraphState, job: SectionJob) -> dict[str, Any]:
    return {
        "section": {
            "key": job.spec.key,
            "purpose": job.spec.purpose,
            "target_platform": job.spec.target_platform,
            "clip_type": job.spec.clip_type,
            "target_count": job.target_count,
            "duration_min_seconds": job.spec.min_seconds,
            "duration_max_seconds": job.spec.max_seconds,
            "focus": job.spec.focus,
        },
        "episode": {
            "id": state["episode"].id,
            "title": state["episode"].title,
            "recording_date": state["episode"].recording_date,
        },
        "context": _context_payload(state["context"]),
        "request": state["request"].model_dump(),
        "transcript": {
            "segment_count": len(state["segments"]),
            "duration_seconds": round(state["segments"][-1].end_seconds, 3) if state["segments"] else 0,
            "segments": _transcript_payloads(state["segments"]),
        },
        "supporting_documents": _supporting_document_payloads(state["supporting_documents"]),
    }


def _context_payload(context: EpisodeContext | None) -> dict[str, Any]:
    if context is None:
        return {}
    return {
        "guest_name": context.guest_name,
        "guest_role": context.guest_role,
        "guest_company": context.guest_company,
        "icp": context.icp,
        "hot_topic": context.hot_topic,
        "episode_plan": context.episode_plan,
    }


def _transcript_payloads(segments: list[TranscriptSegment]) -> list[dict[str, Any]]:
    return [
        {
            "index": index,
            "speaker": segment.speaker,
            "start_seconds": round(segment.start_seconds, 3),
            "end_seconds": round(segment.end_seconds, 3),
            "text": _clip_text(segment.text, TRANSCRIPT_SEGMENT_TEXT_LIMIT),
        }
        for index, segment in enumerate(segments, start=1)
    ]


def _section_drafts_from_response(
    payload: dict[str, Any],
    job: SectionJob,
    segments: list[TranscriptSegment],
) -> list[DraftClip]:
    raw_clips = payload.get("clips")
    if not isinstance(raw_clips, list):
        raise ValueError("LLM response missing clips list")

    drafts: list[DraftClip] = []
    for raw in raw_clips:
        if not isinstance(raw, dict):
            continue
        window = _coerce_section_window(raw, segments, job)
        if window is None:
            continue
        start, end = window
        transcript_excerpt = _transcript_excerpt_for_window(segments, start, end)
        if not transcript_excerpt:
            logger.warning(
                "Skipping section clip with no overlapping transcript section={} start={} end={}",
                job.spec.key,
                start,
                end,
            )
            continue
        metadata = _metadata_for_section(raw.get("platform_metadata"), job)
        draft = DraftClip(
            clip_type=job.spec.clip_type,
            target_platform=job.spec.target_platform,
            purpose=job.spec.purpose,
            moment_type=_safe_moment_type(str(raw.get("moment_type") or "expert_insight")),
            start_seconds=round(start, 3),
            end_seconds=round(end, 3),
            excerpt=transcript_excerpt,
            reasoning=_clip_text(str(raw.get("reasoning") or "Selected by the section specialist."), 700),
            metadata_by_platform=metadata,
        )
        if not _is_duplicate_window(drafts, draft.clip_type, draft.start_seconds, draft.end_seconds):
            drafts.append(draft)
        if len(drafts) >= job.target_count:
            break
    return drafts


def _coerce_section_window(
    raw: dict[str, Any], segments: list[TranscriptSegment], job: SectionJob
) -> tuple[float, float] | None:
    if not segments:
        return None
    transcript_start = max(0.0, segments[0].start_seconds)
    transcript_end = max(segment.end_seconds for segment in segments)
    start = _optional_float(raw.get("start_seconds"))
    end = _optional_float(raw.get("end_seconds"))
    if start is None or end is None:
        logger.warning("Skipping section clip missing timestamps section={}", job.spec.key)
        return None
    start = max(transcript_start, min(start, transcript_end - 1))
    end = max(start + 1, min(end, transcript_end))
    duration = end - start
    if job.spec.min_seconds <= duration <= job.spec.max_seconds:
        return start, end
    logger.warning(
        "Skipping section clip outside duration constraints section={} duration={} min={} max={}",
        job.spec.key,
        duration,
        job.spec.min_seconds,
        job.spec.max_seconds,
    )
    return None


def _transcript_excerpt_for_window(
    segments: list[TranscriptSegment], start_seconds: float, end_seconds: float
) -> str:
    texts = [
        f"{segment.speaker + ': ' if segment.speaker else ''}{segment.text}"
        for segment in segments
        if segment.end_seconds > start_seconds and segment.start_seconds < end_seconds
    ]
    return _clip_text(" ".join(texts), 1200)


def _optional_float(value: object) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _metadata_for_section(value: object, job: SectionJob) -> dict[str, PlatformMetadataDraft]:
    raw_metadata = value if isinstance(value, dict) else {}
    raw = raw_metadata.get(job.spec.target_platform)
    if not isinstance(raw, dict):
        return {}
    title = _clip_text(str(raw.get("title") or ""), 95)
    hook = _clip_text(str(raw.get("hook") or ""), 220)
    caption = _clip_text(str(raw.get("caption") or ""), 1200)
    if not title or not hook or not caption:
        return {}
    return {
        job.spec.target_platform: PlatformMetadataDraft(
            title=title,
            hook=hook,
            caption=caption,
            soft_cta=_clip_text(str(raw.get("soft_cta") or ""), 260)
            or "Watch the full BetterTech conversation for the broader context.",
            business_cta=_clip_text(str(raw.get("business_cta") or ""), 260)
            or "Talk to TKXEL about turning AI strategy into practical product outcomes.",
            hashtags=_normalize_hashtags(raw.get("hashtags")),
            pinned_comment=_clip_text(str(raw.get("pinned_comment") or ""), 260) or None,
            thumbnail_concepts=_normalize_thumbnail_concepts(raw.get("thumbnail_concepts")),
            risk_flags=_list_of_strings(raw.get("risk_flags"), limit=8),
        )
    }


def _normalize_hashtags(value: object) -> list[str]:
    hashtags = []
    for item in _list_of_strings(value, limit=12):
        tag = item.strip()
        if not tag:
            continue
        if not tag.startswith("#"):
            tag = f"#{tag.lstrip('#')}"
        hashtags.append(tag.replace(" ", ""))
    return list(dict.fromkeys(hashtags))[:12] or ["#BetterTech", "#AI"]


def _normalize_thumbnail_concepts(value: object) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    concepts: list[dict[str, Any]] = []
    for item in value[:3]:
        if isinstance(item, dict):
            concepts.append(
                {
                    str(key): _clip_text(str(val), 220)
                    for key, val in item.items()
                    if val is not None
                }
            )
    return concepts


def _list_of_strings(value: object, limit: int) -> list[str]:
    if not isinstance(value, list):
        return []
    return [_clip_text(str(item), 160) for item in value[:limit] if str(item).strip()]
