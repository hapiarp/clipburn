from clipburn.render import reframe_filter


def test_reframe_crop():
    f = reframe_filter("crop")
    assert "crop=720:1280" in f
    assert "force_original_aspect_ratio=increase" in f


def test_reframe_blur():
    f = reframe_filter("blur")
    assert "boxblur" in f
    assert "overlay" in f


def test_reframe_unknown_mode():
    try:
        reframe_filter("stretch")
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError")
