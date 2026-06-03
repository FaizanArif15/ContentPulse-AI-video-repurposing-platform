from __future__ import annotations

import asyncio
import json
import re
import shutil
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class TimeSpan:
    start: float
    end: float

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)


@dataclass(frozen=True)
class ClipTiming:
    start: float
    end: float
    reasons: list[str]

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)


def detect_silences(source_video: Path, noise: str = "-35dB", duration: float = 0.25) -> list[TimeSpan]:
    if not shutil.which("ffmpeg") or not source_video.exists():
        return []

    command = [
        "ffmpeg",
        "-hide_banner",
        "-nostats",
        "-i",
        str(source_video),
        "-vn",
        "-af",
        f"silencedetect=noise={noise}:d={duration}",
        "-f",
        "null",
        "-",
    ]
    completed = subprocess.run(command, check=False, capture_output=True, text=True)
    return _parse_silencedetect_output(completed.stderr)


def _parse_silencedetect_output(output: str) -> list[TimeSpan]:
    spans: list[TimeSpan] = []
    current_start: float | None = None
    for line in output.splitlines():
        start_match = re.search(r"silence_start:\s*(?P<start>[0-9.]+)", line)
        if start_match:
            current_start = float(start_match.group("start"))
            continue
        end_match = re.search(r"silence_end:\s*(?P<end>[0-9.]+)", line)
        if end_match and current_start is not None:
            end = float(end_match.group("end"))
            if end > current_start:
                spans.append(TimeSpan(start=current_start, end=end))
            current_start = None
    return spans


def refine_clip_timing(
    start: float,
    end: float,
    silences: list[TimeSpan],
    snap_window: float = 1.0,
    padding: float = 0.25,
    min_duration: float = 8.0,
) -> ClipTiming:
    """Snap raw LLM clip boundaries to nearby silence edges."""
    refined_start = max(0.0, start - padding)
    refined_end = max(refined_start + min_duration, end + padding)
    reasons: list[str] = ["added small render padding"]

    snapped_start = _snap_start_to_speech(refined_start, refined_end, silences, snap_window, min_duration)
    if snapped_start != refined_start:
        refined_start = snapped_start
        reasons.append("start snapped to nearby speech after silence")

    snapped_end = _snap_end_to_speech(refined_start, refined_end, silences, snap_window, min_duration)
    if snapped_end != refined_end:
        refined_end = snapped_end
        reasons.append("end snapped to nearby silence before next speech")

    return ClipTiming(start=round(refined_start, 3), end=round(refined_end, 3), reasons=reasons)


def _snap_start_to_speech(
    start: float, end: float, silences: list[TimeSpan], snap_window: float, min_duration: float
) -> float:
    for silence in silences:
        if silence.start <= start <= silence.end and silence.end + min_duration <= end:
            return silence.end
        if abs(silence.end - start) <= snap_window and silence.end + min_duration <= end:
            return silence.end
    return start


def _snap_end_to_speech(
    start: float, end: float, silences: list[TimeSpan], snap_window: float, min_duration: float
) -> float:
    for silence in silences:
        if silence.start <= end <= silence.end and silence.start - start >= min_duration:
            return silence.start
        if abs(silence.start - end) <= snap_window and silence.start - start >= min_duration:
            return silence.start
    return end


def load_or_save_media_analysis(
    episode_id: str,
    source_path: Path,
    storage_root: Path,
    silence_noise: str = "-35dB",
    min_silence: float = 0.25,
) -> dict[str, object]:
    """Return cached silence analysis or run FFmpeg and cache the result."""
    cache_path = storage_root / episode_id / "media_analysis.json"
    if cache_path.exists():
        return json.loads(cache_path.read_text(encoding="utf-8"))

    silences = detect_silences(source_path, noise=silence_noise, duration=min_silence)
    analysis = {
        "source_video": str(source_path),
        "silence_detection": {
            "status": "ok" if shutil.which("ffmpeg") else "ffmpeg_missing",
            "noise": silence_noise,
            "min_silence": min_silence,
            "spans": [asdict(span) for span in silences],
        },
    }
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(analysis, indent=2), encoding="utf-8")
    return analysis


async def run_media_analysis_async(
    episode_id: str,
    source_path: Path,
    storage_root: Path,
) -> dict[str, object]:
    """Run FFmpeg silence detection in a thread pool so it doesn't block the event loop."""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(
        None,
        load_or_save_media_analysis,
        episode_id,
        source_path,
        storage_root,
    )


def silences_from_analysis(analysis: dict[str, object]) -> list[TimeSpan]:
    """Extract TimeSpan list from a cached media analysis dict."""
    return [TimeSpan(**s) for s in analysis.get("silence_detection", {}).get("spans", [])]
