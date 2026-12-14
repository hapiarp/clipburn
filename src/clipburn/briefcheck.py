"""Campaign brief checker: validate a clip before posting it.

Paid clipping campaigns (Clippo, Konten.com and similar platforms in
Indonesia) reject clips for boring, mechanical reasons: wrong duration,
a missing required hashtag, a forbidden word, tagging an account the
brief says not to tag. ``clipburn check`` runs those rules locally
*before* upload, so a rejected clip is caught in seconds instead of
after submission.

A brief is a small JSON document; every field is optional and only the
rules present are checked::

    {
      "name": "my-campaign",
      "duration_min_s": 15,
      "duration_max_s": 120,
      "aspect_ratio": "9:16",
      "required_hashtags": ["#Mobee", "#mobeeclips"],
      "forbidden_hashtags": ["#fyp"],
      "max_hashtags": 8,
      "required_words": ["Mobee"],
      "forbidden_words": ["triliun", "pasti profit"],
      "forbidden_mentions": ["@someaccount"],
      "max_caption_chars": 2200
    }

Built-in presets (``--preset``) are editable examples based on real
campaign shapes, not official platform rules — always re-read the
actual brief before posting. The same presets ship as JSON files under
``examples/briefs/`` so you can copy and tweak them.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path


class BriefError(RuntimeError):
    """Raised for unreadable/invalid briefs and unknown presets."""


# ---------------------------------------------------------------------------
# Built-in example presets (mirrored in examples/briefs/*.json)
# ---------------------------------------------------------------------------

PRESETS: dict[str, dict] = {
    "bevan-mobee": {
        "name": "bevan-mobee",
        "description": (
            "Example brief shaped like a Konten.com paid-clipping campaign "
            "(Mobee collab). Editable example, not an official platform rule."
        ),
        "duration_min_s": 15,
        "duration_max_s": 120,
        "aspect_ratio": "9:16",
        "required_hashtags": [
            "#Mobee",
            "#deversifikasiaset",
            "#Belisahamus",
            "#mobeeclips",
        ],
        "required_words": ["Mobee"],
        "forbidden_words": [
            "triliun",
            "500T",
            "pasti profit",
            "jamin profit",
            "dijamin untung",
            "pasti untung",
            "guaranteed profit",
        ],
        "forbidden_mentions": ["@bevanpramudt"],
    },
    "miranda": {
        "name": "miranda",
        "description": (
            "Example brief shaped like a Konten.com hair-color campaign. "
            "The wizard-required hashtags are the ones that bite if you "
            "only read the PDF brief. Editable example, not official."
        ),
        "aspect_ratio": "9:16",
        "required_hashtags": ["#LiterallyMi", "#M1226C1KC"],
    },
    "drama-pintu-sebelah": {
        "name": "drama-pintu-sebelah",
        "description": (
            "Example brief for a Facebook Reels AI-drama page with a fixed "
            "five-hashtag caption rule. Editable example, not official."
        ),
        "aspect_ratio": "9:16",
        "required_hashtags": [
            "#fbpro",
            "#jangkauanluas",
            "#fyp",
            "#reelsfb",
            "#dramarumahtangga",
        ],
        "max_hashtags": 5,
    },
}


def preset_names() -> list[str]:
    return sorted(PRESETS)


def get_preset(name: str) -> dict:
    try:
        # Deep-copy via JSON so callers can merge/override safely.
        return json.loads(json.dumps(PRESETS[name]))
    except KeyError:
        raise BriefError(
            f"unknown preset {name!r}; available: {', '.join(preset_names())}"
        ) from None


def load_brief(path: str | Path) -> dict:
    p = Path(path)
    if not p.is_file():
        raise BriefError(f"brief file not found: {p}")
    try:
        data = json.loads(p.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise BriefError(f"brief is not valid JSON ({p}): {exc}") from exc
    if not isinstance(data, dict):
        raise BriefError(f"brief must be a JSON object: {p}")
    return data


def merge_briefs(base: dict, override: dict) -> dict:
    """Shallow-merge ``override`` onto ``base`` (override wins per key)."""
    merged = dict(base)
    merged.update(override)
    return merged


# ---------------------------------------------------------------------------
# Text helpers
# ---------------------------------------------------------------------------

_HASHTAG_RE = re.compile(r"#(\w+)", re.UNICODE)
_MENTION_RE = re.compile(r"@([\w.]+)", re.UNICODE)


def extract_hashtags(text: str) -> list[str]:
    """Hashtags in ``text``, normalised to ``#lowercase``, order kept."""
    seen: list[str] = []
    for tag in _HASHTAG_RE.findall(text or ""):
        norm = "#" + tag.lower()
        if norm not in seen:
            seen.append(norm)
    return seen


def extract_mentions(text: str) -> list[str]:
    """@mentions in ``text``, normalised to ``@lowercase``, order kept."""
    seen: list[str] = []
    for name in _MENTION_RE.findall(text or ""):
        norm = "@" + name.lower().rstrip(".")
        if norm not in seen:
            seen.append(norm)
    return seen


def _norm_tag(tag: str) -> str:
    tag = str(tag).strip().lower()
    return tag if tag.startswith("#") else "#" + tag


def _norm_mention(name: str) -> str:
    name = str(name).strip().lower()
    return name if name.startswith("@") else "@" + name


def find_phrase(text: str, phrase: str) -> bool:
    """Case-insensitive whole-phrase search (flexible inner whitespace)."""
    if not text or not phrase:
        return False
    pattern = r"(?<!\w)" + re.escape(phrase.strip()).replace(r"\ ", r"\s+") + r"(?!\w)"
    return re.search(pattern, text, flags=re.IGNORECASE | re.UNICODE) is not None


# ---------------------------------------------------------------------------
# Checking
# ---------------------------------------------------------------------------


@dataclass
class RuleResult:
    rule: str
    passed: bool
    detail: str

    def to_dict(self) -> dict:
        return {"rule": self.rule, "passed": self.passed, "detail": self.detail}


@dataclass
class VideoInfo:
    duration_s: float
    width: int
    height: int

    @property
    def aspect(self) -> float:
        return self.width / self.height if self.height else 0.0


def video_info_from_probe(info: dict) -> VideoInfo:
    """Build VideoInfo from an ffprobe dict (see render.probe)."""
    from .render import media_duration

    stream = next(
        (s for s in info.get("streams", []) if s.get("codec_type") == "video"),
        None,
    )
    if stream is None:
        raise BriefError("no video stream found in input")
    try:
        width, height = int(stream["width"]), int(stream["height"])
    except (KeyError, TypeError, ValueError) as exc:
        raise BriefError("could not read video dimensions") from exc
    return VideoInfo(duration_s=media_duration(info), width=width, height=height)


def _parse_aspect(value: str) -> float:
    try:
        w, h = str(value).split(":")
        return float(w) / float(h)
    except (ValueError, ZeroDivisionError) as exc:
        raise BriefError(f"invalid aspect_ratio {value!r}; expected e.g. '9:16'") from exc


def check_brief(
    video: VideoInfo,
    caption: str,
    brief: dict,
    transcript: str | None = None,
) -> list[RuleResult]:
    """Run every rule present in ``brief``; return one result per rule."""
    caption = caption or ""
    results: list[RuleResult] = []

    # --- duration -------------------------------------------------------
    dmin, dmax = brief.get("duration_min_s"), brief.get("duration_max_s")
    if dmin is not None or dmax is not None:
        lo = float(dmin) if dmin is not None else 0.0
        hi = float(dmax) if dmax is not None else float("inf")
        ok = lo <= video.duration_s <= hi
        hi_txt = f"{hi:g}s" if hi != float("inf") else "no max"
        results.append(RuleResult(
            "duration", ok,
            f"{video.duration_s:.1f}s (allowed {lo:g}s .. {hi_txt})",
        ))

    # --- aspect ratio / resolution --------------------------------------
    if brief.get("aspect_ratio"):
        target = _parse_aspect(brief["aspect_ratio"])
        tol = float(brief.get("aspect_tolerance", 0.02))
        ok = abs(video.aspect - target) <= tol
        results.append(RuleResult(
            "aspect_ratio", ok,
            f"{video.width}x{video.height} = {video.aspect:.3f} "
            f"(target {brief['aspect_ratio']} = {target:.3f} ± {tol:g})",
        ))
    if brief.get("min_width") is not None or brief.get("min_height") is not None:
        mw = int(brief.get("min_width") or 0)
        mh = int(brief.get("min_height") or 0)
        ok = video.width >= mw and video.height >= mh
        results.append(RuleResult(
            "min_resolution", ok,
            f"{video.width}x{video.height} (minimum {mw}x{mh})",
        ))

    # --- hashtags ---------------------------------------------------------
    tags = extract_hashtags(caption)
    if brief.get("required_hashtags"):
        required = [_norm_tag(t) for t in brief["required_hashtags"]]
        missing = [t for t in required if t not in tags]
        results.append(RuleResult(
            "required_hashtags", not missing,
            "all present" if not missing else f"missing: {', '.join(missing)}",
        ))
    if brief.get("forbidden_hashtags"):
        forbidden = [_norm_tag(t) for t in brief["forbidden_hashtags"]]
        found = [t for t in forbidden if t in tags]
        results.append(RuleResult(
            "forbidden_hashtags", not found,
            "none found" if not found else f"found: {', '.join(found)}",
        ))
    if brief.get("max_hashtags") is not None:
        limit = int(brief["max_hashtags"])
        results.append(RuleResult(
            "max_hashtags", len(tags) <= limit,
            f"{len(tags)} hashtags (max {limit})",
        ))

    # --- words: required (caption or transcript), forbidden (both) -------
    spoken = transcript or ""
    if brief.get("required_words"):
        missing = [
            w for w in brief["required_words"]
            if not (find_phrase(caption, w) or find_phrase(spoken, w))
        ]
        where = "caption/transcript" if transcript is not None else "caption"
        results.append(RuleResult(
            "required_words", not missing,
            f"all present in {where}" if not missing
            else f"missing from {where}: {', '.join(missing)}",
        ))
    if brief.get("forbidden_words"):
        hits: list[str] = []
        for word in brief["forbidden_words"]:
            if find_phrase(caption, word):
                hits.append(f"{word!r} in caption")
            if transcript is not None and find_phrase(spoken, word):
                hits.append(f"{word!r} in transcript")
        results.append(RuleResult(
            "forbidden_words", not hits,
            "none found" if not hits else "found: " + "; ".join(hits),
        ))

    # --- mentions ---------------------------------------------------------
    if brief.get("forbidden_mentions"):
        mentions = extract_mentions(caption)
        forbidden = [_norm_mention(m) for m in brief["forbidden_mentions"]]
        found = [m for m in forbidden if m in mentions]
        results.append(RuleResult(
            "forbidden_mentions", not found,
            "none found" if not found else f"found: {', '.join(found)}",
        ))

    # --- caption length ---------------------------------------------------
    if brief.get("max_caption_chars") is not None:
        limit = int(brief["max_caption_chars"])
        results.append(RuleResult(
            "max_caption_chars", len(caption) <= limit,
            f"{len(caption)} chars (max {limit})",
        ))

    return results


def all_passed(results: list[RuleResult]) -> bool:
    return all(r.passed for r in results)


def format_report(
    results: list[RuleResult],
    brief_name: str = "brief",
    video_label: str = "",
) -> str:
    lines = [f"clipburn check — brief: {brief_name}"]
    if video_label:
        lines.append(f"video: {video_label}")
    for r in results:
        mark = "PASS" if r.passed else "FAIL"
        lines.append(f"[{mark}] {r.rule}: {r.detail}")
    passed = sum(1 for r in results if r.passed)
    verdict = "PASS — ready to post" if all_passed(results) else "FAIL — fix the rules above before posting"
    lines.append(f"result: {passed}/{len(results)} rules passed — {verdict}")
    return "\n".join(lines)


def report_to_dict(
    results: list[RuleResult],
    brief_name: str = "brief",
    video_label: str = "",
) -> dict:
    return {
        "brief": brief_name,
        "video": video_label,
        "passed": all_passed(results),
        "rules": [r.to_dict() for r in results],
    }
