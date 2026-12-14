"""ffmpeg rendering: reframe to vertical 9:16 and burn ASS captions."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path


class RenderError(RuntimeError):
    pass


def probe(media_path: str) -> dict:
    """Return ffprobe stream/format info as a dict."""
    cmd = [
        "ffprobe", "-v", "error",
        "-show_streams", "-show_format",
        "-of", "json", media_path,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RenderError(f"ffprobe failed for {media_path!r}:\n{proc.stderr[-1000:]}")
    return json.loads(proc.stdout)


def media_duration(info: dict) -> float:
    try:
        return float(info["format"]["duration"])
    except (KeyError, TypeError, ValueError) as exc:
        raise RenderError("could not determine media duration") from exc


def has_audio(info: dict) -> bool:
    return any(s.get("codec_type") == "audio" for s in info.get("streams", []))


def reframe_filter(mode: str = "crop", width: int = 720, height: int = 1280) -> str:
    """Video filter that turns any input into ``width``x``height``.

    crop: scale to fill, centre-crop (default; best for talking heads).
    blur: fit whole frame over a blurred, zoomed copy of itself
          (best for landscape gameplay / screen recordings).
    """
    if mode == "crop":
        return (
            f"scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},setsar=1"
        )
    if mode == "blur":
        return (
            f"split[a][b];"
            f"[a]scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},boxblur=20:5[bg];"
            f"[b]scale={width}:{height}:force_original_aspect_ratio=decrease[fg];"
            f"[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1"
        )
    raise ValueError(f"unknown reframe mode {mode!r}; choose 'crop' or 'blur'")


def _ass_filter_arg(ass_path: str) -> str:
    # Escape characters that are special inside ffmpeg filter arguments.
    escaped = (
        ass_path.replace("\\", "\\\\")
        .replace(":", "\\:")
        .replace("'", "\\'")
        .replace("[", "\\[")
        .replace("]", "\\]")
        .replace(",", "\\,")
        .replace(";", "\\;")
    )
    return f"ass='{escaped}'"


def render(
    input_path: str,
    output_path: str,
    ass_path: str | None = None,
    reframe: str = "crop",
    width: int = 720,
    height: int = 1280,
    keep_ranges: list[tuple[float, float]] | None = None,
    crf: int = 20,
    preset: str = "medium",
    fps: int | None = None,
) -> None:
    """Render the final vertical clip with captions burned in."""
    from .silence import cut_filter

    info = probe(input_path)
    audio = has_audio(info)

    filters: list[str] = []
    if keep_ranges and audio:
        filters.append(cut_filter(keep_ranges))
        v_in, a_map = "[vcut]", "[acut]"
    elif keep_ranges and not audio:
        raise RenderError("silence cutting needs an audio track")
    else:
        v_in, a_map = "[0:v]", "0:a?"

    chain = reframe_filter(reframe, width, height)
    if ass_path:
        chain += "," + _ass_filter_arg(str(Path(ass_path).resolve()))
    filters.append(f"{v_in}{chain}[vout]")

    cmd = [
        "ffmpeg", "-hide_banner", "-nostdin", "-y",
        "-i", input_path,
        "-filter_complex", ";".join(filters),
        "-map", "[vout]",
    ]
    if audio:
        cmd += ["-map", a_map, "-c:a", "aac", "-b:a", "160k"]
    cmd += [
        "-c:v", "libx264", "-preset", preset, "-crf", str(crf),
        "-pix_fmt", "yuv420p",
        # Keep source frame rate (capped at 60) unless --fps was given.
        *(["-r", str(fps)] if fps else ["-fpsmax", "60"]),
        "-movflags", "+faststart",
        output_path,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RenderError(f"ffmpeg render failed:\n{proc.stderr[-3000:]}")
