from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Iterable

import httpx
from loguru import logger

from app.core.config import Settings, get_settings
from app.models import Asset, Episode, EpisodeContext, TranscriptSegment
from app.services.ai_clients import chat_model_name, make_chat_client, resolve_provider
from app.services.llm_files import (
    LLMFileInput,
    azure_document_file_input,
    azure_responses_file_inputs,
    llm_file_manifest,
    openai_document_file_input,
    openai_responses_file_part,
)
from app.services.observability import llm_observation, safe_update


TITLE_PROMPT_VERSION = "episode-title-json-v1"
SECTION_PROMPT_VERSION = "section-specialist-json-v1"
RESPONSES_FILE_INPUT_PROVIDERS = {"azure_openai", "openai"}


@dataclass(frozen=True)
class LLMCallResult:
    content: str
    raw_response: Any
    finish_reason: str | None
    usage_details: dict[str, int] | None
    model: str
    provider: str


async def call_chat_completion(
    *,
    operation: str,
    messages: list[dict[str, str]],
    payload: dict[str, Any],
    provider: str | None = None,
    settings: Settings | None = None,
    name: str | None = None,
    metadata: dict[str, Any] | None = None,
    temperature: float = 0.2,
    max_tokens: int = 1200,
    response_format: dict[str, Any] | None = None,
    prompt_version: str | None = None,
) -> LLMCallResult:
    settings = settings or get_settings()
    selected_provider = resolve_provider(settings, provider)
    client = make_chat_client(settings, selected_provider)
    model = chat_model_name(settings, selected_provider)
    model_parameters = llm_model_parameters(
        temperature=temperature,
        max_tokens=max_tokens,
        response_format=response_format,
        prompt_version=prompt_version,
    )
    trace_metadata = llm_trace_metadata(
        settings,
        operation=operation,
        provider=selected_provider,
        prompt_version=prompt_version,
        extra=metadata,
    )

    with llm_observation(
        name or f"llm_{operation}",
        input=langfuse_llm_input(settings, messages, payload),
        metadata=trace_metadata,
        model=model,
        model_parameters=model_parameters,
        version=prompt_version,
    ) as span:
        logger.info(
            "Calling LLM operation={} provider={} model={}",
            operation,
            selected_provider,
            model,
        )
        kwargs: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if response_format is not None:
            kwargs["response_format"] = response_format
        if selected_provider == "ollama":
            kwargs["extra_body"] = {"think": False}

        completion = await client.chat.completions.create(**kwargs)
        content = openai_completion_content(completion)
        if selected_provider == "ollama":
            content = strip_thinking_tokens(content)
        finish_reason = openai_finish_reason(completion)
        usage_details = llm_usage_details(completion)
        safe_update(
            span,
            output=langfuse_llm_raw_output(settings, content, finish_reason),
            metadata={
                **trace_metadata,
                **completion_metadata(completion),
                "raw_response_length": len(content),
                "raw_response_sha256": sha256_text(content),
            },
            usage_details=usage_details,
        )
        return LLMCallResult(
            content=content,
            raw_response=completion,
            finish_reason=finish_reason,
            usage_details=usage_details,
            model=model,
            provider=selected_provider,
        )


async def call_langchain_chat(
    *,
    operation: str,
    messages: list[dict[str, str]],
    payload: dict[str, Any],
    provider: str | None = None,
    settings: Settings | None = None,
    name: str | None = None,
    metadata: dict[str, Any] | None = None,
    temperature: float = 0.2,
    max_tokens: int = 1200,
    prompt_version: str | None = None,
) -> LLMCallResult:
    settings = settings or get_settings()
    selected_provider = resolve_provider(settings, provider)
    model_name = chat_model_name(settings, selected_provider)
    model = make_langchain_chat_model(
        settings,
        selected_provider,
        temperature=temperature,
        max_tokens=max_tokens,
    )
    model_parameters = llm_model_parameters(
        temperature=temperature,
        max_tokens=max_tokens,
        prompt_version=prompt_version,
    )
    trace_metadata = llm_trace_metadata(
        settings,
        operation=operation,
        provider=selected_provider,
        prompt_version=prompt_version,
        extra=metadata,
    )

    with llm_observation(
        name or f"llm_{operation}",
        input=langfuse_llm_input(settings, messages, payload),
        metadata=trace_metadata,
        model=model_name,
        model_parameters=model_parameters,
        version=prompt_version,
    ) as span:
        logger.info(
            "Calling LangChain LLM operation={} provider={} model={}",
            operation,
            selected_provider,
            model_name,
        )
        response = await model.ainvoke(langchain_messages(messages))
        content = message_content(getattr(response, "content", ""))
        finish_reason = response_finish_reason(response)
        usage_details = langchain_usage_details(response)
        safe_update(
            span,
            output=langfuse_llm_raw_output(settings, content, finish_reason),
            metadata={
                **trace_metadata,
                "raw_response_length": len(content),
                "raw_response_sha256": sha256_text(content),
            },
            usage_details=usage_details,
        )
        return LLMCallResult(
            content=content,
            raw_response=response,
            finish_reason=finish_reason,
            usage_details=usage_details,
            model=model_name,
            provider=selected_provider,
        )


async def call_openai_responses_with_files(
    *,
    operation: str,
    system_text: str,
    user_text: str,
    payload: dict[str, Any],
    file_inputs: list[LLMFileInput],
    provider: str = "openai",
    settings: Settings | None = None,
    name: str | None = None,
    metadata: dict[str, Any] | None = None,
    temperature: float = 0.2,
    max_tokens: int = 1200,
    prompt_version: str | None = None,
    text_format: dict[str, Any] | None = None,
) -> LLMCallResult:
    settings = settings or get_settings()
    selected_provider = resolve_provider(settings, provider)
    if selected_provider not in RESPONSES_FILE_INPUT_PROVIDERS:
        raise RuntimeError(f"{selected_provider} does not support Responses file input calls")

    model = chat_model_name(settings, selected_provider)
    request_url = responses_endpoint_url(settings, selected_provider)
    headers = responses_headers(settings, selected_provider)
    request_file_inputs = (
        azure_responses_file_inputs(file_inputs)
        if selected_provider == "azure_openai"
        else file_inputs
    )
    model_parameters = llm_model_parameters(
        temperature=temperature,
        max_tokens=max_tokens,
        text_format=text_format,
        prompt_version=prompt_version,
    )
    file_manifest = llm_file_manifest(request_file_inputs)
    trace_metadata = llm_trace_metadata(
        settings,
        operation=operation,
        provider=selected_provider,
        prompt_version=prompt_version,
        extra={
            **(metadata or {}),
            "input_file_count": len(request_file_inputs),
            "input_file_bytes": sum(file_input.byte_length for file_input in request_file_inputs),
        },
    )
    request_body = {
        "model": model,
        "instructions": system_text,
        "input": [
            {
                "role": "user",
                "content": [
                    *[openai_responses_file_part(file_input) for file_input in request_file_inputs],
                    {"type": "input_text", "text": user_text},
                ],
            }
        ],
        "temperature": temperature,
        "max_output_tokens": max_tokens,
    }
    if text_format is not None:
        request_body["text"] = {"format": text_format}

    with llm_observation(
        name or f"llm_{operation}",
        input=langfuse_responses_file_input(
            settings,
            system_text=system_text,
            user_text=user_text,
            payload=payload,
            file_manifest=file_manifest,
        ),
        metadata=trace_metadata,
        model=model,
        model_parameters=model_parameters,
        version=prompt_version,
    ) as span:
        logger.info(
            "Calling Responses operation={} provider={} model={} input_files={}",
            operation,
            selected_provider,
            model,
            len(request_file_inputs),
        )
        timeout = getattr(settings, "openai_responses_timeout_seconds", 180)
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(
                request_url,
                headers=headers,
                json=request_body,
            )
        if response.status_code >= 400:
            logger.error(
                "Responses API error status={} body={}",
                response.status_code,
                response.text[:2000],
            )
            safe_update(
                span,
                metadata={
                    **trace_metadata,
                    "http_status_code": response.status_code,
                    "error_body": response.text[:2000],
                },
            )
            response.raise_for_status()

        raw_response = response.json()
        content = openai_responses_output_text(raw_response)
        finish_reason = openai_responses_finish_reason(raw_response)
        usage_details = openai_responses_usage_details(raw_response)
        safe_update(
            span,
            output=langfuse_llm_raw_output(settings, content, finish_reason),
            metadata={
                **trace_metadata,
                **openai_responses_metadata(raw_response),
                "raw_response_length": len(content),
                "raw_response_sha256": sha256_text(content),
            },
            usage_details=usage_details,
        )
        return LLMCallResult(
            content=content,
            raw_response=raw_response,
            finish_reason=finish_reason,
            usage_details=usage_details,
            model=model,
            provider=selected_provider,
        )


def responses_endpoint_url(settings: Settings, provider: str) -> str:
    if provider == "openai":
        if not settings.openai_api_key:
            raise RuntimeError("OPENAI_API_KEY is required for OpenAI Responses file input calls")
        return "https://api.openai.com/v1/responses"

    endpoint = str(getattr(settings, "resolved_azure_openai_endpoint", "") or "").rstrip("/")
    if not endpoint or not getattr(settings, "resolved_azure_openai_api_key", None):
        raise RuntimeError(
            "AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_API_KEY are required for Azure OpenAI "
            "Responses file input calls"
        )
    if endpoint.endswith("/openai/v1/responses"):
        return endpoint
    if endpoint.endswith("/openai/v1"):
        return f"{endpoint}/responses"
    if endpoint.endswith("/openai"):
        return f"{endpoint}/v1/responses"
    return f"{endpoint}/openai/v1/responses"


def responses_headers(settings: Settings, provider: str) -> dict[str, str]:
    if provider == "openai":
        return {
            "Authorization": f"Bearer {settings.openai_api_key}",
            "Content-Type": "application/json",
        }
    return {
        "api-key": str(settings.resolved_azure_openai_api_key),
        "Content-Type": "application/json",
    }


def make_langchain_chat_model(
    settings: Settings,
    provider: str | None = None,
    *,
    temperature: float = 0.2,
    max_tokens: int = 1200,
) -> Any:
    selected_provider = resolve_provider(settings, provider)

    if selected_provider == "openai":
        if not settings.openai_api_key:
            raise RuntimeError("OPENAI_API_KEY is required for the OpenAI provider")
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            api_key=settings.openai_api_key,
            model=chat_model_name(settings, "openai"),
            temperature=temperature,
            max_tokens=max_tokens,
        )

    if not settings.resolved_azure_openai_endpoint or not settings.resolved_azure_openai_api_key:
        raise RuntimeError(
            "AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_API_KEY are required for Azure OpenAI"
        )
    if not settings.resolved_azure_openai_chat_deployment:
        raise RuntimeError("AZURE_OPENAI_CHAT_DEPLOYMENT is required for Azure OpenAI")

    from langchain_openai import AzureChatOpenAI

    return AzureChatOpenAI(
        azure_endpoint=settings.resolved_azure_openai_endpoint,
        api_key=settings.resolved_azure_openai_api_key,
        api_version=settings.resolved_azure_openai_api_version,
        azure_deployment=settings.resolved_azure_openai_chat_deployment,
        temperature=temperature,
        max_tokens=max_tokens,
    )


async def suggest_episode_title(
    episode: Episode,
    context: EpisodeContext | None,
    transcript_segments: Iterable[TranscriptSegment],
    provider: str,
    supporting_documents: Iterable[Asset] | None = None,
) -> str:
    fallback = heuristic_episode_title(episode, context)
    try:
        transcript = " ".join(segment.text for segment in transcript_segments)
        prompt_payload = title_prompt_payload(episode, context, transcript)
        messages = title_messages(prompt_payload)
        metadata = {
            "episode_id": episode.id,
            "episode_title": episode.title,
            "transcript_excerpt_chars": len(prompt_payload["transcript_excerpt"]),
        }
        result = await call_chat_completion(
            operation="episode_title_generation",
            name="llm_episode_title_generation",
            provider=provider,
            messages=messages,
            payload=prompt_payload,
            temperature=0.2,
            max_tokens=375,
            response_format={"type": "json_object"},
            prompt_version=TITLE_PROMPT_VERSION,
            metadata=metadata,
        )
        parsed = json.loads(result.content or "{}")
        title = clean_title(parsed.get("title"))
        if title:
            return title
    except Exception as exc:
        logger.warning(
            "LLM episode title suggestion failed episode_id={} error={}",
            episode.id,
            exc,
        )
    return fallback


def title_messages(prompt_payload: dict[str, Any]) -> list[dict[str, str]]:
    return [
        {
            "role": "system",
            "content": (
                "Create concise, professional podcast episode titles. "
                "Return valid JSON only with a title field."
            ),
        },
        {
            "role": "user",
            "content": (
                "Suggest one specific title under 90 characters from this context. "
                "Avoid clickbait and avoid generic words like Untitled.\n"
                f"{title_prompt_context(prompt_payload)}"
            ),
        },
    ]



def title_prompt_context(
    prompt_payload: dict[str, Any],
    *,
    file_manifest: list[dict[str, Any]] | None = None,
) -> str:
    episode = prompt_payload.get("episode") if isinstance(prompt_payload.get("episode"), dict) else {}
    context = prompt_payload.get("context") if isinstance(prompt_payload.get("context"), dict) else {}
    transcript_excerpt = str(prompt_payload.get("transcript_excerpt") or "")
    lines = [
        "Episode context:",
        f"- current title: {episode.get('current_title')}",
    ]
    for key, value in context.items():
        if value:
            lines.append(f"- {key}: {value}")
    if file_manifest is None:
        lines.append(f"- transcript excerpt: {transcript_excerpt}")
    else:
        lines.extend(
            [
                "Transcript source:",
                f"- attached transcript excerpt chars: {len(transcript_excerpt)}",
                *attached_file_prompt_lines(file_manifest),
            ]
        )
    return "\n".join(lines)



def title_prompt_payload(
    episode: Episode,
    context: EpisodeContext | None,
    transcript: str,
) -> dict[str, Any]:
    return {
        "episode": {
            "current_title": episode.title,
        },
        "context": context_summary(context),
        "transcript_excerpt": transcript[:1800],
    }


def section_system_prompt(
    *,
    section_label: str,
    focus: str,
    uses_file_inputs: bool = False,
    has_segments: bool = True,
) -> str:
    if uses_file_inputs:
        if has_segments:
            input_mode = (
                "Read the attached transcript file for exact segment timestamps and spoken text. "
                "An additional raw transcript file may also be attached for full-text context. "
                "Supporting documents may contain interviewer information, guest notes, podcast "
                "questions, scripts, episode plans, brand references, and other background context. "
            )
        else:
            input_mode = (
                "No timestamped segments are available. "
                "Read the attached raw transcript file for spoken text and use your best judgment "
                "to estimate start_seconds and end_seconds based on the transcript structure. "
                "Supporting documents may contain interviewer information, guest notes, podcast "
                "questions, scripts, episode plans, brand references, and other background context. "
            )
    else:
        input_mode = (
            "Review the provided transcript segments directly and independently choose the best "
            "moments. "
        )
    timestamp_rule = (
        "start_seconds and end_seconds are optional when no timestamped transcript is available — "
        "omit them or set to null rather than inventing values. "
        if not has_segments
        else (
            "Selected timestamps must stay inside the transcript and must be grounded in the "
            "transcript text. "
        )
    )
    return (
        "You are AURORA PRISM, a specialist B2B podcast editor. "
        f"You only select outputs for {section_label}. "
        f"Optimize for {focus}. "
        f"{input_mode}"
        "Use supporting documents only as background context, never as the source for clip "
        "timestamps. "
        f"{timestamp_rule}"
        "You may stitch non-contiguous moments into one clip using the segments array — "
        "cut filler or dead air between two strong sentence-complete moments when it improves the clip. "
        "Return valid JSON only."
    )


def section_user_prompt(
    payload: dict[str, Any],
    *,
    file_manifest: list[dict[str, Any]] | None = None,
    required_clip_count: int | None = None,
    accepted_windows: list[dict[str, float]] | None = None,
    rejection_hint: str | None = None,
) -> str:
    target_platform = payload["section"]["target_platform"]
    duration_min_seconds = payload["section"]["duration_min_seconds"]
    duration_max_seconds = payload["section"]["duration_max_seconds"]
    requested_count = required_clip_count or int(payload["section"]["target_count"])
    source_rule = (
        "- Read the attached transcript file for transcript.segments and exact timestamps.\n"
        "- Read attached supporting documents only for background context such as interviewer "
        "info, "
        "podcast questions, scripts, plans, guest notes, and brand references.\n"
        if file_manifest is not None
        else (
            "- Select directly from transcript.segments; do not rely on pre-selected candidate "
            "clips.\n"
        )
    )
    count_rule = (
        f"- Return exactly {requested_count} additional clips in clips.\n"
        "- Do not overlap the already accepted windows listed below or repeat accepted ideas.\n"
        if accepted_windows
        else "- Return exactly section.target_count clips whenever the transcript has enough valid "
        "distinct moments.\n"
    )
    rejection_block = (
        f"\nREJECTION FEEDBACK (fix these before retrying):\n{rejection_hint}\n"
        if rejection_hint
        else ""
    )
    return (
        "Choose the best outputs for this exact section.\n"
        "Rules:\n"
        "- Return JSON with clips and summary fields.\n"
        "- Each clip must include start_seconds, end_seconds, excerpt, reasoning, and "
        f"platform_metadata for {target_platform} with title, caption, and hashtags.\n"
        f"{source_rule}"
        f"{count_rule}"
        "- If fewer valid distinct moments exist, return every remaining valid clip and explain "
        "the shortage in summary.\n"
        "- Use start_seconds and end_seconds from the transcript timeline.\n"
        f"- Each clip MUST be between {duration_min_seconds} and {duration_max_seconds} seconds "
        f"long. Clips shorter than {duration_min_seconds}s or longer than {duration_max_seconds}s "
        f"will be rejected. Expand the window to include more context if needed.\n"
        "- MULTI-SEGMENT: Actively look for clips that can be improved by cutting out filler, "
        "tangents, or dead air between two strong moments. When you find such a clip, populate "
        "the 'segments' array with {\"start_seconds\": N, \"end_seconds\": N} objects — one per part. "
        "Each segment MUST start and end at a complete sentence boundary, never mid-sentence. "
        f"The SUM of all segment durations must fall within {duration_min_seconds}–"
        f"{duration_max_seconds}s. Set top-level start_seconds/end_seconds to the overall span "
        "(min start, max end of all segments). "
        "For a clip with no cuts needed, set 'segments' to null.\n"
        "- Include platform_metadata only for section.target_platform.\n"
        "- Avoid unsupported claims and do not invent transcript facts.\n"
        f"{rejection_block}"
        f"{section_prompt_context(payload, file_manifest=file_manifest)}"
        f"{accepted_windows_prompt(accepted_windows) if accepted_windows else ''}"
        f"{direct_transcript_prompt(payload) if file_manifest is None else ''}"
    )


def section_prompt_context(
    payload: dict[str, Any],
    *,
    file_manifest: list[dict[str, Any]] | None,
) -> str:
    section = payload.get("section") if isinstance(payload.get("section"), dict) else {}
    episode = payload.get("episode") if isinstance(payload.get("episode"), dict) else {}
    context = payload.get("context") if isinstance(payload.get("context"), dict) else {}
    show_profile = payload.get("show_profile") if isinstance(payload.get("show_profile"), dict) else {}
    request = payload.get("request") if isinstance(payload.get("request"), dict) else {}
    transcript = payload.get("transcript") if isinstance(payload.get("transcript"), dict) else {}
    custom_instructions = str(request.get("custom_instructions") or "").strip()
    lines = [
        "Section context:",
        f"- section key: {section.get('key')}",
        f"- section label: {section.get('label')}",
        f"- target platform: {section.get('target_platform')}",
        f"- target clip count: {section.get('target_count')}",
        (
            "- duration range: "
            f"{section.get('duration_min_seconds')} to {section.get('duration_max_seconds')} seconds"
        ),
        f"- focus: {section.get('focus')}",
    ]
    if episode.get("title"):
        lines.append(f"- episode title: {episode.get('title')}")
    # Show / brand identity — global context for all clips
    if show_profile.get("show_name"):
        lines.append(f"- podcast / show name: {show_profile['show_name']}")
    if show_profile.get("show_tagline"):
        lines.append(f"- show tagline: {show_profile['show_tagline']}")
    if show_profile.get("show_mission"):
        lines.append(f"- show mission: {show_profile['show_mission']}")
    if show_profile.get("brand_voice"):
        lines.append(f"- brand voice / tone: {show_profile['brand_voice']}")
    if show_profile.get("content_goals"):
        lines.append(f"- content goals: {show_profile['content_goals']}")
    if show_profile.get("content_avoid"):
        lines.append(f"- content to avoid: {show_profile['content_avoid']}")
    # Episode-level context
    if context.get("host_name"):
        lines.append(f"- host name: {context['host_name']}")
    if context.get("guest_name"):
        lines.append(f"- guest name: {context['guest_name']}")
    if context.get("guest_role"):
        lines.append(f"- guest role / title: {context['guest_role']}")
    if context.get("guest_company"):
        lines.append(f"- guest company / organisation: {context['guest_company']}")
    if context.get("hot_topic"):
        lines.append(f"- episode hot topic / main angle: {context['hot_topic']}")
    # Audience: episode ICP takes priority; fall back to show's persistent ICP
    episode_icp = context.get("icp") or show_profile.get("persistent_icp")
    if episode_icp:
        lines.append(
            f"- ideal audience (ICP): {episode_icp} — "
            "select clips and write captions/hashtags that will resonate with this audience"
        )
    if context.get("episode_plan"):
        lines.append(
            f"- editorial notes / what to find or avoid: {context['episode_plan']}"
        )
    if custom_instructions:
        lines.append(f"- custom instructions: {custom_instructions}")
    if file_manifest is not None:
        segment_count = transcript.get("segment_count") or 0
        transcript_source = transcript.get("source", "unknown")
        has_transcript_file = transcript.get("has_transcript_file", False)
        if segment_count:
            lines.extend([
                "Transcript source:",
                f"- source type: {transcript_source}",
                f"- attached transcript segments: {segment_count}",
                f"- attached transcript duration seconds: {transcript.get('duration_seconds')}",
            ])
        else:
            lines.extend([
                "Transcript source:",
                f"- no timestamped segments available (source: {transcript_source})",
                "- timestamps are optional; use transcript file text for content selection",
            ])
        if has_transcript_file:
            lines.append("- raw transcript file attached (see attached files)")
        lines.extend(attached_file_prompt_lines(file_manifest))
    return "\n".join(lines) + "\n"


def attached_file_prompt_lines(file_manifest: list[dict[str, Any]]) -> list[str]:
    lines = ["Attached files:"]
    for file_info in file_manifest:
        lines.append(
            "- {filename} ({content_type}); {description}".format(
                filename=file_info.get("filename"),
                content_type=file_info.get("content_type"),
                description=file_info.get("description"),
            )
        )
    return lines


def accepted_windows_prompt(accepted_windows: list[dict[str, float]] | None) -> str:
    if not accepted_windows:
        return ""
    lines = ["Already accepted windows to avoid:"]
    for window in accepted_windows:
        lines.append(
            "- start_seconds={start_seconds}, end_seconds={end_seconds}".format(
                start_seconds=window.get("start_seconds"),
                end_seconds=window.get("end_seconds"),
            )
        )
    return "\n".join(lines) + "\n"


def direct_transcript_prompt(payload: dict[str, Any]) -> str:
    transcript = payload.get("transcript") if isinstance(payload.get("transcript"), dict) else {}
    raw_segments = transcript.get("segments")
    segments = raw_segments if isinstance(raw_segments, list) else []
    if not segments:
        return ""
    lines = [
        "Transcript segments:",
        f"- segment count: {transcript.get('segment_count', len(segments))}",
        f"- duration seconds: {transcript.get('duration_seconds')}",
    ]
    for segment in segments:
        if not isinstance(segment, dict):
            continue
        lines.append(
            "{index}. [{start_seconds}-{end_seconds}] {text}".format(
                index=segment.get("index"),
                start_seconds=segment.get("start_seconds"),
                end_seconds=segment.get("end_seconds"),
                text=segment.get("text"),
            )
        )
    return "\n".join(lines) + "\n"


def text_format_to_response_format(text_format: dict[str, Any]) -> dict[str, Any]:
    """Convert a Responses-API text_format dict into an OpenAI chat response_format dict.

    Responses API shape:  {"type": "json_schema", "name": "...", "strict": True, "schema": {...}}
    Chat API shape:       {"type": "json_schema", "json_schema": {"name": "...", "strict": True, "schema": {...}}}
    """
    if text_format.get("type") != "json_schema":
        return {"type": "json_object"}
    return {
        "type": "json_schema",
        "json_schema": {
            "name": text_format.get("name", "response"),
            "strict": text_format.get("strict", True),
            "schema": text_format.get("schema", {}),
        },
    }


def section_response_text_format(
    target_platform: str,
    *,
    max_clips: int | None = None,
) -> dict[str, Any]:
    clips_schema: dict[str, Any] = {
        "type": "array",
        "items": {
            "type": "object",
            "properties": {
                "start_seconds": {"type": "number"},
                "end_seconds": {"type": "number"},
                "segments": {
                    "anyOf": [
                        {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "start_seconds": {"type": "number"},
                                    "end_seconds": {"type": "number"},
                                },
                                "required": ["start_seconds", "end_seconds"],
                                "additionalProperties": False,
                            },
                        },
                        {"type": "null"},
                    ]
                },
                "excerpt": {"type": "string"},
                "reasoning": {"type": "string"},
                "platform_metadata": {
                    "type": "object",
                    "properties": {
                        target_platform: {
                            "type": "object",
                            "properties": {
                                "title": {"type": "string"},
                                "caption": {"type": "string"},
                                "hashtags": {
                                    "type": "array",
                                    "items": {"type": "string"},
                                },
                            },
                            "required": ["title", "caption", "hashtags"],
                            "additionalProperties": False,
                        }
                    },
                    "required": [target_platform],
                    "additionalProperties": False,
                },
            },
            "required": [
                "start_seconds",
                "end_seconds",
                "segments",
                "excerpt",
                "reasoning",
                "platform_metadata",
            ],
            "additionalProperties": False,
        },
    }
    if max_clips is not None:
        clips_schema["maxItems"] = max(0, int(max_clips))
    return {
        "type": "json_schema",
        "name": f"{target_platform}_section_output",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "clips": clips_schema,
                "summary": {"type": "string"},
            },
            "required": ["clips", "summary"],
            "additionalProperties": False,
        },
    }


def context_summary(context: EpisodeContext | None) -> dict[str, Any]:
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


def heuristic_episode_title(episode: Episode, context: EpisodeContext | None) -> str:
    topic = clean_title(context.hot_topic if context else None)
    guest = clean_title(context.guest_name if context else None)
    if guest and topic:
        return clean_title(f"{guest} on {topic}") or "Untitled episode"
    if topic:
        return topic
    if guest:
        return clean_title(f"Conversation with {guest}") or "Untitled episode"
    return "Untitled episode"


def clean_title(value: object) -> str | None:
    if value is None:
        return None
    title = " ".join(str(value).strip().split())
    if not title:
        return None
    return title[:90].rsplit(" ", 1)[0] if len(title) > 90 else title


def langchain_messages(messages: list[dict[str, str]]) -> list[Any]:
    from langchain_core.messages import HumanMessage, SystemMessage

    converted = []
    for message in messages:
        role = message.get("role")
        content = message.get("content", "")
        if role == "system":
            converted.append(SystemMessage(content=content))
        else:
            converted.append(HumanMessage(content=content))
    return converted


def strip_thinking_tokens(content: str) -> str:
    """Remove <think>...</think> blocks emitted by reasoning models (e.g. qwen3, deepseek-r1)."""
    import re
    return re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL).strip()


def openai_completion_content(completion: Any) -> str:
    choices = getattr(completion, "choices", None) or []
    if not choices:
        return ""
    message = getattr(choices[0], "message", None)
    return str(getattr(message, "content", "") or "")


def openai_finish_reason(completion: Any) -> str | None:
    choices = getattr(completion, "choices", None) or []
    if not choices:
        return None
    reason = getattr(choices[0], "finish_reason", None)
    return str(reason) if reason is not None else None


def message_content(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict):
                text = item.get("text") or item.get("content")
                if text:
                    parts.append(str(text))
            elif item is not None:
                parts.append(str(item))
        return "\n".join(parts)
    return str(content or "")


def response_finish_reason(response: Any) -> str | None:
    metadata = getattr(response, "response_metadata", None)
    if isinstance(metadata, dict):
        reason = metadata.get("finish_reason") or metadata.get("stop_reason")
        return str(reason) if reason is not None else None
    return None


def langfuse_llm_input(
    settings: Any,
    messages: list[dict[str, str]],
    payload: dict[str, Any],
) -> dict[str, Any]:
    if not settings.langfuse_capture_llm_io:
        return {
            "capture_disabled": True,
            "messages": [message_digest(message) for message in messages],
            "payload_summary": llm_payload_summary(payload),
        }
    return truncate_for_langfuse(
        {
            "messages": messages,
            "prompt_payload": payload,
        },
        settings.langfuse_max_llm_io_chars,
    )


def langfuse_responses_file_input(
    settings: Any,
    *,
    system_text: str,
    user_text: str,
    payload: dict[str, Any],
    file_manifest: list[dict[str, Any]],
) -> dict[str, Any]:
    if not settings.langfuse_capture_llm_io:
        return {
            "capture_disabled": True,
            "messages": [
                message_digest({"role": "system", "content": system_text}),
                message_digest({"role": "user", "content": user_text}),
            ],
            "payload_summary": llm_payload_summary(payload),
            "file_manifest": file_manifest,
        }
    return truncate_for_langfuse(
        {
            "messages": [
                {"role": "system", "content": system_text},
                {"role": "user", "content": user_text},
            ],
            "prompt_payload": llm_payload_summary(payload),
            "file_manifest": file_manifest,
        },
        settings.langfuse_max_llm_io_chars,
    )


def langfuse_llm_raw_output(
    settings: Any,
    content: str,
    finish_reason: str | None,
) -> dict[str, Any]:
    if not settings.langfuse_capture_llm_io:
        return {
            "capture_disabled": True,
            "assistant_message": {
                "role": "assistant",
                "content_length": len(content),
                "content_sha256": sha256_text(content),
            },
            "finish_reason": finish_reason,
        }
    return truncate_for_langfuse(
        {
            "assistant_message": {"role": "assistant", "content": content},
            "finish_reason": finish_reason,
        },
        settings.langfuse_max_llm_io_chars,
    )


def llm_trace_metadata(
    settings: Any,
    *,
    operation: str,
    provider: str,
    prompt_version: str | None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return without_none(
        {
            **(extra or {}),
            "operation": operation,
            "provider": provider,
            "prompt_version": prompt_version,
            "capture_llm_io": settings.langfuse_capture_llm_io,
        }
    )


def llm_model_parameters(
    *,
    temperature: float,
    max_tokens: int,
    response_format: dict[str, Any] | None = None,
    text_format: dict[str, Any] | None = None,
    prompt_version: str | None = None,
) -> dict[str, Any]:
    return without_none(
        {
            "temperature": temperature,
            "max_tokens": max_tokens,
            "response_format": response_format,
            "text_format": text_format,
            "prompt_version": prompt_version,
        }
    )


def llm_payload_summary(payload: dict[str, Any]) -> dict[str, Any]:
    transcript = payload.get("transcript")
    raw_transcript_segments = transcript.get("segments") if isinstance(transcript, dict) else []
    transcript_segments = (
        raw_transcript_segments if isinstance(raw_transcript_segments, list) else []
    )
    return {
        "episode": payload.get("episode"),
        "section": payload.get("section"),
        "request": payload.get("request"),
        "transcript": {
            **transcript,
            "segments": f"{len(transcript_segments)} segments",
        }
        if isinstance(transcript, dict)
        else transcript,
        "transcript_excerpt_chars": len(str(payload.get("transcript_excerpt") or "")),
        "supporting_document_count": len(payload.get("supporting_documents") or []),
    }


def llm_response_summary(payload: dict[str, Any]) -> dict[str, Any]:
    raw_clips = payload.get("clips") if isinstance(payload, dict) else None
    clips = raw_clips if isinstance(raw_clips, list) else []
    return {
        "clip_count": len(clips),
        "summary": payload.get("summary") if isinstance(payload, dict) else None,
        "clip_windows": [
            {
                "start_seconds": clip.get("start_seconds"),
                "end_seconds": clip.get("end_seconds"),
            }
            for clip in clips
            if isinstance(clip, dict)
        ],
    }


def completion_metadata(completion: Any) -> dict[str, Any]:
    metadata: dict[str, Any] = {}
    for key in ("id", "created", "model", "system_fingerprint"):
        value = getattr(completion, key, None)
        if value is not None:
            metadata[f"completion_{key}"] = value
    return metadata


def llm_usage_details(completion: Any) -> dict[str, int] | None:
    usage = getattr(completion, "usage", None)
    if usage is None:
        return None

    details = {
        "input": usage_int(usage, "prompt_tokens", "input_tokens"),
        "output": usage_int(usage, "completion_tokens", "output_tokens"),
        "total": usage_int(usage, "total_tokens"),
    }
    cleaned = {key: value for key, value in details.items() if value is not None}
    return cleaned or None


def langchain_usage_details(response: Any) -> dict[str, int] | None:
    metadata = getattr(response, "usage_metadata", None)
    if isinstance(metadata, dict):
        details = {
            "input": metadata.get("input_tokens"),
            "output": metadata.get("output_tokens"),
            "total": metadata.get("total_tokens"),
        }
        cleaned = {key: value for key, value in details.items() if isinstance(value, int)}
        return cleaned or None

    response_metadata = getattr(response, "response_metadata", None)
    token_usage = (
        response_metadata.get("token_usage") if isinstance(response_metadata, dict) else None
    )
    if isinstance(token_usage, dict):
        details = {
            "input": token_usage.get("prompt_tokens"),
            "output": token_usage.get("completion_tokens"),
            "total": token_usage.get("total_tokens"),
        }
        cleaned = {key: value for key, value in details.items() if isinstance(value, int)}
        return cleaned or None
    return None


def openai_responses_output_text(response: dict[str, Any]) -> str:
    output_text = response.get("output_text")
    if isinstance(output_text, str):
        return output_text

    parts: list[str] = []
    for output_item in response.get("output") or []:
        if not isinstance(output_item, dict):
            continue
        for content_item in output_item.get("content") or []:
            if not isinstance(content_item, dict):
                continue
            text = content_item.get("text")
            if isinstance(text, str):
                parts.append(text)
    return "\n".join(parts)


def openai_responses_finish_reason(response: dict[str, Any]) -> str | None:
    status = response.get("status")
    if status is not None:
        return str(status)
    return None


def openai_responses_metadata(response: dict[str, Any]) -> dict[str, Any]:
    metadata: dict[str, Any] = {}
    for key in ("id", "created_at", "model", "status"):
        value = response.get(key)
        if value is not None:
            metadata[f"response_{key}"] = value
    return metadata


def openai_responses_usage_details(response: dict[str, Any]) -> dict[str, int] | None:
    usage = response.get("usage")
    if not isinstance(usage, dict):
        return None
    details = {
        "input": usage.get("input_tokens") or usage.get("prompt_tokens"),
        "output": usage.get("output_tokens") or usage.get("completion_tokens"),
        "total": usage.get("total_tokens"),
    }
    cleaned = {key: value for key, value in details.items() if isinstance(value, int)}
    return cleaned or None


def usage_int(usage: Any, *names: str) -> int | None:
    for name in names:
        value = getattr(usage, name, None)
        if isinstance(value, int):
            return value
    return None


def message_digest(message: dict[str, str]) -> dict[str, Any]:
    content = message.get("content", "")
    return {
        "role": message.get("role"),
        "content_length": len(content),
        "content_sha256": sha256_text(content),
    }


def without_none(values: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in values.items() if value is not None}


def truncate_for_langfuse(value: Any, max_chars: int) -> Any:
    if isinstance(value, str):
        return truncate_trace_text(value, max_chars)
    if isinstance(value, list):
        return [truncate_for_langfuse(item, max_chars) for item in value]
    if isinstance(value, dict):
        return {key: truncate_for_langfuse(item, max_chars) for key, item in value.items()}
    return value


def truncate_trace_text(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    omitted = len(text) - max_chars
    return f"{text[:max_chars]}\n...[truncated {omitted} chars]"


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
