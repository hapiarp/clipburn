"""clipburn command line interface.

Examples:
    clipburn talk.mp4                      # transcribe + burn captions
    clipburn talk.mp4 --language id        # Indonesian speech
    clipburn gameplay.mp4 --reframe blur   # landscape -> vertical, blurred pad
    clipburn talk.mp4 --captions subs.srt  # burn existing subtitles, no Whisper
    clipburn talk.mp4 --srt-only           # just write talk.srt
    clipburn talk.mp4 --headline "HOOK BESAR DI SINI"   # headline band
    clipburn check clip.mp4 --preset bevan-mobee --caption "..."  # brief gate
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from . import __version__
from .briefcheck import (
    BriefError,
    all_passed,
    check_brief,
    format_report,
    get_preset,
    load_brief,
    merge_briefs,
    preset_names,
    report_to_dict,
    video_info_from_probe,
)
from .captions import STYLES, build_ass, group_words, lines_to_srt, parse_srt
from .render import RenderError, has_audio, media_duration, probe, render
from .silence import SilenceError, detect_silences, keep_ranges, remap_time
from .transcribe import TranscriptionError, transcribe


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="clipburn",
        description=(
            "Turn a raw video into a vertical 9:16 clip with word-level "
            "captions burned in — ready for TikTok, Reels and Shorts."
        ),
    )
    p.add_argument("input", help="input video file")
    p.add_argument("-o", "--output", help="output video (default: <input>_clipburn.mp4)")
    p.add_argument(
        "--model", default="small",
        help="Whisper model: tiny, base, small, medium, large-v3, or a local "
             "model directory (default: small)",
    )
    p.add_argument(
        "--language", default=None,
        help="spoken language code, e.g. en, id, es (default: auto-detect)",
    )
    p.add_argument(
        "--captions", metavar="FILE.srt",
        help="burn this .srt file instead of transcribing with Whisper",
    )
    p.add_argument(
        "--caption-style", choices=sorted(STYLES), default="karaoke",
        help="caption look (default: karaoke)",
    )
    p.add_argument(
        "--uppercase", action="store_true",
        help="render captions in UPPERCASE",
    )
    p.add_argument(
        "--headline", metavar="TEXT", default=None,
        help="burn a big hook headline in a black band across the bottom "
             "of the frame for the whole clip (paid-clipper style)",
    )
    p.add_argument(
        "--reframe", choices=["crop", "blur"], default="crop",
        help="crop = fill 9:16 centre-crop; blur = fit over blurred background "
             "(default: crop)",
    )
    p.add_argument(
        "--no-silence-cut", action="store_true",
        help="keep pauses (by default silences >= 0.6s are cut)",
    )
    p.add_argument(
        "--srt-only", action="store_true",
        help="only transcribe and write an .srt file, do not render video",
    )
    p.add_argument(
        "--keep-ass", action="store_true",
        help="keep the generated .ass subtitle file next to the output",
    )
    p.add_argument("--font", default="Arial",
                   help="caption font family name (default: Arial; must be installed)")
    p.add_argument("--device", default="auto", choices=["auto", "cpu", "cuda"],
                   help="Whisper device (default: auto)")
    p.add_argument("--fps", type=int, default=None,
                   help="output frame rate (default: keep source fps, capped at 60)")
    p.add_argument("--silence-db", type=float, default=-35.0,
                   help="silence threshold in dB; lower = less cutting (default: -35)")
    p.add_argument("--width", type=int, default=720, help="output width (default: 720)")
    p.add_argument("--height", type=int, default=1280, help="output height (default: 1280)")
    p.add_argument("--version", action="version", version=f"clipburn {__version__}")
    return p


def _default_output(input_path: Path) -> Path:
    return input_path.with_name(input_path.stem + "_clipburn.mp4")


def build_check_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="clipburn check",
        description=(
            "Check a finished clip against a campaign brief before posting: "
            "duration, 9:16 aspect, required/forbidden hashtags, forbidden "
            "words and mentions. Exit code 0 = pass, 1 = fail, 2 = error."
        ),
    )
    p.add_argument("input", help="finished clip video file")
    p.add_argument("--caption", default="",
                   help="post caption text to check")
    p.add_argument("--caption-file", metavar="FILE",
                   help="read the post caption from this text file")
    p.add_argument("--brief", metavar="FILE.json",
                   help="brief rules as JSON (see examples/briefs/)")
    p.add_argument("--preset", choices=preset_names(), default=None,
                   help="built-in example brief preset")
    p.add_argument("--transcript", metavar="FILE.srt",
                   help="transcript .srt; forbidden/required words are "
                        "also checked against the spoken text")
    p.add_argument("--json", action="store_true",
                   help="machine-readable JSON report")
    p.add_argument("--version", action="version", version=f"clipburn {__version__}")
    return p


def _check_main(argv: list[str]) -> int:
    args = build_check_parser().parse_args(argv)
    input_path = Path(args.input)
    if not input_path.is_file():
        print(f"clipburn check: input not found: {input_path}", file=sys.stderr)
        return 2
    if not args.brief and not args.preset:
        print("clipburn check: pass --brief FILE.json and/or --preset NAME "
              f"(presets: {', '.join(preset_names())})", file=sys.stderr)
        return 2
    caption = args.caption
    if args.caption_file:
        if not Path(args.caption_file).is_file():
            print(f"clipburn check: caption file not found: {args.caption_file}",
                  file=sys.stderr)
            return 2
        caption = Path(args.caption_file).read_text(encoding="utf-8-sig")
    transcript = None
    if args.transcript:
        if not Path(args.transcript).is_file():
            print(f"clipburn check: transcript not found: {args.transcript}",
                  file=sys.stderr)
            return 2
        srt_lines = parse_srt(Path(args.transcript).read_text(encoding="utf-8-sig"))
        transcript = " ".join(line.text for line in srt_lines)
    try:
        brief: dict = {}
        if args.preset:
            brief = get_preset(args.preset)
        if args.brief:
            brief = merge_briefs(brief, load_brief(args.brief))
        video = video_info_from_probe(probe(str(input_path)))
        results = check_brief(video, caption, brief, transcript=transcript)
    except FileNotFoundError as exc:
        print(f"clipburn check: required tool not found ({exc.filename}); "
              "install ffmpeg and make sure ffmpeg/ffprobe are on your PATH.",
              file=sys.stderr)
        return 2
    except (BriefError, RenderError) as exc:
        print(f"clipburn check: {exc}", file=sys.stderr)
        return 2
    brief_name = str(brief.get("name") or args.preset or args.brief)
    if args.json:
        print(json.dumps(
            report_to_dict(results, brief_name, str(input_path)),
            ensure_ascii=False, indent=2,
        ))
    else:
        print(format_report(results, brief_name, str(input_path)))
    return 0 if all_passed(results) else 1


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "check":
        return _check_main(argv[1:])
    return _render_main(argv)


def _render_main(argv: list[str]) -> int:
    args = build_parser().parse_args(argv)
    input_path = Path(args.input)
    if not input_path.is_file():
        print(f"clipburn: input not found: {input_path}", file=sys.stderr)
        return 2
    output_path = Path(args.output) if args.output else _default_output(input_path)
    if output_path.resolve() == input_path.resolve():
        print("clipburn: output must differ from input (refusing to overwrite)",
              file=sys.stderr)
        return 2
    if args.width % 2 or args.height % 2:
        print("clipburn: --width/--height must be even for H.264", file=sys.stderr)
        return 2
    if args.captions and not Path(args.captions).is_file():
        print(f"clipburn: captions file not found: {args.captions}", file=sys.stderr)
        return 2

    try:
        info = probe(str(input_path))
        duration = media_duration(info)

        # 1. Captions: from SRT or Whisper word timestamps.
        if args.captions:
            srt_text = Path(args.captions).read_text(encoding="utf-8-sig")
            parsed = parse_srt(srt_text)
            # SRT cues are often full sentences; regroup into short
            # caption lines so text never overflows the vertical frame.
            lines = group_words([w for line in parsed for w in line.words])
            if not lines:
                print(f"clipburn: no cues parsed from {args.captions}", file=sys.stderr)
                return 2
            print(f"clipburn: {len(lines)} caption lines from {args.captions}")
        else:
            if not has_audio(info):
                print("clipburn: input has no audio track to transcribe; "
                      "pass --captions FILE.srt to burn existing subtitles.",
                      file=sys.stderr)
                return 2
            print(f"clipburn: transcribing with whisper '{args.model}' ...")
            words = transcribe(str(input_path), model=args.model, language=args.language, device=args.device)
            lines = group_words(words)
            print(f"clipburn: {len(words)} words -> {len(lines)} caption lines")

        if args.srt_only:
            srt_path = output_path.with_suffix(".srt")
            srt_path.write_text(lines_to_srt(lines), encoding="utf-8")
            print(f"clipburn: wrote {srt_path}")
            return 0

        # 2. Silence cutting (and caption re-timing onto the cut timeline).
        keeps: list[tuple[float, float]] | None = None
        if not args.no_silence_cut and has_audio(info):
            silences = detect_silences(str(input_path), duration, noise_db=args.silence_db)
            keeps = keep_ranges(silences, duration)
            kept = sum(e - s for s, e in keeps)
            if kept < duration - 0.3:
                print(f"clipburn: cutting silence {duration:.1f}s -> {kept:.1f}s")
                remapped = []
                for line in lines:
                    new_words = []
                    for w in line.words:
                        start = remap_time(w.start, keeps)
                        end = remap_time(w.end, keeps)
                        if end <= start:
                            end = start + 0.05
                        w.start, w.end = start, end
                        new_words.append(w)
                    if new_words:
                        line.words = new_words
                        remapped.append(line)
                lines = remapped
            else:
                keeps = None

        # 3. Build ASS and render.
        out_duration = (
            sum(e - s for s, e in keeps) if keeps else duration
        )
        ass_text = build_ass(
            lines,
            style=args.caption_style,
            width=args.width,
            height=args.height,
            uppercase=args.uppercase,
            font=args.font,
            headline=args.headline,
            duration=out_duration,
        )
        with tempfile.TemporaryDirectory(prefix="clipburn-") as tmp:
            ass_path = Path(tmp) / "captions.ass"
            ass_path.write_text(ass_text, encoding="utf-8")
            print(f"clipburn: rendering {args.width}x{args.height} -> {output_path} ...")
            render(
                str(input_path),
                str(output_path),
                ass_path=str(ass_path),
                reframe=args.reframe,
                width=args.width,
                height=args.height,
                keep_ranges=keeps,
                fps=args.fps,
            )
            if args.keep_ass:
                kept_ass = output_path.with_suffix(".ass")
                kept_ass.write_text(ass_text, encoding="utf-8")
                print(f"clipburn: kept {kept_ass}")
    except FileNotFoundError as exc:
        print(f"clipburn: required tool not found ({exc.filename}); "
              "install ffmpeg and make sure ffmpeg/ffprobe are on your PATH.",
              file=sys.stderr)
        return 1
    except (RenderError, SilenceError, TranscriptionError) as exc:
        print(f"clipburn: {exc}", file=sys.stderr)
        return 1

    print(f"clipburn: done -> {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
