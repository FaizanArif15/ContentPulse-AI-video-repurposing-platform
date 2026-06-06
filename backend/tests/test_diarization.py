"""
Unit tests for speaker diarization in WhisperX transcription.

All tests are offline — no real audio, no real models, no HuggingFace calls.
"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from app.services.whisperx_transcription import _build_output, _run_whisperx


# ---------------------------------------------------------------------------
# _build_output — speaker label handling
# ---------------------------------------------------------------------------

def test_build_output_stores_speaker_on_segment() -> None:
    raw = [
        {"start": 0.0, "end": 5.0, "text": "Hello world.", "speaker": "SPEAKER_00", "words": []},
    ]
    segments, _ = _build_output(raw)

    assert len(segments) == 1
    assert segments[0].speaker == "SPEAKER_00"
    assert segments[0].text == "Hello world."


def test_build_output_no_speaker_is_none() -> None:
    raw = [
        {"start": 0.0, "end": 5.0, "text": "Hello world.", "words": []},
    ]
    segments, _ = _build_output(raw)

    assert segments[0].speaker is None
    assert segments[0].text == "Hello world."


def test_build_output_multiple_speakers_stored_per_segment() -> None:
    raw = [
        {"start": 0.0, "end": 4.0, "text": "I think AI is great.", "speaker": "SPEAKER_00", "words": []},
        {"start": 4.0, "end": 8.0, "text": "I agree completely.", "speaker": "SPEAKER_01", "words": []},
        {"start": 8.0, "end": 12.0, "text": "Let me add something.", "speaker": "SPEAKER_00", "words": []},
    ]
    segments, _ = _build_output(raw)

    assert len(segments) == 3
    assert segments[0].speaker == "SPEAKER_00"
    assert segments[1].speaker == "SPEAKER_01"
    assert segments[2].speaker == "SPEAKER_00"
    assert segments[0].text == "I think AI is great."
    assert segments[1].text == "I agree completely."


def test_build_output_none_speaker_is_none() -> None:
    raw = [
        {"start": 0.0, "end": 5.0, "text": "No speaker here.", "speaker": None, "words": []},
    ]
    segments, _ = _build_output(raw)

    assert segments[0].speaker is None


def test_build_output_empty_speaker_is_none() -> None:
    raw = [
        {"start": 0.0, "end": 5.0, "text": "Empty speaker.", "speaker": "", "words": []},
    ]
    segments, _ = _build_output(raw)

    assert segments[0].speaker is None


def test_build_output_mixed_speaker_and_no_speaker_segments() -> None:
    raw = [
        {"start": 0.0, "end": 4.0, "text": "With speaker.", "speaker": "SPEAKER_00", "words": []},
        {"start": 4.0, "end": 8.0, "text": "Without speaker.", "words": []},
    ]
    segments, _ = _build_output(raw)

    assert segments[0].speaker == "SPEAKER_00"
    assert segments[1].speaker is None
    assert segments[0].text == "With speaker."
    assert segments[1].text == "Without speaker."


# ---------------------------------------------------------------------------
# _run_whisperx — diarization enabled/disabled branching
# ---------------------------------------------------------------------------

def _make_settings(*, diarize: bool, token: str | None, diarize_model: str = "pyannote/speaker-diarization-3.1") -> Any:
    return SimpleNamespace(
        whisperx_device="cpu",
        whisperx_compute_type="float32",
        whisperx_model="base",
        whisperx_language="en",
        whisperx_diarize=diarize,
        whisperx_diarize_model=diarize_model,
        huggingface_token=token,
    )


def _fake_whisperx_module(diarize_pipeline=None):
    """Build a fake whisperx module with controllable diarization."""
    fake_model = MagicMock()
    fake_model.transcribe.return_value = {
        "segments": [{"start": 0.0, "end": 5.0, "text": "Hello.", "words": []}],
        "language": "en",
    }

    fake_align_model = MagicMock()
    fake_align_metadata = MagicMock()

    fake_wx = MagicMock()
    fake_wx.load_model.return_value = fake_model
    fake_wx.load_audio.return_value = MagicMock()
    fake_wx.load_align_model.return_value = (fake_align_model, fake_align_metadata)
    fake_wx.align.return_value = {
        "segments": [{"start": 0.0, "end": 5.0, "text": "Hello.", "words": []}]
    }

    return fake_wx


def test_run_whisperx_calls_diarization_when_enabled_with_token(tmp_path: Path) -> None:
    audio_file = tmp_path / "episode.mp3"
    audio_file.write_bytes(b"fake audio")
    settings = _make_settings(diarize=True, token="hf_test_token")

    fake_wx = _fake_whisperx_module()
    fake_pipeline_instance = MagicMock()
    fake_pipeline_instance.return_value = MagicMock()  # diarize_segments
    fake_diarize_module = MagicMock()
    fake_diarize_module.DiarizationPipeline = MagicMock(return_value=fake_pipeline_instance)
    fake_diarize_module.assign_word_speakers = MagicMock(return_value={
        "segments": [{"start": 0.0, "end": 5.0, "text": "Hello.", "speaker": "SPEAKER_00", "words": []}]
    })

    with patch.dict("sys.modules", {"whisperx": fake_wx, "whisperx.diarize": fake_diarize_module}):
        segments, _ = _run_whisperx(audio_file, settings)

    fake_diarize_module.DiarizationPipeline.assert_called_once_with(
        model_name="pyannote/speaker-diarization-3.1",
        token="hf_test_token",
        device="cpu",
    )
    fake_diarize_module.assign_word_speakers.assert_called_once()
    assert segments[0].speaker == "SPEAKER_00"
    assert segments[0].text == "Hello."


def test_run_whisperx_skips_diarization_when_token_missing(tmp_path: Path) -> None:
    audio_file = tmp_path / "episode.mp3"
    audio_file.write_bytes(b"fake audio")
    settings = _make_settings(diarize=True, token=None)

    fake_wx = _fake_whisperx_module()
    fake_diarize_module = MagicMock()

    with patch.dict("sys.modules", {"whisperx": fake_wx, "whisperx.diarize": fake_diarize_module}):
        segments, _ = _run_whisperx(audio_file, settings)

    # DiarizationPipeline must NOT be instantiated
    fake_diarize_module.DiarizationPipeline.assert_not_called()
    assert segments[0].speaker is None
    assert segments[0].text == "Hello."


def test_run_whisperx_skips_diarization_when_disabled(tmp_path: Path) -> None:
    audio_file = tmp_path / "episode.mp3"
    audio_file.write_bytes(b"fake audio")
    settings = _make_settings(diarize=False, token="hf_test_token")

    fake_wx = _fake_whisperx_module()
    fake_diarize_module = MagicMock()

    with patch.dict("sys.modules", {"whisperx": fake_wx, "whisperx.diarize": fake_diarize_module}):
        segments, _ = _run_whisperx(audio_file, settings)

    fake_diarize_module.DiarizationPipeline.assert_not_called()
    assert segments[0].speaker is None
    assert segments[0].text == "Hello."


def test_run_whisperx_diarization_uses_correct_submodule_not_top_level(tmp_path: Path) -> None:
    """Regression: whisperx 3.8.6 does not expose DiarizationPipeline at top level."""
    audio_file = tmp_path / "episode.mp3"
    audio_file.write_bytes(b"fake audio")
    settings = _make_settings(diarize=True, token="hf_token")

    fake_wx = _fake_whisperx_module()
    # Top-level whisperx has NO DiarizationPipeline (mimics real 3.8.6 behaviour)
    del fake_wx.DiarizationPipeline

    fake_diarize_module = MagicMock()
    fake_diarize_module.DiarizationPipeline = MagicMock(return_value=MagicMock())
    fake_diarize_module.assign_word_speakers = MagicMock(return_value={
        "segments": [{"start": 0.0, "end": 5.0, "text": "Hello.", "speaker": "SPEAKER_00", "words": []}]
    })

    with patch.dict("sys.modules", {"whisperx": fake_wx, "whisperx.diarize": fake_diarize_module}):
        # Should NOT raise AttributeError
        segments, _ = _run_whisperx(audio_file, settings)

    assert segments[0].speaker == "SPEAKER_00"
    assert segments[0].text == "Hello."
