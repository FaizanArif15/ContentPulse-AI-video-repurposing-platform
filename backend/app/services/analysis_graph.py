from __future__ import annotations

import json
import operator
import warnings
from dataclasses import dataclass, replace
from typing import Annotated, Any, TypedDict

# Suppress LangGraph's pending deprecation warning about JsonPlusSerializer
# allowed_objects default until we upgrade to a version that resolves it.
warnings.filterwarnings(
    "ignore",
    message="The default value of `allowed_objects` will change",
    category=DeprecationWarning,
)

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send
from loguru import logger

from app.core.config import get_settings
from app.models import Asset, Episode, EpisodeContext, ShowProfile, TranscriptSegment, WhisperxSegment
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
    _supporting_document_payloads,
)
from app.services.analysis_events import publish_analysis_event
from app.services.llm import (
    RESPONSES_FILE_INPUT_PROVIDERS,
    SECTION_PROMPT_VERSION,
    LLMCallResult,
    call_chat_completion,
    call_openai_responses_with_files,
    call_langchain_chat,
    section_response_text_format,
    section_system_prompt,
    section_user_prompt,
    text_format_to_response_format,
)
from app.services.llm_files import (
    LLMFileInput,
    azure_document_file_input,
    azure_text_file_input,
    llm_file_manifest,
    openai_document_file_input,
    openai_text_file_input,
)


SECTION_ORDER = ("tiktok", "instagram_reels", "youtube_shorts", "linkedin", "highlights")
TRANSCRIPT_SEGMENT_TEXT_LIMIT = 700
SECTION_DURATION_BOUNDARY_TOLERANCE_SECONDS = 2.0


@dataclass(frozen=True)
class SectionSpec:
    key: str
    target_platform: str
    min_seconds: int
    max_seconds: int
    focus: str
    label: str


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
    show_profile: ShowProfile | None
    # whisperx_segments: timestamped segments from WhisperX (preferred when present)
    whisperx_segments: list[WhisperxSegment]
    # transcript_segments: parsed from uploaded transcript file (fallback)
    transcript_segments: list[TranscriptSegment]
    # transcript_source_asset: the raw uploaded transcript file sent as a file input to the LLM
    transcript_source_asset: Asset | None
    request: AnalysisRequest
    supporting_documents: list[Asset]
    section_jobs: list[SectionJob]
    section_job: SectionJob
    section_results: Annotated[list[SectionResult], operator.add]
    final_drafts: list[DraftClip]
    analysis_source: str
    # SSE progress tracking
    episode_id: str
    enabled_sections: list[str]


SECTION_SPECS: dict[str, SectionSpec] = {
    "tiktok": SectionSpec(
        key="tiktok",
        target_platform="tiktok",
        min_seconds=30,
        max_seconds=60,
        focus="fast opening line, trend-native pacing, high retention, and a strong first line",
        label="TikTok",
    ),
    "instagram_reels": SectionSpec(
        key="instagram_reels",
        target_platform="instagram_reels",
        min_seconds=30,
        max_seconds=75,
        focus="visual/social shareability, concise insight, and a clean standalone takeaway",
        label="Reels",
    ),
    "youtube_shorts": SectionSpec(
        key="youtube_shorts",
        target_platform="youtube_shorts",
        min_seconds=30,
        max_seconds=90,
        focus="searchable standalone idea, clear retention arc, and strong replay value",
        label="YouTube Shorts",
    ),
    "linkedin": SectionSpec(
        key="linkedin",
        target_platform="linkedin",
        min_seconds=45,
        max_seconds=120,
        focus="executive relevance, business clarity, and practical B2B insight",
        label="LinkedIn",
    ),
    "highlights": SectionSpec(
        key="highlights",
        target_platform="highlights",
        min_seconds=180,
        max_seconds=360,
        focus="deeper narrative, strategic value, and a complete 3-6 minute segment",
        label="Highlights",
    ),
}


async def run_section_analysis(
    episode: Episode,
    context: EpisodeContext | None,
    whisperx_segments: list[WhisperxSegment],
    transcript_segments: list[TranscriptSegment],
    transcript_source_asset: Asset | None,
    request: AnalysisRequest,
    supporting_documents: list[Asset],
    *,
    show_profile: ShowProfile | None = None,
    episode_id: str = "",
    enabled_sections: list[str] | None = None,
) -> tuple[list[DraftClip], str]:
    graph = _build_section_graph()
    settings = get_settings()
    state = await graph.ainvoke(
        {
            "episode": episode,
            "context": context,
            "show_profile": show_profile,
            "whisperx_segments": whisperx_segments,
            "transcript_segments": transcript_segments,
            "transcript_source_asset": transcript_source_asset,
            "request": request,
            "supporting_documents": supporting_documents,
            "section_results": [],
            "episode_id": episode_id,
            "enabled_sections": enabled_sections or [],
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


def _section_progress(key: str, enabled_sections: list[str], phase: str) -> int:
    """Map a section + phase to a progress percentage in the 20–80 band."""
    total = max(1, len(enabled_sections))
    idx = enabled_sections.index(key) if key in enabled_sections else 0
    # Each section occupies an equal slice of the 20–78 band.
    # 'start' fires at the beginning of that slice; 'done' fires at the end.
    band_start, band_end = 20, 78
    slice_size = (band_end - band_start) / total
    if phase == "start":
        return round(band_start + idx * slice_size)
    return round(band_start + (idx + 1) * slice_size)


async def _section_specialist(state: SectionGraphState) -> dict[str, Any]:
    job = state["section_job"]
    episode_id: str = state.get("episode_id", "")
    enabled_sections: list[str] = state.get("enabled_sections", [])
    source = (
        "llm_file_inputs"
        if state["request"].ai_provider in RESPONSES_FILE_INPUT_PROVIDERS
        else "llm_transcript"
    )

    # Guard: if only WhisperX segments are available and they are shorter than
    # the section's minimum clip duration, skip the LLM entirely and surface a
    # clear warning so the UI can inform the user.
    whisperx_segs = state.get("whisperx_segments") or []
    transcript_segs = state.get("transcript_segments") or []
    if whisperx_segs and not transcript_segs:
        whisperx_duration = (
            whisperx_segs[-1].end_seconds - whisperx_segs[0].start_seconds
            if len(whisperx_segs) >= 2
            else 0.0
        )
        if whisperx_duration < job.spec.min_seconds:
            msg = (
                f"{job.spec.label} requires clips of at least {job.spec.min_seconds}s, "
                f"but the WhisperX transcript only covers {round(whisperx_duration)}s. "
                f"Re-run transcription on the full audio to enable this section."
            )
            logger.warning(
                "Skipping section — WhisperX transcript too short episode_id={} section={} "
                "whisperx_duration={}s min_seconds={}",
                state["episode"].id,
                job.spec.key,
                round(whisperx_duration),
                job.spec.min_seconds,
            )
            if episode_id:
                await publish_analysis_event(
                    episode_id,
                    "analysis.section_skipped",
                    msg,
                    level="warning",
                    progress=_section_progress(job.spec.key, enabled_sections, "done"),
                    data={
                        "section": job.spec.key,
                        "section_label": job.spec.label,
                        "clip_count": 0,
                        "skip_reason": "whisperx_too_short",
                        "whisperx_duration": round(whisperx_duration),
                        "min_seconds": job.spec.min_seconds,
                    },
                )
            return {
                "section_results": [
                    SectionResult(key=job.spec.key, drafts=[], source=source, error=msg)
                ]
            }

    if episode_id:
        await publish_analysis_event(
            episode_id,
            "analysis.section_started",
            f"Running {job.spec.label} specialist",
            progress=_section_progress(job.spec.key, enabled_sections, "start"),
            data={"section": job.spec.key, "section_label": job.spec.label},
        )

    try:
        drafts = await _call_section_llm(state, job)
    except Exception as exc:
        logger.exception(
            "Section LLM failed episode_id={} section={} error={}",
            state["episode"].id,
            job.spec.key,
            exc,
        )
        if episode_id:
            await publish_analysis_event(
                episode_id,
                "analysis.section_failed",
                f"{job.spec.label} failed: {exc}",
                level="warning",
                progress=_section_progress(job.spec.key, enabled_sections, "done"),
                data={"section": job.spec.key, "section_label": job.spec.label},
            )
        return {
            "section_results": [
                SectionResult(key=job.spec.key, drafts=[], source=source, error=str(exc))
            ]
        }

    if not drafts:
        segments = state.get("whisperx_segments") or state.get("transcript_segments") or []
        logger.warning(
            "Section returned no usable clips episode_id={} section={} transcript_segments={}",
            state["episode"].id,
            job.spec.key,
            len(segments),
        )
        if episode_id:
            await publish_analysis_event(
                episode_id,
                "analysis.section_done",
                f"{job.spec.label} — no usable clips found",
                level="warning",
                progress=_section_progress(job.spec.key, enabled_sections, "done"),
                data={"section": job.spec.key, "section_label": job.spec.label, "clip_count": 0},
            )
        return {
            "section_results": [
                SectionResult(
                    key=job.spec.key,
                    drafts=[],
                    source=source,
                    error=f"{job.spec.label} returned no usable clips",
                )
            ]
        }

    if episode_id:
        await publish_analysis_event(
            episode_id,
            "analysis.section_done",
            f"{job.spec.label} — {len(drafts)} clip{'s' if len(drafts) != 1 else ''} selected",
            progress=_section_progress(job.spec.key, enabled_sections, "done"),
            data={"section": job.spec.key, "section_label": job.spec.label, "clip_count": len(drafts)},
        )

    return {
        "section_results": [
            SectionResult(key=job.spec.key, drafts=drafts, source=source)
        ]
    }


async def _call_section_llm(
    state: SectionGraphState,
    job: SectionJob,
) -> list[DraftClip]:
    settings = get_settings()
    payload = _section_payload(state, job)
    provider = state["request"].ai_provider
    use_file_inputs = provider in RESPONSES_FILE_INPUT_PROVIDERS
    file_inputs = _section_file_inputs(state, provider=provider) if use_file_inputs else []
    active_segments = state.get("whisperx_segments") or state.get("transcript_segments") or []
    system_text = section_system_prompt(
        section_label=job.spec.label,
        focus=job.spec.focus,
        uses_file_inputs=use_file_inputs,
        has_segments=bool(active_segments),
    )
    user_text = section_user_prompt(
        payload,
        file_manifest=llm_file_manifest(file_inputs) if use_file_inputs else None,
    )
    trace_metadata = {
        "episode_id": state["episode"].id,
        "episode_title": state["episode"].title,
        "operation": "section_analysis_llm",
        "section": job.spec.key,
        "section_label": job.spec.label,
        "provider": state["request"].ai_provider,
        "prompt_version": SECTION_PROMPT_VERSION,
        "target_count": job.target_count,
        "transcript_segment_count": len(active_segments),
        "input_file_count": len(file_inputs),
        "capture_llm_io": settings.langfuse_capture_llm_io,
    }

    result = await _invoke_section_llm(
        settings=settings,
        provider=provider,
        use_file_inputs=use_file_inputs,
        system_text=system_text,
        user_text=user_text,
        payload=payload,
        file_inputs=file_inputs,
        metadata=trace_metadata,
        text_format=section_response_text_format(
            job.spec.target_platform,
            max_clips=job.target_count,
        ),
    )
    parsed = _load_json_response(result.content)
    drafts, had_duration_violations, rejected_clips = _section_drafts_from_response(parsed, job, active_segments)
    if len(drafts) < job.target_count:
        missing_count = job.target_count - len(drafts)
        logger.warning(
            "Section LLM returned fewer usable clips than requested episode_id={} section={} requested={} valid={} retry_missing={} duration_violations={} rejected_count={}",
            state["episode"].id,
            job.spec.key,
            job.target_count,
            len(drafts),
            missing_count,
            had_duration_violations,
            len(rejected_clips),
        )
        rejection_hint = _build_rejection_hint(rejected_clips, job)
        retry_user_text = section_user_prompt(
            payload,
            file_manifest=llm_file_manifest(file_inputs) if use_file_inputs else None,
            required_clip_count=missing_count,
            accepted_windows=_draft_windows(drafts),
            rejection_hint=rejection_hint,
        )
        retry_result = await _invoke_section_llm(
            settings=settings,
            provider=provider,
            use_file_inputs=use_file_inputs,
            system_text=system_text,
            user_text=retry_user_text,
            payload=payload,
            file_inputs=file_inputs,
            metadata={
                **trace_metadata,
                "retry_attempt": 1,
                "accepted_output_count": len(drafts),
                "missing_output_count": missing_count,
                "had_duration_violations": had_duration_violations,
                "rejected_clip_count": len(rejected_clips),
            },
            text_format=section_response_text_format(
                job.spec.target_platform,
                max_clips=missing_count,
            ),
        )
        retry_parsed = _load_json_response(retry_result.content)
        retry_drafts, _, _ = _section_drafts_from_response(retry_parsed, job, active_segments)
        drafts = _merge_section_drafts(drafts, retry_drafts, job.target_count)
    logger.info(
        "Section LLM response parsed episode_id={} section={} requested_output_count={} valid_output_count={}",
        state["episode"].id,
        job.spec.key,
        job.target_count,
        len(drafts),
    )
    return drafts[: job.target_count]


async def _invoke_section_llm(
    *,
    settings: Any,
    provider: str,
    use_file_inputs: bool,
    system_text: str,
    user_text: str,
    payload: dict[str, Any],
    file_inputs: list[LLMFileInput],
    metadata: dict[str, Any],
    text_format: dict[str, Any] | None = None,
) -> LLMCallResult:
    logger.info(
        "Calling section LLM episode_id={} section={} transcript_segments={}",
        metadata["episode_id"],
        metadata["section"],
        metadata["transcript_segment_count"],
    )
    if use_file_inputs:
        return await call_openai_responses_with_files(
            operation="section_analysis_llm",
            name="llm_section_analysis",
            settings=settings,
            provider=provider,
            system_text=system_text,
            user_text=user_text,
            payload=payload,
            file_inputs=file_inputs,
            metadata=metadata,
            temperature=LLM_TEMPERATURE,
            max_tokens=LLM_MAX_TOKENS,
            prompt_version=f"{LLM_PROMPT_VERSION}:{SECTION_PROMPT_VERSION}",
            text_format=text_format,
        )
    messages = [
        {"role": "system", "content": system_text},
        {"role": "user", "content": user_text},
    ]
    if provider == "ollama":
        return await call_chat_completion(
            operation="section_analysis_llm",
            name="llm_section_analysis",
            provider=provider,
            settings=settings,
            messages=messages,
            payload=payload,
            metadata=metadata,
            temperature=LLM_TEMPERATURE,
            max_tokens=LLM_MAX_TOKENS,
            prompt_version=f"{LLM_PROMPT_VERSION}:{SECTION_PROMPT_VERSION}",
            response_format=text_format_to_response_format(text_format) if text_format else {"type": "json_object"},
        )
    return await call_langchain_chat(
        operation="section_analysis_llm",
        name="llm_section_analysis",
        provider=provider,
        settings=settings,
        messages=messages,
        payload=payload,
        metadata=metadata,
        temperature=LLM_TEMPERATURE,
        max_tokens=LLM_MAX_TOKENS,
        prompt_version=f"{LLM_PROMPT_VERSION}:{SECTION_PROMPT_VERSION}",
    )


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
    active_segments = state.get("whisperx_segments") or state.get("transcript_segments") or []
    has_transcript_file = state.get("transcript_source_asset") is not None
    transcript_source = "whisperx" if state.get("whisperx_segments") else (
        "transcript_file" if has_transcript_file else "transcript_segments"
    )
    return {
        "section": {
            "key": job.spec.key,
            "label": job.spec.label,
            "target_platform": job.spec.target_platform,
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
        "show_profile": _show_profile_payload(state.get("show_profile")),
        "request": state["request"].model_dump(),
        "transcript": {
            "source": transcript_source,
            "segment_count": len(active_segments),
            "duration_seconds": (
                round(active_segments[-1].end_seconds, 3) if active_segments else 0
            ),
            "segments": _transcript_payloads(active_segments) if active_segments else [],
            "has_transcript_file": has_transcript_file,
        },
        "supporting_documents": _supporting_document_payloads(state["supporting_documents"]),
    }


def _section_file_inputs(state: SectionGraphState, *, provider: str) -> list[LLMFileInput]:
    active_segments = state.get("whisperx_segments") or state.get("transcript_segments") or []
    transcript_source_asset: Asset | None = state.get("transcript_source_asset")
    files: list[LLMFileInput] = []

    if active_segments:
        # Segments available (WhisperX or parsed transcript) — send as structured JSON/PDF
        transcript_payload = {
            "source": "whisperx" if state.get("whisperx_segments") else "transcript_segments",
            "segment_count": len(active_segments),
            "duration_seconds": round(active_segments[-1].end_seconds, 3),
            "segments": _transcript_file_payloads(active_segments),
        }
        transcript_text = json.dumps(transcript_payload, ensure_ascii=True, indent=2)
        description = "Exact transcript timeline with segment indexes, start/end seconds, and text."
        if provider == "azure_openai":
            files.append(azure_text_file_input(
                filename="transcript.pdf",
                text=transcript_text,
                description=description,
            ))
        else:
            files.append(openai_text_file_input(
                filename="transcript.json",
                text=transcript_text,
                content_type="application/json",
                description=description,
            ))

    if transcript_source_asset is not None:
        # Always attach the raw transcript file when available, regardless of segments
        transcript_file_input = (
            azure_document_file_input(
                transcript_source_asset,
                description="Original uploaded transcript file. Use for full text context.",
            )
            if provider == "azure_openai"
            else openai_document_file_input(
                transcript_source_asset,
                description="Original uploaded transcript file. Use for full text context.",
            )
        )
        if transcript_file_input is not None:
            files.append(transcript_file_input)

    for document in state["supporting_documents"]:
        file_input = _supporting_document_file_input(document, provider=provider)
        if file_input is not None:
            files.append(file_input)
    return files


def _supporting_document_file_input(document: Asset, *, provider: str) -> LLMFileInput | None:
    description = (
        f"Supporting document ({document.asset_type}) for guest/interviewer context, "
        "questions, scripts, plans, or brand background."
    )
    file_input = (
        azure_document_file_input(document, description=description)
        if provider == "azure_openai"
        else openai_document_file_input(document, description=description)
    )
    if file_input is None:
        logger.warning(
            "Skipping unsupported document for OpenAI file input asset_id={} filename={}",
            document.id,
            document.filename,
        )
    return file_input


def _context_payload(context: EpisodeContext | None) -> dict[str, Any]:
    if context is None:
        return {}
    return {
        "host_name": context.host_name,
        "guest_name": context.guest_name,
        "guest_role": context.guest_role,
        "guest_company": context.guest_company,
        "icp": context.icp,
        "hot_topic": context.hot_topic,
        "episode_plan": context.episode_plan,
    }


def _show_profile_payload(profile: ShowProfile | None) -> dict[str, Any]:
    if profile is None:
        return {}
    return {
        "show_name": profile.show_name,
        "show_tagline": profile.show_tagline,
        "show_mission": profile.show_mission,
        "persistent_icp": profile.persistent_icp,
        "brand_voice": profile.brand_voice,
        "content_goals": profile.content_goals,
        "content_avoid": profile.content_avoid,
    }


def _transcript_payloads(segments: list[TranscriptSegment | WhisperxSegment]) -> list[dict[str, Any]]:
    result = []
    for index, segment in enumerate(segments, start=1):
        entry: dict[str, Any] = {
            "index": index,
            "start_seconds": round(segment.start_seconds, 3),
            "end_seconds": round(segment.end_seconds, 3),
            "text": _clip_text(segment.text, TRANSCRIPT_SEGMENT_TEXT_LIMIT),
        }
        if segment.speaker:
            entry["speaker"] = segment.speaker
        result.append(entry)
    return result


def _transcript_file_payloads(segments: list[TranscriptSegment | WhisperxSegment]) -> list[dict[str, Any]]:
    result = []
    for index, segment in enumerate(segments, start=1):
        entry: dict[str, Any] = {
            "index": index,
            "start_seconds": round(segment.start_seconds, 3),
            "end_seconds": round(segment.end_seconds, 3),
            "text": segment.text,
        }
        if segment.speaker:
            entry["speaker"] = segment.speaker
        result.append(entry)
    return result


@dataclass(frozen=True)
class _RejectedClip:
    start_seconds: float
    end_seconds: float
    duration: float
    reason: str


def _build_rejection_hint(rejected_clips: list[_RejectedClip], job: SectionJob) -> str | None:
    if not rejected_clips:
        return None
    lines = [
        f"The following clips from your previous response were rejected because their duration "
        f"was outside the required {job.spec.min_seconds}–{job.spec.max_seconds} second range:"
    ]
    for clip in rejected_clips[:5]:
        lines.append(
            f"  - {clip.start_seconds}s–{clip.end_seconds}s ({clip.duration}s): {clip.reason}"
        )
    lines.append(
        f"Each clip MUST be {job.spec.min_seconds}–{job.spec.max_seconds} seconds. "
        f"Expand start/end boundaries in the transcript to meet the minimum, "
        f"or trim to stay within the maximum."
    )
    return " ".join(lines) if len(lines) == 1 else "\n".join(lines)


def _section_drafts_from_response(
    payload: dict[str, Any],
    job: SectionJob,
    segments: list[TranscriptSegment],
) -> tuple[list[DraftClip], bool, list[_RejectedClip]]:
    """Returns (drafts, had_duration_violations, rejected_clips)."""
    raw_clips = payload.get("clips")
    if not isinstance(raw_clips, list):
        raise ValueError("LLM response missing clips list")

    drafts: list[DraftClip] = []
    had_duration_violations = False
    rejected: list[_RejectedClip] = []
    for raw in raw_clips:
        if not isinstance(raw, dict):
            continue

        # Parse optional multi-segment array
        parsed_segments: list[dict] | None = None
        raw_segs = raw.get("segments")
        logger.debug(
            "Clip raw segments section={} raw_segs={}",
            job.spec.key,
            raw_segs,
        )
        if isinstance(raw_segs, list) and len(raw_segs) >= 2:
            valid_segs = []
            for seg in raw_segs:
                if not isinstance(seg, dict):
                    continue
                s = _optional_float(seg.get("start_seconds"))
                e = _optional_float(seg.get("end_seconds"))
                if s is not None and e is not None and e > s:
                    valid_segs.append({"start": s, "end": e})
            if len(valid_segs) >= 2:
                parsed_segments = sorted(valid_segs, key=lambda x: x["start"])
                logger.info(
                    "Multi-segment clip parsed section={} segment_count={} segments={}",
                    job.spec.key,
                    len(parsed_segments),
                    parsed_segments,
                )

        start_raw = _optional_float(raw.get("start_seconds"))
        end_raw = _optional_float(raw.get("end_seconds"))

        # Derive span from segments when available
        if parsed_segments:
            start_raw = parsed_segments[0]["start"]
            end_raw = parsed_segments[-1]["end"]
        elif start_raw is None or end_raw is None:
            continue

        # Duration: sum of stitched segments, or simple span
        if parsed_segments:
            duration = sum(s["end"] - s["start"] for s in parsed_segments)
            suffix = " (stitched)"
        else:
            duration = end_raw - start_raw  # type: ignore[operator]
            suffix = ""

        if duration < job.spec.min_seconds or duration > job.spec.max_seconds:
            had_duration_violations = True
            reason = (
                f"too short ({round(duration, 1)}s{suffix} < {job.spec.min_seconds}s minimum)"
                if duration < job.spec.min_seconds
                else f"too long ({round(duration, 1)}s{suffix} > {job.spec.max_seconds}s maximum)"
            )
            rejected.append(_RejectedClip(
                start_seconds=start_raw,
                end_seconds=end_raw,
                duration=round(duration, 1),
                reason=reason,
            ))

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
            target_platform=job.spec.target_platform,
            start_seconds=round(start, 3),
            end_seconds=round(end, 3),
            segments=parsed_segments,
            excerpt=transcript_excerpt,
            reasoning=_clip_text(str(raw.get("reasoning") or "Selected by the section specialist."), 700),
            metadata_by_platform=metadata,
        )
        if not _is_duplicate_window(drafts, draft.start_seconds, draft.end_seconds, draft.segments):
            drafts.append(draft)
        if len(drafts) >= job.target_count:
            break
    return drafts, had_duration_violations, rejected


def _merge_section_drafts(
    accepted: list[DraftClip],
    candidates: list[DraftClip],
    target_count: int,
) -> list[DraftClip]:
    merged = list(accepted)
    for candidate in candidates:
        if not _is_duplicate_window(merged, candidate.start_seconds, candidate.end_seconds, candidate.segments):
            merged.append(candidate)
        if len(merged) >= target_count:
            break
    return merged


def _draft_windows(drafts: list[DraftClip]) -> list[dict[str, float]]:
    return [
        {
            "start_seconds": draft.start_seconds,
            "end_seconds": draft.end_seconds,
        }
        for draft in drafts
    ]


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
    lower_limit = max(1.0, job.spec.min_seconds - SECTION_DURATION_BOUNDARY_TOLERANCE_SECONDS)
    upper_limit = job.spec.max_seconds + SECTION_DURATION_BOUNDARY_TOLERANCE_SECONDS
    if lower_limit <= duration <= upper_limit:
        return start, end
    logger.warning(
        "Skipping section clip outside duration constraints section={} duration={} min={} max={}",
        job.spec.key,
        round(duration, 3),
        job.spec.min_seconds,
        job.spec.max_seconds,
    )
    return None


def _transcript_excerpt_for_window(
    segments: list[TranscriptSegment], start_seconds: float, end_seconds: float
) -> str:
    texts = [
        segment.text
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
    caption = _clip_text(str(raw.get("caption") or ""), 1200)
    if not title or not caption:
        return {}
    return {
        job.spec.target_platform: PlatformMetadataDraft(
            title=title,
            caption=caption,
            hashtags=_normalize_hashtags(raw.get("hashtags")),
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


def _list_of_strings(value: object, limit: int) -> list[str]:
    if not isinstance(value, list):
        return []
    return [_clip_text(str(item), 160) for item in value[:limit] if str(item).strip()]
