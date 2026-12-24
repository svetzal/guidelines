"""Run with: uv run --no-project --with pytest --with numpy pytest -p no:cacheprovider test_speech.py"""

import re
from pathlib import Path

import numpy as np
import pytest

from speech import (
    LISTENER,
    MAX_FRAMES,
    MODELS,
    RATE,
    SPEAKER,
    TRANSCRIBE_MODELS,
    SpeechError,
    attempt_seed,
    check_voices,
    choose_seeds,
    compare_words,
    drive_of,
    failure_reason,
    file_stem,
    folder_of,
    frame_limit,
    gigabytes_to_download,
    join,
    models_for,
    next_number,
    paragraphs,
    parse_cast,
    plan,
    spoken_text,
    spoken_words,
    summary,
    text_notes,
    trim,
)


def whole(text):
    return [text]


def halves(text):
    return [text[: len(text) // 2], text[len(text) // 2 :]]


def heard(written, listened):
    return compare_words(spoken_words(written), spoken_words(listened))


def test_a_cast_names_speakers_and_their_voices():
    assert parse_cast(["Anna=narrator", "Old Ben"]) == [("Anna", "narrator"), ("Old Ben", None)]


@pytest.mark.parametrize("entries", [["=voice"], ["Anna", "anna=x"], [f"n{i}" for i in range(17)], ["A:b"]])
def test_a_cast_that_cannot_be_performed_is_refused(entries):
    with pytest.raises(SpeechError):
        parse_cast(entries)


def test_names_at_the_start_of_lines_become_speaker_marks():
    text = "Anna: Are you there?\nben : Yes. Anna: is a name.\n\nStill Ben.\n\nAnna: Good."
    assert paragraphs(text, ["Anna", "Ben"]) == [
        "<|speaker:0|> Are you there?\n<|speaker:1|> Yes. Anna: is a name.",
        "<|speaker:1|> Still Ben.",
        "<|speaker:0|> Good.",
    ]


def test_text_without_a_cast_is_only_cut_at_blank_lines():
    assert paragraphs("One.\nTwo.\n \n\nThree: four.", []) == ["One.\nTwo.", "Three: four."]


@pytest.mark.parametrize(
    "text",
    [
        "[softly Hello",
        "Hello] there",
        "[a [b] c] Hi",
        "[sadly\n\nHello]",
        "<slow>One.\n\nTwo.</slow>",
        "Hi</slow>",
        "<|im_end|> Hi",
    ],
)
def test_directions_the_model_would_misread_are_refused(text):
    with pytest.raises(SpeechError):
        paragraphs(text, [])


def test_a_scene_must_open_with_someone_speaking():
    with pytest.raises(SpeechError):
        paragraphs("It was late.\nAnna: Hello.", ["Anna"])


def test_a_text_with_only_directions_says_nothing():
    with pytest.raises(SpeechError):
        plan(["[laughs]"], whole)


def test_a_sound_on_its_own_joins_the_nearest_words():
    texts = [passage["text"] for passage in plan(["[sighs]", "Hmm.", "[laughs]", "Oh!"], whole)]
    assert texts == ["[sighs] Hmm. [laughs]", "Oh!"]


def test_a_passage_the_model_cannot_finish_is_refused():
    with pytest.raises(SpeechError):
        plan(["<whisper>" + "word " * 200 + "</whisper>"], whole)


def test_a_long_text_needs_saved_voices_for_everyone_who_speaks():
    blocks = ["<|speaker:0|> Hello there.", "<|speaker:1|> Hi."]
    passages = plan(blocks, whole)
    check_voices(passages, [("Anna", "a"), ("Ben", "b"), ("Silent", None)])
    with pytest.raises(SpeechError, match="Ben"):
        check_voices(passages, [("Anna", "a"), ("Ben", None)])
    check_voices(passages[:1], [("Anna", None)])
    with pytest.raises(SpeechError):
        check_voices(plan(["One two.", "Three."], whole), [("", None)])


def test_surprising_texts_are_pointed_out():
    blocks = ["[sadly] One two three four.", "<|speaker:0|> Hi.\nCarl: Hello (waves)."]
    notes = text_notes(blocks, plan(blocks, halves), ["Anna"])
    assert "2 passages" in notes[0]
    assert "Carl" in notes[1]
    assert "round" in notes[2]
    assert text_notes(["Plain."], plan(["Plain."], whole), []) == []


def test_directions_are_not_words():
    text = "<|speaker:3|> [icy calm] Promise me <whisper>you won’t tell</whisper>. [laughs]"
    assert spoken_text(text) == "Promise me you won’t tell ."
    assert spoken_words(text) == ["promise", "me", "you", "won't", "tell"]


def test_languages_without_spaces_are_compared_by_letter():
    assert spoken_words("你好 world") == ["你", "好", "world"]


def test_a_faithful_reading_passes():
    text = "[sighs] Fine. If we miss it, it's on you."
    assert heard(text, "Fine, if we miss it, it's on you.")["ok"]
    assert heard("[laughs] That is so funny.", "Ha ha ha, that is so funny.")["ok"]
    assert heard("Oh! Hmm.", "")["ok"]


@pytest.mark.parametrize(
    ("written", "listened"),
    [
        ("We met Siobhan on March twenty-third at the pier.", "We met Shivon on March 23rd at the pier."),
        ("It cost one hundred and twenty-three dollars.", "It cost $123."),
        ("She was born in nineteen eighty-seven.", "She was born in 1987."),
        ("Meet me at 9 a.m. sharp.", "Meet me at 9am sharp."),
        ("We cannot go.", "We can not go."),
        ("OK, good-bye.", "Okay, goodbye."),
        ("There were 12,500 people.", "There were 12500 people."),
        ("Zoe\u0301 is here.", "Zo\u00e9 is here."),
    ],
)
def test_other_spellings_of_the_same_words_pass(written, listened):
    assert heard(written, listened)["ok"]


@pytest.mark.parametrize(
    ("written", "listened"),
    [
        ("The train leaves at nine. Bring your coat and the blue suitcase.", "The train leaves at nine."),
        ("[softly, a little sad] I kept your letters.", "Softly a little sad, I kept your letters."),
        ("Yes.", ""),
        ("Go home now.", "Go now."),
        ("Please do not give him the key tonight.", "Please do give him the key tonight."),
        ("Meet me at 9:30 on March 3.", "Meet me at 5:15 on March 8."),
        (" ".join(f"w{'x' * i}" for i in range(26)), " ".join(f"w{'x' * i}" for i in range(0, 26, 2))),
        ("I kept every one of your letters.", "Thank you for watching this video today."),
    ],
)
def test_dropped_added_or_different_words_fail(written, listened):
    assert not heard(written, listened)["ok"]


def test_a_swapped_word_is_reported():
    assert heard("I will always love the sea.", "I will never love the sea.")["changed"] == ["always > never"]


def test_noises_are_words_in_other_languages():
    assert not compare_words(["er", "ging", "um", "neun"], ["ging", "neun"], "de")["ok"]


def test_a_take_is_summed_up_by_its_faults():
    good, bad = heard("Hello there.", "Hello there."), heard("Bring your coat now.", "Bring your coat.")
    assert summary([good]) == "all words heard"
    assert summary([good, bad]) == "passage 2 missing: now"
    assert summary([{"ok": None}]) == "words not checked"


def test_the_missing_words_are_named():
    result = heard("Bring your coat and the blue suitcase.", "Bring your coat.")
    assert result["missing"] == ["and the blue suitcase"]


def test_every_try_at_every_passage_has_its_own_seed():
    seeds = {attempt_seed(2**32 - 1, passage, attempt) for passage in range(300) for attempt in range(3)}
    assert len(seeds) == 900
    assert all(0 <= seed < 2**32 for seed in seeds)
    assert attempt_seed(42, 0, 0) == 42


def test_short_lines_get_less_room_to_run_on():
    assert frame_limit("Yes.") < frame_limit("x" * 100) < frame_limit("x" * 300) == MAX_FRAMES


def test_silence_is_cut_from_the_ends_only():
    audio = np.zeros(5 * RATE, dtype=np.float32)
    audio[RATE : 2 * RATE] = audio[3 * RATE : 4 * RATE] = 0.5
    assert len(trim(audio)) / RATE == pytest.approx(3.16, abs=0.01)
    assert len(trim(np.zeros(RATE, dtype=np.float32))) == 0


def test_paragraphs_are_further_apart_than_passages():
    second = np.ones(RATE, dtype=np.float32)
    passages = [{"paragraph": 0}, {"paragraph": 0}, {"paragraph": 1}]
    assert len(join([second] * 3, passages)) / RATE == pytest.approx(4.0, abs=0.001)
    assert np.abs(join([second * 2], passages[:1])).max() == 1


def test_names_become_plain_file_names():
    assert file_stem("Old Ben's  Voice!") == "old-ben-s-voice"
    assert file_stem("../..") == "speech"


def test_a_new_take_never_reuses_a_number():
    assert next_number("intro", ["Intro-04-seed1.wav", "intro-02-seed9.json", "introduction-30-seed1.wav"]) == 5
    assert next_number("intro", []) == 1


def test_given_seeds_win_over_random_ones():
    assert choose_seeds([5, 6], 1, lambda: 7) == [5, 6]
    assert choose_seeds(None, 2, lambda: 7) == [7, 7]
    with pytest.raises(SpeechError):
        choose_seeds([-1], 1, lambda: 7)


ENGINEER = "<|phoneme_start|>EH1 N JH AH0 N IH1 R<|phoneme_end|>"


def test_a_word_in_phonemes_reaches_the_model_unchanged():
    passages = plan(paragraphs(f"Ben: I am an {ENGINEER}.", ["Ben"]), whole)
    assert passages == [{"paragraph": 0, "text": f"<|speaker:0|> I am an {ENGINEER}."}]


def test_phonemes_are_never_cut_in_half():
    def at_spaces_outside_brackets(text):
        return re.findall(r"\[[^\]]*\]|[^\s\[]+", text)

    assert ENGINEER in [passage["text"] for passage in plan([f"One {ENGINEER} two"], at_spaces_outside_brackets)]


@pytest.mark.parametrize("text", ["<|phoneme_start|>EH1", "EH1<|phoneme_end|>", "<|phoneme_start|> <|phoneme_end|>"])
def test_broken_phoneme_marks_are_refused(text):
    with pytest.raises(SpeechError, match="phoneme_start"):
        paragraphs(f"Say {text} now", [])


@pytest.mark.parametrize(
    ("listened", "ok"),
    [
        ("I am an engineer today", True),
        ("I am an engine ear today", True),
        ("I am an today", False),
        ("I am an engineer and a doctor of today", False),
    ],
)
def test_a_word_in_phonemes_must_be_heard_but_may_be_any_word(listened, ok):
    assert heard(f"I am an {ENGINEER} today", listened)["ok"] is ok


def test_a_scene_with_a_direction_on_each_turn_needs_no_note():
    blocks = ["<|speaker:0|> [low] Report.\n<|speaker:1|> [fast] It is not great."]
    passages = [{"paragraph": 0, "text": "Report."}, {"paragraph": 0, "text": "It is not great."}]
    assert text_notes(blocks, passages, ["Captain", "Engineer"]) == []


def test_a_stopped_download_needs_only_the_rest():
    assert gigabytes_to_download(10, present=0, free=100) == 10
    assert gigabytes_to_download(10, present=7.5, free=100) == 2.5


def test_a_download_that_would_fill_the_disk_is_refused():
    with pytest.raises(SpeechError, match="8.0 GB more"):
        gigabytes_to_download(10, present=2, free=9)


def test_only_the_models_a_run_uses_are_downloaded():
    assert models_for("en") == (SPEAKER, LISTENER)
    assert models_for("sv") == (SPEAKER,)
    assert models_for("en", speaking=False) == (LISTENER,)


def test_the_listener_is_the_one_of_the_transcribe_skill():
    assert folder_of(MODELS, LISTENER) == TRANSCRIBE_MODELS / LISTENER.folder
    assert folder_of(MODELS, SPEAKER) == MODELS / SPEAKER.folder
    assert folder_of(Path("disk"), LISTENER) == Path("disk") / LISTENER.folder


def test_a_failed_download_says_why():
    log = "Warning: no token\nError: Connection refused.\nHint: set HF_DEBUG=1\n"
    assert failure_reason(log) == "Connection refused"
    assert failure_reason("Traceback\nOSError: disk full\nHint: x") == "OSError: disk full"
    assert failure_reason("") == "no reason given"


def test_the_drive_of_a_folder_is_known():
    assert drive_of(Path("/Volumes/Big Disk/models/one")) == "Big Disk"
    assert drive_of(Path("/Users/ann/Volumes/models")) is None
    assert drive_of(Path("/Volumes")) is None
