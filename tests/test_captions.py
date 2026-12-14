from clipburn.captions import (
    Word,
    build_ass,
    group_words,
    lines_to_srt,
    parse_srt,
)


def words(spec):
    return [Word(text=t, start=s, end=e) for t, s, e in spec]


def test_grouping_max_words():
    ws = words([(f"w{i}", i * 0.3, i * 0.3 + 0.25) for i in range(9)])
    lines = group_words(ws, max_words=4)
    assert [len(l.words) for l in lines] == [4, 4, 1]


def test_grouping_breaks_on_pause():
    ws = words([("hello", 0.0, 0.4), ("there", 0.5, 0.9), ("again", 3.0, 3.4)])
    lines = group_words(ws)
    assert len(lines) == 2
    assert lines[0].text == "hello there"
    assert lines[1].text == "again"


def test_grouping_breaks_on_sentence_end():
    ws = words([("Stop.", 0.0, 0.4), ("Go", 0.5, 0.8), ("now", 0.9, 1.2)])
    lines = group_words(ws)
    assert lines[0].text == "Stop."
    assert lines[1].text == "Go now"


def test_grouping_skips_empty_words():
    ws = words([("  ", 0.0, 0.2), ("real", 0.3, 0.6)])
    lines = group_words(ws)
    assert len(lines) == 1 and lines[0].text == "real"


def test_ass_contains_karaoke_and_safe_zone():
    lines = group_words(words([("hello", 0.0, 0.5), ("world", 0.6, 1.1)]))
    ass = build_ass(lines)
    assert "PlayResX: 720" in ass
    assert "PlayResY: 1280" in ass
    assert "{\\k50}hello" in ass
    assert "{\\k60}world" in ass  # includes 0.1s gap before the word
    assert ",340," in ass  # MarginV safe zone
    assert "Dialogue: 0,0:00:00.00,0:00:01.25" in ass  # end + 0.15 hold


def test_ass_uppercase_and_style_validation():
    lines = group_words(words([("hello", 0.0, 0.5)]))
    assert "HELLO" in build_ass(lines, uppercase=True)
    try:
        build_ass(lines, style="nope")
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError for unknown style")


def test_ass_escapes_braces():
    lines = group_words(words([("{wow}", 0.0, 0.5)]))
    assert "\\{wow\\}" in build_ass(lines)


def test_srt_roundtrip():
    lines = group_words(words([("hello", 0.0, 0.5), ("world", 0.6, 1.1)]))
    srt = lines_to_srt(lines)
    assert "00:00:00,000 --> 00:00:01,100" in srt
    parsed = parse_srt(srt)
    assert len(parsed) == 1
    assert parsed[0].text == "hello world"
    # Even word timing across the cue.
    assert parsed[0].words[0].start == 0.0
    assert abs(parsed[0].words[1].end - 1.1) < 1e-9


def test_parse_srt_strips_tags_and_skips_garbage():
    srt = "1\n00:00:01,000 --> 00:00:02,000\n<i>hi</i> there\n\nnot a cue\n"
    lines = parse_srt(srt)
    assert len(lines) == 1
    assert lines[0].text == "hi there"


def test_ass_lines_never_overlap_and_scale_with_height():
    ws = words([("one", 0.0, 0.5), ("two", 0.55, 1.0), ("three", 2.0, 2.5)])
    lines = group_words(ws, max_words=1)
    ass = build_ass(lines, width=1080, height=1920)
    # First line ends at next line start (0.55), not end+0.15=0.65.
    assert "Dialogue: 0,0:00:00.00,0:00:00.55" in ass
    # Font 64 -> 96 and MarginV 340 -> 510 at 1920 tall.
    assert ",96," in ass
    assert ",510," in ass
