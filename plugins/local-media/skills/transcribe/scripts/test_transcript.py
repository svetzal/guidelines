"""Run with: uv run --no-project --with pytest --with numpy pytest -p no:cacheprovider test_transcript.py"""

import json
from itertools import pairwise
from pathlib import Path

import numpy as np
import pytest

from transcript import (
    CUE_WIDTH,
    MISSED,
    PACKS,
    PIECE,
    SEARCH,
    STEP,
    TICKS,
    Heard,
    Remote,
    Repeat,
    TranscriptError,
    Word,
    about_speakers,
    as_json,
    bytes_to_download,
    check_room,
    clock,
    cut_runs,
    damage,
    doubt,
    drive_of,
    file_stem,
    hear_well,
    holds_another_model,
    is_final,
    join,
    loudest,
    missed_speech,
    next_number,
    notes_on,
    overlap_share,
    places_to_cut,
    read_names,
    read_time,
    render,
    repeats,
    replace_words,
    settle_repeats,
    shorten,
    split_cues,
    split_paragraphs,
    spread,
    stamp,
    width,
    with_marks,
    with_speakers,
    without_repeats,
)


def said(text: str, start: float = 0, speaker: int | None = None, each: float = 0.5) -> list[Word]:
    """These words one after the other, half a second each."""
    return [
        Word(start + place * each, start + (place + 1) * each, word, speaker) for place, word in enumerate(text.split())
    ]


def voices(seconds: float, *turns: tuple[int, float, float]) -> np.ndarray:
    """The activity of eight voices, for turns of (voice, start, end)."""
    activity = np.zeros((int(seconds * TICKS), 8), np.float32)
    for voice, start, end in turns:
        activity[int(start * TICKS) : int(end * TICKS), voice] = 0.9
    return activity


def texts(words) -> str:
    return " ".join(word.text for word in words)


# Times and names


@pytest.mark.parametrize(("text", "seconds"), [("90", 90), ("12:30", 750), ("1:02:03.5", 3723.5)])
def test_times_are_read(text, seconds):
    assert read_time(text) == seconds


@pytest.mark.parametrize("text", ["", "1:xx", "-5", "1:2:3:4"])
def test_other_times_are_refused(text):
    with pytest.raises(TranscriptError, match="time"):
        read_time(text)


def test_times_are_shown_with_hours_only_when_needed():
    assert clock(75.9) == "01:15"
    assert clock(75, hours=True) == "0:01:15"
    assert clock(3675) == "1:01:15"
    assert stamp(3675.0456, ",") == "01:01:15,046"
    assert stamp(59.9999, ".") == "00:01:00.000"


def test_file_names_are_plain_and_numbered():
    assert file_stem("Réunion du 5 mai (final).m4a") == "réunion-du-5-mai-final-m4a"
    assert file_stem("...") == "recording"
    names = ["call-01.json", "Call-03.plain.txt", "call-home-07.txt", "call-9 notes.txt"]
    assert next_number("call", names) == 4
    assert next_number("call", ["call-20241105.json", "call-2024.txt", "call-05.m4a"]) == 1
    assert file_stem("re\u0301union") == "réunion"


def test_speakers_are_named_by_number():
    words = said("a", speaker=1) + said("b", speaker=2)
    assert read_names(["1=Anna", "2=Ben Ito"], words) == {1: "Anna", 2: "Ben Ito"}
    with pytest.raises(TranscriptError, match="no speaker 3"):
        read_names(["3=Cleo"], words)
    with pytest.raises(TranscriptError, match="OLD=NEW"):
        read_names(["Anna"], words)


# Cutting


def test_a_short_recording_is_one_piece():
    assert places_to_cut(np.ones(100), np.ones(100), 10) == [0, 10]


def test_a_recording_is_cut_where_nobody_speaks():
    loudness, talk = np.ones(600), np.ones(600)
    talk[300] = 0  # noisy, but nobody speaks
    loudness[310] = 0.1
    assert places_to_cut(loudness, talk, 60) == pytest.approx([0, 30.05, 60])


def test_a_recording_without_a_pause_is_cut_at_its_quietest_moment():
    loudness = np.ones(600)
    loudness[310] = 0.1
    assert places_to_cut(loudness, np.ones(600), 60)[1] == pytest.approx(31.05)


def test_no_piece_is_longer_than_the_model_takes():
    chance = np.random.default_rng(1)
    cuts = places_to_cut(chance.random(20_000), chance.random(20_000), 2000)
    pieces = np.diff(cuts)
    assert cuts[0] == 0
    assert cuts[-1] == 2000
    assert pieces.max() <= PIECE
    assert pieces[:-1].min() >= PIECE - SEARCH - STEP


# Doubtful pieces


def test_a_model_that_repeats_itself_is_noticed():
    words = said("so " + "yeah, " * 60 + "right")
    assert repeats(words) == [(1, 1, 60)]
    assert texts(without_repeats(words)) == "so yeah, right"


def test_a_repeated_phrase_is_noticed():
    words = said("and " + "thank you very much. " * 5 + "bye")
    assert texts(without_repeats(words)) == "and thank you very much. bye"


def test_ordinary_repetition_is_left_alone():
    words = said("no no no no, that is very very good, bye bye, bye bye")
    assert repeats(words) == []
    assert without_repeats(words) == words


def test_speech_without_words_is_found():
    activity = voices(20, (0, 1, 4), (1, 10, 15))
    assert missed_speech(said("one two three four five six", start=1), activity, offset=60) == [(70, 75)]
    assert missed_speech(said("yes", start=1), voices(20, (0, 1, 2.9))) == []


def test_missing_words_and_repeats_cast_doubt():
    activity = voices(20, (0, 0, 20))
    good = said(" ".join(f"word{number}" for number in range(40)))
    assert doubt(good, activity) == 0
    assert doubt(good[:20], activity) > MISSED
    assert doubt(said("yeah " * 40), activity) > doubt(good[:20], activity)


def test_notes_name_what_to_listen_to():
    activity = voices(20, (0, 1, 4), (1, 1, 4), (1, 10, 15))
    notes = " ".join(
        notes_on(said("one two three four five six", start=1), activity, 60, 3, [Repeat(2, "yeah", 64, False)])
    )
    for part in ("from 01:10 to 01:15", "stuck near 01:02", "at once in 38%", "3 words could not be timed"):
        assert part in notes
    assert notes_on(said("one two", start=1), voices(5, (0, 1, 2)), 0, 0, []) == []


def test_words_without_times_are_spread_evenly():
    assert spread("one two", 10, 14) == [Word(10, 12, "one"), Word(12, 14, "two")]
    assert spread("", 10, 14) == []


def test_a_believable_repeat_is_kept_and_told_of():
    words = said("Did you take it? " + "No, " * 10)
    assert settle_repeats(words) == (words, [Repeat(2.0, "No", 10, True)])
    assert '"No" comes 10 times' in notes_on(words, voices(9, (0, 0, 9)), 0, 0, [Repeat(2, "No", 10, True)])[0]


@pytest.mark.parametrize(("times", "each"), [(60, 0.5), (12, 0.05)])
def test_a_repeat_that_nobody_can_say_is_kept_once(times, each):
    words, found = settle_repeats(said("so " + "yeah, " * times + "right", each=each))
    assert texts(words) == "so yeah, right"
    assert [(repeat.phrase, repeat.times, repeat.kept) for repeat in found] == [("yeah", times, False)]


def heard_in_parts(good_parts: bool):
    """Hear 20 seconds, where the whole lacks words and the halves may have them."""
    asked = []

    def hear(start, end):
        asked.append((start, end))
        return Heard([Word(start, end, "whole" if end - start == 20 else "part")], 0, [])

    def doubt_in(heard, start, end):
        return 0 if good_parts and heard.words[0].text == "part" else 5

    return hear_well(hear, doubt_in, lambda start, end: (start + end) / 2, 0, 20), asked


def test_a_doubtful_piece_is_heard_again_in_parts():
    heard, asked = heard_in_parts(good_parts=True)
    assert [(word.start, word.end, word.text) for word in heard.words] == [(0, 10, "part"), (10, 20, "part")]
    assert asked == [(0, 20), (0, 10), (10, 20)]


def test_the_whole_stays_when_the_parts_are_no_better():
    heard, asked = heard_in_parts(good_parts=False)
    assert texts(heard.words) == "whole"
    assert (0, 5) in asked


def test_a_word_does_not_last_through_a_silence():
    assert shorten(Word(5, 16, "mm-hmm.")).end == pytest.approx(7.1)
    assert shorten(Word(5, 6, "yes")).end == 6


def test_a_damaged_recording_is_told_of():
    assert "Only 06:20 of 08:27" in damage("Header missing", 380, 507)[0]
    assert "Header missing" in damage("Header missing\nmore", 507, 507)[0]
    assert damage("", 12, 20) == ["The sound is 00:12 long, of the 00:20 that the file says it has."]
    assert damage("", 506, 507) == []
    assert damage("", 506, None) == []


# Punctuation


def test_punctuation_that_the_timing_lost_comes_back():
    words = [Word(0, 1, "convient"), Word(1, 2, "Oui")]
    assert [word.text for word in with_marks(words, "convient ? Oui.")] == ["convient ?", "Oui."]


def test_opening_marks_go_to_the_next_word():
    words = [Word(0, 1, "dijo"), Word(1, 2, "hola")]
    assert [word.text for word in with_marks(words, "dijo: ¿hola?")] == ["dijo:", "¿hola?"]
    assert [word.text for word in with_marks(words[1:], '"hola"')] == ['"hola"']


def test_marks_in_text_without_spaces_come_back():
    words = [Word(place, place + 1, part) for place, part in enumerate(["会議", "です", "田中"])]
    assert join([word.text for word in with_marks(words, "会議です。田中。")]) == "会議です。田中。"


@pytest.mark.parametrize(
    ("bits", "text", "words"),
    [
        (["202", "6", "年", "1", "2", "月"], "2026年12月", ["2026", "年", "12", "月"]),
        (["G", "o", "ogle", "クラウド", "の", "i", "P", "h", "one"], "Googleクラウドの iPhone", None),
        (["35", ",000", "元"], "35,000元", ["35,000", "元"]),
        (["3", "5", "000", "元"], "35,000元。", ["35,000", "元。"]),
        (["one", "two"], "one two", ["one", "two"]),
    ],
)
def test_bits_of_numbers_and_latin_words_become_whole(bits, text, words):
    found = with_marks([Word(place, place + 1, bit) for place, bit in enumerate(bits)], text)
    assert [word.text for word in found] == (words or ["Google", "クラウド", "の", "iPhone"])
    assert found[0].start == 0
    assert found[-1].end == len(bits)


def test_long_text_without_spaces_can_change_lines():
    text = "我们使用「OpenAI」的模型,价格是35,000元。" * 4
    words = cut_runs([Word(0, 20, text, 2)])
    assert join([word.text for word in words]) == text
    assert "「OpenAI」" in [word.text for word in words]
    assert {word.speaker for word in words} == {2}
    assert all(width(line) <= CUE_WIDTH for cue in split_cues(words) for line in cue.lines)
    assert cut_runs([Word(0, 1, "会議")]) == [Word(0, 1, "会議")]
    assert len(spread("今日は会議です。", 0, 7)) == 7


def test_a_word_that_is_spelled_differently_changes_nothing_else():
    words = said("alpha zwoelf gamma")
    assert [word.text for word in with_marks(words, "alpha, zwölf, gamma.")] == ["alpha", "zwoelf", "gamma."]


# Speakers


def test_words_go_to_the_voice_that_speaks():
    activity = voices(10, (5, 0, 4), (2, 4, 10))
    words = with_speakers(said("one two three four", 0) + said("five six", 5), activity)
    assert [word.speaker for word in words] == [1, 1, 1, 1, 2, 2]


def test_a_flicker_does_not_change_the_speaker():
    activity = voices(3, (0, 0, 3))
    activity[100:150] = 0
    activity[100:150, 0], activity[100:150, 1] = 0.4, 0.6
    assert {word.speaker for word in with_speakers(said("one two three four five six"), activity)} == {1}


def test_no_words_have_no_speakers():
    assert with_speakers([], voices(1)) == []
    assert about_speakers([]) == []


def test_a_known_number_of_speakers_keeps_those_who_talk_most():
    activity = loudest(voices(10, (0, 0, 1), (3, 1, 5), (6, 5, 10)), 2)
    assert np.flatnonzero(activity.sum(axis=0)).tolist() == [3, 6]


def test_overlap_is_a_share_of_the_speech():
    assert overlap_share(voices(10, (0, 0, 4), (1, 3, 4))) == pytest.approx(0.25)
    assert overlap_share(voices(1)) == 0


def test_speakers_are_described_by_their_longest_turn():
    words = said("hi", 0, 1) + said("hello there Anna", 1, 2) + said("I am Anna Lee", 3, 1)
    first, second = about_speakers(words)
    assert (first["speaker"], first["at"], first["says"]) == (1, "00:03", "I am Anna Lee")
    assert second["seconds"] == 2


# Corrections


def test_corrections_keep_punctuation_and_endings():
    words, counts = replace_words(said('"fransana, met Fransana\'s FRANSANA."'), {"Fransana": "Francina"})
    assert texts(words) == '"Francina, met Francina\'s Francina."'
    assert counts == {"Fransana": 3}


def test_a_phrase_can_become_one_word_and_keeps_its_time():
    words, counts = replace_words(said("ask the post grass, now"), {"post grass": "Postgres"})
    assert words[2] == Word(1.0, 2.0, "Postgres,")
    assert len(words) == 4
    assert counts["post grass"] == 1


def test_a_correction_that_fits_nothing_is_counted_as_none():
    assert replace_words(said("grassland post"), {"grass": "x", "post grass": "y"}) == (
        said("grassland post"),
        {"grass": 0, "post grass": 0},
    )


def test_corrections_are_made_at_once_and_within_a_turn():
    words = said("Ann met Beth", 0, 1) + said("Lee spoke", 2, 2)
    changed, counts = replace_words(words, {"Ann": "Beth", "Beth": "Ann", "Beth Lee": "x"})
    assert texts(changed) == "Beth met Ann Lee spoke"
    assert counts == {"Ann": 1, "Beth": 1, "Beth Lee": 0}


def test_corrections_leave_longer_words_alone():
    words = said("don't re-enter Annette, Ann.")
    assert texts(replace_words(words, {"don": "x", "t": "x", "enter": "x", "ann": "Anne"})[0]) == (
        "don't re-enter Annette, Anne."
    )


def test_corrections_work_without_spaces():
    words = said("会 議 は 2026 年 です。")
    changed, counts = replace_words(words, {"会議": "打合せ", "2026": "2027"})
    assert join([word.text for word in changed]) == "打合せは2027年です。"
    assert counts == {"会議": 1, "2026": 1}


# Text


def test_chinese_and_japanese_have_no_spaces_but_korean_has():
    assert join(["会議", "です。", "OK", "then"]) == "会議です。OK then"
    assert join(["안녕", "하세요"]) == "안녕 하세요"


def test_a_transcript_shows_times_and_speakers():
    words = said("Hello there.", 0, 1) + said("Hi.", 65, 2)
    assert render(words, "txt", {2: "Ben"}) == "[00:00] Speaker 1: Hello there.\n\n[01:05] Ben: Hi.\n"
    assert render(words, "plain", {}) == "Hello there.\n\nHi.\n"


def test_one_speaker_gets_no_label_unless_named():
    words = said("Hello there.", 0, 1)
    assert render(words, "txt", {}) == "[00:00] Hello there.\n"
    assert render(words, "txt", {1: "Ann"}) == "[00:00] Ann: Hello there.\n"


def test_long_turns_become_paragraphs():
    words = said("word " * 120 + "end. New one.") + said("Later.", 100)
    assert [texts(part)[-8:] for part in split_paragraphs(words)] == ["ord end.", "New one.", "Later."]


def test_subtitles_are_short_and_in_order():
    words = said("some words that go on, and on without any full stop " * 8, each=0.3)
    cues = split_cues(words)
    assert " ".join(line for cue in cues for line in cue.lines) == texts(words)
    assert all(len(cue.lines) <= 2 and all(width(line) <= CUE_WIDTH for line in cue.lines) for cue in cues)
    assert all(cue.end - cue.start <= 6.01 for cue in cues)
    assert all(one.end <= other.start for one, other in pairwise(cues))


def test_a_subtitle_ends_with_an_arabic_question():
    cues = split_cues(said("هل يمكنك أن تأتي إلى الاجتماع غدا؟ نعم", each=0.3))
    assert len(cues) == 2


def test_a_subtitle_has_one_speaker_and_stays_long_enough_to_read():
    cues = split_cues([Word(0, 0.2, "Yes.", 1), Word(3, 3.2, "No.", 2), Word(3.3, 4, "Why?", 1)])
    assert [(cue.start, cue.end) for cue in cues] == [(0, 1), (3, 3.3), (3.3, 4.3)]


def test_subtitle_files_have_their_own_forms():
    words = [Word(1, 2, "R&D", 1), Word(3.5, 5, "Yes.", 2)]
    assert render(words, "srt", {1: "Ann"}) == (
        "1\n00:00:01,000 --> 00:00:02,000\nAnn: R&D\n\n2\n00:00:03,500 --> 00:00:05,000\nSpeaker 2: Yes.\n"
    )
    assert render(words, "vtt", {1: "Ann"}).startswith(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ann>R&amp;D\n\n00:00:03.500"
    )


def test_the_saved_words_can_be_read_again():
    words = said("Où est-il ?", 1.234, 2)
    found = json.loads(as_json({"notes": []}, words))
    assert found["notes"] == []
    assert found["words"][0] == [1.23, 1.73, "Où", 2]
    assert len(found["words"]) == 3


# Downloads


FILES = (Remote("a", "", 10, ""), Remote("b/c", "", 100, ""))


def test_a_download_counts_what_is_there():
    assert bytes_to_download(FILES, {}, {}) == 110
    assert bytes_to_download(FILES, {"a": 10}, {"b/c": 40}) == 60


def test_another_version_of_a_model_is_noticed():
    assert holds_another_model(FILES, {"a": 11})
    assert not holds_another_model(FILES, {"a": 10})


def test_a_full_disk_is_refused_before_the_download():
    check_room(int(2e9), int(5e9))
    with pytest.raises(TranscriptError, match="disk"):
        check_room(int(2e9), int(3e9))


def test_only_a_lasting_refusal_ends_the_tries():
    assert is_final("The requested URL returned error: 404")
    assert not is_final("The requested URL returned error: 429")


def test_the_model_files_are_told_apart():
    for pack in PACKS:
        assert len({file.name for file in pack.files}) == len(pack.files)
        assert all(len(file.sha256) == 64 and file.url.endswith(file.name) for file in pack.files)


def test_the_drive_of_a_folder_is_known():
    assert drive_of(Path("/Volumes/Big Disk/models/one")) == "Big Disk"
    assert drive_of(Path("/Users/ann/Volumes/models")) is None
    assert drive_of(Path("/Volumes")) is None
