from __future__ import annotations

import asyncio
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from loguru import logger

from app.core.config import Settings
from app.services.transcripts import ParsedSegment


class WhisperXUnavailable(RuntimeError):
    """Raised when whisperx is not installed."""


@dataclass(frozen=True)
class ParsedWord:
    segment_index: int
    word: str
    start_seconds: float
    end_seconds: float


# ---------------------------------------------------------------------------
# Model cache — each model keyed by its config so settings changes reload it
# ---------------------------------------------------------------------------
_cache_lock = threading.Lock()
_transcription_model: dict[str, Any] = {}   # key: "<model>:<device>:<compute_type>:<language>"
_align_models: dict[str, Any] = {}          # key: "<language>:<device>"
_diarization_model: dict[str, Any] = {}     # key: "<model_name>:<device>"


def _get_transcription_model(model_name: str, device: str, compute_type: str, language: str | None) -> Any:
    import whisperx
    key = f"{model_name}:{device}:{compute_type}:{language or 'auto'}"
    with _cache_lock:
        if key not in _transcription_model:
            logger.info("WhisperX loading transcription model key={}", key)
            _transcription_model[key] = whisperx.load_model(
                model_name, device, compute_type=compute_type, language=language
            )
            logger.info("WhisperX transcription model loaded key={}", key)
        return _transcription_model[key]


def _get_align_model(language: str, device: str) -> tuple[Any, Any]:
    import whisperx
    key = f"{language}:{device}"
    with _cache_lock:
        if key not in _align_models:
            logger.info("WhisperX loading alignment model key={}", key)
            _align_models[key] = whisperx.load_align_model(language_code=language, device=device)
            logger.info("WhisperX alignment model loaded key={}", key)
        return _align_models[key]


def _get_diarization_model(model_name: str, token: str, device: str) -> Any:
    from whisperx.diarize import DiarizationPipeline
    key = f"{model_name}:{device}"
    with _cache_lock:
        if key not in _diarization_model:
            logger.info("WhisperX loading diarization model key={}", key)
            _diarization_model[key] = DiarizationPipeline(
                model_name=model_name,
                token=token,
                device=device,
            )
            logger.info("WhisperX diarization model loaded key={}", key)
        return _diarization_model[key]


def _run_whisperx(
    path: Path,
    settings: Settings,
    progress_cb: "Callable[[str, int], None] | None" = None,
) -> tuple[list[ParsedSegment], list[ParsedWord]]:
    """Blocking WhisperX transcription — call via asyncio.to_thread."""
    from collections.abc import Callable  # noqa: F401 — type hint only

    def _step(label: str, pct: int) -> None:
        logger.info("WhisperX step={} progress={}", label, pct)
        if progress_cb:
            progress_cb(label, pct)

    try:
        import whisperx  # lazy import — heavy dependency
    except ImportError as exc:
        raise WhisperXUnavailable(
            "whisperx is not installed. Run: pip install whisperx"
        ) from exc

    device = settings.whisperx_device
    compute_type = settings.whisperx_compute_type
    model_name = settings.whisperx_model
    language = settings.whisperx_language.strip() or None

    logger.info(
        "WhisperX transcribing path={} model={} device={} compute_type={} language={}",
        path,
        model_name,
        device,
        compute_type,
        language or "auto",
    )

    # Step 1: transcribe
    _step("Loading transcription model", 10)
    model = _get_transcription_model(model_name, device, compute_type, language)
    _step("Transcribing audio", 20)
    audio = whisperx.load_audio(str(path))
    result = model.transcribe(audio, batch_size=16, language=language)
    detected_language = result.get("language", language or "en")
    logger.info("WhisperX transcription done segment_count={} language={}", len(result["segments"]), detected_language)

    # Step 2: word-level alignment
    _step("Aligning words", 45)
    align_model, align_metadata = _get_align_model(detected_language, device)
    result = whisperx.align(result["segments"], align_model, align_metadata, audio, device)
    total_words_after_align = sum(len(s.get("words", [])) for s in result["segments"])
    logger.info(
        "WhisperX word alignment done aligned_segments={} total_words={}",
        len(result["segments"]),
        total_words_after_align,
    )

    # Step 3: optional speaker diarization
    if settings.whisperx_diarize and settings.huggingface_token:
        from whisperx.diarize import assign_word_speakers
        _step("Identifying speakers", 65)
        logger.info("WhisperX diarizing with pyannote model={}", settings.whisperx_diarize_model)
        diarize_model = _get_diarization_model(
            settings.whisperx_diarize_model, settings.huggingface_token, device
        )
        diarize_segments = diarize_model(audio)
        result = assign_word_speakers(diarize_segments, result)
        logger.info("WhisperX diarization done")
    elif settings.whisperx_diarize:
        logger.warning("WhisperX diarization requested but HUGGINGFACE_TOKEN not set; skipping")

    _step("Building output", 78)
    return _build_output(result["segments"])


def _build_output(
    raw_segments: list[dict],
) -> tuple[list[ParsedSegment], list[ParsedWord]]:
    segments: list[ParsedSegment] = []
    words: list[ParsedWord] = []
    skipped_segments = 0
    skipped_words = 0

    logger.debug("WhisperX _build_output raw_segment_count={}", len(raw_segments))

    for seg_index, seg in enumerate(raw_segments):
        start = round(float(seg.get("start", 0)), 3)
        end = round(float(seg.get("end", start + 1)), 3)
        text = str(seg.get("text", "")).strip()
        raw_words = seg.get("words", [])

        if not text:
            skipped_segments += 1
            logger.debug("WhisperX skipping empty segment seg_index={} start={}", seg_index, start)
            continue

        speaker = seg.get("speaker") or None

        segments.append(
            ParsedSegment(
                start_seconds=max(0.0, start),
                end_seconds=max(start + 0.1, end),
                text=text,
                speaker=speaker,
            )
        )

        logger.debug(
            "WhisperX segment seg_index={} start={} end={} speaker={} text_preview={!r} raw_word_count={}",
            seg_index,
            start,
            end,
            speaker or "none",
            text[:60],
            len(raw_words),
        )

        seg_word_count = 0
        for w in raw_words:
            word_text = str(w.get("word", "")).strip()
            w_start = w.get("start")
            w_end = w.get("end")
            if not word_text or w_start is None or w_end is None:
                skipped_words += 1
                logger.debug(
                    "WhisperX skipping word with missing data seg_index={} word={!r} start={} end={}",
                    seg_index,
                    word_text,
                    w_start,
                    w_end,
                )
                continue
            words.append(
                ParsedWord(
                    segment_index=seg_index,
                    word=word_text,
                    start_seconds=round(float(w_start), 3),
                    end_seconds=round(float(w_end), 3),
                )
            )
            seg_word_count += 1

        if len(raw_words) > 0 and seg_word_count == 0:
            logger.warning(
                "WhisperX segment had {} raw words but 0 kept — all missing timestamps seg_index={} text={!r}",
                len(raw_words),
                seg_index,
                text[:60],
            )

    logger.info(
        "WhisperX _build_output done segments_kept={} segments_skipped={} words_kept={} words_skipped={}",
        len(segments),
        skipped_segments,
        len(words),
        skipped_words,
    )

    if len(words) == 0 and len(segments) > 0:
        logger.warning(
            "WhisperX produced {} segments but 0 words — "
            "alignment may have failed or audio language is unsupported",
            len(segments),
        )

    return segments, words


async def transcribe_with_whisperx(
    path: Path,
    settings: Settings,
    progress_cb: "Callable[[str, int], None] | None" = None,
) -> tuple[list[ParsedSegment], list[ParsedWord]]:
    """Async wrapper — runs blocking WhisperX work in a thread pool."""
    from collections.abc import Callable  # noqa: F401 — type hint only
    segments, words = await asyncio.to_thread(_run_whisperx, path, settings, progress_cb)
    logger.info(
        "WhisperX complete path={} segments={} words={}",
        path,
        len(segments),
        len(words),
    )
    return segments, words
