import json
from io import BytesIO
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from pypdf import PdfReader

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
	    {"start_seconds": 10}
	    {"start_seconds": 120}
	  ],
	  "summary": "Recovered response"
	}
"""

    parsed = _load_json_response(malformed)

    assert parsed["summary"] == "Recovered response"
    assert [clip["start_seconds"] for clip in parsed["clips"]] == [10, 120]


def test_load_json_response_accepts_unescaped_control_chars_in_strings() -> None:
    malformed = (
        '{"clips": [{"start_seconds": 10, "end_seconds": 200, '
        '"excerpt": "first line\nsecond line", "reasoning": "good", '
        '"platform_metadata": {"highlights": {"title": "Title", '
        '"caption": "line one\nline two", "hashtags": ["#AI"]}}}], '
        '"summary": "summary line one\nsummary line two"}'
    )

    parsed = _load_json_response(malformed)

    assert parsed["summary"] == "summary line one\nsummary line two"
    assert parsed["clips"][0]["excerpt"] == "first line\nsecond line"
    assert parsed["clips"][0]["platform_metadata"]["highlights"]["caption"] == (
        "line one\nline two"
    )


def test_load_json_response_decodes_nested_json_string() -> None:
    nested = '{"clips": [], "summary": "Wrapped JSON"}'
    json_string = json.dumps(nested)
    parsed = _load_json_response(json_string)

    assert json_string.startswith('"')
    assert parsed == {"clips": [], "summary": "Wrapped JSON"}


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
    assert SECTION_SPECS["highlights"].target_platform == "highlights"


def test_section_window_accepts_near_min_duration_boundary() -> None:
    job = SectionJob(spec=SECTION_SPECS["linkedin"], target_count=1)
    segments = [
        SimpleNamespace(start_seconds=0, end_seconds=40, text="First part."),
        SimpleNamespace(start_seconds=40, end_seconds=90, text="Second part."),
    ]

    window = analysis_graph._coerce_section_window(
        {"start_seconds": 10, "end_seconds": 54.192},
        segments,
        job,
    )

    assert window == pytest.approx((10, 54.192))


def test_section_window_rejects_large_duration_miss() -> None:
    job = SectionJob(spec=SECTION_SPECS["linkedin"], target_count=1)
    segments = [
        SimpleNamespace(start_seconds=0, end_seconds=40, text="First part."),
        SimpleNamespace(start_seconds=40, end_seconds=90, text="Second part."),
    ]

    window = analysis_graph._coerce_section_window(
        {"start_seconds": 10, "end_seconds": 50},
        segments,
        job,
    )

    assert window is None


@pytest.mark.asyncio
async def test_section_specialist_raises_when_llm_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_call_openai_responses_with_files(**_kwargs):
        raise RuntimeError("provider unavailable")

    monkeypatch.setattr(
        analysis_graph,
        "call_openai_responses_with_files",
        fake_call_openai_responses_with_files,
    )

    with pytest.raises(SectionAnalysisError, match="TikTok section LLM failed"):
        await _section_specialist(_section_state())


@pytest.mark.asyncio
async def test_section_specialist_raises_when_llm_returns_no_usable_clips(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_call_openai_responses_with_files(**_kwargs):
        return SimpleNamespace(content='{"clips": []}')

    monkeypatch.setattr(
        analysis_graph,
        "call_openai_responses_with_files",
        fake_call_openai_responses_with_files,
    )

    with pytest.raises(SectionAnalysisError, match="returned no usable clips"):
        await _section_specialist(_section_state())


@pytest.mark.asyncio
@pytest.mark.parametrize("provider", ["azure_openai", "openai"])
async def test_section_specialist_sends_transcript_as_file_input(
    provider: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_call_openai_responses_with_files(**kwargs):
        assert kwargs["provider"] == provider
        transcript_file = kwargs["file_inputs"][0]
        if provider == "azure_openai":
            assert transcript_file.filename == "transcript.pdf"
            assert transcript_file.content_type == "application/pdf"
            assert "AI strategy needs clear product outcomes" in _pdf_text(transcript_file.data)
        else:
            assert transcript_file.filename == "transcript.json"
            assert transcript_file.content_type == "application/json"
            assert b"AI strategy needs clear product outcomes" in transcript_file.data
        assert "AI strategy needs clear product outcomes" not in kwargs["user_text"]
        assert transcript_file.description.startswith("Exact transcript timeline")
        assert kwargs["text_format"]["name"] == "tiktok_section_output"
        assert kwargs["text_format"]["schema"]["properties"]["clips"]["maxItems"] == 1
        return SimpleNamespace(
            content="""
            {
              "clips": [
                {
                  "start_seconds": 0,
                  "end_seconds": 40,
                  "reasoning": "Strong file-input transcript selection.",
                  "platform_metadata": {
                    "tiktok": {
                      "title": "Practical AI Strategy",
                      "caption": "A grounded AI strategy moment.",
                      "hashtags": ["#AI"]
                    }
                  }
                }
              ]
            }
            """
        )

    monkeypatch.setattr(
        analysis_graph,
        "call_openai_responses_with_files",
        fake_call_openai_responses_with_files,
    )

    state = _section_state()
    state["request"] = AnalysisRequest(
        ai_provider=provider,
        sections={
            "tiktok": {"enabled": True, "target_count": 1},
            "instagram_reels": {"enabled": False, "target_count": 3},
            "youtube_shorts": {"enabled": False, "target_count": 3},
            "linkedin": {"enabled": False, "target_count": 3},
            "highlights": {"enabled": False, "target_count": 3},
        },
    )

    result = await _section_specialist(state)

    section_result = result["section_results"][0]
    assert section_result.source == "llm_file_inputs"
    assert section_result.drafts[0].start_seconds == 0
    assert "AI strategy" in section_result.drafts[0].excerpt


@pytest.mark.asyncio
async def test_section_specialist_retries_when_valid_outputs_are_below_target(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict] = []

    async def fake_call_openai_responses_with_files(**kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            return SimpleNamespace(
                content="""
                {
                  "clips": [
                    {
                      "start_seconds": 0,
                      "end_seconds": 30,
                      "reasoning": "First usable TikTok clip.",
                      "platform_metadata": {
                        "tiktok": {
                          "title": "Practical AI Strategy",
                          "caption": "A grounded AI strategy moment.",
                          "hashtags": ["#AI"]
                        }
                      }
                    }
                  ]
                }
                """
            )
        return SimpleNamespace(
            content="""
            {
              "clips": [
                {
                  "start_seconds": 30,
                  "end_seconds": 60,
                  "reasoning": "Second usable TikTok clip.",
                  "platform_metadata": {
                    "tiktok": {
                      "title": "Governance To Value",
                      "caption": "A clear governance takeaway.",
                      "hashtags": ["#AI"]
                    }
                  }
                },
                {
                  "start_seconds": 60,
                  "end_seconds": 90,
                  "reasoning": "Third usable TikTok clip.",
                  "platform_metadata": {
                    "tiktok": {
                      "title": "Sharper Platform Decisions",
                      "caption": "A platform decision takeaway.",
                      "hashtags": ["#AI"]
                    }
                  }
                }
              ]
            }
            """
        )

    monkeypatch.setattr(
        analysis_graph,
        "call_openai_responses_with_files",
        fake_call_openai_responses_with_files,
    )

    state = _section_state()
    state["request"] = AnalysisRequest(
        ai_provider="azure_openai",
        sections={
            "tiktok": {"enabled": True, "target_count": 3},
            "instagram_reels": {"enabled": False, "target_count": 3},
            "youtube_shorts": {"enabled": False, "target_count": 3},
            "linkedin": {"enabled": False, "target_count": 3},
            "highlights": {"enabled": False, "target_count": 3},
        },
    )
    state["section_job"] = SectionJob(spec=SECTION_SPECS["tiktok"], target_count=3)

    result = await _section_specialist(state)

    section_result = result["section_results"][0]
    assert len(calls) == 2
    assert calls[0]["text_format"]["schema"]["properties"]["clips"]["maxItems"] == 3
    assert calls[1]["text_format"]["schema"]["properties"]["clips"]["maxItems"] == 2
    assert "Return exactly 2 additional clips" in calls[1]["user_text"]
    assert "Already accepted windows to avoid:" in calls[1]["user_text"]
    assert "start_seconds=0" in calls[1]["user_text"]
    assert "input_json:" not in calls[1]["user_text"]
    assert len(section_result.drafts) == 3
    assert [draft.start_seconds for draft in section_result.drafts] == [0, 30, 60]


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
                start_seconds=0,
                end_seconds=20,
                text="AI strategy needs clear product outcomes before any model choice.",
            ),
            SimpleNamespace(
                start_seconds=20,
                end_seconds=45,
                text="The practical lesson is to tie governance, data, and delivery to business value.",
            ),
            SimpleNamespace(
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


def _pdf_text(data: bytes) -> str:
    reader = PdfReader(BytesIO(data))
    return "\n".join(page.extract_text() or "" for page in reader.pages)
