from clipburn.silence import (
    cut_filter,
    keep_ranges,
    parse_silencedetect,
    remap_time,
)

STDERR = """
[silencedetect @ 0x1] silence_start: 2.0
[silencedetect @ 0x1] silence_end: 4.0 | silence_duration: 2.0
[silencedetect @ 0x1] silence_start: 6.5
[silencedetect @ 0x1] silence_end: 6.9 | silence_duration: 0.4
[silencedetect @ 0x1] silence_start: 9.0
"""


def test_parse_silencedetect_closes_trailing_silence():
    assert parse_silencedetect(STDERR, duration=10.0) == [
        (2.0, 4.0),
        (6.5, 6.9),
        (9.0, 10.0),
    ]


def test_keep_ranges_cuts_long_silences_only():
    silences = [(2.0, 4.0), (6.5, 6.9), (9.0, 10.0)]
    keeps = keep_ranges(silences, duration=10.0, min_silence=0.6, pad=0.1)
    # 0.4s pause at 6.5 is kept; long silences are cut with 0.1s padding.
    assert keeps == [(0.0, 2.1), (3.9, 9.1)]


def test_keep_ranges_no_silence():
    assert keep_ranges([], duration=5.0) == [(0.0, 5.0)]


def test_remap_time():
    keeps = [(0.0, 2.1), (3.9, 9.1)]
    assert remap_time(1.0, keeps) == 1.0
    assert remap_time(3.0, keeps) == 2.1  # clamped to cut boundary, not dropped
    assert abs(remap_time(5.0, keeps) - (2.1 + 1.1)) < 1e-9


def test_cut_filter_labels():
    f = cut_filter([(0.0, 2.1), (3.9, 9.1)])
    assert "concat=n=2:v=1:a=1[vcut][acut]" in f
    assert "trim=start=3.900:end=9.100" in f


def test_keep_ranges_silence_at_start_leaves_no_scrap():
    assert keep_ranges([(0.0, 2.0)], duration=5.0, pad=0.12) == [(1.88, 5.0)]
