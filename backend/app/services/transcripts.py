from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass

from loguru import logger


LABEL_TS_RE = re.compile(
    r"^(?P<speaker>.*?)\s*\((?P<ts>\d{1,2}:\d{2}(?::\d{2})?(?:[\.,]\d{1,3})?)\)\s*$"
)
INLINE_TS_RE = re.compile(
    r"^(?P<ts>\d{1,2}:\d{2}(?::\d{2})?(?:[\.,]\d{1,3})?)\s*[-–—:]\s*(?P<text>.+)$"
)
RANGE_RE = re.compile(
    r"(?P<start>\d{1,2}:\d{2}(?::\d{2})?(?:[\.,]\d{1,3})?)\s*-->\s*"
    r"(?P<end>\d{1,2}:\d{2}(?::\d{2})?(?:[\.,]\d{1,3})?)"
)


@dataclass(frozen=True)
class ParsedSegment:
    start_seconds: float
    end_seconds: float
    text: str
    speaker: str | None = None


def timestamp_to_seconds(raw: str) -> float:
    clean = raw.strip().replace(",", ".")
    parts = clean.split(":")
    if len(parts) == 2:
        minutes, seconds = parts
        return int(minutes) * 60 + float(seconds)
    if len(parts) == 3:
        hours, minutes, seconds = parts
        return int(hours) * 3600 + int(minutes) * 60 + float(seconds)
    raise ValueError(f"Unsupported timestamp: {raw}")


def seconds_to_timestamp(seconds: float) -> str:
    seconds = max(0, seconds)
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = seconds % 60
    if hours:
        return f"{hours:02d}:{minutes:02d}:{secs:06.3f}"
    return f"{minutes:02d}:{secs:06.3f}"


def parse_transcript(content: str, source_format: str = "txt") -> list[ParsedSegment]:
    source_format = source_format.lower().strip(".")
    logger.info("Parsing transcript source_format={} content_length={}", source_format, len(content))
    if source_format == "csv":
        segments = _parse_csv(content)
    elif "-->" in content or source_format in {"vtt", "srt"}:
        segments = _parse_timed_cues(content)
    else:
        segments = _parse_riverside_txt(content)

    if not segments:
        logger.info("Transcript parser found no timed segments, falling back to untimed text")
        segments = _parse_untimed_text(content)
    finalized = _finalize_end_times(segments)
    logger.info("Transcript parsed source_format={} segment_count={}", source_format, len(finalized))
    return finalized


def _parse_csv(content: str) -> list[ParsedSegment]:
    reader = csv.DictReader(io.StringIO(content))
    segments: list[ParsedSegment] = []
    for row in reader:
        start_raw = row.get("start") or row.get("start_time") or row.get("timestamp")
        text = row.get("text") or row.get("transcript") or row.get("content")
        if not start_raw or not text:
            continue
        end_raw = row.get("end") or row.get("end_time")
        start = timestamp_to_seconds(start_raw)
        end = timestamp_to_seconds(end_raw) if end_raw else start + _estimate_duration(text)
        segments.append(
            ParsedSegment(
                start_seconds=start,
                end_seconds=end,
                text=_clean_text(text),
            )
        )
    logger.debug("CSV transcript parser produced segments={}", len(segments))
    return segments


def _parse_timed_cues(content: str) -> list[ParsedSegment]:
    normalized = content.replace("\r\n", "\n").replace("\r", "\n")
    blocks = re.split(r"\n\s*\n", normalized)
    segments: list[ParsedSegment] = []
    for block in blocks:
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        if not lines:
            continue
        range_line_index = next((i for i, line in enumerate(lines) if "-->" in line), None)
        if range_line_index is None:
            continue
        match = RANGE_RE.search(lines[range_line_index])
        if not match:
            continue
        body = " ".join(lines[range_line_index + 1 :])
        segments.append(
            ParsedSegment(
                start_seconds=timestamp_to_seconds(match.group("start")),
                end_seconds=timestamp_to_seconds(match.group("end")),
                text=_clean_text(body),
            )
        )
    parsed = [segment for segment in segments if segment.text]
    logger.debug("Timed cue transcript parser produced segments={}", len(parsed))
    return parsed


def _parse_riverside_txt(content: str) -> list[ParsedSegment]:
    lines = content.replace("\r\n", "\n").replace("\r", "\n").splitlines()
    segments: list[ParsedSegment] = []
    start: float | None = None
    current_speaker: str | None = None
    buffer: list[str] = []

    def flush() -> None:
        nonlocal buffer, start
        if start is None:
            buffer = []
            return
        text = _clean_text(" ".join(buffer))
        if text:
            segments.append(
                ParsedSegment(
                    start_seconds=start,
                    end_seconds=start + _estimate_duration(text),
                    text=text,
                    speaker=current_speaker or None,
                )
            )
        buffer = []

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        label_match = LABEL_TS_RE.match(stripped)
        inline_match = INLINE_TS_RE.match(stripped)
        if label_match:
            flush()
            start = timestamp_to_seconds(label_match.group("ts"))
            speaker_raw = label_match.group("speaker").strip()
            current_speaker = speaker_raw if speaker_raw else None
        elif inline_match:
            flush()
            start = timestamp_to_seconds(inline_match.group("ts"))
            buffer = [inline_match.group("text")]
        else:
            buffer.append(stripped)
    flush()
    named = sum(1 for s in segments if s.speaker)
    logger.debug(
        "Riverside transcript parser produced segments={} named_speakers={}",
        len(segments), named,
    )
    return segments


def has_named_speakers(segments: list[ParsedSegment]) -> bool:
    """Return True if at least one segment has a non-generic speaker name."""
    for seg in segments:
        if seg.speaker and not seg.speaker.upper().startswith("SPEAKER"):
            return True
    return False


def _parse_untimed_text(content: str) -> list[ParsedSegment]:
    words = content.split()
    segments: list[ParsedSegment] = []
    cursor = 0.0
    for index in range(0, len(words), 90):
        text = " ".join(words[index : index + 90])
        duration = _estimate_duration(text)
        segments.append(
            ParsedSegment(
                start_seconds=cursor,
                end_seconds=cursor + duration,
                text=text,
            )
        )
        cursor += duration
    logger.debug("Untimed transcript parser produced segments={}", len(segments))
    return segments


def _finalize_end_times(segments: list[ParsedSegment]) -> list[ParsedSegment]:
    ordered = sorted(segments, key=lambda item: item.start_seconds)
    finalized: list[ParsedSegment] = []
    for index, segment in enumerate(ordered):
        next_start = ordered[index + 1].start_seconds if index + 1 < len(ordered) else None
        if next_start is not None and next_start > segment.start_seconds:
            end = min(max(segment.end_seconds, segment.start_seconds + 1), next_start - 0.05)
        else:
            end = max(segment.end_seconds, segment.start_seconds + 1)
        finalized.append(
            ParsedSegment(
                start_seconds=round(segment.start_seconds, 3),
                end_seconds=round(end, 3),
                text=segment.text,
            )
        )
    return finalized


def _estimate_duration(text: str) -> float:
    words = max(1, len(text.split()))
    return max(3.0, words / 2.6)


def _clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def map_speakers_from_named_transcript(
    whisperx_segments: list,           # list[WhisperxSegment ORM objects]
    named_segments: list[ParsedSegment],
    min_overlap_ratio: float = 0.3,
) -> dict[str, str | None]:
    """Map WhisperX segment IDs to real speaker names using time-window overlap.

    For each WhisperX segment find the named-transcript window with the greatest
    overlap.  Only assign a name when the overlap covers at least `min_overlap_ratio`
    of the WhisperX segment duration (avoids mis-labelling tiny overlaps).

    Returns a dict {whisperx_segment_id: speaker_name_or_None}.
    """
    if not named_segments or not whisperx_segments:
        return {}

    # Pre-build named windows with real end times (already finalised by caller)
    named = [
        (s.start_seconds, s.end_seconds, s.speaker)
        for s in named_segments
        if s.speaker
    ]
    if not named:
        return {}

    result: dict[str, str | None] = {}

    for seg in whisperx_segments:
        wx_start: float = seg.start_seconds
        wx_end: float = seg.end_seconds
        wx_dur = max(wx_end - wx_start, 0.001)

        best_speaker: str | None = None
        best_overlap: float = 0.0

        for n_start, n_end, n_speaker in named:
            # Overlap = intersection of [wx_start, wx_end] and [n_start, n_end]
            overlap = max(0.0, min(wx_end, n_end) - max(wx_start, n_start))
            if overlap > best_overlap:
                best_overlap = overlap
                best_speaker = n_speaker

        # Only assign if overlap is meaningful relative to segment length
        if best_overlap / wx_dur >= min_overlap_ratio:
            result[seg.id] = best_speaker
        else:
            result[seg.id] = None

    assigned = sum(1 for v in result.values() if v)
    logger.info(
        "Speaker mapping complete whisperx_segments={} assigned={} unassigned={}",
        len(whisperx_segments),
        assigned,
        len(result) - assigned,
    )
    return result
