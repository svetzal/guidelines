"""Run with: uv run --no-project --with pytest --with numpy pytest -p no:cacheprovider test_song.py"""

from pathlib import Path

import numpy as np
import pytest

from song import (
    SongError,
    checked_score,
    choose_seeds,
    drive_of,
    ending_start,
    ends_loud,
    failure_reason,
    folder_name,
    generation_options,
    gigabytes_to_download,
    input_notes,
    next_take,
    plan_key,
    sung_lines,
    was_cut_off,
)


@pytest.mark.parametrize(
    ("written", "spelled"),
    [("A minor", "A minor"), ("Am", "A minor"), ("Bb major", "B♭ major"), ("f#min", "F# minor"), ("C", "C major")],
)
def test_keys_are_spelled_as_the_plan_spells_them(written, spelled):
    assert plan_key(written) == spelled


@pytest.mark.parametrize("key", ["H minor", "", "A minor blues"])
def test_a_key_that_does_not_exist_is_refused(key):
    with pytest.raises(SongError):
        plan_key(key)


def test_fixed_values_reach_the_model_under_its_own_names():
    song = {"description": " Folk ", "bpm": 96, "key": "Am", "beats_per_bar": 3, "duration": 120, "score": True}
    assert generation_options(song, "[Verse]\nHello\n") == {
        "caption": "Folk",
        "lyrics": "[Verse]\nHello",
        "abc": True,
        "bpm": 96,
        "keyscale": "A minor",
        "timesignature": "3",
        "duration": 120,
    }


SCORE = "M:3/4\nK:Gm\nB2 AB G2|\n"


def test_a_score_from_a_file_reaches_the_model():
    options = generation_options({"description": "Folk", "score": "tune.abc"}, "", SCORE)
    assert options["score"] == SCORE
    assert options["abc"] is True


def test_a_whole_score_is_accepted():
    assert checked_score(SCORE, "tune.abc") == SCORE.strip()
    assert checked_score(SCORE + "V: Ins\nG6|] % the end\n% a comment\n", "tune.abc")


@pytest.mark.parametrize("score", ["", "B2 AB G2|", "K:Gm\n", "K:Gm\nB2 AB G2|\nG6", "K:Gm\nV: Ins\n"])
def test_a_score_the_model_would_lose_part_of_is_refused(score):
    with pytest.raises(SongError):
        checked_score(score, "tune.abc")


def test_a_score_without_a_duration_is_pointed_out():
    options = {"lyrics": "la", "score": SCORE}
    assert "score" in input_notes(options)[0]
    assert input_notes({**options, "duration": 60}) == []


def test_values_left_out_are_left_to_the_model():
    assert generation_options({"description": "Folk"}, "") == {"caption": "Folk", "lyrics": "", "abc": False}


@pytest.mark.parametrize(
    "song",
    [
        {},
        {"description": "  "},
        {"description": "Folk", "tempo": 96},
        {"description": "Folk", "bpm": "96"},
        {"description": "Folk", "bpm": True},
        {"description": "Folk", "bpm": 500},
        {"description": "Folk", "duration": 601},
        {"description": "Folk", "language": "English"},
        {"description": "x" * 4076},
    ],
)
def test_inputs_the_model_cannot_use_are_refused(song):
    with pytest.raises(SongError):
        generation_options(song, "")


def test_seeds_come_from_the_command_then_the_song_then_chance():
    def draw():
        return 7

    assert choose_seeds([1, 2], [5], None, draw) == [5]
    assert choose_seeds([1, 2], None, 3, draw) == [7, 7, 7]
    assert choose_seeds([1, 2], None, None, draw) == [1, 2]
    assert choose_seeds([], None, None, draw) == [7]


@pytest.mark.parametrize("seed", [-1, 2**32, "42", True])
def test_a_seed_the_model_would_change_is_refused(seed):
    with pytest.raises(SongError):
        choose_seeds([seed], None, None, lambda: 7)


def test_a_new_take_never_reuses_a_number():
    assert next_take([]) == 1
    assert next_take(["song.toml", "take-01-seed4.flac", "take-09-seed4.json"]) == 10


def test_titles_become_safe_folder_names():
    assert folder_name("  AC/DC: live ") == "AC DC live"
    with pytest.raises(SongError):
        folder_name("../")


def test_section_tags_are_not_sung():
    assert sung_lines("[Verse 1 - Piano]\nHello\n\n(oh yeah)\n[Solo]") == ["Hello", "(oh yeah)"]


def test_surprising_inputs_are_pointed_out():
    assert "instrumental" in input_notes({"lyrics": "[Solo]"})[0]
    assert "tight" in input_notes({"lyrics": "la\n" * 40, "duration": 30})[0]
    assert input_notes({"lyrics": "la\n" * 10, "duration": 60}) == []


def ended(stage, reason):
    return {"event": "stage_end", "stage": stage, "reason": reason}


def test_a_song_is_cut_off_only_when_its_music_hits_the_limit():
    assert was_cut_off([ended("plan", "stop"), ended("music", "length"), {"event": "audio"}])
    assert not was_cut_off([ended("plan", "length"), ended("music", "stop")])
    assert not was_cut_off([])


def test_a_new_ending_keeps_the_first_half_and_the_part_a_retake_keeps():
    assert ending_start(40, 8, 0) == 32
    assert ending_start(10, 8, 0) == 5
    assert ending_start(40, 12, 35) == 35


def test_a_song_that_stops_at_full_volume_is_told_from_one_that_dies_away():
    loud = np.ones((1000, 2), dtype=np.float32)
    assert ends_loud(loud, 50)
    assert not ends_loud(loud * np.linspace(1, 0, 1000)[:, None], 50)
    assert not ends_loud(np.zeros((1000, 2), dtype=np.float32), 50)


def test_a_stopped_download_needs_only_the_rest():
    assert gigabytes_to_download(10, present=0, free=100) == 10
    assert gigabytes_to_download(10, present=7.5, free=100) == 2.5


def test_a_download_that_would_fill_the_disk_is_refused():
    with pytest.raises(SongError, match="8.0 GB more"):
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
