"""
Standalone WhisperX test script — calls _run_whisperx directly (no asyncio).

Usage:
    python scripts/test_whisperx.py <audio_file> [language]

Examples:
    python scripts/test_whisperx.py audio.wav
    python scripts/test_whisperx.py audio.wav en
    python scripts/test_whisperx.py audio.wav en --model large-v2
"""

import sys
from pathlib import Path
from loguru import logger

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main() -> None:
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    audio_path = Path(sys.argv[1]).resolve()
    if not audio_path.exists():
        print(f"File not found: {audio_path}")
        sys.exit(1)

    # Optional positional: language code e.g. "en"
    language_arg = sys.argv[2] if len(sys.argv) > 2 and not sys.argv[2].startswith("--") else None

    # Optional --model override
    model_override = None
    for i, arg in enumerate(sys.argv):
        if arg == "--model" and i + 1 < len(sys.argv):
            model_override = sys.argv[i + 1]

    logger.remove()
    logger.add(sys.stdout, level="DEBUG", format="{time:HH:mm:ss} | {level:<8} | {message}")

    from app.core.config import get_settings
    from app.services.whisperx_transcription import _run_whisperx

    settings = get_settings()

    # Apply overrides
    if language_arg:
        object.__setattr__(settings, "whisperx_language", language_arg) if hasattr(settings, "__slots__") else setattr(settings, "whisperx_language", language_arg)
    if model_override:
        setattr(settings, "whisperx_model", model_override)

    # Re-read after possible override
    language_label = getattr(settings, "whisperx_language", None) or "auto-detect"

    logger.info("=== WhisperX Test ===")
    logger.info("Audio file : {}", audio_path)
    logger.info("Model      : {}", settings.whisperx_model)
    logger.info("Device     : {}", settings.whisperx_device)
    logger.info("Compute    : {}", settings.whisperx_compute_type)
    logger.info("Language   : {}", language_label)
    logger.info("Diarize    : {}", settings.whisperx_diarize)
    logger.info("====================")
    logger.info("Running — this takes a few minutes on CPU, be patient...")

    segments, words = _run_whisperx(audio_path, settings)

    # ── Sentence-level output ─────────────────────────────────────────
    print("\n" + "=" * 70)
    print(f"SENTENCE-LEVEL SEGMENTS  ({len(segments)} total)")
    print("=" * 70)
    for i, seg in enumerate(segments):
        print(f"[{i:03d}] {seg.start_seconds:8.3f}s → {seg.end_seconds:8.3f}s  {seg.text}")

    # ── Word-level output ─────────────────────────────────────────────
    print("\n" + "=" * 70)
    print(f"WORD-LEVEL TIMESTAMPS  ({len(words)} total, showing first 60)")
    print("=" * 70)
    for w in words[:60]:
        print(f"  [seg {w.segment_index:03d}] {w.start_seconds:8.3f}s → {w.end_seconds:8.3f}s  {w.word!r}")
    if len(words) > 60:
        print(f"  ... and {len(words) - 60} more words")

    # ── Summary ──────────────────────────────────────────────────────
    print("\n" + "=" * 70)
    print("SUMMARY")
    print("=" * 70)
    print(f"  Segments          : {len(segments)}")
    print(f"  Words             : {len(words)}")
    if segments:
        duration = segments[-1].end_seconds - segments[0].start_seconds
        print(f"  Audio duration    : {duration:.1f}s  ({duration/60:.1f} min)")
        print(f"  Avg words/segment : {len(words)/len(segments):.1f}")
    if len(words) == 0 and len(segments) > 0:
        print("\n  WARNING: 0 words produced.")
        print("  Possible causes:")
        print("    - Language not supported by wav2vec2 alignment model")
        print("    - All word timestamps were missing in the WhisperX output")
        print("    - Try passing the language explicitly: python test_whisperx.py audio.wav en")


if __name__ == "__main__":
    main()
