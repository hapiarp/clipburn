from clipburn.captions import (
    CaptionLine,
    Word,
    build_ass,
    fit_headline,
    wrap_headline,
)

LINES = [CaptionLine(words=[Word("halo", 0.0, 0.5), Word("semua", 0.5, 1.0)])]


def test_wrap_headline_max_lines():
    lines = wrap_headline("satu dua tiga empat lima enam tujuh", max_chars=12)
    assert all(len(ln) <= 12 or " " not in ln for ln in lines)
    assert " ".join(lines) == "satu dua tiga empat lima enam tujuh"


def test_fit_headline_shrinks_long_text_to_three_lines():
    text = "SEROBOT ANTREAN OBAT ANAK DEMAM DI PUSKESMAS PAGI INI JUGA"
    lines, fontsize = fit_headline(text, width=720, height=1280)
    assert 1 <= len(lines) <= 3
    assert fontsize >= 20
    # Short headline keeps the big clipper-standard size (~6.9% of height).
    short_lines, short_fs = fit_headline("HOOK BESAR", width=720, height=1280)
    assert short_lines == ["HOOK BESAR"]
    assert short_fs == round(1280 * 0.069)


def test_build_ass_with_headline_band():
    ass = build_ass(
        LINES, width=720, height=1280,
        headline="SEROBOT ANTREAN KASIR", duration=30.0,
    )
    assert "Style: Headline," in ass
    assert "Style: HeadlineBand," in ass
    # Full-width black band rectangle at the bottom of the frame.
    assert "\\p1}m 0 0 l 720 0" in ass
    assert "SEROBOT" in ass
    # Headline spans the whole clip duration.
    assert "0:00:00.00,0:00:30.00,Headline," in ass
    # Captions still present (written after the band, so drawn on top).
    assert ",Default,," in ass
    assert ass.index("HeadlineBand,,") < ass.index(",Default,,")


def test_build_ass_without_headline_has_no_band_event():
    ass = build_ass(LINES, width=720, height=1280)
    assert "HeadlineBand,," not in ass
    assert "\\p1" not in ass
