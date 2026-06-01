from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.schemas.api import AnalysisRequest
from app.services.analysis import (
    _load_json_response,
    _supporting_document_payloads,
)
from app.services import analysis_graph
from app.services.analysis_graph import (
    SECTION_SPECS,
    SectionAnalysisError,
    SectionJob,
    _section_specialist,
    plan_section_jobs,
)
from app.services.llm import langfuse_llm_input


def test_load_json_response_recovers_complete_clip_objects() -> None:
    malformed = """
	{
	  "clips": [
	    {"start_seconds": 10, "clip_type": "short"}
	    {"start_seconds": 120, "clip_type": "highlight"}
	  ],
	  "summary": "Recovered response"
	}
"""

    parsed = _load_json_response(malformed)

    assert parsed["summary"] == "Recovered response"
    assert [clip["start_seconds"] for clip in parsed["clips"]] == [10, 120]


def test_langfuse_llm_input_includes_raw_messages_when_capture_enabled() -> None:
    settings = SimpleNamespace(langfuse_capture_llm_io=True, langfuse_max_llm_io_chars=250000)
    messages = [
        {"role": "system", "content": "system prompt"},
        {"role": "user", "content": "user prompt"},
    ]
    payload = {
        "episode": {"id": "episode-1"},
        "transcript": {"segments": [{"start_seconds": 0, "end_seconds": 40, "text": "Clip text"}]},
    }

    trace_input = langfuse_llm_input(settings, messages, payload)

    assert trace_input["messages"] == messages
    assert trace_input["prompt_payload"] == payload


def test_langfuse_llm_input_hashes_messages_when_capture_disabled() -> None:
    settings = SimpleNamespace(langfuse_capture_llm_io=False, langfuse_max_llm_io_chars=250000)
    messages = [{"role": "user", "content": "sensitive transcript prompt"}]

    trace_input = langfuse_llm_input(settings, messages, {"transcript": {"segments": []}})

    assert trace_input["capture_disabled"] is True
    assert trace_input["messages"][0]["content_length"] == len("sensitive transcript prompt")
    assert "content_sha256" in trace_input["messages"][0]
    assert "content" not in trace_input["messages"][0]


def test_supporting_document_payloads_include_trimmed_extracted_text() -> None:
    document = SimpleNamespace(
        filename="guest-brief.pdf",
        asset_type="guest_document",
        content_type="application/pdf",
        extracted_text="AI governance strategy " * 200,
    )

    payloads = _supporting_document_payloads([document])

    assert len(payloads) == 1
    assert payloads[0]["filename"] == "guest-brief.pdf"
    assert payloads[0]["asset_type"] == "guest_document"
    assert payloads[0]["content_type"] == "application/pdf"
    assert payloads[0]["text_excerpt"].startswith("AI governance strategy")
    assert len(payloads[0]["text_excerpt"]) < len(document.extracted_text)


def test_analysis_request_defaults_to_three_per_enabled_section() -> None:
    request = AnalysisRequest()

    jobs = plan_section_jobs(request)

    assert [job.spec.key for job in jobs] == ["tiktok", "instagram_reels", "youtube_shorts", "linkedin"]
    assert {job.target_count for job in jobs} == {3}


def test_section_jobs_use_per_section_custom_durations() -> None:
    request = AnalysisRequest(
        sections={
            "tiktok": {
                "enabled": True,
                "target_count": 2,
                "duration_min_seconds": 20,
                "duration_max_seconds": 50,
            },
            "instagram_reels": {"enabled": False, "target_count": 3},
            "youtube_shorts": {"enabled": False, "target_count": 3},
            "linkedin": {"enabled": False, "target_count": 3},
            "highlights": {
                "enabled": True,
                "target_count": 1,
                "duration_min_seconds": 240,
                "duration_max_seconds": 420,
            },
        }
    )

    jobs = plan_section_jobs(request)

    assert [(job.spec.key, job.spec.min_seconds, job.spec.max_seconds, job.target_count) for job in jobs] == [
        ("tiktok", 20, 50, 2),
        ("highlights", 240, 420, 1),
    ]


def test_section_duration_rejects_min_greater_than_max() -> None:
    with pytest.raises(ValidationError):
        AnalysisRequest(
            sections={
                "tiktok": {
                    "enabled": True,
                    "target_count": 3,
                    "duration_min_seconds": 90,
                    "duration_max_seconds": 30,
                }
            }
        )


def test_section_prompt_specs_are_specialized() -> None:
    assert SECTION_SPECS["tiktok"].max_seconds == 60
    assert SECTION_SPECS["instagram_reels"].target_platform == "instagram_reels"
    assert SECTION_SPECS["youtube_shorts"].focus
    assert SECTION_SPECS["linkedin"].min_seconds == 45
    assert SECTION_SPECS["highlights"].clip_type == "highlight"


@pytest.mark.asyncio
async def test_section_specialist_raises_when_llm_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_call_langchain_chat(**_kwargs):
        raise RuntimeError("provider unavailable")

    monkeypatch.setattr(analysis_graph, "call_langchain_chat", fake_call_langchain_chat)

    with pytest.raises(SectionAnalysisError, match="TikTok section LLM failed"):
        await _section_specialist(_section_state())


@pytest.mark.asyncio
async def test_section_specialist_raises_when_llm_returns_no_usable_clips(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_call_langchain_chat(**_kwargs):
        return SimpleNamespace(content='{"clips": []}')

    monkeypatch.setattr(analysis_graph, "call_langchain_chat", fake_call_langchain_chat)

    with pytest.raises(SectionAnalysisError, match="returned no usable clips"):
        await _section_specialist(_section_state())


@pytest.mark.asyncio
async def test_section_specialist_selects_directly_from_transcript(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_call_langchain_chat(**kwargs):
        payload = kwargs["payload"]
        assert "candidate_moments" not in payload
        assert payload["transcript"]["segments"][0]["text"].startswith("AI strategy")
        return SimpleNamespace(
            content="""
            {
              "clips": [
                {
                  "clip_type": "short",
                  "moment_type": "expert_insight",
                  "start_seconds": 0,
                  "end_seconds": 40,
                  "reasoning": "Strong direct transcript selection.",
                  "platform_metadata": {
                    "tiktok": {
                      "title": "Practical AI Strategy",
                      "hook": "Most AI plans miss this",
                      "caption": "A grounded AI strategy moment.",
                      "soft_cta": "Watch the full conversation.",
                      "business_cta": "Talk to TKXEL.",
                      "hashtags": ["#AI"],
                      "thumbnail_concepts": [],
                      "risk_flags": []
                    }
                  }
                }
              ]
            }
            """
        )

    monkeypatch.setattr(analysis_graph, "call_langchain_chat", fake_call_langchain_chat)

    result = await _section_specialist(_section_state())

    section_result = result["section_results"][0]
    assert section_result.source == "llm_transcript"
    draft = section_result.drafts[0]
    assert draft.target_platform == "tiktok"
    assert draft.start_seconds == 0
    assert draft.end_seconds == 40
    assert "AI strategy" in draft.excerpt
    assert draft.metadata_by_platform["tiktok"].title == "Practical AI Strategy"


def _section_state():
    return {
        "episode": SimpleNamespace(
            id="episode-1",
            title="Enterprise AI",
            recording_date=None,
        ),
        "context": None,
        "segments": [
            SimpleNamespace(
                speaker="Guest",
                start_seconds=0,
                end_seconds=20,
                text="AI strategy needs clear product outcomes before any model choice.",
            ),
            SimpleNamespace(
                speaker="Guest",
                start_seconds=20,
                end_seconds=45,
                text="The practical lesson is to tie governance, data, and delivery to business value.",
            ),
            SimpleNamespace(
                speaker="Host",
                start_seconds=45,
                end_seconds=90,
                text="That gives technology leaders a sharper way to evaluate platform decisions.",
            ),
        ],
        "request": AnalysisRequest(
            sections={
                "tiktok": {"enabled": True, "target_count": 1},
                "instagram_reels": {"enabled": False, "target_count": 3},
                "youtube_shorts": {"enabled": False, "target_count": 3},
                "linkedin": {"enabled": False, "target_count": 3},
                "highlights": {"enabled": False, "target_count": 3},
            },
        ),
        "supporting_documents": [],
        "section_job": SectionJob(spec=SECTION_SPECS["tiktok"], target_count=1),
        "section_results": [],
    }
