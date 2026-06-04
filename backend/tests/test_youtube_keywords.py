from types import SimpleNamespace

import pytest

from app.schemas.api import KeywordSuggestionRequest
from app.services import youtube_keywords


@pytest.mark.asyncio
async def test_keyword_suggestions_use_mock_without_youtube_key() -> None:
    clip = SimpleNamespace(
        id="clip-1",
        target_platform="youtube_shorts",
        excerpt="Enterprise AI strategy needs governance and executive alignment.",
        reasoning="Strong B2B AI leadership moment.",
        metadata_items=[
            SimpleNamespace(
                title="AI Governance For Leaders",
                caption="A practical AI strategy takeaway.",
                hashtags=["#AIGovernance"],
            )
        ],
    )
    context = SimpleNamespace(
        guest_name="Dr. Ada",
        guest_role="CTO",
        guest_company="ExampleCo",
        icp="B2B technology leaders",
        hot_topic="AI governance",
        episode_plan="Focus on responsible AI strategy.",
    )
    settings = SimpleNamespace(
        youtube_api_key=None,
        youtube_region_code="US",
        youtube_relevance_language="en",
    )

    result = await youtube_keywords.suggest_keywords_for_clip(
        clip,
        context,
        KeywordSuggestionRequest(max_keywords=6),
        settings=settings,
    )

    assert result.source == "mock"
    assert result.warning
    assert result.seo_keywords
    assert result.youtube_tags
    assert result.hashtags
    assert result.clip_id == "clip-1"


@pytest.mark.asyncio
async def test_keyword_suggestions_fall_back_to_mock_when_youtube_fails(monkeypatch) -> None:
    async def fail_fetch(*_args, **_kwargs):
        raise RuntimeError("quota exceeded")

    monkeypatch.setattr(youtube_keywords, "_fetch_related_videos", fail_fetch)
    clip = SimpleNamespace(
        id="clip-1",
        target_platform="linkedin",
        excerpt="AI governance can unlock enterprise value.",
        reasoning="Executive strategy insight.",
        metadata_items=[],
    )
    settings = SimpleNamespace(
        youtube_api_key="test-key",
        youtube_region_code="US",
        youtube_relevance_language="en",
        youtube_search_days=90,
    )

    result = await youtube_keywords.suggest_keywords_for_clip(
        clip,
        None,
        KeywordSuggestionRequest(max_keywords=5),
        settings=settings,
    )

    assert result.source == "mock"
    assert "YouTube lookup failed" in (result.warning or "")
    assert len(result.seo_keywords) == 5
