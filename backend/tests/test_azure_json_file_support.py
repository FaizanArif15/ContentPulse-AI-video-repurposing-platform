"""
Live test — checks whether the configured Azure OpenAI deployment accepts .json file inputs.

Run manually:
    uv run pytest tests/test_azure_json_file_support.py -v -s

Requires a real .env with AZURE_OPENAI_* configured. Skipped automatically if not configured.
"""
from __future__ import annotations

import json

import httpx
import pytest

from app.core.config import get_settings
from app.services.llm import responses_endpoint_url, responses_headers, chat_model_name
from app.services.llm_files import openai_responses_file_part, LLMFileInput


def _make_file_part(filename: str, content_type: str, data: bytes) -> dict:
    return openai_responses_file_part(
        LLMFileInput(
            filename=filename,
            content_type=content_type,
            data=data,
            description="Test file",
        )
    )


def _minimal_request(model: str, file_part: dict) -> dict:
    return {
        "model": model,
        "instructions": "You are a helpful assistant.",
        "input": [
            {
                "role": "user",
                "content": [
                    file_part,
                    {"type": "input_text", "text": "Reply with just: OK"},
                ],
            }
        ],
        "max_output_tokens": 16,
    }


@pytest.fixture
def azure_settings():
    settings = get_settings()
    if not getattr(settings, "resolved_azure_openai_endpoint", None):
        pytest.skip("Azure OpenAI not configured — set AZURE_OPENAI_* in .env")
    if not getattr(settings, "resolved_azure_openai_api_key", None):
        pytest.skip("AZURE_OPENAI_API_KEY not configured")
    return settings


@pytest.mark.asyncio
async def test_azure_accepts_json_file(azure_settings) -> None:
    """Send a .json file to Azure Responses API and assert it is accepted (status 200)."""
    settings = azure_settings
    url = responses_endpoint_url(settings, "azure_openai")
    headers = responses_headers(settings, "azure_openai")
    model = chat_model_name(settings, "azure_openai")

    json_data = json.dumps({"segments": [{"index": 1, "start_seconds": 0.0, "end_seconds": 5.0, "text": "Hello world"}]}).encode()
    file_part = _make_file_part("transcript.json", "application/json", json_data)
    body = _minimal_request(model, file_part)

    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(url, headers=headers, json=body)

    print(f"\nStatus: {response.status_code}")
    print(f"Body: {response.text[:500]}")

    assert response.status_code == 200, (
        f"Azure rejected .json file — status {response.status_code}: {response.text[:500]}"
    )


@pytest.mark.asyncio
async def test_azure_accepts_pdf_file(azure_settings) -> None:
    """Baseline — confirm Azure accepts .pdf (should always pass)."""
    from app.services.llm_files import azure_text_file_input

    settings = azure_settings
    url = responses_endpoint_url(settings, "azure_openai")
    headers = responses_headers(settings, "azure_openai")
    model = chat_model_name(settings, "azure_openai")

    file_input = azure_text_file_input(
        filename="transcript.pdf",
        text='{"segments": [{"index": 1, "start_seconds": 0.0, "end_seconds": 5.0, "text": "Hello world"}]}',
        description="Test transcript",
    )
    file_part = openai_responses_file_part(file_input)
    body = _minimal_request(model, file_part)

    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(url, headers=headers, json=body)

    print(f"\nStatus: {response.status_code}")
    print(f"Body: {response.text[:500]}")

    assert response.status_code == 200, (
        f"Azure rejected .pdf file — status {response.status_code}: {response.text[:500]}"
    )
