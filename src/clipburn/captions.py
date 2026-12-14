"""Caption grouping and ASS (Advanced SubStation Alpha) generation.

clipburn burns captions with libass through ffmpeg's ``ass`` filter.
The style is tuned for vertical 720x1280 video: large bold text sitting
above the bottom safe zone that TikTok / Reels / Shorts reserve for their
own UI (description, buttons, progress bar).

Word-level highlighting uses ASS karaoke tags (``\\k``): each word in a
line starts in the secondary colour and flips to the primary colour when
its karaoke timing elapses. With ``highlight`` style the spoken word is
additionally scaled up via ``\\t`` transforms.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Word:
    """One transcribed word with timing in seconds."""

    text: str
    start: float
    end: float

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)


@dataclass
class CaptionLine:
    """A group of words shown together on screen."""

    words: list[Word] = field(default_factory=list)

    @property
    def start(self) -> float:
        return self.words[0].start

    @property
    def end(self) -> float:
        return self.words[-1].end

    @property
    def text(self) -> str:
        return " ".join(w.text.strip() for w in self.words)


# ---------------------------------------------------------------------------
# Grouping
# ---------------------------------------------------------------------------

SENTENCE_END = (".", "!", "?", "…")


def group_words(
    words: list[Word],
    max_words: int = 4,
    max_chars: int = 22,
    max_gap: float = 0.8,
    max_duration: float = 2.5,
) -> list[CaptionLine]:
    """Group word timestamps into short caption lines (2-4 words by default).

    A new line starts when any limit is hit: word count, character count,
    a pause longer than ``max_gap`` seconds, line duration, or the end of
    a sentence.
    """
    lines: list[CaptionLine] = []
    current: list[Word] = []

    def flush() -> None:
        nonlocal current
        if current:
            lines.append(CaptionLine(words=current))
            current = []

    for word in words:
        text = word.text.strip()
        if not text:
            continue
        if current:
            prev = current[-1]
            gap = word.start - prev.end
            chars = sum(len(w.text.strip()) + 1 for w in current) + len(text)
            duration = word.end - current[0].start
            if (
                len(current) >= max_words
                or chars > max_chars
                or gap > max_gap
                or duration > max_duration
                or prev.text.strip().endswith(SENTENCE_END)
            ):
                flush()
        current.append(Word(text=text, start=word.start, end=max(word.end, word.start)))
    flush()
    return lines


# ---------------------------------------------------------------------------
# ASS generation
# ---------------------------------------------------------------------------

# ASS colours are &HAABBGGRR (alpha, blue, green, red).
STYLES = {
    # White text, spoken word flips to yellow.
    "karaoke": {
        "primary": "&H0000FFFF",    # yellow (spoken)
        "secondary": "&H00FFFFFF",  # white (not yet spoken)
        "outline": "&H00000000",
        "back": "&H64000000",
        "fontsize": 64,
        "bold": -1,
        "outline_w": 5,
        "shadow": 2,
    },
    # All-white text, no colour flip (karaoke timing still applied so the
    # line appears word by word in sync).
    "plain": {
        "primary": "&H00FFFFFF",
        "secondary": "&H00FFFFFF",
        "outline": "&H00000000",
        "back": "&H64000000",
        "fontsize": 56,
        "bold": -1,
        "outline_w": 4,
        "shadow": 2,
    },
    # Big uppercase-style punch: white -> green flip, larger font.
    "punch": {
        "primary": "&H0000FF7F",    # spring green (spoken)
        "secondary": "&H00FFFFFF",
        "outline": "&H00000000",
        "back": "&H96000000",
        "fontsize": 76,
        "bold": -1,
        "outline_w": 6,
        "shadow": 3,
    },
}

# Bottom margin in a 1280-tall frame: keeps captions above the platform UI.
# TikTok/Reels reserve roughly the bottom 320px; 340 gives breathing room.
DEFAULT_MARGIN_V = 340

# Headline band (paid-clipper style): a solid black band across the bottom
# ~27% of the frame with big bold white hook text, shown for the whole
# clip. Captions already sit above that zone (DEFAULT_MARGIN_V), so the
# two never collide.
HEADLINE_BAND_FRACTION = 0.27
HEADLINE_MAX_LINES = 3


def wrap_headline(text: str, max_chars: int) -> list[str]:
    """Word-wrap headline text to at most HEADLINE_MAX_LINES lines.

    Lines are balanced-ish greedy wraps; a single word longer than
    ``max_chars`` gets its own line (libass will shrink-wrap it visually
    rather than us chopping a word in half).
    """
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if current and len(candidate) > max_chars:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines


def fit_headline(
    text: str, width: int, height: int
) -> tuple[list[str], int]:
    """Pick headline lines + font size that fit the band in <= 3 lines.

    Base size mirrors the clipper standard (fs132 on a 1080x1920 frame,
    i.e. ~6.9% of frame height); long headlines step the size down
    until they wrap into three lines.
    """
    fontsize = max(20, int(round(height * 0.069)))
    while fontsize > 20:
        # Bold sans averages ~0.52em per character incl. spaces.
        max_chars = max(6, int(width / (fontsize * 0.52)))
        lines = wrap_headline(text, max_chars)
        if len(lines) <= HEADLINE_MAX_LINES:
            return lines, fontsize
        fontsize = int(fontsize * 0.88)
    max_chars = max(6, int(width / (fontsize * 0.52)))
    return wrap_headline(text, max_chars)[:HEADLINE_MAX_LINES], fontsize


def _ass_time(seconds: float) -> str:
    """Format seconds as ASS timestamp H:MM:SS.cc"""
    seconds = max(0.0, seconds)
    cs = int(round(seconds * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}").replace("\n", "\\N")


def build_ass(
    lines: list[CaptionLine],
    style: str = "karaoke",
    width: int = 720,
    height: int = 1280,
    font: str = "Arial",
    margin_v: int = DEFAULT_MARGIN_V,
    uppercase: bool = False,
    headline: str | None = None,
    duration: float | None = None,
) -> str:
    """Build a complete .ass document from caption lines.

    Each line is one Dialogue event with per-word ``\\k`` karaoke timing
    (centiseconds). The first word's karaoke duration includes any lead-in
    silence inside the line so highlighting stays in sync with speech.
    """
    if style not in STYLES:
        raise ValueError(f"unknown caption style {style!r}; choose from {sorted(STYLES)}")
    st = STYLES[style]

    # Style metrics are tuned for 1280px-tall video; scale for other heights
    # so 1080x1920 keeps the same proportions and safe zone.
    scale = height / 1280.0
    fontsize = max(12, int(round(st['fontsize'] * scale)))
    outline_w = max(1, int(round(st['outline_w'] * scale)))
    shadow = max(0, int(round(st['shadow'] * scale)))
    margin_v = int(round(margin_v * scale))
    margin_lr = max(10, int(round(40 * width / 720.0)))

    # Headline band geometry (drawn as an ASS rectangle + centred text).
    headline_lines: list[str] = []
    headline_fs = 0
    band_h = int(round(height * HEADLINE_BAND_FRACTION))
    if headline and headline.strip():
        headline_lines, headline_fs = fit_headline(headline.strip(), width, height)

    header = f"""[Script Info]
Title: clipburn captions
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font},{fontsize},{st['primary']},{st['secondary']},{st['outline']},{st['back']},{st['bold']},0,0,0,100,100,0,0,1,{outline_w},{shadow},2,{margin_lr},{margin_lr},{margin_v},1
Style: HeadlineBand,{font},20,&H00000000,&H00000000,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1
Style: Headline,{font},{max(headline_fs, 20)},&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    events: list[str] = []
    if headline_lines:
        end_s = duration if duration else max(
            (line.end for line in lines if line.words), default=10.0
        )
        band_y = height - band_h
        events.append(
            f"Dialogue: 0,{_ass_time(0)},{_ass_time(end_s)},HeadlineBand,,0,0,0,,"
            f"{{\\an7\\pos(0,{band_y})\\p1}}m 0 0 l {width} 0 l {width} {band_h} "
            f"l 0 {band_h}{{\\p0}}"
        )
        headline_text = "\\N".join(_escape(ln) for ln in headline_lines)
        events.append(
            f"Dialogue: 1,{_ass_time(0)},{_ass_time(end_s)},Headline,,0,0,0,,"
            f"{{\\an5\\pos({width // 2},{band_y + band_h // 2})}}{headline_text}"
        )
    for idx, line in enumerate(lines):
        if not line.words:
            continue
        parts: list[str] = []
        cursor = line.start
        for word in line.words:
            # Karaoke duration covers from the previous word's end (or line
            # start) to this word's end, so gaps don't desync the highlight.
            k_cs = max(1, int(round((word.end - cursor) * 100)))
            text = word.text.strip()
            if uppercase:
                text = text.upper()
            parts.append(f"{{\\k{k_cs}}}{_escape(text)}")
            cursor = word.end
        # Hold the finished line a touch after the last word, but never
        # overlap the next line (stacked captions jump around on screen).
        end = line.end + 0.15
        if idx + 1 < len(lines):
            end = min(end, lines[idx + 1].start)
        end = max(end, line.end)
        events.append(
            f"Dialogue: 0,{_ass_time(line.start)},{_ass_time(end)},Default,,0,0,0,,"
            + " ".join(parts)
        )
    return header + "\n".join(events) + "\n"


# ---------------------------------------------------------------------------
# SRT import/export (burn captions without running Whisper)
# ---------------------------------------------------------------------------

def _srt_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _parse_srt_time(value: str) -> float:
    value = value.strip().replace(".", ",")
    hms, _, ms = value.partition(",")
    h, m, s = (int(p) for p in hms.split(":"))
    return h * 3600 + m * 60 + s + int((ms + "000")[:3]) / 1000.0


def lines_to_srt(lines: list[CaptionLine]) -> str:
    blocks = []
    for i, line in enumerate(lines, 1):
        blocks.append(f"{i}\n{_srt_time(line.start)} --> {_srt_time(line.end)}\n{line.text}\n")
    return "\n".join(blocks)


def parse_srt(text: str) -> list[CaptionLine]:
    """Parse an .srt file into caption lines.

    SRT has no word timings, so each cue's words get evenly spaced timings
    across the cue duration — good enough for karaoke highlighting.
    """
    lines: list[CaptionLine] = []
    blocks = [b.strip() for b in text.replace("\r\n", "\n").split("\n\n") if b.strip()]
    for block in blocks:
        rows = block.split("\n")
        timing_idx = next((i for i, r in enumerate(rows) if "-->" in r), None)
        if timing_idx is None:
            continue
        start_s, _, end_s = rows[timing_idx].partition("-->")
        try:
            start, end = _parse_srt_time(start_s), _parse_srt_time(end_s)
        except ValueError:
            continue
        caption = " ".join(rows[timing_idx + 1:]).strip()
        # Strip simple HTML tags some SRT files carry.
        for tag in ("<i>", "</i>", "<b>", "</b>", "<u>", "</u>"):
            caption = caption.replace(tag, "")
        words_text = caption.split()
        if not words_text or end <= start:
            continue
        step = (end - start) / len(words_text)
        words = [
            Word(text=w, start=start + i * step, end=start + (i + 1) * step)
            for i, w in enumerate(words_text)
        ]
        lines.append(CaptionLine(words=words))
    return lines
