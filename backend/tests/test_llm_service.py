from __future__ import annotations

from contextlib import contextmanager
from io import BytesIO
from types import SimpleNamespace
from typing import Any

import pytest
from pypdf import PdfReader

from app.services import llm


@pytest.mark.asyncio
async def test_call_chat_completion_wraps_langfuse_generation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = SimpleNamespace(
        ai_provider="azure_openai",
        langfuse_capture_llm_io=True,
        langfuse_max_llm_io_chars=250000,
    )
    create_kwargs: dict[str, Any] = {}

    class FakeCompletions:
        async def create(self, **kwargs: Any) -> Any:
            create_kwargs.update(kwargs)
            return SimpleNamespace(
                id="completion-1",
                created=123,
                model="deployment-1",
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(content='{"title": "Practical AI Strategy"}'),
                        finish_reason="stop",
                    )
                ],
                usage=SimpleNamespace(prompt_tokens=12, completion_tokens=7, total_tokens=19),
            )

    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions()))
    observations: list[dict[str, Any]] = []
    updates: list[dict[str, Any]] = []

    @contextmanager
    def fake_observation(*args: Any, **kwargs: Any):
        observations.append({"args": args, **kwargs})
        yield SimpleNamespace(update=lambda **values: updates.append(values))

    monkeypatch.setattr(llm, "make_chat_client", lambda *_args, **_kwargs: fake_client)
    monkeypatch.setattr(llm, "chat_model_name", lambda *_args, **_kwargs: "deployment-1")
    monkeypatch.setattr(llm, "llm_observation", fake_observation)

    result = await llm.call_chat_completion(
        operation="episode_title_generation",
        name="llm_episode_title_generation",
        provider="azure_openai",
        settings=settings,
        messages=[{"role": "user", "content": "Suggest a title"}],
        payload={"episode": {"id": "episode-1"}},
        temperature=0.2,
        max_tokens=120,
        response_format={"type": "json_object"},
        prompt_version="episode-title-json-v1",
    )

    assert result.content == '{"title": "Practical AI Strategy"}'
    assert create_kwargs["model"] == "deployment-1"
    assert create_kwargs["response_format"] == {"type": "json_object"}
    assert observations[0]["args"] == ("llm_episode_title_generation",)
    assert observations[0]["metadata"]["operation"] == "episode_title_generation"
    assert observations[0]["input"]["prompt_payload"]["episode"]["id"] == "episode-1"
    assert updates[0]["usage_details"] == {"input": 12, "output": 7, "total": 19}


@pytest.mark.asyncio
async def test_call_openai_responses_with_files_uses_file_parts_without_tracing_file_data(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = SimpleNamespace(
        openai_api_key="test-key",
        langfuse_capture_llm_io=True,
        langfuse_max_llm_io_chars=250000,
        openai_responses_timeout_seconds=30,
    )
    posted: dict[str, Any] = {}

    class FakeResponse:
        status_code = 200

        def json(self) -> dict[str, Any]:
            return {
                "id": "resp_1",
                "model": "gpt-test",
                "status": "completed",
                "output": [
                    {
                        "type": "message",
                        "content": [{"type": "output_text", "text": '{"clips": []}'}],
                    }
                ],
                "usage": {"input_tokens": 15, "output_tokens": 5, "total_tokens": 20},
            }

    class FakeAsyncClient:
        def __init__(self, **kwargs: Any) -> None:
            posted["timeout"] = kwargs["timeout"]

        async def __aenter__(self) -> "FakeAsyncClient":
            return self

        async def __aexit__(self, *_args: Any) -> None:
            return None

        async def post(self, url: str, **kwargs: Any) -> FakeResponse:
            posted["url"] = url
            posted["headers"] = kwargs["headers"]
            posted["json"] = kwargs["json"]
            return FakeResponse()

    observations: list[dict[str, Any]] = []
    updates: list[dict[str, Any]] = []

    @contextmanager
    def fake_observation(*args: Any, **kwargs: Any):
        observations.append({"args": args, **kwargs})
        yield SimpleNamespace(update=lambda **values: updates.append(values))

    monkeypatch.setattr(llm, "chat_model_name", lambda *_args, **_kwargs: "gpt-test")
    monkeypatch.setattr(llm.httpx, "AsyncClient", FakeAsyncClient)
    monkeypatch.setattr(llm, "llm_observation", fake_observation)

    result = await llm.call_openai_responses_with_files(
        operation="section_analysis_llm",
        name="llm_section_analysis",
        settings=settings,
        system_text="Use the files.",
        user_text="Return JSON.",
        payload={"transcript": {"segments": [{"text": "hidden in file"}]}},
        file_inputs=[
            llm.LLMFileInput(
                filename="transcript.json",
                content_type="application/json",
                data=b'{"segments":[]}',
                description="Transcript",
            )
        ],
        max_tokens=200,
        prompt_version="test-v1",
        text_format=llm.section_response_text_format("tiktok", max_clips=3),
    )

    assert result.content == '{"clips": []}'
    assert posted["url"] == "https://api.openai.com/v1/responses"
    content = posted["json"]["input"][0]["content"]
    assert content[0]["type"] == "input_file"
    assert content[0]["filename"] == "transcript.json"
    assert content[0]["file_data"].startswith("data:application/json;base64,")
    assert content[1] == {"type": "input_text", "text": "Return JSON."}
    assert posted["json"]["text"]["format"]["name"] == "tiktok_section_output"
    assert posted["json"]["text"]["format"]["schema"]["properties"]["clips"]["maxItems"] == 3
    assert observations[0]["input"]["file_manifest"][0]["filename"] == "transcript.json"
    assert observations[0]["model_parameters"]["text_format"]["name"] == "tiktok_section_output"
    assert "file_data" not in str(observations[0]["input"])
    assert updates[0]["usage_details"] == {"input": 15, "output": 5, "total": 20}


@pytest.mark.asyncio
async def test_call_azure_responses_with_files_uses_azure_endpoint_and_api_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = SimpleNamespace(
        resolved_azure_openai_endpoint="https://example.openai.azure.com/",
        resolved_azure_openai_api_key="azure-key",
        resolved_azure_openai_chat_deployment="gpt-4.1",
        langfuse_capture_llm_io=True,
        langfuse_max_llm_io_chars=250000,
        openai_responses_timeout_seconds=30,
    )
    posted: dict[str, Any] = {}

    class FakeResponse:
        status_code = 200

        def json(self) -> dict[str, Any]:
            return {
                "id": "resp_azure_1",
                "model": "gpt-4.1",
                "status": "completed",
                "output_text": '{"clips": []}',
                "usage": {"input_tokens": 10, "output_tokens": 4, "total_tokens": 14},
            }

    class FakeAsyncClient:
        def __init__(self, **kwargs: Any) -> None:
            posted["timeout"] = kwargs["timeout"]

        async def __aenter__(self) -> "FakeAsyncClient":
            return self

        async def __aexit__(self, *_args: Any) -> None:
            return None

        async def post(self, url: str, **kwargs: Any) -> FakeResponse:
            posted["url"] = url
            posted["headers"] = kwargs["headers"]
            posted["json"] = kwargs["json"]
            return FakeResponse()

    observations: list[dict[str, Any]] = []

    @contextmanager
    def fake_observation(*args: Any, **kwargs: Any):
        observations.append({"args": args, **kwargs})
        yield SimpleNamespace(update=lambda **_values: None)

    monkeypatch.setattr(llm, "chat_model_name", lambda *_args, **_kwargs: "gpt-4.1")
    monkeypatch.setattr(llm.httpx, "AsyncClient", FakeAsyncClient)
    monkeypatch.setattr(llm, "llm_observation", fake_observation)

    result = await llm.call_openai_responses_with_files(
        operation="section_analysis_llm",
        name="llm_section_analysis",
        provider="azure_openai",
        settings=settings,
        system_text="Use the files.",
        user_text="Return JSON.",
        payload={"transcript": {"segments": [{"text": "hidden in file"}]}},
        file_inputs=[
            llm.LLMFileInput(
                filename="transcript.json",
                content_type="application/json",
                data=b'{"segments":[]}',
                description="Transcript",
            )
        ],
        max_tokens=200,
        prompt_version="test-v1",
        text_format=llm.section_response_text_format("tiktok", max_clips=2),
    )

    assert result.provider == "azure_openai"
    assert result.content == '{"clips": []}'
    assert posted["url"] == "https://example.openai.azure.com/openai/v1/responses"
    assert posted["headers"] == {"api-key": "azure-key", "Content-Type": "application/json"}
    assert posted["json"]["model"] == "gpt-4.1"
    content = posted["json"]["input"][0]["content"]
    assert content[0]["type"] == "input_file"
    assert content[0]["filename"] == "transcript.pdf"
    assert content[0]["file_data"].startswith("data:application/pdf;base64,")
    assert content[1] == {"type": "input_text", "text": "Return JSON."}
    assert posted["json"]["text"]["format"]["schema"]["properties"]["clips"]["maxItems"] == 2
    assert observations[0]["metadata"]["provider"] == "azure_openai"


@pytest.mark.asyncio
async def test_suggest_episode_title_uses_azure_file_inputs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    episode = SimpleNamespace(
        id="episode-1",
        title="Untitled episode",
    )
    context = SimpleNamespace(
        guest_name="Dr. Ada",
        guest_role="CTO",
        guest_company="ExampleCo",
        icp="B2B technology leaders",
        hot_topic="AI strategy",
        episode_plan=None,
    )
    segment = SimpleNamespace(
        start_seconds=0,
        end_seconds=35,
        text="AI strategy needs clear product outcomes.",
    )
    calls: list[dict[str, Any]] = []

    async def fake_call_openai_responses_with_files(**kwargs: Any) -> llm.LLMCallResult:
        calls.append(kwargs)
        return llm.LLMCallResult(
            content='{"title": "AI Strategy With Dr. Ada"}',
            raw_response=None,
            finish_reason="completed",
            usage_details=None,
            model="gpt-4.1",
            provider="azure_openai",
        )

    monkeypatch.setattr(
        llm,
        "call_openai_responses_with_files",
        fake_call_openai_responses_with_files,
    )

    title = await llm.suggest_episode_title(episode, context, [segment], "azure_openai")

    assert title == "AI Strategy With Dr. Ada"
    assert calls[0]["operation"] == "episode_title_generation"
    assert calls[0]["provider"] == "azure_openai"
    assert calls[0]["file_inputs"][0].filename == "transcript.pdf"
    assert calls[0]["file_inputs"][0].content_type == "application/pdf"
    assert "AI strategy needs clear product outcomes" in _pdf_text(calls[0]["file_inputs"][0].data)
    assert "AI strategy needs clear product outcomes" not in calls[0]["user_text"]
    assert calls[0]["text_format"]["name"] == "episode_title_output"
    assert calls[0]["payload"]["transcript_excerpt"] == segment.text
    assert calls[0]["payload"]["context"]["guest_name"] == "Dr. Ada"


@pytest.mark.asyncio
async def test_suggest_episode_title_uses_openai_file_inputs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    episode = SimpleNamespace(
        id="episode-1",
        title="Untitled episode",
    )
    context = SimpleNamespace(
        guest_name="Dr. Ada",
        guest_role="CTO",
        guest_company="ExampleCo",
        icp="B2B technology leaders",
        hot_topic="AI strategy",
        episode_plan=None,
    )
    segment = SimpleNamespace(
        start_seconds=0,
        end_seconds=35,
        text="AI strategy needs clear product outcomes.",
    )
    calls: list[dict[str, Any]] = []

    async def fake_call_openai_responses_with_files(**kwargs: Any) -> llm.LLMCallResult:
        calls.append(kwargs)
        return llm.LLMCallResult(
            content='{"title": "AI Strategy With Dr. Ada"}',
            raw_response=None,
            finish_reason="completed",
            usage_details=None,
            model="gpt-test",
            provider="openai",
        )

    monkeypatch.setattr(
        llm,
        "call_openai_responses_with_files",
        fake_call_openai_responses_with_files,
    )

    title = await llm.suggest_episode_title(episode, context, [segment], "openai")

    assert title == "AI Strategy With Dr. Ada"
    assert calls[0]["operation"] == "episode_title_generation"
    assert calls[0]["provider"] == "openai"
    assert calls[0]["file_inputs"][0].filename == "transcript.json"
    assert b"AI strategy needs clear product outcomes" in calls[0]["file_inputs"][0].data
    assert "AI strategy needs clear product outcomes" not in calls[0]["user_text"]
    assert calls[0]["text_format"]["name"] == "episode_title_output"


def test_section_response_text_format_is_platform_specific() -> None:
    text_format = llm.section_response_text_format("linkedin", max_clips=4)

    assert text_format["type"] == "json_schema"
    assert text_format["strict"] is True
    clips_schema = text_format["schema"]["properties"]["clips"]
    metadata_schema = clips_schema["items"]["properties"]["platform_metadata"]
    assert clips_schema["maxItems"] == 4
    assert metadata_schema["required"] == ["linkedin"]
    assert metadata_schema["properties"]["linkedin"]["required"] == [
        "title",
        "caption",
        "hashtags",
    ]


def test_section_user_prompt_uses_duration_range_not_exact_target() -> None:
    prompt = llm.section_user_prompt(
        {
            "section": {
                "key": "linkedin",
                "label": "LinkedIn",
                "target_platform": "linkedin",
                "target_count": 2,
                "duration_min_seconds": 45,
                "duration_max_seconds": 120,
                "focus": "business clarity",
            },
            "episode": {},
            "context": {},
            "request": {},
            "transcript": {"segments": []},
            "supporting_documents": [],
        }
    )

    assert "between 45 and 120 seconds inclusive" in prompt
    assert "do not target an exact duration" in prompt
    assert "input_json:" not in prompt
    assert "output_schema:" not in prompt
    assert "Score moments by" not in prompt
    assert "- target clip count: 2" in prompt


def test_section_user_prompt_uses_context_lines_for_file_inputs() -> None:
    prompt = llm.section_user_prompt(
        {
            "section": {
                "key": "linkedin",
                "label": "LinkedIn",
                "target_platform": "linkedin",
                "target_count": 2,
                "duration_min_seconds": 45,
                "duration_max_seconds": 120,
                "focus": "business clarity",
            },
            "episode": {"title": "Building Better AI"},
            "context": {},
            "request": {
                "custom_instructions": "Prefer moments about governance.",
                "sections": {"tiktok": {"enabled": True}},
            },
            "transcript": {"segment_count": 175, "duration_seconds": 2831.464},
            "supporting_documents": [],
        },
        file_manifest=[
            {
                "filename": "transcript.pdf",
                "content_type": "application/pdf",
                "description": "Exact transcript timeline.",
                "byte_length": 49359,
                "sha256": "abc123",
            }
        ],
    )

    assert "input_json:" not in prompt
    assert "output_schema:" not in prompt
    assert "Score moments by" not in prompt
    assert '"sections"' not in prompt
    assert "Section context:" in prompt
    assert "- target clip count: 2" in prompt
    assert "Transcript source:" in prompt
    assert "transcript.pdf (application/pdf)" in prompt
    assert "bytes=" not in prompt
    assert "sha256" not in prompt
    assert "Prefer moments about governance." in prompt


def _pdf_text(data: bytes) -> str:
    reader = PdfReader(BytesIO(data))
    return "\n".join(page.extract_text() or "" for page in reader.pages)
