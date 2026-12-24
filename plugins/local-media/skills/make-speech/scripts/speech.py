#!/usr/bin/env -S uv run --locked --script
# /// script
# requires-python = ">=3.13,<3.14"
# dependencies = ["mlx-audio==0.6.13", "huggingface-hub"]
# ///
"""Speak text on this Mac with Fish Audio Drama 3, and check that every word was said.

  speech.py say --text "[softly, a little sad] I kept your letters." --takes 3
  speech.py keep narrator ~/Music/"Drama 3"/i-kept-your-letters-02-seed7.json
                                    save the voice of a take you like
  speech.py say --text-file chapter.txt --voice narrator
  speech.py say --text-file scene.txt --cast Anna=narrator Ben=old-sailor
                                    lines in scene.txt start with "Anna:" or "Ben:"
  speech.py add me recording.m4a --consent "Sam Lee, own voice, by email"
                                    save the voice of a real person who agreed
  speech.py voices                  list the saved voices
  speech.py check --text-file chapter.txt --voice narrator
                                    test the inputs; speaks nothing

Recordings are numbered and never overwritten. The settings that made each one, and the
words heard in it, are saved beside it as JSON. The first run downloads the models,
26.4 GB. After that, nothing here uses the network.
"""

import argparse
import difflib
import fcntl
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unicodedata
import wave
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

LIBRARY = Path.home() / "Music" / "Drama 3"
SHARE = Path.home() / ".local" / "share"
MODELS = SHARE / "make-speech" / "models"
TRANSCRIBE_MODELS = SHARE / "transcribe" / "models"  # of the transcribe skill, whose speech model listens here
# The languages the word check understands. Drama 3 itself speaks many more.
CHECKED_LANGUAGES = ("ar", "de", "el", "en", "es", "fr", "it", "ja", "ko", "nl", "pl", "pt", "vi", "zh")
RATE = 44100
SPARE_GB = 2  # disk space to leave free after a download
PROGRESS_SECONDS = 30
LOCK, TRANSCRIBE_LOCK = ".download.lock", ".transcribe.lock"
MAX_SPEAKERS = 16
MAX_FRAMES = 1024  # about 47 s, the most the model makes in one go
MAX_PASSAGE_BYTES = 600  # more than this may not fit in MAX_FRAMES
ATTEMPTS = 3
PAUSE, PARAGRAPH_PAUSE = 0.3, 0.7  # seconds between passages
EDGE_SECONDS = 0.08
QUIET = 0.004  # sample level that counts as silence
MIN_VOICE_SECONDS, MAX_VOICE_SECONDS = 4, 60
# Laughter and hesitation, which the listener may write down or leave out.
NOISES = frozenset(
    ("ha", "hah", "haha", "hahaha", "heh", "hehe", "um", "umm", "uh", "uhh", "hm", "hmm", "mm", "mmm")
    + ("oh", "ooh", "ah", "ahh", "aah", "er", "erm", "huh")
)
SPEAKER_TOKEN = re.compile(r"<\|speaker:(\d+)\|>")
PHONEMES = re.compile(r"<\|phoneme_start\|>([^<>|\[\]\n]*\w[^<>|\[\]\n]*)<\|phoneme_end\|>")
SOUNDED = "\ue000"  # stands for a word given in phonemes, whose spelling is unknown


class Model(NamedTuple):
    """Files from one fixed version of a public Hugging Face repository."""

    folder: str
    repository: str
    revision: str
    gigabytes: float
    files: tuple[str, ...]


SPEAKER = Model(
    folder="fish-audio-drama-3-4bit",
    repository="mlx-community/fish-audio-drama-3-4bit",
    revision="2b0c8028998533972e77359cce56b8bf1c5d6d4a",
    gigabytes=23.8,
    files=(
        *(f"model-0000{part}.safetensors" for part in range(1, 7)),
        "codec.safetensors",
        "config.json",
        "tokenizer.json",
        "tokenizer_config.json",
    ),
)
LISTENER = Model(
    folder="cohere-transcribe-2.0-8bit",
    repository="mlx-community/cohere-transcribe-2.0-8bit",
    revision="062c60e1cbad7fdb2591235b569fb8ba6b709f8b",
    gigabytes=2.6,
    files=(
        "model.safetensors",
        "config.json",
        "processor_config.json",
        "tokenizer.json",
        "tokenizer_config.json",
    ),
)


class SpeechError(Exception):
    """A problem the user can fix; the message says how."""


# Decisions over plain data


def file_stem(text: str) -> str:
    """A short, plain file name from a title or the first words spoken."""
    words = re.findall(r"[^\W_]+", text.lower())
    return "-".join(words[:6])[:60] or "speech"


def next_number(stem: str, filenames) -> int:
    # The disk ignores case, so a renamed "Intro-01" also counts for "intro".
    pattern = re.compile(re.escape(stem) + r"-(\d+)-seed\d+\.", re.IGNORECASE)
    return max((int(match[1]) for name in filenames if (match := pattern.match(name))), default=0) + 1


def choose_seeds(seeds: list[int] | None, takes: int, draw) -> list[int]:
    chosen = seeds or [draw() for _ in range(takes)]
    if not all(0 <= seed < 2**32 for seed in chosen):
        raise SpeechError("Seeds must be whole numbers from 0 to 4294967295.")
    return chosen


def attempt_seed(seed: int, passage: int, attempt: int) -> int:
    """A different, repeatable seed for every passage and every try at it."""
    return (seed + 7919 * passage + 104729 * attempt) % 2**32


def parse_cast(entries: list[str]) -> list[tuple[str, str | None]]:
    """["Anna=narrator", "Ben"] becomes [("Anna", "narrator"), ("Ben", None)]."""
    cast = []
    for entry in entries:
        name, _, voice = (part.strip() for part in entry.partition("="))
        if not name or ":" in name:
            raise SpeechError(f'Cast entry "{entry}" is not NAME or NAME=VOICE.')
        cast.append((name, voice or None))
    names = [name.casefold() for name, _ in cast]
    if len(set(names)) < len(names):
        raise SpeechError("A name appears twice in --cast.")
    if len(cast) > MAX_SPEAKERS:
        raise SpeechError(f"The model has at most {MAX_SPEAKERS} speakers, not {len(cast)}.")
    return cast


def check_directions(text: str):
    depth = 0
    for character in text:
        depth += {"[": 1, "]": -1}.get(character, 0)
        if depth not in (0, 1):
            break
    if depth:
        raise SpeechError(f'A direction in [square brackets] is not closed, or one is inside another: "{text[:60]}"')
    waiting = []
    for closing, tag in re.findall(r"<(/?)([A-Za-z][\w-]*)[^>]*>", text):
        if not closing:
            waiting.append(tag)
        elif not waiting or waiting.pop() != tag:
            waiting = [tag]
            break
    if waiting:
        raise SpeechError(f"<{waiting[0]}> and </{waiting[0]}> must be a pair in one paragraph.")


def paragraphs(text: str, names: list[str]) -> list[str]:
    """The text cut at blank lines. With a cast, "Anna:" becomes the model's own speaker mark."""
    if "<|" in PHONEMES.sub("", text):
        raise SpeechError(
            'The only "<|...|>" marks allowed are <|phoneme_start|>EH1 N JH AH0 N IH1 R<|phoneme_end|>, on one line. '
            "Name the speakers with --cast."
        )
    if names:
        marks = {name.casefold(): f"<|speaker:{index}|>" for index, name in enumerate(names)}
        cue = re.compile(rf"^[ \t]*({'|'.join(map(re.escape, names))})[ \t]*:", re.IGNORECASE | re.MULTILINE)
        if not cue.match(text.lstrip()):
            raise SpeechError(f'The text must start with a speaker from the cast, such as "{names[0]}: Hello."')
        try:
            text = cue.sub(lambda match: marks[match[1].casefold()], text.lstrip())
        except KeyError as error:
            raise SpeechError(f"The text spells the speaker {error} in another way than --cast does.") from error
    blocks, speaker = [], ""
    for block in re.split(r"\n\s*\n", text):
        block = block.strip()
        if not block:
            continue
        check_directions(block)
        if not SPEAKER_TOKEN.match(block):
            block = f"{speaker} {block}".strip()
        if said := SPEAKER_TOKEN.findall(block):
            speaker = f"<|speaker:{said[-1]}|>"
        blocks.append(block)
    return blocks


def plan(blocks: list[str], split) -> list[dict]:
    """The passages to speak one at a time. `split` is the model's own rule for long text."""
    passages, sounds = [], ""
    for number, block in enumerate(blocks):
        # Written like a [direction], phonemes are never cut in half.
        for text in split(PHONEMES.sub(r"[phonemes:\1]", block)):
            text = re.sub(r"\[phonemes:([^\]]*)\]", r"<|phoneme_start|>\1<|phoneme_end|>", text)
            if len(text.encode("utf-8")) > MAX_PASSAGE_BYTES:
                raise SpeechError(f'A <tag> or [direction] is too long to speak in one go: "{text[:60]}..."')
            if any(character.isalnum() or character == SOUNDED for character in spoken_text(text)):
                passages.append({"paragraph": number, "text": f"{sounds} {text}".strip()})
                sounds = ""
            elif passages:  # only a sound, such as [laughs]: it belongs to the words before it
                passages[-1]["text"] += f" {text}"
            else:
                sounds = f"{sounds} {text}".strip()
    if not passages:
        raise SpeechError("There are no words to say in the text.")
    return passages


def check_voices(passages: list[dict], cast: list[tuple[str, str | None]]):
    """The model invents a new voice for each passage, so a longer text needs saved ones."""
    if len(passages) == 1:
        return
    used = {int(number) for passage in passages for number in SPEAKER_TOKEN.findall(passage["text"])} or {0}
    lacking = [cast[number][0] or "The text" for number in sorted(used) if not cast[number][1]]
    if lacking:
        raise SpeechError(
            f"No saved voice for: {', '.join(lacking)}. This text is spoken in {len(passages)} passages and "
            "an invented voice would change between them. Make a short take, save it with keep, then use that voice."
        )


def text_notes(blocks: list[str], passages: list[dict], names: list[str]) -> list[str]:
    """Things that are allowed but often surprise people."""
    notes = []
    for number, block in enumerate(blocks):
        parts = sum(passage["paragraph"] == number for passage in passages)
        one_speaker = len(SPEAKER_TOKEN.findall(block)) < 2
        if parts > 1 and one_speaker and re.match(r"(<\|speaker:\d+\|>)?\s*\[", block):
            notes.append(
                f"Paragraph {number + 1} is spoken in {parts} passages; a direction at its start shapes only the first."
            )
    strangers = {match[1] for block in blocks for match in re.finditer(r"^([A-Z][\w ]{0,20}):", block, re.MULTILINE)}
    if names and strangers:
        notes.append(f"Not in the cast, so the name is read aloud: {', '.join(sorted(strangers))}.")
    if any("(" in block for block in blocks):
        notes.append("Words in (round brackets) are spoken. Directions go in [square brackets].")
    return notes


def spoken_text(text: str) -> str:
    """The text without speaker marks, [directions] and <tags>, and with one mark for each word in phonemes."""
    text = PHONEMES.sub(SOUNDED, text)
    return " ".join(re.sub(r"<\|[^|>]*\|>|\[[^\]]*\]|</?[A-Za-z][^>]*>", " ", text).split())


def spoken_words(text: str) -> list[str]:
    """Words to compare. Scripts written without spaces are compared letter by letter."""
    plain = unicodedata.normalize("NFC", spoken_text(text)).lower().replace("’", "'")
    plain = re.sub(r"(\d)(?:st|nd|rd|th)\b", r"\1", re.sub(r"(\d),(?=\d{3})", r"\1", plain))
    found = re.findall(
        r"\ue000|[\u3040-\u30ff\u3400-\u9fff]|(?:(?![\u3040-\u30ff\u3400-\u9fff])[^\W_])+(?:'[^\W_]+)*", plain
    )
    return ["ok" if word == "okay" else word for word in found]


def compare_words(written: list[str], heard: list[str], language: str = "en") -> dict:
    """What was left out, added or changed. "20" for "twenty" and "can not" for "cannot" are none of these."""
    missing, added, changed, misheard, wrong_number = [], [], [], 0, False
    for kind, a, b, c, d in difflib.SequenceMatcher(None, written, heard, autojunk=False).get_opcodes():
        # In other languages, "um" and "ha" are words.
        before = [word for word in written[a:b] if language != "en" or word not in NOISES]
        after = [word for word in heard[c:d] if word not in NOISES]
        if kind == "equal" or "".join(before) == "".join(after):
            continue
        sounded = before.count(SOUNDED)
        before = ["(phonemes)" if word == SOUNDED else word for word in before]
        if sounded == len(before) and sounded <= len(after) <= 3 * sounded:
            continue  # something was said there; only a person can tell if it was right
        numbers = [any(character.isdigit() for character in "".join(run)) for run in (before, after)]
        if any(numbers) and before and after and abs(len(before) - len(after)) <= 8:
            changed.append(f"{' '.join(before)} > {' '.join(after)}")
            misheard += 1  # a number is one thing, however many words it takes
            wrong_number = wrong_number or all(numbers)
        elif len(before) > len(after):
            missing.append(" ".join(before))
        elif len(after) > len(before):
            added.append(" ".join(after))
        else:
            changed.append(f"{' '.join(before)} > {' '.join(after)}")
            misheard += len(before) - sounded
    same = difflib.SequenceMatcher(None, written, heard, autojunk=False).ratio()
    few_changes = misheard <= max(1, len(written) // 4)
    return {
        "ok": not missing and not added and not wrong_number and few_changes,
        "match": round(same, 3),
        "missing": missing,
        "added": added,
        "changed": changed,
    }


def summary(results: list[dict]) -> str:
    """What the listener made of a take, in a few words."""
    if any(result["ok"] is None for result in results):
        return "words not checked"
    faults = [
        f"passage {number} {kind}: {'; '.join(result[kind])}"
        for number, result in enumerate(results, 1)
        for kind in ("missing", "added", "changed")
        if result[kind]
    ]
    return ", ".join(faults) or "all words heard"


def frame_limit(text: str) -> int:
    """Room for slow speech, but a short line that falls silent is stopped early."""
    return min(MAX_FRAMES, 200 + 5 * len(text.encode("utf-8")))


def models_for(language: str, speaking: bool = True) -> tuple[Model, ...]:
    """The models a run needs. The listener is no use in a language it does not know."""
    return (SPEAKER,) * speaking + (LISTENER,) * (language in CHECKED_LANGUAGES)


def failure_reason(log: str) -> str:
    """The line of the downloader's output that says what went wrong."""
    lines = [line.strip() for line in log.splitlines() if line.strip()]
    errors = [line.removeprefix("Error:").strip() for line in lines if line.startswith("Error:")]
    others = [line for line in lines if not line.startswith(("Hint:", "Warning:", "path="))]
    return (errors or others or ["no reason given"])[-1].rstrip(".")


def gigabytes_to_download(total: float, present: float, free: float) -> float:
    """What is left to download, when the disk has room for it."""
    left = max(total - present, 0.1)
    if left + SPARE_GB > free:
        raise SpeechError(
            f"The model files need {left:.1f} GB more and {SPARE_GB} GB to spare, but only {free:.1f} GB of disk is free."
        )
    return round(left, 1)


# Sound, as arrays of samples


def trim(audio):
    """Cut the silence at both ends, leaving a little."""
    import numpy as np

    loud = np.flatnonzero(np.abs(audio) > QUIET)
    if not len(loud):
        return audio[:0]
    edge = int(EDGE_SECONDS * RATE)
    return audio[max(0, loud[0] - edge) : loud[-1] + edge]


def join(parts: list, passages: list[dict]):
    """One recording, with a longer pause between paragraphs than inside one."""
    import numpy as np

    pieces = []
    for index, part in enumerate(parts):
        if index:
            same = passages[index]["paragraph"] == passages[index - 1]["paragraph"]
            pieces.append(np.zeros(int((PAUSE if same else PARAGRAPH_PAUSE) * RATE), dtype=np.float32))
        pieces.append(part)
    audio = np.concatenate(pieces)
    return audio / max(1.0, float(np.abs(audio).max(initial=0)))


# Files


def read_text(text: str | None, path: Path | None) -> str:
    if path:
        try:
            text = path.read_text(encoding="utf-8-sig")
        except OSError as error:
            raise SpeechError(f"Cannot read {path}: {error.strerror}.") from error
        except UnicodeDecodeError as error:
            raise SpeechError(f"{path} is not UTF-8 text. Save it again as UTF-8.") from error
    text = unicodedata.normalize("NFC", (text or "").replace("\r\n", "\n")).strip()
    try:
        text.encode("utf-8")
    except UnicodeEncodeError as error:
        raise SpeechError("The text is not UTF-8. Put it in a UTF-8 file and use --text-file.") from error
    if not text:
        raise SpeechError("The text is empty.")
    return text


def check_folder(folder: Path):
    """Find out now, not after a long run, that nothing can be saved here."""
    nearest = next(path for path in (folder.absolute(), *folder.absolute().parents) if path.exists())
    if not nearest.is_dir():
        raise SpeechError(f"Cannot save in {folder}: {nearest} is a file, not a folder.")
    if not os.access(nearest, os.W_OK | os.X_OK):
        raise SpeechError(f"Cannot save in {folder}: no permission to write in {nearest}.")


def folder_of(models: Path, model: Model) -> Path:
    """Where a model is or will be. The listener belongs to the transcribe skill, unless --models says otherwise."""
    return (TRANSCRIBE_MODELS if models == MODELS and model == LISTENER else models) / model.folder


def drive_of(path: Path) -> str | None:
    """The name of the external drive that a path is on, if it is on one."""
    return path.parts[2] if path.parts[:2] == ("/", "Volumes") and len(path.parts) > 2 else None


def check_attached(folder: Path):
    """The models may be behind a link to an external drive. Without it, stop: a download must not take their place."""
    place = folder.resolve()
    drive = drive_of(place)
    if drive and not Path("/Volumes", drive).is_dir():
        raise SpeechError(
            f'The model files are on the drive "{drive}", which is not attached. Attach it and run this again. '
            "Nothing was downloaded."
        )
    for link in (folder, *folder.parents):
        if link.is_symlink() and not link.exists():
            raise SpeechError(f"{link} is a link to {link.readlink()}, which is not there. Nothing was downloaded.")


def missing_files(folder: Path, model: Model) -> list[str]:
    check_attached(folder_of(folder, model))
    paths = {name: folder_of(folder, model) / name for name in model.files}
    return [name for name, path in paths.items() if not path.is_file() or not path.stat().st_size]


def partial_files(folder: Path, needed: tuple[Model, ...]) -> list[Path]:
    """Halves of files, from a download that is running or was stopped. The next one cannot use them."""
    return [path for model in needed for path in (folder_of(folder, model) / ".cache").rglob("*.incomplete")]


def gigabytes(paths) -> float:
    size = 0
    for path in paths:
        try:
            size += path.stat().st_size
        except FileNotFoundError:  # not there yet, or just renamed by a running download
            pass
    return size / 1e9


def check_custom_folder(folder: Path, needed: tuple[Model, ...]):
    """A typing error must not start a download of many gigabytes."""
    if not folder.is_dir():
        raise SpeechError(f"There is no model folder {folder}. Create it to download into it, or leave out --models.")
    used = any(not path.name.startswith(".") for path in folder.iterdir())
    known = (folder / LOCK).exists() or any(len(missing_files(folder, model)) < len(model.files) for model in needed)
    if used and not known:
        raise SpeechError(f"{folder} holds other files and no model. Give --models an empty folder, or leave it out.")


def missing_gigabytes(folder: Path, needed: tuple[Model, ...]) -> float:
    """How much a run would download first: 0 when every model file is there."""
    if not any(missing_files(folder, model) for model in needed):
        return 0
    if folder != MODELS:
        check_custom_folder(folder, needed)
    for model in needed:
        check_folder(folder_of(folder, model))
    nearest = next(path for path in (folder.absolute(), *folder.absolute().parents) if path.exists())
    total = sum(model.gigabytes for model in needed)
    present = gigabytes(folder_of(folder, model) / name for model in needed for name in model.files)
    free = shutil.disk_usage(nearest).free / 1e9 + gigabytes(partial_files(folder, needed))
    return gigabytes_to_download(total, present, free)


def download_missing(folder: Path, needed: tuple[Model, ...]):
    """Fetch the model files that are not there yet. If it stops, the next run fetches only the rest."""
    left = missing_gigabytes(folder, needed)
    if not left:
        return
    say_status(f"Model files are missing. Downloading {left:g} GB from Hugging Face, this once...")
    for model in needed:
        if not missing_files(folder, model):
            continue
        target = folder_of(folder, model)
        home = target.parent
        home.mkdir(parents=True, exist_ok=True)
        with (home / (TRANSCRIBE_LOCK if home == TRANSCRIBE_MODELS else LOCK)).open("w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise SpeechError(
                    f"Another command is downloading to {home}. Run this again when it is done."
                ) from error
            for path in partial_files(folder, (model,)):
                path.unlink()
            say_status(f"  {model.repository}, to {target}")
            download(target, model, missing_files(folder, model), lock)
    say_status("Model files are complete.")


def download(target: Path, model: Model, names: list[str], lock):
    # The files are public. An old sign-in on this computer must not make the download fail.
    private = ("HF_TOKEN", "HUGGING_FACE_HUB_TOKEN", "HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE")
    environment = {name: value for name, value in os.environ.items() if name not in private}
    environment |= {"HF_HUB_DISABLE_IMPLICIT_TOKEN": "1", "HF_HUB_DISABLE_TELEMETRY": "1"}
    # One file at a time, so that a stop loses at most one. A separate process, so that this one can stay offline.
    command = [Path(sys.executable).parent / "hf", "download", model.repository, *names, "--max-workers", "1"]
    command += ["--revision", model.revision, "--local-dir", target]
    alone = (model._replace(folder=""),)
    with tempfile.TemporaryFile("w+", encoding="utf-8") as log:
        with subprocess.Popen(command, env=environment, stdout=log, stderr=log, pass_fds=[lock.fileno()]) as process:
            try:
                while process.poll() is None:
                    try:
                        process.wait(timeout=PROGRESS_SECONDS)
                    except subprocess.TimeoutExpired:
                        done = gigabytes([*(target / name for name in model.files), *partial_files(target, alone)])
                        say_status(f"  {done:.1f} of {model.gigabytes:g} GB of {model.repository}")
            except BaseException:
                process.kill()
                raise
        log.seek(0)
        reason = failure_reason(log.read())
    if process.returncode or missing_files(target, alone[0]):
        raise SpeechError(
            f"The download from huggingface.co/{model.repository} did not finish: {reason}. "
            "Once that is put right, run the same command again; it fetches only the files still missing."
        )


def read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise SpeechError(f"Cannot read {path}: {error.strerror}.") from error
    except ValueError as error:
        raise SpeechError(f"{path} is damaged or is not a settings file.") from error


def write_new(path: Path, data: bytes):
    """Write a file that must not exist yet, and leave nothing behind on failure."""
    with path.open("xb") as file:
        try:
            file.write(data)
        except BaseException:
            path.unlink()
            raise


def convert(source: Path, target: Path, *options: str):
    """Change the format with the converter that comes with macOS."""
    command = ["/usr/bin/afconvert", *options, str(source), str(target)]
    done = subprocess.run(command, capture_output=True, check=False)
    if done.returncode:
        raise SpeechError(f"Cannot convert {source} as sound. It may be damaged, or not a sound file.")


def wav_bytes(audio) -> bytes:
    from io import BytesIO

    import numpy as np

    data = BytesIO()
    with wave.open(data, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(RATE)
        file.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
    return data.getvalue()


def wav_seconds(path: Path) -> float:
    with wave.open(str(path)) as file:
        return file.getnframes() / file.getframerate()


def encode(audio, audio_format: str) -> bytes:
    data = wav_bytes(audio)
    if audio_format == "wav":
        return data
    with tempfile.TemporaryDirectory(prefix="make-speech-") as work:
        source, target = Path(work) / "take.wav", Path(work) / "take.m4a"
        source.write_bytes(data)
        convert(source, target, "-f", "m4af", "-d", "aac", "-b", "128000")
        return target.read_bytes()


def save_take(audio, record: dict, folder: Path, stem: str, audio_format: str) -> dict:
    """Save the recording and its settings under the next free number."""
    data = encode(audio, audio_format)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        number = next_number(stem, (path.name for path in folder.iterdir()))
        while True:
            path = folder / f"{stem}-{number:02d}-seed{record['seed']}.{audio_format}"
            try:
                write_new(path, data)
                break
            except FileExistsError:  # another run took the name first
                number += 1
        record = {"file": str(path.resolve()), **record}
        settings = json.dumps(record, ensure_ascii=False, indent=2) + "\n"
        try:
            path.with_suffix(".json").write_text(settings, encoding="utf-8")
        except BaseException:
            path.unlink()  # without its settings, a take cannot be repeated or kept
            raise
    except OSError as error:
        raise SpeechError(f"Cannot save in {folder}: {error.strerror}.") from error
    return record


def voices_folder(library: Path) -> Path:
    return library / "voices"


def read_voice(library: Path, name: str) -> dict:
    folder = voices_folder(library) / file_stem(name)
    if not (folder / "voice.json").is_file() or not (folder / "voice.wav").is_file():
        raise SpeechError(f'There is no saved voice "{name}". See them with: speech.py voices')
    return {**read_json(folder / "voice.json"), "file": str(folder / "voice.wav")}


def new_voice(library: Path, name: str) -> Path:
    folder = voices_folder(library) / file_stem(name)
    if folder.exists():
        raise SpeechError(f'There is already a voice "{folder.name}". Choose another name.')
    return folder


def voice_sound(source: Path, sound: Path) -> float:
    """Convert a sound file for use as a voice, and return its length."""
    convert(source, sound, "-f", "WAVE", "-d", f"LEI16@{RATE}", "-c", "1")
    seconds = wav_seconds(sound)
    if not MIN_VOICE_SECONDS <= seconds <= MAX_VOICE_SECONDS:
        raise SpeechError(
            f"The recording is {seconds:.1f} s long. A voice needs {MIN_VOICE_SECONDS} to {MAX_VOICE_SECONDS} s; "
            "10 to 30 s of clear speech is best."
        )
    return seconds


def save_voice(library: Path, name: str, source: Path, describe) -> dict:
    """Copy a sound file into the library as a voice. It appears only when complete, and never replaces one."""
    folder = new_voice(library, name)
    try:
        folder.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".new-", dir=folder.parent) as work:
            ready = Path(work) / "voice"
            ready.mkdir()
            seconds = voice_sound(source, ready / "voice.wav")
            record = {"voice": folder.name, "seconds": round(seconds, 1), **describe(ready / "voice.wav")}
            settings = json.dumps(record, ensure_ascii=False, indent=2) + "\n"
            (ready / "voice.json").write_text(settings, encoding="utf-8")
            ready.rename(folder)
    except OSError as error:
        raise SpeechError(f"Cannot save in {folder.parent}: {error.strerror}.") from error
    return record


def prepare_inputs(args) -> dict:
    """Test everything a run needs except the models, and return it."""
    from mlx_audio.tts.models.fish_drama3.chunking import split_text

    check_folder(args.folder or args.library)
    cast = parse_cast(args.cast) if args.cast else [("", args.voice)]
    names = [name for name, _ in cast if name]
    voices = [(number, read_voice(args.library, voice)) for number, (_, voice) in enumerate(cast) if voice]
    blocks = paragraphs(read_text(args.text, args.text_file), names)
    passages = plan(blocks, split_text)
    check_voices(passages, cast)
    notes = text_notes(blocks, passages, names)
    if args.language not in CHECKED_LANGUAGES:
        notes.append(f'The words cannot be checked in "{args.language}". Someone has to listen to every take.')
    return {
        "cast": cast,
        "voices": voices,
        "passages": passages,
        "notes": notes,
        "seeds": choose_seeds(args.seeds, args.takes, lambda: secrets.randbits(32)),
    }


# The models


def say_status(message: str):
    print(message, file=sys.stderr, flush=True)


class Studio:
    """The loaded models: one speaks, the other listens to what was said."""

    def __init__(self, models: Path, language: str, speaking: bool = True):
        # Everything comes from the local model folder; only download_missing uses the network.
        os.environ["HF_HUB_OFFLINE"] = "1"
        from mlx_audio.stt.utils import load_model as load_listener
        from mlx_audio.tts.utils import load_model as load_speaker

        say_status("Loading the models...")
        self.language = language
        self.listener = load_listener(folder_of(models, LISTENER)) if language in CHECKED_LANGUAGES else None
        self.speaker = load_speaker(folder_of(models, SPEAKER)) if speaking else None

    def listen(self, audio) -> str:
        """The words in a sound file or an array of samples."""
        rate = {} if isinstance(audio, str) else {"sample_rate": RATE}
        return self.listener.generate(audio, language=self.language, **rate).text.strip()

    def speak(self, text: str, voices: list[tuple[int, dict]], seed: int):
        """One attempt at one passage: its samples, and whether it had to be stopped."""
        import mlx.core as mx
        import numpy as np

        mx.random.seed(seed)
        limit = frame_limit(text)
        references = {}
        if voices:
            references["ref_audio"] = [voice["file"] for _, voice in voices]
            references["ref_text"] = [f"<|speaker:{number}|> {voice['transcript']}" for number, voice in voices]
        results = list(self.speaker.generate(text, max_tokens=limit, **references))
        audio = np.concatenate([np.array(result.audio, dtype=np.float32) for result in results])
        return trim(audio), sum(result.token_count for result in results) >= limit

    def perform(self, passage: dict, index: int, voices: list, seed: int):
        """The first attempt with every word in it, or else the closest one."""
        written = spoken_words(passage["text"])
        best = None
        for attempt in range(ATTEMPTS):
            audio, stopped = self.speak(passage["text"], voices, attempt_seed(seed, index, attempt))
            result = {"text": passage["text"], "attempts": attempt + 1}
            if not self.listener:
                return audio, {**result, "ok": None}
            heard = self.listen(audio) if len(audio) else ""
            result |= {"heard": heard, **compare_words(written, spoken_words(heard), self.language)}
            result["ok"] = result["ok"] and not stopped
            if best is None or (result["ok"], result["match"]) > (best[1]["ok"], best[1]["match"]):
                best = audio, result
            if result["ok"]:
                break
            say_status(f"  Passage {index + 1}, try {attempt + 1}: words are wrong or missing")
        audio, result = best
        return audio, {**result, "attempts": attempt + 1}


# Commands


def check(args) -> dict:
    inputs = prepare_inputs(args)
    count = len(inputs["passages"])
    left = missing_gigabytes(args.models, models_for(args.language))
    say_status(f"Inputs are valid: {count} passage{'s' * (count != 1)}.")
    if left:
        folders = [str(folder_of(args.models, model)) for model in models_for(args.language)]
        say_status(f"The first run will download {left:g} GB of model files, for {' and '.join(folders)}.")
    else:
        say_status("Models found.")
    for note in inputs["notes"]:
        say_status(f"Note: {note}")
    return {"passages": inputs["passages"], "notes": inputs["notes"], "download_gb": left}


def say(args) -> dict:
    inputs = prepare_inputs(args)
    for note in inputs["notes"]:
        say_status(f"Note: {note}")
    download_missing(args.models, models_for(args.language))
    passages = inputs["passages"]
    stem = file_stem(args.name or spoken_text(passages[0]["text"]))
    studio = Studio(args.models, args.language)
    takes = []
    for position, seed in enumerate(inputs["seeds"], 1):
        say_status(f"Take {position} of {len(inputs['seeds'])}, seed {seed}")
        started = time.monotonic()
        parts, results = [], []
        for index, passage in enumerate(passages):
            audio, result = studio.perform(passage, index, inputs["voices"], seed)
            parts.append(audio)
            results.append(result)
            if len(passages) > 1:
                say_status(f"  {index + 1} of {len(passages)} passages")
        audio = join(parts, passages)
        doubtful = [number for number, result in enumerate(results, 1) if not result["ok"]]
        record = {
            "seed": seed,
            "seconds": round(len(audio) / RATE, 1),
            "words_checked": studio.listener is not None,
            "doubtful_passages": doubtful,
            "cast": [{"name": name, "voice": voice} for name, voice in inputs["cast"]],
            "language": args.language,
            "model": SPEAKER.folder,
            "render_seconds": round(time.monotonic() - started, 1),
            "made": datetime.now().astimezone().isoformat(timespec="seconds"),
            "passages": results,
        }
        takes.append(save_take(audio, record, args.folder or args.library, stem, args.format))
        verdict = summary(results)
        say_status(f"Saved {takes[-1]['file']} ({record['seconds']:g} s, {verdict}, {record['render_seconds']:g} s)")
    return {"takes": takes}


def keep(args) -> dict:
    if not args.take.is_file():
        raise SpeechError(f"There is no take at {args.take}.")
    take = read_json(args.take.with_suffix(".json"))
    try:
        sound, passages, cast = Path(take["file"]), take["passages"], take["cast"]
        text = " ".join(passage["text"] for passage in passages)
    except (KeyError, TypeError) as error:
        raise SpeechError(f"{args.take} is not a take made by this script.") from error
    # The take may have been moved with its settings since it was made.
    sound = args.take.with_suffix(sound.suffix)
    if not sound.is_file():
        raise SpeechError(f"The recording {sound} is missing.")
    if len(cast) > 1:
        raise SpeechError("This take has several speakers. Save a voice from a take with one.")
    if cast[0]["voice"]:
        raise SpeechError(f'This take already uses the saved voice "{cast[0]["voice"]}".')
    if take["doubtful_passages"] and take["words_checked"]:
        raise SpeechError(
            "Some words in this take are wrong or missing, which would spoil the voice. Use another take."
        )
    if PHONEMES.search(text):
        raise SpeechError("This take has words in phonemes. Save a voice from a take in ordinary spelling.")
    details = {"transcript": spoken_text(text), "origin": "invented by the model", "made_from": take["file"]}
    voice = save_voice(args.library, args.voice_name, sound, lambda _: details)
    say_status(f'Saved the voice "{voice["voice"]}". Use it with: speech.py say --voice {voice["voice"]}')
    return voice


def add(args) -> dict:
    if not args.consent.strip():
        raise SpeechError("--consent must say who agreed to the use of this voice.")
    if not args.recording.is_file():
        raise SpeechError(f"There is no recording at {args.recording}.")
    if not args.transcript and args.language not in CHECKED_LANGUAGES:
        raise SpeechError(f'The words cannot be found in "{args.language}". Give them with --transcript.')

    def describe(sound: Path) -> dict:
        transcript = args.transcript
        if not transcript:
            download_missing(args.models, models_for(args.language, speaking=False))
            transcript = Studio(args.models, args.language, speaking=False).listen(str(sound))
            say_status(f"Heard: {transcript}")
            say_status("If that is not exactly what was said, add it under another name with --transcript.")
        if not spoken_words(transcript):
            raise SpeechError("No words were found in the recording.")
        return {"transcript": spoken_text(transcript), "origin": "recording", "consent": args.consent.strip()}

    voice = save_voice(args.library, args.voice_name, args.recording, describe)
    say_status(f'Saved the voice "{voice["voice"]}" ({voice["seconds"]:g} s).')
    return voice


def list_voices(args) -> dict:
    folder = voices_folder(args.library)
    voices = [read_json(path) for path in sorted(folder.glob("*/voice.json"))]
    for voice in voices:
        origin = f"recording, agreed: {voice['consent']}" if voice.get("consent") else voice["origin"]
        say_status(f"{voice['voice']:20} {voice['seconds']:5.1f} s  {origin}")
    if not voices:
        say_status("No saved voices yet. Make a take with say, then save its voice with keep.")
    return {"folder": str(folder), "voices": voices}


def positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return value


def parse(argv=None):
    parser = argparse.ArgumentParser(
        prog="speech.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--library", type=Path, default=LIBRARY, help=f"recordings and voices (default: {LIBRARY})")
    shared.add_argument("--json", action="store_true", help="print the result as JSON on standard output")
    model = argparse.ArgumentParser(add_help=False)
    model.add_argument(
        "--models",
        type=Path,
        default=MODELS,
        help=f"folder of both models; missing files are downloaded (default: {MODELS} and {TRANSCRIBE_MODELS})",
    )
    model.add_argument("--language", default="en", help="code of the spoken language (default: en)")
    speaking = argparse.ArgumentParser(add_help=False)
    text = speaking.add_mutually_exclusive_group(required=True)
    text.add_argument("--text", help="what to say, with directions in [square brackets]")
    text.add_argument("--text-file", type=Path, help="text file of what to say; a blank line is a longer pause")
    who = speaking.add_mutually_exclusive_group()
    who.add_argument("--voice", help="a saved voice (default: the model invents one for each take)")
    who.add_argument("--cast", nargs="+", metavar="NAME[=VOICE]", help='speakers, for lines that start "NAME:"')
    count = speaking.add_mutually_exclusive_group()
    count.add_argument("--takes", type=positive, default=1, help="takes to make, with random seeds (default: 1)")
    count.add_argument("--seeds", type=int, nargs="+", help="make one take for each of these seeds")
    speaking.add_argument("--name", help="start of the file names (default: the first words spoken)")
    speaking.add_argument("--folder", type=Path, help="where to save the recordings (default: the library)")
    speaking.add_argument("--format", choices=("wav", "m4a"), default="wav")
    commands = parser.add_subparsers(required=True, metavar="COMMAND")

    def command(name, action, help_text, *parents):
        added = commands.add_parser(name, help=help_text, description=help_text, parents=[shared, *parents])
        added.set_defaults(action=action)
        return added

    command("say", say, "[Mutates] Speak a text and check the words", speaking, model)
    command("check", check, "Check the models and the inputs of say; speaks nothing", speaking, model)
    keeping = command("keep", keep, "[Mutates] Save the voice the model invented for a take")
    keeping.add_argument("voice_name", metavar="NAME", help="name for the voice")
    keeping.add_argument("take", type=Path, metavar="TAKE", help="the take's recording or its .json file")
    adding = command("add", add, "[Mutates] Save the voice in a recording of someone who agreed to it", model)
    adding.add_argument("voice_name", metavar="NAME", help="name for the voice")
    adding.add_argument("recording", type=Path, help=f"{MIN_VOICE_SECONDS} to {MAX_VOICE_SECONDS} s of one person")
    adding.add_argument("--consent", required=True, help="who agreed to the use of this voice, and how")
    adding.add_argument("--transcript", help="the exact words of the recording (default: listen and write them down)")
    command("voices", list_voices, "List the saved voices")
    return parser.parse_args(argv)


def main() -> int:
    args = parse()
    # A shell starts background jobs with Ctrl-C ignored, and a timeout sends TERM. Both must stop cleanly.
    for stop in (signal.SIGINT, signal.SIGTERM):
        signal.signal(stop, signal.default_int_handler)
    try:
        result = args.action(args)
    except SpeechError as error:
        say_status(f"Error: {error}")
        return 1
    except KeyboardInterrupt:
        say_status("Stopped. Finished takes are saved.")
        return 130
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
