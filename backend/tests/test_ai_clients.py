from types import SimpleNamespace

from app.services.ai_clients import effective_chat_provider, provider_status


def make_settings(**overrides):
    defaults = {
        "ai_provider": "azure_openai",
        "ai_provider_options": ["azure_openai", "openai"],
        "resolved_azure_openai_endpoint": None,
        "resolved_azure_openai_api_key": None,
        "resolved_azure_openai_chat_deployment": None,
        "resolved_azure_openai_transcription_deployment": None,
        "openai_api_key": None,
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def test_provider_status_prefers_openai_when_azure_chat_is_incomplete() -> None:
    settings = make_settings(openai_api_key="sk-test")

    status = provider_status(settings)

    assert status["default_provider"] == "openai"
    assert status["openai_configured"] is True
    assert status["azure_openai_configured"] is False


def test_effective_chat_provider_falls_back_to_configured_openai() -> None:
    settings = make_settings(openai_api_key="sk-test")

    assert effective_chat_provider(settings, "azure_openai") == "openai"


def test_effective_chat_provider_falls_back_to_configured_azure() -> None:
    settings = make_settings(
        ai_provider="openai",
        resolved_azure_openai_endpoint="https://example.openai.azure.com/",
        resolved_azure_openai_api_key="azure-key",
        resolved_azure_openai_chat_deployment="chat-deployment",
    )

    assert effective_chat_provider(settings, "openai") == "azure_openai"
