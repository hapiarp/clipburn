# clipburn

**Built for Indonesian paid clippers: raw video → vertical 9:16 clip with
word-level Bahasa Indonesia captions, a headline band, and a campaign
brief-checker that catches rejection reasons before you post.**

Generic auto-caption tools already exist. clipburn is for the workflow
behind paid clipping campaigns (Clippo, Konten.com and similar): you clip
someone else's footage against a written brief — fixed duration window,
required hashtags, forbidden words, accounts you must not tag — and one
missed rule means the clip earns nothing. clipburn renders the clip in
that style (karaoke captions above the safe zone, big hook headline in a
black band) and then checks the finished clip against the brief locally,
in seconds, before upload.

Under the hood it transcribes speech with
[faster-whisper](https://github.com/SYSTRAN/faster-whisper), groups words
into short caption lines, highlights each word as it is spoken, cuts long
silences, reframes to 720×1280, and burns everything in with
ffmpeg/libass.

![clipburn demo](examples/demo.gif)

## Features

- **Campaign brief-checker** — `clipburn check` validates duration, 9:16
  aspect, required/forbidden hashtags, forbidden words (caption *and*
  transcript) and forbidden mentions before posting; exit code 0/1 makes
  it usable as a pre-posting gate in scripts and CI
- **Headline band** — `--headline "HOOK TEXT"` burns the big bold hook in
  a black band across the bottom of the frame, paid-clipper style
- **Word-level karaoke captions** — every word flips colour exactly when spoken
- **Safe-zone aware** — captions sit above the TikTok/Reels/Shorts bottom UI
- **Silence cutting** — pauses ≥ 0.6s are removed, captions re-timed automatically
- **Two reframe modes** — centre-crop for talking heads, blurred-pad for landscape footage
- **Bring your own subtitles** — burn an existing `.srt` without running Whisper
- **Light install** — the base package has zero dependencies; Whisper is an optional extra
- **Many languages** — English, Indonesian, Spanish, … (auto-detect or `--language`).
  Latin-script languages work best today; CJK/Thai/RTL caption layout is not tuned yet

## Install

Requirements: Python ≥ 3.10 and [ffmpeg](https://ffmpeg.org/download.html)
(with `libass` + fontconfig, included in most standard builds) plus
`ffprobe` on your PATH.

> First run downloads the Whisper model (`small` ≈ 500 MB, `medium` ≈ 1.5 GB)
> and caches it locally. Transcription runs on CPU by default; pass
> `--device cuda` if you have an NVIDIA GPU.

```bash
# From GitHub (PyPI release coming soon)
pip install "clipburn[whisper] @ git+https://github.com/hapiarp/clipburn"

# Or clone and install in editable mode
git clone https://github.com/hapiarp/clipburn
cd clipburn
pip install -e ".[whisper]"
```

Only need to burn existing `.srt` files? Skip the extra:
`pip install git+https://github.com/hapiarp/clipburn`

## Usage

```bash
# 1. Talking-head video -> captioned vertical clip
clipburn talk.mp4

# 2. Non-English speech, bigger model for accuracy
clipburn lecture.mp4 --language id --model medium

# 3. Landscape gameplay -> vertical with blurred background, keep pauses
clipburn gameplay.mp4 --reframe blur --no-silence-cut

# 4. Burn subtitles you already have (no Whisper needed)
clipburn talk.mp4 --captions subs.srt --caption-style punch --uppercase

# 5. Just the transcript as .srt
clipburn talk.mp4 --srt-only

# 6. Paid-clipper style: headline band + Indonesian captions
clipburn podcast.mp4 --language id --headline "SEROBOT ANTREAN OBAT ANAK DEMAM!"
```

![clipburn headline band](examples/headline-frame.png)

### Check a clip against a campaign brief

```bash
# Built-in example preset (editable examples, not official platform rules)
clipburn check clip.mp4 --preset bevan-mobee \
  --caption "Cara bagi aset pakai Mobee #Mobee #deversifikasiaset #Belisahamus #mobeeclips"

# Your own brief JSON + transcript word check + machine-readable report
clipburn check clip.mp4 --brief my-brief.json --caption-file caption.txt \
  --transcript clip.srt --json
```

```text
clipburn check — brief: bevan-mobee
video: clip.mp4
[PASS] duration: 45.0s (allowed 15s .. 120s)
[PASS] aspect_ratio: 720x1280 = 0.562 (target 9:16 = 0.562 ± 0.02)
[PASS] required_hashtags: all present
[PASS] required_words: all present in caption/transcript
[FAIL] forbidden_words: found: 'pasti profit' in transcript
[PASS] forbidden_mentions: none found
result: 5/6 rules passed — FAIL — fix the rules above before posting
```

Exit code is `0` when every rule passes, `1` on any failure, `2` on
usage/input errors — drop it in front of your upload step.

A brief is plain JSON; every field is optional and only present rules run.
Copy a preset from [`examples/briefs/`](examples/briefs/) and edit it:

| Field | Checks |
|---|---|
| `duration_min_s` / `duration_max_s` | clip duration window |
| `aspect_ratio` (+ `aspect_tolerance`) | frame shape, e.g. `"9:16"` |
| `min_width` / `min_height` | minimum resolution |
| `required_hashtags` | every tag must be in the caption |
| `forbidden_hashtags` / `max_hashtags` | banned tags / tag count cap |
| `required_words` | must appear in caption or transcript |
| `forbidden_words` | must not appear in caption or transcript (phrases ok) |
| `forbidden_mentions` | accounts the brief says not to tag |
| `max_caption_chars` | caption length cap |

Built-in presets: `bevan-mobee`, `miranda`, `drama-pintu-sebelah` —
real campaign shapes from Indonesian paid clipping, shipped as editable
examples. Always re-read the actual campaign brief; rules change.

Output defaults to `<input>_clipburn.mp4` next to your input file.
Default 720×1280 keeps renders fast and files small; platforms accept it fine.

### Options

| Option | Default | What it does |
|---|---|---|
| `-o, --output` | `<input>_clipburn.mp4` | Output video path |
| `--model` | `small` | Whisper model: `tiny`/`base`/`small`/`medium`/`large-v3` or a local model dir |
| `--language` | auto | Spoken language code (`en`, `id`, `es`, …) |
| `--captions FILE.srt` | — | Burn this subtitle file instead of transcribing |
| `--caption-style` | `karaoke` | `karaoke` (white→yellow), `plain` (all white), `punch` (big, white→green) |
| `--uppercase` | off | Render captions in UPPERCASE |
| `--headline TEXT` | — | Burn a big hook headline in a black band across the bottom (max 3 lines, auto-shrinks) |
| `--reframe` | `crop` | `crop` = fill 9:16; `blur` = fit over blurred background |
| `--no-silence-cut` | off | Keep pauses instead of cutting silences ≥ 0.6s |
| `--srt-only` | off | Write an `.srt` transcript, don't render |
| `--keep-ass` | off | Keep the generated `.ass` file for manual tweaking |
| `--font` | `Arial` | Caption font family (must be installed on your system) |
| `--device` | `auto` | Whisper device: `auto`, `cpu`, `cuda` |
| `--fps` | source (≤60) | Output frame rate |
| `--silence-db` | `-35` | Silence threshold in dB; lower = less cutting |
| `--width` / `--height` | `720` / `1280` | Output resolution (use `1080`/`1920` for full HD; caption size and safe zone scale automatically) |

## How it works

1. **Transcribe** — faster-whisper with word timestamps (audio decoded via ffmpeg to 16 kHz mono).
2. **Group** — words become 2–4 word caption lines, breaking on pauses and sentence ends.
3. **Cut** — ffmpeg `silencedetect` finds long pauses; the video is trimmed and every caption timestamp is remapped onto the cut timeline.
4. **Burn** — captions become an ASS subtitle with per-word `\k` karaoke timing, rendered by libass while ffmpeg reframes to 9:16 (H.264 + AAC, faststart).

## Roadmap

- [ ] PyPI release
- [ ] Face-aware crop (keep the speaker centred instead of blind centre-crop)
- [ ] More campaign brief presets (contributions welcome — real brief shapes)
- [ ] Background music mixing with ducking
- [ ] Batch mode for a folder of clips
- [ ] More caption styles + custom font/colour flags

## Contributing

Issues and pull requests are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md).
If clipburn saved you editing time, a star helps other creators find it.

## License

[MIT](LICENSE) © Hapiar
