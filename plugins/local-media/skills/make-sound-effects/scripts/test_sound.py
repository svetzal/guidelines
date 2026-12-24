"""Run with: uv run --no-project --with pytest --with numpy --with pillow pytest -p no:cacheprovider test_sound.py"""

from pathlib import Path

import numpy as np
import pytest

from picture import EDGE, LEVEL, PITCH, WIDTH, draw, pitches, tick
from sound import (
    LONGEST,
    PACKS,
    PEAK,
    STEERED,
    VIDEO_AVOID,
    Remote,
    SoundError,
    bytes_to_download,
    check_room,
    choose_seeds,
    decibels,
    drive_of,
    file_stem,
    finish,
    holds_another_model,
    in_place,
    is_final,
    make_loop,
    next_number,
    notes_on_sound,
    notes_on_text,
    parse,
    picture_length,
    seconds_to_make,
    sounding,
    text_settings,
    video_ending,
    video_settings,
    windows,
    with_tag,
    without_silence,
)

RATE = 1000
FILES = (Remote("a", "", 100, ""), Remote("b", "", 50, ""))


def asked(*options):
    return parse(["make", *options])


def tone(seconds, level=0.5, rate=RATE):
    wave = level * np.sin(np.arange(round(seconds * rate)) * 0.5)
    return np.stack([wave, wave], axis=1).astype(np.float32)


def quiet(seconds, rate=RATE):
    return np.zeros((round(seconds * rate), 2), np.float32)


def test_file_names_come_from_the_text_without_its_tags():
    assert file_stem("TrackType: SFX, A Door slams, hard!") == "a-door-slams-hard"
    assert file_stem("...") == "sound"


def test_numbers_go_on_from_the_highest_whatever_the_letter_case():
    assert next_number("door", ["Door-04-seed1.wav", "door-02-seed9.json", "doorbell-09-seed1.wav"]) == 5
    assert next_number("door", []) == 1


def test_an_effect_is_marked_as_one_unless_the_text_says_what_it_is():
    assert with_tag("A coin drops") == "TrackType: SFX, A coin drops"
    assert with_tag("TrackType: Instrument, a harp") == "TrackType: Instrument, a harp"


def test_given_seeds_are_used_and_others_are_drawn():
    assert choose_seeds([3, 4], 1, None) == [3, 4]
    assert choose_seeds(None, 2, lambda: 7) == [7, 7]
    with pytest.raises(SoundError):
        choose_seeds([-1], 1, None)


def test_avoiding_something_needs_guidance():
    assert text_settings(asked("--text", "a", "--seconds", "2"))["guidance"] == 1
    assert text_settings(asked("--text", "a", "--seconds", "2", "--avoid", "b"))["guidance"] == STEERED
    with pytest.raises(SoundError, match="does nothing"):
        text_settings(asked("--text", "a", "--seconds", "2", "--avoid", "b", "--guidance", "1"))


@pytest.mark.parametrize(
    "options",
    [
        [],
        ["--text", "a"],
        ["--text", "a", "--seconds", "1", "--loop"],
        ["--text", "a", "--seconds", "379", "--loop"],
        ["--text", "a", "--seconds", "5", "--loop", "--trim"],
        ["--text", "a", "--seconds", "5", "--draft"],
        ["--text", "a", "--seconds", "5", "--start", "2"],
    ],
)
def test_what_the_text_model_cannot_do_is_refused(options):
    with pytest.raises(SoundError):
        text_settings(asked(*options))


def test_a_video_is_used_to_its_end():
    settings = video_settings(asked("--start", "2"), 10.0)
    assert (settings["start"], settings["seconds"], settings["steps"], settings["avoid"]) == (2, 8, 50, VIDEO_AVOID)


def test_a_draft_takes_fewer_steps_unless_steps_are_given():
    assert video_settings(asked("--draft"), 10.0)["steps"] == 30
    assert video_settings(asked("--draft", "--steps", "12"), 10.0)["steps"] == 12


@pytest.mark.parametrize(
    "options", [["--loop"], ["--trim"], ["--start", "9.5"], ["--seconds", "11"], ["--avoid", "a", "--guidance", "1"]]
)
def test_what_the_video_model_cannot_do_is_refused(options):
    with pytest.raises(SoundError):
        video_settings(asked(*options), 10.0)


def test_the_model_is_asked_for_whole_seconds_and_for_more_when_it_must_loop():
    assert seconds_to_make({"seconds": 1.2, "loop": False}) == 2
    assert seconds_to_make({"seconds": 8, "loop": True}) == 14
    assert seconds_to_make({"seconds": 374, "loop": True}) == LONGEST


def test_the_end_of_a_loop_runs_into_its_start():
    long = np.arange(200, dtype=np.float32)[:, None]
    loop = make_loop(long, 100, 20)
    assert len(loop) == 100
    assert loop[0, 0] == pytest.approx(100)  # what came after the last sample, 99
    assert loop[20:, 0].tolist() == long[20:100, 0].tolist()


def test_a_loop_of_an_even_sound_has_no_dip_or_jump():
    noise = np.random.default_rng(1).normal(0, 0.1, (14 * RATE, 1)).astype(np.float32)
    loop, _ = finish(noise, RATE, 8, loop=True, trim=False)
    parts = loop[:, 0].reshape(16, -1).std(axis=1)
    assert len(loop) == 8 * RATE
    assert parts.max() / parts.min() < 1.3


def test_silence_at_the_ends_is_cut_and_a_silent_sound_is_kept():
    sound = np.concatenate([quiet(0.5), tone(1), quiet(0.5)])
    assert len(without_silence(sound, RATE)) == pytest.approx(1050, abs=10)
    assert len(without_silence(quiet(1), RATE)) == 1000


def test_a_sound_is_cut_to_length_levelled_and_ends_without_a_click():
    sound, before = finish(tone(2), RATE, 1.5, loop=False, trim=False)
    assert len(sound) == 1500
    assert before == pytest.approx(-6, abs=0.1)
    assert decibels(np.abs(sound).max()) == pytest.approx(PEAK, abs=0.01)
    assert sound[0, 0] == sound[-1, 0] == 0


def test_near_silence_is_not_made_loud():
    sound, _ = finish(tone(1, level=0.001), RATE, 1, loop=False, trim=False)
    assert np.abs(sound).max() <= 0.001


def test_it_is_known_when_there_is_sound():
    sound = np.concatenate([quiet(0.5), tone(0.5), quiet(0.5), tone(0.5), quiet(0.1), tone(0.4)])
    assert sounding(sound, RATE) == [(0.5, 1.0), (1.5, 2.5)]
    assert sounding(quiet(1), RATE) == []


def test_long_sounds_are_heard_in_pieces_from_start_to_end():
    assert windows(5, 10, 6) == [0]
    assert windows(25, 10, 6) == [0, 8, 15]
    assert (len(windows(1000, 10, 6)), windows(1000, 10, 6)[-1]) == (6, 990)


def test_doubtful_sounds_get_a_note():
    spans = [(0.0, 1.0)]
    assert notes_on_sound(-3, 0, 0.4, spans) == notes_on_sound(-3, 0, None, spans) == []
    assert "match" in notes_on_sound(-3, 0, 0.1, spans)[0]
    assert "cut off" in notes_on_sound(0, 0.01, 0.4, spans)[0]
    assert "silent" in notes_on_sound(-60, 0, 0.1, spans)[0]


def test_text_that_the_model_reads_badly_gets_a_note():
    assert notes_on_text("A café door") == []
    assert "words" in notes_on_text("word " * 200)[0]
    assert "English" in notes_on_text("雨の音")[0]


def test_a_download_carries_on_and_starts_again_when_a_part_is_too_long():
    assert bytes_to_download(FILES, {"a": 100}, {"b": 20}) == 30
    assert bytes_to_download(FILES, {"a": 100, "b": 50}, {}) == 0
    assert bytes_to_download(FILES, {"a": 100}, {"b": 60}) == 50


def test_a_folder_with_another_model_is_known():
    assert holds_another_model(FILES, {"a": 99})
    assert not holds_another_model(FILES, {"a": 100})


def test_a_full_disk_stops_a_download_before_it_starts():
    check_room(0, 0)
    with pytest.raises(SoundError, match="GB"):
        check_room(10 * 10**9, 11 * 10**9)


def test_only_a_refusal_ends_the_tries():
    assert is_final("The requested URL returned error: 404")
    assert not is_final("The requested URL returned error: 429")
    assert not is_final("Could not resolve host")


def test_the_drive_of_a_folder_is_known():
    assert drive_of(Path("/Volumes/Backup/models")) == "Backup"
    assert drive_of(Path("/Users/me/models")) is None


def test_every_model_file_has_a_checksum_and_a_fixed_version():
    for file in (file for pack in PACKS for file in pack.files):
        assert len(file.sha256) == 64
        assert "/resolve/main/" not in file.url


def test_a_pitch_is_drawn_at_its_height():
    rate = 8000
    low = np.sin(2 * np.pi * 200 * np.arange(rate) / rate)
    high = np.sin(2 * np.pi * 2000 * np.arange(rate) / rate)
    rows = [int(pitches(sound, rate, 10, 100)[:, 5].argmax()) for sound in (low, high)]
    assert rows[1] < rows[0]


def test_any_sound_can_be_drawn():
    for sound in (tone(0.01), quiet(1), tone(3)):
        assert draw(sound, RATE).size == (WIDTH + EDGE, LEVEL + PITCH + 40)
    assert [tick(seconds) for seconds in (0.5, 5, 380)] == [0.05, 0.5, 60]


def test_a_very_long_video_is_done_in_parts():
    with pytest.raises(SoundError, match="in parts"):
        video_settings(asked(), 3600.0)


def test_the_length_of_a_video_is_that_of_its_picture():
    whole = {"start_time": "1.4", "duration": "40.0"}
    assert picture_length({"start_time": "2.4", "duration": "5.0"}, whole) == pytest.approx(6)
    assert picture_length({"start_time": "0", "tags": {"DURATION": "00:01:05.5"}}, {"duration": "90"}) == 65.5
    assert picture_length({}, whole) == 40


def test_the_copy_of_a_video_is_a_file_that_can_hold_its_picture():
    endings = [video_ending(*kind) for kind in ((".MOV", "prores"), (".webm", "vp9"), (".gif", "gif"))]
    assert endings == ["mov", "mp4", "mkv"]


def test_silence_is_drawn_dark():
    assert np.asarray(draw(quiet(1), RATE))[LEVEL + 10 + PITCH // 2, EDGE + WIDTH // 3].max() < 30


def test_a_sound_for_a_part_of_a_video_gets_silence_round_it():
    whole = in_place(np.ones((1000, 1), np.float32), RATE, start=2, length=5)
    assert (len(whole), whole.sum(), sounding(whole, RATE)) == (5000, 1000, [(2.0, 3.0)])
    assert in_place(np.ones((1000, 1), np.float32), RATE, start=4.5, length=5).sum() == 500
