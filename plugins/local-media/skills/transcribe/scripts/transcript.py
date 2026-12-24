#!/usr/bin/env -S uv run --locked --script
# /// script
# requires-python = ">=3.13,<3.14"
# dependencies = ["mlx-audio==0.6.13", "numpy>=2.3,<3"]
# ///
"""Write down what is said in a recording, with times and speakers, on this Mac.

  transcript.py make meeting.m4a                         who said what and when, as text
  transcript.py make talk.mp4 --to txt srt               text and subtitles
  transcript.py make memo.opus --clean --to plain        only the words, without "um" and repeats
  transcript.py make call.wav --speakers 2 --from 5:00 --until 12:30
  transcript.py check meeting.m4a                        test the recording; writes nothing
  transcript.py export meeting-01.json --to srt --names 1=Anna "2=Ben Ito" --replace "Fransana=Francina"
                                                         again, with names and corrected words

Transcripts are numbered and never overwritten. The JSON file beside each holds every word with its
time and speaker, for export. The first run downloads the models, 2.8 GB. After that, nothing here
uses the network.
"""

import argparse
import fcntl
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unicodedata
from datetime import datetime
from itertools import pairwise
from pathlib import Path
from typing import NamedTuple

LIBRARY = Path.home() / "Documents" / "Transcripts"
SHARE = Path.home() / ".local" / "share"
MODELS = SHARE / "transcribe" / "models"
LANGUAGES = ("ar", "de", "el", "en", "es", "fr", "it", "ja", "ko", "nl", "pl", "pt", "vi", "zh")
FORMATS = ("txt", "plain", "srt", "vtt")
RATE = 16_000  # samples in a second, as both models want them
TICKS = 100  # the speaker model gives this many values a second
STEP = 0.1  # seconds; how finely the places to cut are searched
PIECE = 34.8  # seconds that the speech model hears at once; it takes no more than 35
SEARCH = 10  # seconds at the end of a piece in which to look for a quiet moment to cut
LOST = 40  # letters of a text that may be passed over to find the next word
SPEAKING = 0.5  # how sure the speaker model must be that someone speaks
SWITCH = 1.5  # how much evidence a change of speaker needs; found by test on recorded meetings
STUCK = 8  # times that one word, or a phrase in half as many, comes in a row when the model is stuck
BELIEVABLE, HURRIED = 20, 0.15  # repeats that a person may say, and seconds a word that are too few to say it
SHORTEST = 8  # seconds; a doubtful piece that is shorter is not cut again
LONGEST = 2  # seconds that a word may take; more means that its end was not found
MISSED = 2  # seconds of speech without words that are worth a note
OVERLAP = 0.05  # share of the speech in which people talk at once that is worth a note
WIDE_RUN = 4  # letters of Chinese or Japanese that may stay together as one word
SHORT_BY = 0.02  # share of a recording that may be missing before it is worth a note
OPENING = "([{«„“‘「『¿¡"
ENDS, COMMAS = ".?!。？！؟", ",;:，、；：،؛"
PARAGRAPH = 500  # letters after which a paragraph may end
PAUSE = 2.5  # seconds of silence that start a new paragraph
CUE_WIDTH, CUE_LINES, CUE_SECONDS, CUE_PAUSE = 42, 2, 6, 0.8  # of a subtitle
SPARE_GB = 2  # disk space to leave free after a download
PROGRESS_SECONDS = 30
RETRY_SECONDS = (2, 10, 30, 60, 120, 120)  # waits between tries that bring nothing, before giving up
LOCK = ".transcribe.lock"  # make-speech, which uses the speech model too, takes the same one
PART = ".part"
STOPS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)


class Word(NamedTuple):
    start: float  # seconds from the start of the recording
    end: float
    text: str
    speaker: int | None = None  # from 1, in the order in which they first speak


class Repeat(NamedTuple):
    """A phrase that the model wrote many times in a row."""

    start: float
    phrase: str
    times: int
    kept: bool  # whether a person may well have said it that often


class Heard(NamedTuple):
    words: list[Word]
    untimed: int  # words whose times are guesses
    stuck: list[Repeat]


class Cue(NamedTuple):
    start: float
    end: float
    lines: tuple[str, ...]
    speaker: int | None


class Remote(NamedTuple):
    """One file of a fixed version, with what proves that it arrived whole."""

    name: str
    url: str
    size: int
    sha256: str


class Pack(NamedTuple):
    """A model: the name of its folder and the files it must hold."""

    folder: str
    files: tuple[Remote, ...]


def remotes(repository: str, revision: str, *files: tuple[str, int, str]) -> tuple[Remote, ...]:
    hub = f"https://huggingface.co/{repository}/resolve/{revision}/"
    return tuple(Remote(name, hub + name, size, sha256) for name, size, sha256 in files)


SPEECH = Pack(
    "cohere-transcribe-2.0-8bit",
    remotes(
        "mlx-community/cohere-transcribe-2.0-8bit",
        "062c60e1cbad7fdb2591235b569fb8ba6b709f8b",
        ("config.json", 2_424, "9f549dacb6e740d85d5ff8900cd0fc68d8388a8265a18f78f19a1a20018370ed"),
        ("processor_config.json", 1_187, "c6b8badb39b4621af0348edf9c2fca088ff178d8b6e664933c5023ced493b773"),
        ("tokenizer_config.json", 4_238, "9acb489676f6933e83f121cb0974d1f055b283dca5b7bf7c99cc647c7942abc3"),
        ("tokenizer.json", 1_816_684, "e1d0e811976d86979b8d4320d26b52c626b45588b1d9bb39846613bdb054fee5"),
        (
            "alignment_tokenizer/tokenizer.json",
            1_639_617,
            "f8cc0473d6eddf38289a2084c3a12bbf211911ff95819fe5f3ee43c113bb1587",
        ),
        (
            "alignment_tokenizer/tokenizer_config.json",
            269,
            "0c661b8af99274bf302673793b8e85ae90050d330a8be42cf121f61c64c75f68",
        ),
        ("model.safetensors", 2_567_665_059, "e9b0b6e871d69f3a79567a335775d1db33cf88c5cfec6f90f2f0f2bdb43f8571"),
    ),
)
SPEAKERS = Pack(
    "nemotron-3-diarization",
    remotes(
        "mlx-community/Nemotron-3-Diarization",
        "59ed2dbfc1346dcea9d423c71306a3a2499c568f",
        ("config.json", 1_521, "f215091252bc54f8dcc7d682962a659e03a6bcb26d1c86e4728b8c6730130eb4"),
        ("README.md", 1_402, "d1b1fbd0f419306e2de500e1e1884aff0a90d8cc0b9422152c18929d903e44e9"),
        ("model.safetensors", 198_632_220, "21e8427d1795c9c46c5800f56b16061734ffd0dcadd71d9bcf0b4d6ef7261da5"),
    ),
)
PACKS = (SPEECH, SPEAKERS)


class TranscriptError(Exception):
    """A problem the user can fix; the message says how."""


# Decisions over plain data


def file_stem(text: str) -> str:
    """A short, plain file name from a title or the name of the recording."""
    words = re.findall(r"[^\W_]+", unicodedata.normalize("NFC", text).lower())
    return "-".join(words[:8])[:60] or "recording"


def next_number(stem: str, filenames) -> int:
    """The number after the highest one of our own files; a date in a name is not such a number."""
    pattern = re.compile(re.escape(stem) + r"-(\d{2,3})\.(plain\.txt|txt|srt|vtt|json)", re.IGNORECASE)
    return max((int(match[1]) for name in filenames if (match := pattern.fullmatch(name))), default=0) + 1


def read_time(text: str) -> float:
    """Seconds from "90", "12:30" or "1:02:03"."""
    if not re.fullmatch(r"(\d+:){0,2}\d+(\.\d+)?", text):
        raise TranscriptError(f'"{text}" is not a time. Write seconds, or 12:30, or 1:02:03.')
    seconds = 0.0
    for part in text.split(":"):
        seconds = seconds * 60 + float(part)
    return seconds


def clock(seconds: float, hours: bool = False) -> str:
    whole = int(seconds)
    short = f"{whole // 60 % 60:02d}:{whole % 60:02d}"
    return f"{whole // 3600}:{short}" if hours or whole >= 3600 else short


def pairs(entries: list[str], what: str) -> dict[str, str]:
    """["1=Anna"] becomes {"1": "Anna"}."""
    found = {}
    for entry in entries:
        old, sign, new = (part.strip() for part in entry.partition("="))
        if not (old and sign and new) or old in found:
            raise TranscriptError(f'{what} "{entry}" is not OLD=NEW, or comes twice.')
        found[old] = new
    return found


def read_names(entries: list[str], words: list[Word]) -> dict[int, str]:
    names, known = pairs(entries, "--names"), {str(word.speaker) for word in words if word.speaker}
    if unknown := [number for number in names if number not in known]:
        raise TranscriptError(f"There is no speaker {unknown[0]} here. Speakers: {', '.join(sorted(known)) or 'one'}.")
    return {int(number): name for number, name in names.items()}


def quietest(loudness, talk, first: float, last: float) -> float:
    """The best moment to cut: where nobody speaks if possible, else where it is quietest.

    Both inputs hold one value for each STEP of the recording.
    """
    steps = range(int(first / STEP), int(last / STEP))
    best = min(steps, key=lambda step: (round(float(talk[step]), 1), float(loudness[step])))
    return (best + 0.5) * STEP


def places_to_cut(loudness, talk, seconds: float) -> list[float]:
    """The ends of the pieces in which the model hears a recording."""
    cuts = [0.0]
    while cuts[-1] + PIECE < seconds:
        cuts.append(quietest(loudness, talk, cuts[-1] + PIECE - SEARCH, cuts[-1] + PIECE))
    return [*cuts, seconds]


def repeats(words: list[Word]) -> list[tuple[int, int, int]]:
    """Where the model got stuck: the first word, the length of the phrase, and how often it comes in a row."""
    texts = [re.sub(r"\W", "", word.text).casefold() for word in words]
    found, place = [], 0
    while place < len(texts):
        for size in range(1, 9):
            phrase, times = texts[place : place + size], 1
            while texts[place + times * size : place + (times + 1) * size] == phrase:
                times += 1
            if times >= (STUCK if size == 1 else STUCK // 2):
                found.append((place, size, times))
                place += size * times - 1
                break
        place += 1
    return found


def without_repeats(words: list[Word]) -> list[Word]:
    """The words, with a phrase that the model got stuck on kept once."""
    for place, size, times in reversed(repeats(words)):
        words = words[: place + size] + words[place + size * times :]
    return words


def settle_repeats(words: list[Word]) -> tuple[list[Word], list[Repeat]]:
    """Remove the repeats that nobody can have said, and tell of the others."""
    found = []
    for place, size, times in reversed(repeats(words)):
        run = words[place : place + size * times]
        kept = times <= BELIEVABLE and (run[-1].end - run[0].start) / len(run) >= HURRIED
        phrase = join([word.text for word in run[:size]]).strip(ENDS + COMMAS + " ")
        found.insert(0, Repeat(run[0].start, phrase, times, kept))
        if not kept:
            words = words[: place + size] + words[place + size * times :]
    return words, found


def spread(text: str, start: float, end: float) -> list[Word]:
    """Words with even times, for a piece whose words the model could not time."""
    parts = [part for word in text.split() for part in letters_apart(word)]
    step = (end - start) / max(len(parts), 1)
    return [Word(start + step * place, start + step * (place + 1), part) for place, part in enumerate(parts)]


def letters_apart(text: str) -> list[str]:
    """Text without spaces, cut between its Chinese or Japanese letters. Marks stay with their letter."""
    parts: list[str] = []
    for letter in text:
        begins = letter.isalnum() or letter in OPENING
        after_opening = parts and all(each in OPENING for each in parts[-1])
        if not parts or (begins and not after_opening and (is_wide(letter) or is_wide(parts[-1][-1]))):
            parts.append(letter)
        else:
            parts[-1] += letter
    return parts


def cut_runs(words: list[Word]) -> list[Word]:
    """The words, where a long run of Chinese or Japanese is cut, so that lines and speakers can change in it."""
    result = []
    for word in words:
        if sum(map(is_wide, word.text)) > WIDE_RUN:
            parts = spread(word.text, word.start, word.end)
            result += [part._replace(speaker=word.speaker) for part in parts]
        else:
            result.append(word)
    return result


def shorten(word: Word) -> Word:
    """The word without the silence that the model sometimes counts as part of it."""
    return word._replace(end=min(word.end, word.start + max(LONGEST, len(word.text) * 0.3)))


def with_marks(words: list[Word], text: str) -> list[Word]:
    """The words as they stand in the text.

    When the model gives times, it leaves out some punctuation, and in Chinese and Japanese it cuts numbers and
    Latin words into bits. The bits become one word again.
    """
    result, place = [], 0
    for word in words:
        found = text.find(word.text, place)
        between = text[place:found] if found >= 0 else ""
        if found < 0 or len(between) > LOST:  # spelled differently, so its place is unknown
            result.append(word)
            continue
        place = found + len(word.text)
        if not re.search(r"\w", between):
            before = result[-1].text + between if result else ""
            if before and not re.search(r"\s", between) and not is_wide(before[-1]) and not is_wide(word.text[0]):
                result[-1] = result[-1]._replace(end=word.end, text=before + word.text)
                continue
            closing, opening = re.fullmatch(rf"(\s*[^\s{re.escape(OPENING)}]*)\s*(.*)", between, re.DOTALL).groups()
            if result:
                result[-1] = result[-1]._replace(text=result[-1].text + closing.rstrip())
            else:
                opening = between
            word = word._replace(text=opening.strip() + word.text)
        result.append(word)
    rest = text[place:].rstrip()
    if result and not re.search(r"\w", rest):
        result[-1] = result[-1]._replace(text=result[-1].text + rest)
    return result


def loudest(activity, count: int):
    """The activity of the speakers who talk most, when it is known how many there are."""
    import numpy as np

    kept = np.argsort(-activity.sum(axis=0))[:count]
    result = np.zeros_like(activity)
    result[:, kept] = activity[:, kept]
    return result


def with_speakers(words: list[Word], activity) -> list[Word]:
    """Give each word the most likely speaker, where a change of speaker needs evidence.

    A change costs less after a pause or at the end of a sentence. The cheapest path through all words wins.
    """
    import numpy as np

    if not words:
        return []
    shares = []
    for word in words:
        first = min(int(word.start * TICKS), len(activity) - 1)
        shares.append(activity[first : max(int(word.end * TICKS), first + 1)].mean(axis=0))
    evidence = np.log(np.clip(shares, 0.02, 1))
    total, came_from = evidence[0], []
    stay = np.eye(activity.shape[1])
    for (before, word), seen in zip(pairwise(words), evidence[1:], strict=True):
        cost = SWITCH * np.exp(-max(word.start - before.end, 0))
        if before.text[-1:] in ENDS:
            cost = max(cost - SWITCH / 2, 0)
        steps = total[:, None] - cost * (1 - stay)
        came_from.append(steps.argmax(axis=0))
        total = steps.max(axis=0) + seen
    path = [int(total.argmax())]
    for sources in reversed(came_from):
        path.append(int(sources[path[-1]]))
    path.reverse()
    numbers = {column: number for number, column in enumerate(dict.fromkeys(path), 1)}
    return [word._replace(speaker=numbers[column]) for word, column in zip(words, path, strict=True)]


def doubt(words: list[Word], activity) -> float:
    """How bad the words of a piece are, in seconds: speech without words, where a repeated phrase is not words."""
    missed = missed_speech(without_repeats(words), activity)
    return sum(end - start for start, end in missed) + (MISSED if repeats(words) else 0)


def missed_speech(words: list[Word], activity, offset: float = 0) -> list[tuple[float, float]]:
    """Stretches in which someone speaks but no words were written."""
    import numpy as np

    silent = activity.max(axis=1) > SPEAKING
    for word in words:
        silent[max(int((word.start - 0.5) * TICKS), 0) : int((word.end + 0.5) * TICKS)] = False
    edges = np.flatnonzero(np.diff(np.r_[False, silent, False].astype(int))).reshape(-1, 2) / TICKS
    return [(offset + float(start), offset + float(end)) for start, end in edges if end - start >= MISSED]


def overlap_share(activity) -> float:
    """How much of the speech has two or more people talking at once."""
    voices = (activity > SPEAKING).sum(axis=1)
    return float((voices > 1).sum() / max((voices > 0).sum(), 1))


def notes_on(words: list[Word], activity, offset: float, untimed: int, stuck: list[Repeat]) -> list[str]:
    notes = [
        f'"{each.phrase}" comes {each.times} times in a row near {clock(offset + each.start)}. Listen whether that is so.'
        if each.kept
        else f'The model got stuck near {clock(offset + each.start)} and wrote "{each.phrase}" {each.times} times; '
        "it was kept once. Listen to what is said there."
        for each in stuck
    ]
    notes += [
        f"Someone speaks from {clock(start)} to {clock(end)}, but no words were written."
        for start, end in missed_speech(words, activity, offset)
    ]
    if (share := overlap_share(activity)) > OVERLAP:
        notes.append(f"People talk at once in {share:.0%} of the speech. Words are missing or misplaced there.")
    if untimed:
        notes.append(f"{untimed} words could not be timed, so their times are guesses.")
    return notes


def about_speakers(words: list[Word]) -> list[dict]:
    """How long each speaker talks, and their longest stretch, which helps to tell who it is."""
    speakers = []
    for number in sorted({word.speaker for word in words if word.speaker}):
        turns = [turn for turn in split_turns(words) if turn[0].speaker == number]
        longest = max(turns, key=len)
        speakers.append(
            {
                "speaker": number,
                "seconds": round(sum(turn[-1].end - turn[0].start for turn in turns)),
                "at": clock(longest[0].start),
                "says": join([word.text for word in longest])[:200],
            }
        )
    return speakers


def is_wide(letter: str) -> bool:
    """Whether a letter is of a script written without spaces: Chinese or Japanese, not Korean."""
    return unicodedata.east_asian_width(letter) in "WF" and not "\uac00" <= letter <= "\ud7a3"


def join(parts: list[str]) -> str:
    text = ""
    for part in parts:
        text += part if not text or not part or is_wide(text[-1]) or is_wide(part[0]) else f" {part}"
    return text


def width(text: str) -> int:
    return sum(1 + (unicodedata.east_asian_width(letter) in "WF") for letter in text)


def replace_words(words: list[Word], changes: dict[str, str]) -> tuple[list[Word], dict[str, int]]:
    """Correct words or phrases that were heard wrongly, all at once and within the turn of one speaker.

    Capitals do not matter. Punctuation, 's and times stay.
    """
    olds, counts, result = sorted(changes, key=len, reverse=True), dict.fromkeys(changes, 0), []
    if not changes:
        return words, counts
    pattern = re.compile("|".join(f"({whole_words(old)})" for old in olds), re.IGNORECASE)
    for turn in split_turns(words):
        text, starts, ends = join([word.text for word in turn]), [], []
        for word in turn:
            starts.append(text.index(word.text, ends[-1] if ends else 0))
            ends.append(starts[-1] + len(word.text))
        matches, place = list(pattern.finditer(text)), 0
        while place < len(turn):
            last, new, done = place, "", starts[place]
            while matches and matches[0].start() < ends[last]:
                match = matches.pop(0)
                while ends[last] < match.end():
                    last += 1
                old = olds[match.lastindex - 1]
                counts[old] += 1
                new += text[done : match.start()] + changes[old]
                done = match.end()
            result.append(turn[place]._replace(end=turn[last].end, text=new + text[done : ends[last]]))
            place = last + 1
    return result, counts


def whole_words(old: str) -> str:
    """A pattern for a phrase that is not part of a longer word. Chinese and Japanese have no such borders."""
    letter = r"[^\W\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff]"
    pattern = r"\s+".join(map(re.escape, old.split()))
    if re.match(letter, old):
        pattern = rf"(?<!{letter})(?<!{letter}['’-])" + pattern
    if re.match(letter, old[-1]):
        pattern += rf"(?:(?=['’]s(?!{letter}))|(?!['’-]?{letter}))"
    return pattern


def split_turns(words: list[Word]) -> list[list[Word]]:
    """The words, cut where the speaker changes."""
    turns: list[list[Word]] = []
    for word in words:
        if turns and turns[-1][-1].speaker == word.speaker:
            turns[-1].append(word)
        else:
            turns.append([word])
    return turns


def split_paragraphs(words: list[Word]) -> list[list[Word]]:
    """Turns, cut again at long pauses, and at the end of a sentence once they are long."""
    result = []
    for turn in split_turns(words):
        part, length = [turn[0]], len(turn[0].text)
        for before, word in pairwise(turn):
            ended = before.text[-1:] in ENDS
            if word.start - before.end > PAUSE or (ended and length > PARAGRAPH):
                result.append(part)
                part, length = [], 0
            part.append(word)
            length += len(word.text) + 1
        result.append(part)
    return result


def split_cues(words: list[Word]) -> list[Cue]:
    """Subtitles: short enough to read, cut at pauses, speakers and sentences where possible."""
    cues, part = [], []
    for word in words:
        if part and starts_cue(part, word):
            cues.append(part)
            part = []
        part.append(word)
    if part:
        cues.append(part)
    ends = [cue[0].start for cue in cues[1:]] + [float("inf")]
    return [
        Cue(cue[0].start, max(cue[-1].end, min(cue[0].start + 1, end)), wrap(cue), cue[0].speaker)
        for cue, end in zip(cues, ends, strict=True)
    ]


def starts_cue(part: list[Word], word: Word) -> bool:
    text, last = join([each.text for each in part]), part[-1]
    return (
        word.speaker != last.speaker
        or word.start - last.end > CUE_PAUSE
        or word.end - part[0].start > CUE_SECONDS
        or len(wrap([*part, word])) > CUE_LINES
        or (last.text[-1:] in ENDS and width(text) > CUE_WIDTH / 2)
        or (last.text[-1:] in COMMAS and width(text) > CUE_WIDTH * 1.4)
    )


def wrap(words: list[Word]) -> tuple[str, ...]:
    lines, line = [], []
    for word in words:
        if line and width(join([*line, word.text])) > CUE_WIDTH:
            lines.append(join(line))
            line = []
        line.append(word.text)
    return (*lines, join(line))


def stamp(seconds: float, mark: str) -> str:
    thousandths = round(max(seconds, 0) * 1000)
    seconds, thousandths = divmod(thousandths, 1000)
    return f"{seconds // 3600:02d}:{seconds // 60 % 60:02d}:{seconds % 60:02d}{mark}{thousandths:03d}"


def render(words: list[Word], form: str, names: dict[int, str]) -> str:
    """The transcript in one of the FORMATS."""
    several = len({word.speaker for word in words}) > 1 or bool(names)

    def name(speaker):
        return names.get(speaker, f"Speaker {speaker}") if several and speaker else ""

    if form in ("srt", "vtt"):
        return render_cues(split_cues(words), form, name)
    blocks = []
    for part in split_paragraphs(words):
        text = join([word.text for word in part])
        if form == "txt":
            speaker = f" {name(part[0].speaker)}:" if name(part[0].speaker) else ""
            text = f"[{clock(part[0].start, words[-1].end >= 3600)}]{speaker} {text}"
        blocks.append(text)
    return "\n\n".join(blocks) + "\n"


def render_cues(cues: list[Cue], form: str, name) -> str:
    blocks, last = [], None
    for number, cue in enumerate(cues, 1):
        text, speaker = "\n".join(cue.lines), name(cue.speaker)
        if form == "vtt":
            text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            text = f"<v {re.sub('[<>&]', '', speaker)}>{text}" if speaker else text
        elif speaker and speaker != last:
            text = f"{speaker}: {text}"
        last = speaker
        mark = "." if form == "vtt" else ","
        times = f"{stamp(cue.start, mark)} --> {stamp(cue.end, mark)}"
        blocks.append(f"{times}\n{text}" if form == "vtt" else f"{number}\n{times}\n{text}")
    return ("WEBVTT\n\n" if form == "vtt" else "") + "\n\n".join(blocks) + "\n"


def bytes_to_download(files, whole: dict[str, int], parts: dict[str, int]) -> int:
    """What is left, given the size of each file and of each unfinished part that is there."""
    lacking = [file for file in files if whole.get(file.name) != file.size]
    return sum(file.size - (part if (part := parts.get(file.name, 0)) <= file.size else 0) for file in lacking)


def holds_another_model(files, whole: dict[str, int]) -> bool:
    """Whether a folder has files of these names that a download would destroy."""
    return any(whole.get(file.name, file.size) != file.size for file in files)


def damage(errors: str, seconds: float, expected: float | None) -> list[str]:
    """What to say of a recording of which not everything could be read."""
    if expected and expected - seconds > max(1, expected * SHORT_BY):
        if not errors:
            return [f"The sound is {clock(seconds)} long, of the {clock(expected)} that the file says it has."]
        note = f"Only {clock(seconds)} of {clock(expected)} could be read. The recording is damaged: "
        return [note + "words are missing, and the times after the damage are too early."]
    return [f"The recording may be damaged ({errors.splitlines()[0]}). Listen to its end."] if errors else []


def check_room(needed: int, free: int):
    if needed and needed / 1e9 + SPARE_GB > free / 1e9:
        raise TranscriptError(
            f"The download needs {needed / 1e9:.1f} GB and {SPARE_GB} GB to spare, "
            f"but only {free / 1e9:.1f} GB of disk is free."
        )


def is_final(reason: str) -> bool:
    """Whether the server's answer will be the same next time: a 4xx that is not "wait" or "slow down"."""
    match = re.search(r"returned error: (4\d\d)", reason)
    return bool(match) and match[1] not in ("408", "429")


# Files


def nearest_folder(folder: Path) -> Path:
    return next(path for path in (folder.absolute(), *folder.absolute().parents) if path.exists())


def check_folder(folder: Path):
    """Find out now, not after a long render, that nothing can be saved here."""
    nearest = nearest_folder(folder)
    if not nearest.is_dir():
        raise TranscriptError(f"Cannot save in {folder}: {nearest} is a file, not a folder.")
    if not os.access(nearest, os.W_OK | os.X_OK):
        raise TranscriptError(f"Cannot save in {folder}: no permission to write in {nearest}.")


def look_at(path: Path) -> dict:
    """What a recording holds: its length and its sound tracks."""
    if not path.is_file():
        hint = " For a video on the web, download it first with yt-dlp." if re.match(r"https?:/", str(path)) else ""
        raise TranscriptError(f"There is no file at {path}.{hint}")
    command = ["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "format=duration:stream=index"]
    done = run_tool([*command, "-of", "json", f"file:{path.absolute()}"])
    try:
        found = json.loads(done.stdout or "{}")
    except ValueError:
        found = {}
    if done.returncode or not found.get("streams"):
        raise TranscriptError(f"Cannot find any sound in {path}. It may be damaged, or not a recording.")
    return {"tracks": len(found["streams"]), "seconds": float(found.get("format", {}).get("duration", 0))}


def run_tool(command: list[str]) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, check=False)
    except FileNotFoundError as error:
        raise TranscriptError(f"{command[0]} is missing. Install it with: brew install ffmpeg") from error


def load_sound(path: Path, track: int, start: float, until: float | None):
    """One track of a recording or video as samples for the models, and what went wrong while reading it."""
    import numpy as np

    command = ["ffmpeg", "-nostdin", "-v", "error", "-ss", str(start)]
    if until is not None:
        command += ["-t", str(until - start)]
    command += ["-i", f"file:{path.absolute()}", "-map", f"0:a:{track - 1}", "-ac", "1", "-ar", str(RATE)]
    command += ["-af", "aresample=async=1:first_pts=0"]  # silence where the track starts late or has a gap
    done = run_tool([*command, "-f", "f32le", "-"])
    errors = done.stderr.decode(errors="replace").strip()
    if done.returncode or len(done.stdout) < RATE:  # a quarter of a second
        reason = errors.splitlines()[-1] if errors else "there is less than a quarter of a second"
        raise TranscriptError(f"Cannot read the sound of {path}: {reason}")
    return np.frombuffer(done.stdout, "<f4"), errors


def sizes_in(folder: Path, files, ending: str = "") -> dict[str, int]:
    """The size of each of these files that is there."""
    paths = {file.name: folder / (file.name + ending) for file in files}
    return {name: path.stat().st_size for name, path in paths.items() if path.is_file()}


def drive_of(path: Path) -> str | None:
    """The name of the external drive that a path is on, if it is on one."""
    return path.parts[2] if path.parts[:2] == ("/", "Volumes") and len(path.parts) > 2 else None


def check_attached(folder: Path):
    """The models may be behind a link to an external drive. Without it, stop: a download must not take their place."""
    place = folder.resolve()
    drive = drive_of(place)
    if drive and not Path("/Volumes", drive).is_dir():
        raise TranscriptError(
            f'The model files are on the drive "{drive}", which is not attached. Attach it and run this again. '
            "Nothing was downloaded."
        )
    for link in (folder, *folder.parents):
        if link.is_symlink() and not link.exists():
            raise TranscriptError(f"{link} is a link to {link.readlink()}, which is not there. Nothing was downloaded.")


def missing(folder: Path, files) -> list[Remote]:
    check_attached(folder)
    sizes = sizes_in(folder, files)
    return [file for file in files if sizes.get(file.name) != file.size]


def folder_of(pack: Pack, models: Path) -> Path:
    return models / pack.folder


def download_left(models: Path) -> int:
    """How many bytes a run would download first: 0 when everything is there."""
    left = 0
    for pack in PACKS:
        folder = folder_of(pack, models)
        if missing(folder, pack.files):
            if models != MODELS:
                check_custom_folder(models)
            check_folder(folder)
            left += bytes_to_download(pack.files, sizes_in(folder, pack.files), sizes_in(folder, pack.files, PART))
    check_room(left, shutil.disk_usage(nearest_folder(models)).free)
    return left


def check_custom_folder(models: Path):
    """A typing error must not start a large download, or mix the models with other files."""
    if not models.is_dir():
        raise TranscriptError(f"There is no model folder {models}. Create it to download into it, or omit --models.")
    if (models / LOCK).exists():
        return
    others = [path for path in models.iterdir() if not path.name.startswith(".")]
    folders = [models / pack.folder for pack in PACKS]
    known = any(folder in others for folder in folders)
    if (others and not known) or any(
        holds_another_model(pack.files, sizes_in(models / pack.folder, pack.files)) for pack in PACKS
    ):
        raise TranscriptError(
            f"{models} holds other files, not these models. Give --models an empty folder, or leave it out."
        )


def download_missing(models: Path):
    """Fetch what is not there yet. A stopped download carries on where it was."""
    left = download_left(models)
    if not any(missing(folder_of(pack, models), pack.files) for pack in PACKS):
        return
    models.mkdir(parents=True, exist_ok=True)
    with (models / LOCK).open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise TranscriptError(f"Another command is downloading to {models}. Try again when it is done.") from error
        say(f"Downloading {max(left / 1e9, 0.1):.1f} GB to {models}, this once...")
        for pack in PACKS:
            folder = folder_of(pack, models)
            for file in missing(folder, pack.files):
                (folder / file.name).parent.mkdir(parents=True, exist_ok=True)
                fetch(file, folder, lock)
    say("The download is complete.")


def fetch(file: Remote, folder: Path, lock):
    target, part = folder / file.name, folder / (file.name + PART)
    target.unlink(missing_ok=True)  # only here when it is damaged: the size is wrong
    if part.exists() and part.stat().st_size > file.size:
        part.unlink()
    command = ["curl", "--disable", "--fail", "--silent", "--show-error", "--location", "--proto", "=https"]
    command += ["--continue-at", "-", "--speed-limit", "1000", "--speed-time", "60", "--connect-timeout", "30"]
    command += ["--output", str(part), file.url]
    waits = iter(RETRY_SECONDS)
    while not part.exists() or part.stat().st_size < file.size:
        before = part.stat().st_size if part.exists() else 0
        reason = run_download(command, part, file, lock)
        if part.exists() and part.stat().st_size > before:
            waits = iter(RETRY_SECONDS)
        wait = None if is_final(reason) else next(waits, None)
        if wait is None:
            raise TranscriptError(
                f"The download of {file.name} did not finish: {reason or 'the server sent nothing'}. "
                "Once that is put right, run the same command again; it carries on from here."
            )
        if reason:
            say(f"  {reason}. Trying again in {wait} s...")
            time.sleep(wait)
    if file.size > 1e9:
        say(f"  Checking {file.name}...")
    with part.open("rb") as data:
        found = hashlib.file_digest(data, "sha256").hexdigest()
    if found != file.sha256:
        part.unlink()
        raise TranscriptError(
            f"{file.name} arrived damaged and was removed. Run the same command again to fetch it again."
        )
    part.rename(target)


def stay_awake():
    """Keep the Mac from sleeping while this script runs. This ends by itself."""
    subprocess.Popen(["/usr/bin/caffeinate", "-i", "-w", str(os.getpid())], stdin=subprocess.DEVNULL)


def run_download(command: list[str], part: Path, file: Remote, lock) -> str:
    """Run curl once and return what went wrong, if anything did."""
    with tempfile.TemporaryFile("w+") as log:
        with subprocess.Popen(command, stdout=log, stderr=log, pass_fds=[lock.fileno()]) as process:
            try:
                while process.poll() is None:
                    try:
                        process.wait(timeout=PROGRESS_SECONDS)
                    except subprocess.TimeoutExpired:
                        done = part.stat().st_size if part.exists() else 0
                        say(f"  {done / 1e9:.1f} of {file.size / 1e9:.1f} GB of {file.name}")
            except BaseException:
                process.kill()
                raise
        log.seek(0)
        lines = log.read().strip().splitlines()
    return re.sub(r"^curl: \(\d+\) ", "", lines[-1]).rstrip(".") if process.returncode and lines else ""


def read_transcript(path: Path) -> tuple[dict, list[Word]]:
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        words = [Word(*word) for word in record["words"]]
        if not words or not all(isinstance(word.text, str) and word.start <= word.end for word in words):
            raise ValueError
    except OSError as error:
        raise TranscriptError(f"Cannot read {path}: {error.strerror}.") from error
    except (ValueError, TypeError, KeyError) as error:
        raise TranscriptError(f"{path} is not a transcript. Give the .json file that make saved.") from error
    return record, words


def save_transcript(folder: Path, stem: str, contents: dict[str, str]) -> list[str]:
    """Save a new transcript; if its folder went away or is full, save it elsewhere rather than lose it."""
    try:
        return write_files(folder, stem, contents)
    except TranscriptError as error:
        kept = write_files(Path(tempfile.mkdtemp(prefix="transcribe-rescued-")), stem, contents)
        raise TranscriptError(f"{error} The transcript is safe in {', '.join(kept)}: move it.") from error


def write_files(folder: Path, stem: str, contents: dict[str, str]) -> list[str]:
    """Save files with one name and these endings, under the first number that is free for all of them."""
    try:
        folder.mkdir(parents=True, exist_ok=True)
        number, taken = next_number(stem, (path.name for path in folder.iterdir())), []
        while True:
            paths = [folder / f"{stem}-{number:02d}.{ending}" for ending in contents]
            try:
                for path in paths:
                    path.open("xb").close()
                    taken.append(path)
                break
            except FileExistsError:  # another run took the name first
                for path in taken:
                    path.unlink()
                number, taken = number + 1, []
        try:
            for path, text in zip(paths, contents.values(), strict=True):
                path.write_text(text, encoding="utf-8")
        except BaseException:
            for path in paths:
                path.unlink(missing_ok=True)
            raise
    except OSError as error:
        raise TranscriptError(f"Cannot save in {folder}: {error.strerror}.") from error
    return [str(path.resolve()) for path in paths]


def as_json(record: dict, words: list[Word]) -> str:
    """The record with one word on a line, so that a person can search it."""
    head = json.dumps(record, ensure_ascii=False, indent=2).removesuffix("\n}")
    lines = [json.dumps([round(word.start, 2), round(word.end, 2), *word[2:]], ensure_ascii=False) for word in words]
    return f'{head},\n  "words": [\n    ' + ",\n    ".join(lines) + "\n  ]\n}\n"


# The models


def hear_well(hear, doubt_in, cut_in, start: float, end: float) -> Heard:
    """Hear a piece. If words seem to be missing, hear it again in two parts, and keep the better one."""
    whole = hear(start, end)
    bad = doubt_in(whole, start, end)
    if bad and end - start > SHORTEST:
        middle = cut_in(start, end)
        first = hear_well(hear, doubt_in, cut_in, start, middle)
        second = hear_well(hear, doubt_in, cut_in, middle, end)
        parts = Heard(*(one + other for one, other in zip(first, second, strict=True)))
        if doubt_in(parts, start, end) < bad:
            return parts
    words, stuck = settle_repeats(whole.words)
    return Heard(words, whole.untimed, stuck)


class Listener:
    """Both models, loaded once for all recordings of a command."""

    def __init__(self, models: Path):
        os.environ["HF_HUB_OFFLINE"] = "1"  # nothing may be fetched behind our back
        from mlx_audio.stt import load as load_speech
        from mlx_audio.vad import load as load_speakers

        self.speech = load_speech(str(folder_of(SPEECH, models)))
        self.speakers = load_speakers(str(folder_of(SPEAKERS, models)), strict=True)

    def activity(self, sound):
        """How likely it is that each of eight voices speaks, for each hundredth of a second."""
        import numpy as np

        return np.array(self.speakers.generate(sound, sample_rate=RATE).speaker_probs, dtype=np.float32)

    def words(self, sound, activity, language: str, mode: str) -> Heard:
        """Every word with its time."""
        import numpy as np

        block, seconds = int(RATE * STEP), len(sound) / RATE
        steps = int(np.ceil(seconds / STEP))
        padded = np.pad(sound, (0, steps * block - len(sound)))
        loudness = (padded.reshape(steps, block) ** 2).mean(axis=1)
        ticks = int(steps * STEP * TICKS + 0.5)
        frames = np.pad(activity, ((0, max(ticks - len(activity), 0)), (0, 0)))[:ticks]
        talk = frames.max(axis=1).reshape(steps, -1).max(axis=1)

        def hear(start: float, end: float) -> Heard:
            piece = sound[int(start * RATE) : int(end * RATE)]
            result = self.speech.generate(piece, language=language, transcript_mode=mode, word_timestamps=True)
            if result.unaligned_words:
                words = cut_runs(spread(result.text, start, end))
                return Heard(words, len(words), [])
            timed = (word for segment in result.segments for word in segment["words"])
            words = [shorten(Word(start + word["start"], start + word["end"], word["word"])) for word in timed]
            return Heard(cut_runs(with_marks(words, result.text)), 0, [])

        def doubt_in(heard: Heard, start: float, end: float) -> float:
            here = [word._replace(start=word.start - start, end=word.end - start) for word in heard.words]
            return doubt(here, frames[int(start * TICKS) : int(end * TICKS)])

        def cut_in(start: float, end: float) -> float:
            third = (end - start) / 3
            return quietest(loudness, talk, start + third, end - third)

        found, said = Heard([], 0, []), time.monotonic()
        # The model can lose the times of a whole recording at once, so each piece is timed by itself.
        for start, end in pairwise(places_to_cut(loudness, talk, seconds)):
            found = Heard(
                *(one + other for one, other in zip(found, hear_well(hear, doubt_in, cut_in, start, end), strict=True))
            )
            if time.monotonic() - said >= PROGRESS_SECONDS:
                say(f"  {clock(end)} of {clock(seconds)}")
                said = time.monotonic()
        return found


# Commands


def say(message: str):
    print(message, file=sys.stderr, flush=True)


def prepare_inputs(args) -> dict:
    """Test everything a run needs except the models, and return it."""
    check_folder(args.folder)
    start = read_time(args.start) if args.start else 0.0
    until = read_time(args.until) if args.until else None
    if until is not None and until <= start:
        raise TranscriptError("--until must be later than --from.")
    if args.name and len(args.recordings) > 1:
        raise TranscriptError("--name is for one recording. Leave it out to use the name of each.")
    found = []
    for path in args.recordings:
        about = look_at(path)
        if args.track > about["tracks"]:
            raise TranscriptError(f"{path} has {about['tracks']} sound track(s), so there is no track {args.track}.")
        if 0 < about["seconds"] < 0.25:
            raise TranscriptError(f"{path} is shorter than a quarter of a second.")
        if about["seconds"] and start >= about["seconds"]:
            raise TranscriptError(f"{path} is only {clock(about['seconds'])} long, so --from is past its end.")
        if about["tracks"] > 1:
            say(f"Note: {path.name} has {about['tracks']} sound tracks. This uses track {args.track}; see --track.")
        found.append({"path": path, "stem": file_stem(args.name or path.stem), **about})
    return {"recordings": found, "start": start, "until": until}


def check(args) -> dict:
    inputs = prepare_inputs(args)
    left = download_left(args.models)
    for each in inputs["recordings"]:
        length = f"{clock(each['seconds'])} long" if each["seconds"] else "the file does not say how long it is"
        say(f"{each['path']}: {length}. It can be used.")
    say(f"The first run will download {left / 1e9:.1f} GB to {args.models}." if left else "Models found.")
    recordings = [
        {"file": str(each["path"]), "seconds": round(each["seconds"]), "tracks": each["tracks"]}
        for each in inputs["recordings"]
    ]
    return {"recordings": recordings, "download_gb": round(left / 1e9, 1)}


def make(args) -> dict:
    """Write a transcript of each recording."""
    inputs = prepare_inputs(args)
    stay_awake()
    download_missing(args.models)
    say("Loading the models...")
    listener, made, failed = Listener(args.models), [], []
    for each in inputs["recordings"]:
        try:
            made.append(transcribe(listener, each, inputs["start"], inputs["until"], args))
        except TranscriptError as error:  # the other recordings can still be done
            say(f"Error: {error}")
            failed.append({"recording": str(each["path"].resolve()), "error": str(error)})
    return {"transcripts": made, "failed": failed}


def transcribe(listener: Listener, recording: dict, start: float, until: float | None, args) -> dict:
    path, started = recording["path"], time.monotonic()
    sound, errors = load_sound(path, args.track, start, until)
    seconds = len(sound) / RATE
    expected = min(until or recording["seconds"], recording["seconds"]) - start if recording["seconds"] else None
    say(f"{path.name}: {clock(seconds)} of sound")
    activity = listener.activity(sound)
    if args.speakers:
        activity = loudest(activity, args.speakers)
    words, untimed, stuck = listener.words(sound, activity, args.language, "clean" if args.clean else "verbatim")
    if not words:
        say(f"No speech was found in {path}, so nothing was saved.")
        return {"recording": str(path.resolve()), "files": [], "notes": ["No speech was found."]}
    notes = damage(errors, seconds, expected) + notes_on(words, activity, start, untimed, stuck)
    words = with_speakers(words, activity)
    words = [word._replace(start=word.start + start, end=word.end + start) for word in words]
    record = {
        "recording": str(path.resolve()),
        "seconds": round(seconds, 1),
        "language": args.language,
        "mode": "clean" if args.clean else "verbatim",
        "speakers": about_speakers(words),
        "notes": notes,
        "models": [pack.folder for pack in PACKS],
        "made": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    texts = {ending_of(form): render(words, form, {}) for form in args.to}
    files = save_transcript(args.folder, recording["stem"], {**texts, "json": as_json(record, words)})
    say(f"Saved {', '.join(files)} ({len(words)} words, took {time.monotonic() - started:.0f} s)")
    for note in notes:
        say(f"Note: {note}")
    if len(record["speakers"]) > 1:
        for speaker in record["speakers"]:
            say(f"Speaker {speaker['speaker']}, {clock(speaker['seconds'])}, at {speaker['at']}: {speaker['says']}")
    return {"files": files, "words": len(words), **{key: value for key, value in record.items() if key != "models"}}


def ending_of(form: str) -> str:
    return "plain.txt" if form == "plain" else form


def export(args) -> dict:
    """Save a finished transcript again, with names, corrected words or another format."""
    _, words = read_transcript(args.transcript)
    names = read_names(args.names, words)
    folder = args.folder or args.transcript.parent
    check_folder(folder)
    words, counts = replace_words(words, pairs(args.replace, "--replace"))
    for old, count in counts.items():
        say(f'"{old}" was replaced {count} time{"" if count == 1 else "s"}.')
    stem = re.sub(r"-\d+$", "", args.transcript.stem)
    files = write_files(folder, stem, {ending_of(form): render(words, form, names) for form in args.to})
    say(f"Saved {', '.join(files)}")
    return {"files": files, "replaced": counts}


def speaker_count(text: str) -> int:
    value = int(text)
    if not 1 <= value <= 8:
        raise argparse.ArgumentTypeError("must be from 1 to 8")
    return value


def track_number(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return value


def parse(argv=None):
    parser = argparse.ArgumentParser(
        prog="transcript.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    formats = argparse.ArgumentParser(add_help=False)
    formats.add_argument(
        "--to",
        nargs="+",
        choices=FORMATS,
        default=["txt"],
        help="txt: times, speakers and words (default). plain: only the words. srt, vtt: subtitles",
    )
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("recordings", type=Path, nargs="+", metavar="RECORDING", help="sound or video files")
    shared.add_argument(
        "--language",
        choices=("auto", *LANGUAGES),
        default="auto",
        help="default: auto. Give it for a recording of a few seconds",
    )
    shared.add_argument("--clean", action="store_true", help='leave out "um", repeats and false starts')
    shared.add_argument("--speakers", type=speaker_count, metavar="1-8", help="how many people speak, if that is known")
    shared.add_argument("--from", dest="start", metavar="TIME", help="start here: 90, 12:30 or 1:02:03")
    shared.add_argument("--until", metavar="TIME", help="stop here")
    shared.add_argument("--track", type=track_number, default=1, help="sound track to use (default: 1)")
    shared.add_argument("--name", help="start of the file names (default: the name of the recording)")
    shared.add_argument("--folder", type=Path, default=LIBRARY, help=f"where to save (default: {LIBRARY})")
    shared.add_argument(
        "--models", type=Path, default=MODELS, help=f"model folder; missing files are downloaded (default: {MODELS})"
    )
    output = argparse.ArgumentParser(add_help=False)
    output.add_argument("--json", action="store_true", help="print the result as JSON on standard output")
    commands = parser.add_subparsers(required=True, metavar="COMMAND")

    def add(name, action, help_text, *parents):
        command = commands.add_parser(name, help=help_text, description=help_text, parents=[*parents, output])
        command.set_defaults(action=action)
        return command

    add("make", make, "[Mutates] Write transcripts of recordings", shared, formats)
    add("check", check, "Check the models and the recordings; writes nothing", shared, formats)
    exporting = add("export", export, "[Mutates] Save a transcript again, with names or corrections", formats)
    exporting.add_argument("transcript", type=Path, help="the .json file that make saved")
    exporting.add_argument("--names", nargs="+", default=[], metavar="N=NAME", help='for example 1=Anna "2=Ben Ito"')
    exporting.add_argument("--replace", nargs="+", default=[], metavar="OLD=NEW", help="correct words heard wrongly")
    exporting.add_argument("--folder", type=Path, help="where to save (default: beside the transcript)")
    return parser.parse_args(argv)


def main() -> int:
    args = parse()
    # A shell starts background jobs with Ctrl-C ignored, and a timeout sends TERM. Both must stop cleanly.
    # HUP is a closed terminal, unless nohup asked to ignore that.
    for stop in STOPS:
        if stop != signal.SIGHUP or signal.getsignal(stop) != signal.SIG_IGN:
            signal.signal(stop, signal.default_int_handler)
    try:
        result = args.action(args)
    except TranscriptError as error:
        say(f"Error: {error}")
        return 1
    except KeyboardInterrupt:
        say("Stopped. Finished transcripts are saved.")
        return 130
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result.get("failed") else 0


if __name__ == "__main__":
    sys.exit(main())
