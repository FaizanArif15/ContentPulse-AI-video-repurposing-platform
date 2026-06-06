from __future__ import annotations

from pathlib import Path

from loguru import logger

from app.core.config import Settings, get_settings
from app.services.transcripts import ParsedSegment
from app.services.whisperx_transcription import ParsedWord, WhisperXUnavailable, transcribe_with_whisperx


class AudioTranscriptionUnavailable(RuntimeError):
    """Raised when audio transcription is intentionally skipped due to missing config."""


TRANSCRIBABLE_SUFFIXES = {".mp3", ".mp4", ".mpeg", ".mpga", ".m4a", ".wav", ".webm"}
TRANSCRIBABLE_CONTENT_TYPES = {
    "audio/mpeg",
    "audio/mp3",
    "audio/mp4",
    "audio/mpga",
    "audio/m4a",
    "audio/wav",
    "audio/x-wav",
    "audio/webm",
    "video/mp4",
    "video/webm",
}


def is_transcribable_upload(filename: str | None, content_type: str | None) -> bool:
    suffix = Path(filename or "").suffix.lower()
    normalized_content_type = (content_type or "").split(";")[0].strip().lower()
    return (
        suffix in TRANSCRIBABLE_SUFFIXES
        or normalized_content_type.startswith("audio/")
        or normalized_content_type in TRANSCRIBABLE_CONTENT_TYPES
    )


async def transcribe_audio_file(
    path: Path,
    content_type: str | None = None,
    settings: Settings | None = None,
    progress_cb: "Callable[[str, int], None] | None" = None,
) -> tuple[list[ParsedSegment], list[ParsedWord] | None]:
    from collections.abc import Callable  # noqa: F401 — type hint only
    settings = settings or get_settings()
    logger.info("Transcribing with WhisperX path={}", path)
    try:
        segments, words = await transcribe_with_whisperx(path, settings, progress_cb)
        return segments, words
    except WhisperXUnavailable as exc:
        raise AudioTranscriptionUnavailable(str(exc)) from exc
