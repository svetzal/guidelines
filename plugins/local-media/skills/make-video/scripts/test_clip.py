"""Run with: uv run --no-project --with pytest pytest -p no:cacheprovider test_clip.py"""

import base64
from pathlib import Path

import pytest

from clip import (
    DRAFT_SIZES,
    FPS,
    FRAMES_MODEL,
    MAX_PIXELS,
    NO_REFERENCES,
    REFERENCE_FIELDS,
    REFERENCES_MODEL,
    SIZES,
    ClipError,
    Remote,
    bytes_to_download,
    check_counts,
    check_longest,
    check_request_size,
    check_room,
    check_shortest,
    check_shots,
    check_total,
    choose_seeds,
    drive_of,
    failure_reason,
    file_stem,
    frames_for,
    holds_another_model,
    is_final,
    is_other_model,
    label_notes,
    next_number,
    parse_size,
    part_cut_off,
    prompt_notes,
    reference_frames,
    reference_labels,
    request_body,
    shape_of,
    with_pictures,
)

FULL = "integrated_multimodal_description: [Shot 1] A canoe.\n\noverall_soundscape: Water.\n\nnon_diegetic_music: N/A"
REFERENCED = """subject_definitions:
<Subject 1> is the woman in <Picture 1>.

summary:
[reference generation] <Subject 1> drinks tea.

retention_analysis:
<Subject 1> (appears in [Shot 1]): fully_preserved - her face and coat are kept.

detailed_description:
The target video is live-action.
[Shot 1] Anna lifts a cup.

overall_soundscape:
Room tone.

non_diegetic_music:
N/A"""


@pytest.mark.parametrize("name", SIZES)
def test_every_named_shape_is_a_size_the_model_accepts(name):
    width, height = parse_size(name, "standard")
    assert parse_size(f"{width}x{height}", "standard") == (width, height)
    assert width * height <= MAX_PIXELS


@pytest.mark.parametrize("name", DRAFT_SIZES)
def test_a_draft_is_smaller_and_keeps_its_shape(name):
    draft, full = parse_size(name, "draft"), parse_size(name, "standard")
    assert parse_size("{}x{}".format(*draft), "best") == draft
    assert draft[0] * draft[1] < full[0] * full[1] / 2
    assert part_cut_off(draft, full) < 0.04


def test_a_size_that_was_asked_for_is_kept_in_a_draft():
    assert parse_size("wide-hd", "draft") == SIZES["wide-hd"]
    assert parse_size("960x544", "draft") == (960, 544)


@pytest.mark.parametrize("text", ["big", "960", "960x", "128x960", "1376x768", "-32x960"])
def test_a_size_the_model_cannot_make_is_refused(text):
    with pytest.raises(ClipError):
        parse_size(text, "standard")


def test_a_size_off_the_grid_is_answered_with_the_nearest_one():
    with pytest.raises(ClipError, match="960x544"):
        parse_size("960x540", "standard")


@pytest.mark.parametrize(
    ("picture", "shape"),
    [
        ((1920, 1080), "wide"),
        ((3000, 1000), "wide"),
        ((4032, 3024), "landscape"),
        ((1000, 1000), "square"),
        ((832, 1248), "portrait"),
        ((1080, 1920), "tall"),
    ],
)
def test_the_clip_takes_the_shape_of_the_picture(picture, shape):
    assert shape_of(*picture) == shape


def test_only_a_picture_of_another_shape_is_cut():
    assert part_cut_off((1920, 1088), (960, 544)) == 0
    assert part_cut_off((1000, 1000), (1000, 500)) == part_cut_off((500, 1000), (1000, 1000)) == 0.5


@pytest.mark.parametrize("seconds", [2, 4, 5, 7.5, 10, 15])
def test_a_length_becomes_the_nearest_one_the_model_makes(seconds):
    frames = frames_for(seconds)
    assert frames % 17 == 5
    assert abs(frames / FPS - seconds) <= 17 / FPS / 2


@pytest.mark.parametrize("seconds", [0, 1.9, 16, float("nan")])
def test_a_length_the_model_cannot_make_is_refused(seconds):
    with pytest.raises(ClipError):
        frames_for(seconds)


def test_a_clip_too_large_for_the_engine_is_refused_before_rendering():
    check_total(frames_for(15), SIZES["wide"])
    with pytest.raises(ClipError, match="can last 11 seconds"):
        check_total(frames_for(15), SIZES["wide-hd"])


def test_cuts_must_follow_each_other_inside_the_clip():
    check_shots(
        "[Shot 1] A bell. At 12:30 it rings. [Shot 2] At 00:02.500, the camera cuts. [Shot 3] At 00:04.000, it cuts.", 5
    )
    with pytest.raises(ClipError, match="later"):
        check_shots("[Shot 2] At 00:04.000, the camera cuts. [Shot 3] At 00:02.000, it cuts.", 5)
    with pytest.raises(ClipError, match=r"cuts at 6 s, but the clip lasts 5\.17 s"):
        check_shots("[Shot 2] At 00:06.000, the camera cuts to a dog.", 5.17)


def test_a_prompt_in_the_trained_layout_needs_no_notes():
    assert prompt_notes(FULL) == []
    assert len(prompt_notes("A canoe on a lake")) == 3
    assert len(prompt_notes(FULL.replace("[Shot 1] ", ""))) == 1


def test_pictures_are_placed_on_the_timeline():
    prompt = "[Shot 1] A. [Shot 2] At 00:02.000, the camera cuts to B."
    assert with_pictures(prompt, 5.17, first=False, last=False) == prompt
    first = with_pictures(prompt, 5.17, first=True, last=False)
    assert "at 0.00 seconds" in first
    assert first.endswith("\n\n" + prompt)
    assert "[Shot 2]) aligns with the 5.17-second" in with_pictures(prompt, 5.17, first=False, last=True)
    both = with_pictures(prompt, 5.17, first=True, last=True)
    assert "Picture 1 (from Shot 1) aligns with the 0.00-second" in both
    assert "Picture 2 (from Shot 2) aligns with the 5.17-second" in both


def test_a_prompt_that_already_places_its_pictures_is_left_alone():
    prompt = with_pictures("A", 5, first=True, last=True)
    assert with_pictures(prompt, 5, first=True, last=True) == prompt


@pytest.mark.parametrize(
    ("text", "stem"),
    [
        ("Winter Lights", "winter-lights"),
        (REFERENCED, "anna-lifts-a-cup-overall-soundscape"),
        (FULL, "a-canoe-overall-soundscape-water-non"),
        ("integrated_multimodal_description: [Shot 1] A red canoe drifts on a still lake", "a-red-canoe-drifts-on-a"),
        ("../../etc: x", "etc-x"),
        ("!!!", "clip"),
    ],
)
def test_names_become_plain_file_names(text, stem):
    assert file_stem(text) == stem


def test_a_new_clip_never_reuses_a_number():
    names = ["canoe-01-seed4.mp4", "canoe-09-seed4.json", "canoe-two-30-seed1.mp4", "notes.txt"]
    assert next_number("canoe", names) == 10
    assert next_number("dog", names) == 1
    assert next_number("canoe", ["Canoe-04-seed1.mp4"]) == 5


def test_given_seeds_win_over_random_ones():
    assert choose_seeds([5, 6], 1, lambda: 7) == [5, 6]
    assert choose_seeds(None, 3, lambda: 7) == [7, 7, 7]
    with pytest.raises(ClipError):
        choose_seeds([-1], 1, lambda: 7)


def test_a_stopped_download_needs_only_the_rest():
    files = [Remote("a", "", 100, ""), Remote("b", "", 50, "")]
    assert bytes_to_download(files, {}, {}) == 150
    assert bytes_to_download(files, {"b": 50}, {"a": 70}) == 30


def test_a_damaged_file_or_part_is_fetched_whole():
    files = [Remote("a", "", 100, "")]
    assert bytes_to_download(files, {"a": 90}, {}) == 100
    assert bytes_to_download(files, {}, {"a": 101}) == 100


def test_the_files_of_another_model_are_never_replaced():
    files = [Remote("config.json", "", 100, ""), Remote("vocab.json", "", 50, "")]
    assert holds_another_model(files, {"config.json": 90, "vocab.json": 50})
    assert not holds_another_model(files, {"vocab.json": 50})


@pytest.mark.parametrize(
    ("reason", "final"),
    [
        ("The requested URL returned error: 404", True),
        ("The requested URL returned error: 429", False),
        ("The requested URL returned error: 503", False),
        ("Could not resolve host: huggingface.co", False),
        ("", False),
    ],
)
def test_only_a_lasting_refusal_ends_a_download_at_once(reason, final):
    assert is_final(reason) is final


def test_a_download_that_would_fill_the_disk_is_refused():
    check_room(0, free=0)
    check_room(70 * 10**9, free=80 * 10**9)
    with pytest.raises(ClipError, match=r"70\.0 GB"):
        check_room(70 * 10**9, free=74 * 10**9)


def test_the_request_carries_the_quality_and_only_the_pictures_given():
    inputs = {"prompt": "x", "size": (960, 544), "frames": 124, "quality": "draft", "first": b"png", "last": None}
    inputs |= NO_REFERENCES | {"detail": "match"}
    body = request_body(inputs, 7)
    assert body["turbo"] is True
    assert body["seed"] == 7
    assert base64.b64decode(body["first_frame_image"]) == b"png"
    assert "last_frame_image" not in body
    assert not [name for name in body if name.startswith("ref_")]
    assert "turbo" not in request_body(inputs | {"quality": "best"}, 7)


def test_the_request_carries_references_in_the_order_given():
    inputs = {"prompt": "x", "size": (960, 544), "frames": 124, "quality": "draft", "first": None, "last": None}
    inputs |= {"images": [b"a", b"b"], "videos": [([b"1", b"2"], b"wav"), ([b"3"], None)], "audios": [b"c"]}
    body = request_body(inputs | {"detail": "max"}, 7)
    assert [base64.b64decode(image) for image in body["ref_images"]] == [b"a", b"b"]
    assert body["ref_image_size"] == "max"
    assert [base64.b64decode(frame) for frame in body["ref_videos"][0]["frames"]] == [b"1", b"2"]
    assert base64.b64decode(body["ref_videos"][0]["audio"]) == b"wav"
    assert "audio" not in body["ref_videos"][1]
    assert [base64.b64decode(audio) for audio in body["ref_audios"]] == [b"c"]


def test_references_are_numbered_by_kind_with_the_sound_of_videos_first():
    labels = reference_labels(["a.png", "b.png"], [("quiet.mp4", False), ("talk.mp4", True)], ["voice.wav"])
    assert labels == {
        "Picture 1": "a.png",
        "Picture 2": "b.png",
        "Video 1": "quiet.mp4",
        "Video 2": "talk.mp4",
        "Audio 1": "the sound of talk.mp4",
        "Audio 2": "voice.wav",
    }


def test_a_prompt_must_match_its_references():
    labels = {"Picture 1": "anna.png"}
    assert prompt_notes(REFERENCED, REFERENCE_FIELDS) == label_notes(REFERENCED, labels) == []
    assert "voice.wav" in label_notes(REFERENCED, labels | {"Audio 1": "voice.wav"})[0]
    assert "<Subject 2>" in label_notes(REFERENCED + " <Subject 2> waves.", labels)[0]
    with pytest.raises(ClipError, match=r"<Video 1>.*Given: <Picture 1>"):
        label_notes(REFERENCED + " <Video 1>", labels)


def test_more_references_than_the_model_takes_are_refused():
    check_counts(image=9, video=3, audio=0)
    with pytest.raises(ClipError, match="at most 3 reference audio"):
        check_counts(image=0, video=0, audio=4)
    with pytest.raises(ClipError, match="at most 12"):
        check_counts(image=9, video=3, audio=1)


def test_references_of_the_wrong_length_are_refused():
    check_shortest("a.mp4", 2.0)
    with pytest.raises(ClipError, match="at least 2 s"):
        check_shortest("a.mp4", 1.9)
    check_longest("audio", [2, 13])
    with pytest.raises(ClipError, match=r"16\.0 s together"):
        check_longest("audio", [8, 8])


def test_references_as_long_as_the_clip_are_accepted():
    check_longest("video", [frames_for(15) / FPS])
    check_longest("video", [frames_for(5) / FPS] * 3)


def test_references_too_large_for_one_request_are_refused():
    check_request_size([bytes(1000)] * 9)
    with pytest.raises(ClipError, match="too large"):
        check_request_size([bytes(100_000_000)] * 4)


def test_a_folder_of_the_other_model_is_known_by_any_of_its_own_files():
    frames, references = FRAMES_MODEL.files, REFERENCES_MODEL.files
    for file in set(frames) - set(references):
        assert is_other_model({file.name: file.size}, references, frames)
        assert not is_other_model({file.name: file.size}, frames, frames)
    shared = {file.name: file.size for file in set(frames) & set(references)}
    assert not is_other_model(shared, references, frames)


@pytest.mark.parametrize(
    ("available", "wanted", "used"), [(400, 124, 124), (100, 124, 90), (124, 124, 124), (4, 56, 0)]
)
def test_a_reference_video_is_cut_to_a_length_the_engine_uses(available, wanted, used):
    assert reference_frames(available, wanted) == used


def test_the_two_models_differ_only_in_what_must_be_fetched_again():
    again = set(REFERENCES_MODEL.files) - set(FRAMES_MODEL.files)
    assert {file.name for file in again} == {"config.json", "NOTICE", "MODIFICATIONS.md", "transformer.safetensors"}
    assert {file.name for file in REFERENCES_MODEL.files} == {file.name for file in FRAMES_MODEL.files}


def test_a_failure_says_why():
    assert failure_reason("loading\nerror: no such file.\nbye\n") == "error: no such file"
    assert failure_reason("one\ntwo\n") == "two"
    assert failure_reason("") == "no reason given"


def test_the_drive_of_a_folder_is_known():
    assert drive_of(Path("/Volumes/Big Disk/models/one")) == "Big Disk"
    assert drive_of(Path("/Users/ann/Volumes/models")) is None
    assert drive_of(Path("/Volumes")) is None
