from __future__ import annotations

from contextlib import contextmanager
from types import SimpleNamespace
from typing import Any

from app.services import observability


def test_observation_skips_non_llm_spans(monkeypatch) -> None:
    settings = SimpleNamespace(langfuse_enabled=True, langfuse_configured=True)
    prepared = False

    def fail_if_prepared(_settings):
        nonlocal prepared
        prepared = True

    monkeypatch.setattr(observability, "get_settings", lambda: settings)
    monkeypatch.setattr(observability, "_prepare_langfuse_environment", fail_if_prepared)

    with observability.observation("render_clip", as_type="span") as span:
        span.update(output={"ignored": True})

    assert isinstance(span, observability.NoopObservation)
    assert prepared is False


def test_llm_observation_uses_generation_type(monkeypatch) -> None:
    captured: dict[str, Any] = {}

    @contextmanager
    def fake_observation(name: str, **kwargs: Any):
        captured["name"] = name
        captured.update(kwargs)
        yield SimpleNamespace(update=lambda **_values: None)

    monkeypatch.setattr(observability, "observation", fake_observation)

    with observability.llm_observation("llm_section_analysis", as_type="span"):
        pass

    assert captured["name"] == "llm_section_analysis"
    assert captured["as_type"] == observability.LANGFUSE_LLM_OBSERVATION_TYPE
