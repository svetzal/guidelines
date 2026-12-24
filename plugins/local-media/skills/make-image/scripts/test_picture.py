"""Run with: uv run --no-project --with pytest pytest -p no:cacheprovider test_picture.py"""

from pathlib import Path

import pytest

from picture import (
    MAX_PIXELS,
    SIZES,
    PictureError,
    choose_seeds,
    drive_of,
    failure_reason,
    file_stem,
    fit_within,
    gigabytes_to_download,
    next_number,
    parse_size,
)


@pytest.mark.parametrize("name", SIZES)
def test_every_named_shape_is_a_size_the_model_accepts(name):
    width, height = parse_size(name)
    assert parse_size(f"{width}x{height}") == (width, height)


@pytest.mark.parametrize("text", ["big", "1024", "1024x", "128x1024", "4112x256", "4096x2048", "-16x1024"])
def test_a_size_the_model_cannot_make_is_refused(text):
    with pytest.raises(PictureError):
        parse_size(text)


def test_a_size_off_the_grid_is_answered_with_the_nearest_one():
    with pytest.raises(PictureError, match="1920x1088"):
        parse_size("1920x1080")


def test_large_photos_shrink_and_keep_their_shape():
    width, height = fit_within(4032, 3024, 1024 * 1024)
    assert width * height <= 1024 * 1024
    assert width / height == pytest.approx(4 / 3, rel=0.01)


def test_small_images_are_never_enlarged():
    assert fit_within(640, 480, MAX_PIXELS) == (640, 480)


@pytest.mark.parametrize(
    ("text", "stem"),
    [
        ("Winter Lights", "winter-lights"),
        ("A red canoe, on a still lake at dawn", "a-red-canoe-on-a-still"),
        ("../../etc: x", "etc-x"),
        ("Café à Montréal", "café-à-montréal"),
        ("!!!", "image"),
    ],
)
def test_names_become_plain_file_names(text, stem):
    assert file_stem(text) == stem


def test_a_new_image_never_reuses_a_number():
    names = ["poster-01-seed4.png", "poster-09-seed4.json", "poster-two-30-seed1.png", "notes.txt"]
    assert next_number("poster", names) == 10
    assert next_number("canoe", names) == 1
    assert next_number("poster", ["Poster-04-seed1.png"]) == 5


def test_given_seeds_win_over_random_ones():
    assert choose_seeds([5, 6], 1, lambda: 7) == [5, 6]
    assert choose_seeds(None, 3, lambda: 7) == [7, 7, 7]


@pytest.mark.parametrize("seed", [-1, 2**32])
def test_a_seed_out_of_range_is_refused(seed):
    with pytest.raises(PictureError):
        choose_seeds([seed], 1, lambda: 7)


def test_a_stopped_download_needs_only_the_rest():
    assert gigabytes_to_download(10, present=0, free=100) == 10
    assert gigabytes_to_download(10, present=7.5, free=100) == 2.5


def test_a_download_that_would_fill_the_disk_is_refused():
    with pytest.raises(PictureError, match="8.0 GB more"):
        gigabytes_to_download(10, present=2, free=9)


def test_a_failed_download_says_why():
    log = "Warning: no token\nError: Connection refused.\nHint: set HF_DEBUG=1\n"
    assert failure_reason(log) == "Connection refused"
    assert failure_reason("Traceback\nOSError: disk full\nHint: x") == "OSError: disk full"
    assert failure_reason("") == "no reason given"


def test_the_drive_of_a_folder_is_known():
    assert drive_of(Path("/Volumes/Big Disk/models/one")) == "Big Disk"
    assert drive_of(Path("/Users/ann/Volumes/models")) is None
    assert drive_of(Path("/Volumes")) is None
