from __future__ import annotations

from typing import Any

from loguru import logger

from app.core.config import Settings


def provider_status(settings: Settings) -> dict[str, Any]:
    azure_openai_configured = bool(
        settings.resolved_azure_openai_endpoint
        and settings.resolved_azure_openai_api_key
        and settings.resolved_azure_openai_chat_deployment
    )
    openai_configured = bool(settings.openai_api_key)
    ollama_configured = bool(settings.ollama_base_url and settings.ollama_model)
    env_provider = settings.ai_provider  # explicitly set in .env, or pydantic default

    # If AI_PROVIDER is explicitly set in .env and that provider is configured, honour it.
    # Otherwise: try OpenAI first, then Azure, then Ollama, then fall back to the env/default value.
    if env_provider == "openai" and openai_configured:
        default_provider = "openai"
    elif env_provider == "azure_openai" and azure_openai_configured:
        default_provider = "azure_openai"
    elif env_provider == "ollama" and ollama_configured:
        default_provider = "ollama"
    elif openai_configured:
        default_provider = "openai"
    elif azure_openai_configured:
        default_provider = "azure_openai"
    elif ollama_configured:
        default_provider = "ollama"
    else:
        default_provider = env_provider

    status = {
        "default_provider": default_provider,
        "providers": settings.ai_provider_options,
        "azure_openai_configured": azure_openai_configured,
        "azure_openai_transcription_configured": bool(
            settings.resolved_azure_openai_endpoint
            and settings.resolved_azure_openai_api_key
            and settings.resolved_azure_openai_transcription_deployment
        ),
        "openai_configured": openai_configured,
        "ollama_configured": ollama_configured,
    }
    logger.info(
        "Provider status default_provider={} azure_configured={} openai_configured={} ollama_configured={}",
        status["default_provider"],
        status["azure_openai_configured"],
        status["openai_configured"],
        status["ollama_configured"],
    )
    return status


def resolve_provider(settings: Settings, requested: str | None = None) -> str:
    status = provider_status(settings)
    if requested == "openai" and status["openai_configured"]:
        return "openai"
    if requested == "azure_openai" and status["azure_openai_configured"]:
        return "azure_openai"
    if requested == "ollama" and status["ollama_configured"]:
        return "ollama"
    return str(status["default_provider"])


def effective_chat_provider(settings: Settings, requested: str | None = None) -> str:
    status = provider_status(settings)
    if requested == "openai" and status["openai_configured"]:
        return "openai"
    if requested == "azure_openai" and status["azure_openai_configured"]:
        return "azure_openai"
    if requested == "ollama" and status["ollama_configured"]:
        return "ollama"
    return str(status["default_provider"])


def make_chat_client(settings: Settings, provider: str | None = None):
    selected = provider or settings.ai_provider
    logger.info("Creating chat client provider={}", selected)
    try:
        from openai import AsyncAzureOpenAI, AsyncOpenAI
    except ImportError as exc:
        logger.exception("OpenAI SDK import failed")
        raise RuntimeError("Install backend dependencies with uv sync before using live AI providers") from exc

    if selected == "openai":
        if not settings.openai_api_key:
            logger.warning("OpenAI client requested but OPENAI_API_KEY is missing")
            raise RuntimeError("OPENAI_API_KEY is required for the OpenAI provider")
        return AsyncOpenAI(api_key=settings.openai_api_key)

    if selected == "ollama":
        if not settings.ollama_base_url:
            logger.warning("Ollama client requested but OLLAMA_BASE_URL is missing")
            raise RuntimeError("OLLAMA_BASE_URL is required for the Ollama provider")
        logger.debug("Ollama client configured base_url={}", settings.ollama_base_url)
        return AsyncOpenAI(base_url=f"{settings.ollama_base_url.rstrip('/')}/v1", api_key="ollama")

    if not settings.resolved_azure_openai_endpoint or not settings.resolved_azure_openai_api_key:
        logger.warning("Azure OpenAI client requested but endpoint or API key is missing")
        raise RuntimeError("AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_API_KEY are required for Azure OpenAI")
    logger.debug(
        "Azure OpenAI client configured endpoint={} api_version={}",
        settings.resolved_azure_openai_endpoint,
        settings.resolved_azure_openai_api_version,
    )
    return AsyncAzureOpenAI(
        api_key=settings.resolved_azure_openai_api_key,
        azure_endpoint=settings.resolved_azure_openai_endpoint,
        api_version=settings.resolved_azure_openai_api_version,
    )


def chat_model_name(settings: Settings, provider: str | None = None) -> str:
    selected = provider or settings.ai_provider
    if selected == "openai":
        model = (settings.openai_model or "").strip()
        if not model:
            raise RuntimeError("OPENAI_MODEL is required when using the OpenAI provider")
        logger.info("LLM call provider={} model={}", selected, model)
        return model
    if selected == "ollama":
        model = (settings.ollama_model or "").strip()
        if not model:
            raise RuntimeError("OLLAMA_MODEL is required when using the Ollama provider")
        logger.info("LLM call provider={} model={}", selected, model)
        return model
    if not settings.resolved_azure_openai_chat_deployment:
        logger.warning("Azure OpenAI chat deployment missing")
        raise RuntimeError("AZURE_OPENAI_CHAT_DEPLOYMENT is required for Azure OpenAI chat calls")
    logger.info("LLM call provider={} model={}", selected, settings.resolved_azure_openai_chat_deployment)
    return settings.resolved_azure_openai_chat_deployment
