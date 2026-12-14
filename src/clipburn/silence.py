"""Silence detection and cutting via ffmpeg's silencedetect filter."""

from __future__ import annotations

import re
import subprocess


class SilenceError(RuntimeError):
    pass


_SILENCE_START = re.compile(r"silence_start:\s*(-?[\d.]+)")
_SILENCE_END = re.compile(r"silence_end:\s*(-?[\d.]+)")


def parse_silencedetect(stderr: str, duration: float) -> list[tuple[float, float]]:
    """Parse ffmpeg silencedetect output into (start, end) silence ranges.

    A trailing silence with no ``silence_end`` (file ends while silent) is
    closed at ``duration``.
    """
    ranges: list[tuple[float, float]] = []
    open_start: float | None = None
    for line in stderr.splitlines():
        m = _SILENCE_START.search(line)
        if m:
            open_start = float(m.group(1))
            continue
        m = _SILENCE_END.search(line)
        if m and open_start is not None:
            ranges.append((open_start, float(m.group(1))))
            open_start = None
    if open_start is not None and duration > open_start:
        ranges.append((open_start, duration))
    return ranges


def keep_ranges(
    silences: list[tuple[float, float]],
    duration: float,
    min_silence: float = 0.6,
    pad: float = 0.12,
) -> list[tuple[float, float]]:
    """Invert silence ranges into the ranges worth keeping.

    Silences shorter than ``min_silence`` are kept (natural pauses).
    Kept ranges are padded by ``pad`` seconds into the silence on both
    sides so speech doesn't sound clipped.
    """
    cuts = [(s, e) for s, e in silences if e - s >= min_silence]
    if not cuts:
        return [(0.0, duration)]
    keeps: list[tuple[float, float]] = []
    cursor = 0.0
    for s, e in cuts:
        # A silence starting at 0 leaves nothing before it; don't keep a
        # pad-sized scrap of silence at the head of the video.
        keep_end = min(duration, s + pad) if s > 0 else 0.0
        if keep_end > cursor:
            keeps.append((cursor, keep_end))
        # A silence running to the end of the file leaves nothing after it.
        cursor = duration if e >= duration else max(cursor, e - pad)
    if cursor < duration:
        keeps.append((cursor, duration))
    # Merge overlaps created by padding.
    merged: list[tuple[float, float]] = []
    for s, e in keeps:
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    return [(s, e) for s, e in merged if e - s > 0.05]


def remap_time(t: float, keeps: list[tuple[float, float]]) -> float:
    """Map a timestamp from the original timeline to the cut timeline.

    Timestamps inside a removed silence are clamped to the nearest cut
    boundary instead of being dropped, so words at the edge of a pause
    never vanish from the captions.
    """
    offset = 0.0
    for s, e in keeps:
        if t < s:
            return offset  # inside removed silence before this range
        if s <= t <= e:
            return offset + (t - s)
        offset += e - s
    return offset


def detect_silences(
    media_path: str,
    duration: float,
    noise_db: float = -35.0,
    min_duration: float = 0.4,
) -> list[tuple[float, float]]:
    """Run ffmpeg silencedetect on ``media_path``."""
    cmd = [
        "ffmpeg", "-hide_banner", "-nostdin",
        "-i", media_path,
        "-af", f"silencedetect=noise={noise_db}dB:d={min_duration}",
        "-f", "null", "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise SilenceError(f"ffmpeg silencedetect failed:\n{proc.stderr[-2000:]}")
    return parse_silencedetect(proc.stderr, duration)


def cut_filter(keeps: list[tuple[float, float]]) -> str:
    """Build an ffmpeg filtergraph that keeps only ``keeps`` ranges.

    Produces labelled outputs [vcut] and [acut] from inputs [0:v] / [0:a].
    """
    parts: list[str] = []
    labels: list[str] = []
    for i, (s, e) in enumerate(keeps):
        parts.append(f"[0:v]trim=start={s:.3f}:end={e:.3f},setpts=PTS-STARTPTS[v{i}]")
        parts.append(f"[0:a]atrim=start={s:.3f}:end={e:.3f},asetpts=PTS-STARTPTS[a{i}]")
        labels.append(f"[v{i}][a{i}]")
    parts.append("".join(labels) + f"concat=n={len(keeps)}:v=1:a=1[vcut][acut]")
    return ";".join(parts)
