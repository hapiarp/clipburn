import json
from pathlib import Path

import pytest

from clipburn import cli
from clipburn.briefcheck import (
    PRESETS,
    BriefError,
    VideoInfo,
    all_passed,
    check_brief,
    extract_hashtags,
    extract_mentions,
    find_phrase,
    get_preset,
    load_brief,
    merge_briefs,
)

VIDEO = VideoInfo(duration_s=45.0, width=720, height=1280)
GOOD_CAPTION = "Cara bagi aset pakai Mobee #Mobee #deversifikasiaset #Belisahamus #mobeeclips"


def rule(results, name):
    return next(r for r in results if r.rule == name)


def test_extract_hashtags_and_mentions_normalised():
    assert extract_hashtags("halo #Mobee #mobee #FYP") == ["#mobee", "#fyp"]
    assert extract_mentions("tag @BevanPramudt dan @mobee.id.") == [
        "@bevanpramudt", "@mobee.id",
    ]


def test_find_phrase_whole_word_case_insensitive():
    assert find_phrase("Janji PASTI   PROFIT besar", "pasti profit")
    assert find_phrase("target 500T tercapai", "500T")
    assert not find_phrase("profitabilitas naik", "profit")
    assert not find_phrase("", "mobee")


def test_bevan_preset_passes_good_clip():
    results = check_brief(VIDEO, GOOD_CAPTION, get_preset("bevan-mobee"))
    assert all_passed(results), [r.detail for r in results if not r.passed]


def test_duration_rule_fails_outside_range():
    brief = get_preset("bevan-mobee")
    short = check_brief(VideoInfo(10.0, 720, 1280), GOOD_CAPTION, brief)
    long = check_brief(VideoInfo(180.0, 720, 1280), GOOD_CAPTION, brief)
    assert not rule(short, "duration").passed
    assert not rule(long, "duration").passed


def test_aspect_rule_fails_landscape():
    results = check_brief(
        VideoInfo(45.0, 1280, 720), GOOD_CAPTION, get_preset("bevan-mobee"))
    assert not rule(results, "aspect_ratio").passed


def test_missing_and_forbidden_hashtags():
    brief = {
        "required_hashtags": ["#Mobee", "#mobeeclips"],
        "forbidden_hashtags": ["#fyp"],
        "max_hashtags": 2,
    }
    results = check_brief(VIDEO, "halo #Mobee #fyp #extra", brief)
    assert not rule(results, "required_hashtags").passed
    assert "#mobeeclips" in rule(results, "required_hashtags").detail
    assert not rule(results, "forbidden_hashtags").passed
    assert not rule(results, "max_hashtags").passed


def test_forbidden_words_in_caption_and_transcript():
    brief = {"forbidden_words": ["triliun", "pasti profit"]}
    in_caption = check_brief(VIDEO, "target triliun rupiah", brief)
    assert not rule(in_caption, "forbidden_words").passed
    in_speech = check_brief(
        VIDEO, "caption bersih", brief,
        transcript="ini pasti profit buat kamu")
    assert not rule(in_speech, "forbidden_words").passed
    assert "transcript" in rule(in_speech, "forbidden_words").detail
    clean = check_brief(VIDEO, "caption bersih", brief, transcript="halo semua")
    assert rule(clean, "forbidden_words").passed


def test_required_word_can_come_from_transcript():
    brief = {"required_words": ["Mobee"]}
    spoken = check_brief(VIDEO, "caption tanpa brand", brief,
                          transcript="aku pakai Mobee buat diversifikasi")
    assert rule(spoken, "required_words").passed
    missing = check_brief(VIDEO, "caption tanpa brand", brief)
    assert not rule(missing, "required_words").passed


def test_forbidden_mention_and_caption_length():
    brief = {"forbidden_mentions": ["@bevanpramudt"], "max_caption_chars": 10}
    results = check_brief(VIDEO, "makasih @BevanPramudt keren banget", brief)
    assert not rule(results, "forbidden_mentions").passed
    assert not rule(results, "max_caption_chars").passed


def test_drama_preset_exactly_five_hashtags():
    caption = "serobot antrean #fbpro #jangkauanluas #fyp #reelsfb #dramarumahtangga"
    assert all_passed(check_brief(VIDEO, caption, get_preset("drama-pintu-sebelah")))
    extra = check_brief(VIDEO, caption + " #viral", get_preset("drama-pintu-sebelah"))
    assert not rule(extra, "max_hashtags").passed
    missing = check_brief(VIDEO, "#fbpro #fyp", get_preset("drama-pintu-sebelah"))
    assert not rule(missing, "required_hashtags").passed


def test_preset_loading_and_unknown_preset():
    assert get_preset("miranda")["required_hashtags"] == ["#LiterallyMi", "#M1226C1KC"]
    with pytest.raises(BriefError):
        get_preset("tidak-ada")
    # Presets are copies: mutating one must not poison the next load.
    get_preset("miranda")["required_hashtags"].append("#x")
    assert "#x" not in get_preset("miranda")["required_hashtags"]


def test_example_brief_files_match_presets():
    briefs_dir = Path(__file__).parent.parent / "examples" / "briefs"
    for name, preset in PRESETS.items():
        on_disk = json.loads((briefs_dir / f"{name}.json").read_text(encoding="utf-8"))
        assert on_disk == preset, name


def test_load_and_merge_brief(tmp_path):
    path = tmp_path / "brief.json"
    path.write_text(json.dumps({"duration_max_s": 60}), encoding="utf-8")
    merged = merge_briefs(get_preset("bevan-mobee"), load_brief(path))
    assert merged["duration_max_s"] == 60
    assert merged["duration_min_s"] == 15
    with pytest.raises(BriefError):
        load_brief(tmp_path / "nope.json")
    bad = tmp_path / "bad.json"
    bad.write_text("{bukan json", encoding="utf-8")
    with pytest.raises(BriefError):
        load_brief(bad)


def _fake_probe(duration=45.0, width=720, height=1280):
    return lambda path: {
        "format": {"duration": str(duration)},
        "streams": [{"codec_type": "video", "width": width, "height": height}],
    }


def test_cli_check_exit_codes(tmp_path, monkeypatch, capsys):
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"fake")
    monkeypatch.setattr(cli, "probe", _fake_probe())

    ok = cli.main(["check", str(video), "--preset", "bevan-mobee",
                   "--caption", GOOD_CAPTION])
    assert ok == 0
    assert "PASS" in capsys.readouterr().out

    fail = cli.main(["check", str(video), "--preset", "bevan-mobee",
                     "--caption", "caption kurang hashtag #Mobee"])
    assert fail == 1
    assert "FAIL" in capsys.readouterr().out

    as_json = cli.main(["check", str(video), "--preset", "drama-pintu-sebelah",
                        "--caption", "#fbpro", "--json"])
    assert as_json == 1
    report = json.loads(capsys.readouterr().out)
    assert report["passed"] is False
    assert report["brief"] == "drama-pintu-sebelah"

    # No brief/preset and missing input are usage errors (exit 2).
    assert cli.main(["check", str(video)]) == 2
    assert cli.main(["check", str(tmp_path / "nope.mp4"),
                     "--preset", "miranda"]) == 2
