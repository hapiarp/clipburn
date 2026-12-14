"""Word-level transcription with faster-whisper (optional dependency)."""

from __future__ import annotations

import subprocess
import tempfile
import wave
from pathlib import Path

from .captions import Word


class TranscriptionError(RuntimeError):
    pass


def _decode_audio(media_path: str):
    """Decode any media file to a 16 kHz mono float32 numpy array via ffmpeg.

    Doing this ourselves avoids depending on PyAV's container handling,
    which varies across faster-whisper / av version combinations.
    """
    import numpy as np

    with tempfile.TemporaryDirectory(prefix="clipburn-audio-") as tmp:
        wav_path = Path(tmp) / "audio.wav"
        cmd = [
            "ffmpeg", "-hide_banner", "-nostdin", "-y",
            "-i", media_path,
            "-vn", "-ac", "1", "-ar", "16000",
            "-c:a", "pcm_s16le", str(wav_path),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            raise TranscriptionError(
                f"ffmpeg could not extract audio:\n{proc.stderr[-1500:]}"
            )
        with wave.open(str(wav_path), "rb") as wf:
            frames = wf.readframes(wf.getnframes())
    return np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0


def transcribe(
    media_path: str,
    model: str = "small",
    language: str | None = None,
    device: str = "auto",
) -> list[Word]:
    """Transcribe ``media_path`` and return word-level timestamps.

    ``model`` is any faster-whisper model name (tiny/base/small/medium/
    large-v3) or a local model directory. Raises TranscriptionError with
    install instructions when faster-whisper is not installed.
    """
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise TranscriptionError(
            "faster-whisper is not installed. Install the whisper extra:\n"
            "    pip install 'clipburn[whisper]'\n"
            "or skip transcription and burn an existing subtitle file:\n"
            "    clipburn input.mp4 --captions subs.srt"
        ) from exc

    compute_type = {"cuda": "float16", "cpu": "int8"}.get(device, "default")
    try:
        whisper = WhisperModel(model, device=device, compute_type=compute_type)
    except Exception as exc:  # model download / device errors
        raise TranscriptionError(f"could not load whisper model {model!r}: {exc}") from exc

    audio = _decode_audio(media_path)
    try:
        segments, _info = whisper.transcribe(
            audio,
            language=language,
            word_timestamps=True,
            vad_filter=True,
        )
        words: list[Word] = []
        for segment in segments:
            for w in segment.words or []:
                text = w.word.strip()
                if text:
                    words.append(Word(text=text, start=float(w.start), end=float(w.end)))
    except TranscriptionError:
        raise
    except Exception as exc:
        raise TranscriptionError(f"transcription failed: {exc}") from exc
    if not words:
        raise TranscriptionError(
            "no speech detected. Check the audio track, or pass --language "
            "explicitly (e.g. --language id)."
        )
    return words
