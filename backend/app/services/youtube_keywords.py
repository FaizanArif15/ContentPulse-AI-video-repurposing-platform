from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from loguru import logger

from app.core.config import Settings, get_settings
from app.models import ClipCandidate, EpisodeContext
from app.schemas.api import (
    KeywordSuggestionItem,
    KeywordSuggestionRequest,
    KeywordSuggestionResponse,
)


YOUTUBE_SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"
YOUTUBE_VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"
DEFAULT_MOCK_TERMS = [
    "ai strategy",
    "enterprise ai",
    "ai governance",
    "responsible ai",
    "technology leadership",
    "digital transformation",
    "business strategy",
    "podcast insights",
    "b2b marketing",
    "executive leadership",
    "innovation strategy",
    "future of work",
]
STOP_WORDS = {
    "about",
    "after",
    "again",
    "also",
    "because",
    "before",
    "being",
    "between",
    "businesses",
    "could",
    "does",
    "doing",
    "from",
    "have",
    "into",
    "more",
    "most",
    "only",
    "people",
    "podcast",
    "really",
    "should",
    "that",
    "their",
    "there",
    "these",
    "thing",
    "things",
    "this",
    "through",
    "what",
    "when",
    "where",
    "which",
    "while",
    "with",
    "would",
}


async def suggest_keywords_for_clip(
    clip: ClipCandidate,
    context: EpisodeContext | None,
    request: KeywordSuggestionRequest,
    *,
    settings: Settings | None = None,
) -> KeywordSuggestionResponse:
    settings = settings or get_settings()
    seed_text = _seed_text(clip, context)
    seed_terms = _extract_keyword_terms(seed_text, limit=10)
    query = _clean_query(request.query) or _query_from_terms(seed_terms, clip)

    if not settings.youtube_api_key:
        return _mock_response(
            clip=clip,
            context=context,
            request=request,
            settings=settings,
            query=query,
            warning="YOUTUBE_API_KEY is not configured; showing mock keyword suggestions.",
        )

    try:
        videos = await _fetch_related_videos(query, request, settings)
    except Exception as exc:
        logger.warning("YouTube keyword lookup failed clip_id={} error={}", clip.id, exc)
        return _mock_response(
            clip=clip,
            context=context,
            request=request,
            settings=settings,
            query=query,
            warning=f"YouTube lookup failed; showing mock suggestions instead. {exc}",
        )

    if not videos:
        return _mock_response(
            clip=clip,
            context=context,
            request=request,
            settings=settings,
            query=query,
            warning="YouTube returned no related videos; showing mock suggestions instead.",
        )

    return _rank_live_response(
        clip=clip,
        context=context,
        request=request,
        settings=settings,
        query=query,
        videos=videos,
        seed_terms=seed_terms,
    )


async def _fetch_related_videos(
    query: str,
    request: KeywordSuggestionRequest,
    settings: Settings,
) -> list[dict[str, Any]]:
    published_after = (
        datetime.now(UTC) - timedelta(days=settings.youtube_search_days)
    ).isoformat(timespec="seconds").replace("+00:00", "Z")
    search_params = {
        "part": "snippet",
        "type": "video",
        "q": query,
        "maxResults": min(25, request.max_videos),
        "order": "relevance",
        "regionCode": settings.youtube_region_code,
        "relevanceLanguage": settings.youtube_relevance_language,
        "publishedAfter": published_after,
        "safeSearch": "moderate",
        "key": settings.youtube_api_key,
    }
    async with httpx.AsyncClient(timeout=settings.youtube_request_timeout_seconds) as client:
        search_response = await client.get(YOUTUBE_SEARCH_URL, params=search_params)
        search_response.raise_for_status()
        search_payload = search_response.json()
        video_ids = [
            item.get("id", {}).get("videoId")
            for item in search_payload.get("items", [])
            if item.get("id", {}).get("videoId")
        ]
        if not video_ids:
            return []

        video_response = await client.get(
            YOUTUBE_VIDEOS_URL,
            params={
                "part": "snippet,statistics",
                "id": ",".join(video_ids),
                "key": settings.youtube_api_key,
            },
        )
        video_response.raise_for_status()
        return list(video_response.json().get("items", []))


def _rank_live_response(
    *,
    clip: ClipCandidate,
    context: EpisodeContext | None,
    request: KeywordSuggestionRequest,
    settings: Settings,
    query: str,
    videos: list[dict[str, Any]],
    seed_terms: list[str],
) -> KeywordSuggestionResponse:
    scores: dict[str, float] = defaultdict(float)
    sources: dict[str, set[str]] = defaultdict(set)
    reasons: dict[str, set[str]] = defaultdict(set)

    for term in seed_terms:
        scores[term] += 2.5
        sources[term].add("clip_context")
        reasons[term].add("matched the episode or clip context")

    for video in videos:
        snippet = video.get("snippet", {}) if isinstance(video.get("snippet"), dict) else {}
        statistics = video.get("statistics", {}) if isinstance(video.get("statistics"), dict) else {}
        title = str(snippet.get("title") or "")
        description = str(snippet.get("description") or "")
        tags = [str(tag) for tag in snippet.get("tags") or [] if str(tag).strip()]
        view_count = _int_value(statistics.get("viewCount"))
        popularity = min(2.5, math.log10(max(view_count, 1) + 1) / 3)

        for term in _extract_keyword_terms(title, limit=16):
            scores[term] += 1.4 + popularity
            sources[term].add("youtube_title")
            reasons[term].add("appeared in related YouTube video titles")
        for tag in tags[:30]:
            term = _normalize_term(tag)
            if term:
                scores[term] += 2.0 + popularity
                sources[term].add("youtube_tag")
                reasons[term].add("appeared in related YouTube tags")
        for term in _extract_keyword_terms(description, limit=20):
            scores[term] += 0.35
            sources[term].add("youtube_description")

    fallback_terms = _mock_terms(clip, context)
    for term in fallback_terms:
        if term not in scores:
            scores[term] = 0.75
            sources[term].add("fallback")
            reasons[term].add("added as a relevant backup keyword")

    items = _items_from_scores(scores, sources, reasons, request.max_keywords)
    tags = _youtube_tags(items)
    hashtags = _hashtags(items)
    return KeywordSuggestionResponse(
        clip_id=clip.id,
        query=query,
        source="youtube",
        region_code=settings.youtube_region_code,
        relevance_language=settings.youtube_relevance_language,
        seo_keywords=items,
        youtube_tags=tags,
        hashtags=hashtags,
        related_video_count=len(videos),
        related_video_titles=_video_titles(videos),
    )


def _mock_response(
    *,
    clip: ClipCandidate,
    context: EpisodeContext | None,
    request: KeywordSuggestionRequest,
    settings: Settings,
    query: str,
    warning: str | None = None,
) -> KeywordSuggestionResponse:
    terms = _mock_terms(clip, context)
    scores = {term: round(1.0 - index * 0.035, 3) for index, term in enumerate(terms)}
    sources = {term: {"mock", "clip_context"} for term in terms}
    reasons = {
        term: {"mocked from clip, metadata, and episode context for UI review"}
        for term in terms
    }
    items = _items_from_scores(scores, sources, reasons, request.max_keywords)
    return KeywordSuggestionResponse(
        clip_id=clip.id,
        query=query,
        source="mock",
        region_code=settings.youtube_region_code,
        relevance_language=settings.youtube_relevance_language,
        seo_keywords=items,
        youtube_tags=_youtube_tags(items),
        hashtags=_hashtags(items),
        related_video_count=3,
        related_video_titles=[
            "Mock: Enterprise AI Strategy Lessons",
            "Mock: Responsible AI Leadership",
            "Mock: Digital Transformation Podcast Highlights",
        ],
        warning=warning,
    )


def _mock_terms(clip: ClipCandidate, context: EpisodeContext | None) -> list[str]:
    extracted = _extract_keyword_terms(_seed_text(clip, context), limit=10)
    seeded = [*extracted, *DEFAULT_MOCK_TERMS]
    return list(dict.fromkeys(term for term in seeded if term))[:18]


def _items_from_scores(
    scores: dict[str, float],
    sources: dict[str, set[str]],
    reasons: dict[str, set[str]],
    limit: int,
) -> list[KeywordSuggestionItem]:
    if not scores:
        return []
    max_score = max(scores.values()) or 1
    ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
    items: list[KeywordSuggestionItem] = []
    for term, raw_score in ranked:
        if len(items) >= limit:
            break
        normalized = _normalize_term(term)
        if not normalized or any(existing.term == normalized for existing in items):
            continue
        items.append(
            KeywordSuggestionItem(
                term=normalized,
                score=round(min(1.0, raw_score / max_score), 3),
                sources=sorted(sources.get(term) or {"fallback"}),
                reason="; ".join(sorted(reasons.get(term) or {"related to clip context"})),
            )
        )
    return items


def _seed_text(clip: ClipCandidate, context: EpisodeContext | None) -> str:
    metadata_text = " ".join(
        " ".join(
            [
                str(getattr(item, "title", "") or ""),
                str(getattr(item, "caption", "") or ""),
                " ".join(str(tag) for tag in (getattr(item, "hashtags", None) or [])),
            ]
        )
        for item in getattr(clip, "metadata_items", []) or []
    )
    context_parts = []
    if context is not None:
        context_parts = [
            context.guest_name,
            context.guest_role,
            context.guest_company,
            context.icp,
            context.hot_topic,
            context.episode_plan,
        ]
    return " ".join(
        str(part)
        for part in [
            clip.target_platform,
            clip.excerpt,
            clip.reasoning,
            metadata_text,
            *context_parts,
        ]
        if part
    )


def _extract_keyword_terms(text: str, *, limit: int) -> list[str]:
    tokens = [
        token.lower()
        for token in re.findall(r"[A-Za-z][A-Za-z0-9]+", text)
        if len(token) > 2 and token.lower() not in STOP_WORDS
    ]
    counter: Counter[str] = Counter()
    for size in (3, 2, 1):
        for index in range(0, max(0, len(tokens) - size + 1)):
            phrase_tokens = tokens[index : index + size]
            if any(token in STOP_WORDS for token in phrase_tokens):
                continue
            phrase = " ".join(phrase_tokens)
            if len(phrase) < 4:
                continue
            counter[phrase] += size
    return [term for term, _count in counter.most_common(limit)]


def _youtube_tags(items: list[KeywordSuggestionItem]) -> list[str]:
    tags = []
    for item in items:
        tag = item.term[:60].strip()
        if tag and tag not in tags:
            tags.append(tag)
    return tags[:15]


def _hashtags(items: list[KeywordSuggestionItem]) -> list[str]:
    hashtags = []
    for item in items:
        tag = re.sub(r"[^A-Za-z0-9]+", "", item.term.title())
        if not tag:
            continue
        hashtag = f"#{tag[:38]}"
        if hashtag not in hashtags:
            hashtags.append(hashtag)
    return hashtags[:12]


def _video_titles(videos: list[dict[str, Any]]) -> list[str]:
    titles = []
    for video in videos[:8]:
        snippet = video.get("snippet", {}) if isinstance(video.get("snippet"), dict) else {}
        title = str(snippet.get("title") or "").strip()
        if title:
            titles.append(title)
    return titles


def _query_from_terms(seed_terms: list[str], clip: ClipCandidate) -> str:
    terms = seed_terms[:3] or [clip.target_platform.replace("_", " ")]
    return " ".join(terms)[:180]


def _clean_query(query: str | None) -> str | None:
    cleaned = " ".join(str(query or "").strip().split())
    return cleaned or None


def _normalize_term(value: str) -> str:
    text = re.sub(r"#[A-Za-z0-9_]+", lambda match: match.group(0).lstrip("#"), value)
    text = re.sub(r"[^A-Za-z0-9 &/+-]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip().lower()
    words = [word for word in text.split() if word not in STOP_WORDS]
    if not words or len(" ".join(words)) < 3:
        return ""
    return " ".join(words)[:80]


def _int_value(value: object) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0
