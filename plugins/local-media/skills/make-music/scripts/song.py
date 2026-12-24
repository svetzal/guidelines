#!/usr/bin/env -S uv run --locked --script
# /// script
# requires-python = ">=3.13,<3.14"
# dependencies = ["acemusic[mlx]", "huggingface-hub"]
#
# [tool.uv.sources]
# acemusic = { git = "https://github.com/ACE-Music/ACE-Music-V1-Flash", tag = "v0.3.4" }
# ///
"""Make songs on this Mac with ACE Music V1 Flash.

Each song is a folder with song.toml (how it should sound) and lyrics.txt (the words).
Every take is saved beside them with the seed and settings that made it.
The first render downloads the models, 10.9 GB. After that, nothing here uses the network.

  song.py new "Winter Lights"        create the folder and its two input files
  song.py check "Winter Lights"      check the models and inputs; makes nothing
  song.py render "Winter Lights"     make one take per seed
  song.py retake "Winter Lights" 2 --at 45
                                     keep the first 45 s of take 2, write the rest again
  song.py cover "Winter Lights" song.mp3
                                     write the recording's melody and chords to a score to follow
  song.py list "Winter Lights"       show the takes
"""

import argparse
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
import tomllib
import zipfile
from datetime import datetime
from pathlib import Path
from threading import Thread
from typing import NamedTuple

LIBRARY = Path.home() / "Music" / "ACE Music"
MODELS = Path.home() / ".local" / "share" / "make-music" / "models" / "ace-music-v1-flash"
TRANSCRIBER = MODELS.with_name("sheetsage2")
FORMATS = ("flac", "wav", "mp3", "m4a")
# The model reads 4096 characters, including the "# Caption" and "# Lyric" headings put around
# the text. It drops whatever is past that without saying so.
MAX_TEXT = 4096 - 21
MAX_SECONDS = 600
# The model stops dead at its length limit, even mid-phrase, and can also end a song at full
# volume. Either way the last seconds are written again, going back this far on each try, until
# the music dies away by itself. Going back only 4 seconds rarely left room for an ending.
ENDING_REWINDS = (8, 8, 12, 12)
OVERRUN_SECONDS = 30
QUIET_DROP_DB = 20
SPARE_GB = 2  # disk space to leave free after a download
PROGRESS_SECONDS = 30
LOCK = ".download.lock"
FIELDS = {
    "description": str,
    "duration": (int, float),
    "bpm": (int, float),
    "key": str,
    "beats_per_bar": int,
    "language": str,
    "score": (bool, str),
    "seeds": list,
}
TEMPLATE = """\
# How the song should sound: genre, voice, instruments, mood, production.
description = ""

# Optional. Remove the # to fix a value; the model chooses the ones left out.
# duration = 180          # target seconds, up to 600; may run up to 30 s over to end naturally
# bpm = 96
# key = "A minor"         # or "Bb major", "F# minor"
# beats_per_bar = 4
# language = "en"
# score = true            # write the melody and chords first; saved as .abc
# score = "score.abc"     # or follow the melody and chords in this file
# seeds = [42, 43]        # one take per seed; random when left out
"""


class Model(NamedTuple):
    """Files from one fixed version of a public Hugging Face repository."""

    folder: str
    repository: str
    revision: str
    gigabytes: float
    files: tuple[str, ...]


ACE = Model(
    folder="",
    repository="ACE-Music/ACE-Music-V1-Flash",
    revision="24af681c6be59f85cca8213a898de2e0b854ea04",
    gigabytes=10.9,
    files=(
        "lm-mlx-4bit/config.json",
        "lm-mlx-4bit/model.safetensors",
        "lm-mlx-4bit/tokenizer.json",
        "lm-mlx-4bit/loop/config.json",
        "lm-mlx-4bit/loop/weights.safetensors",
        "drafter/config.json",
        "drafter/model.safetensors",
        "dit/config.json",
        "dit/tokenizer/tokenizer.json",
        "dit/weights.safetensors",
        "decoder/config.json",
        "decoder/weights.safetensors",
    ),
)

# SheetSage2 turns a recording into a score. It checks its encoder's version itself.
SHEETSAGE = (
    Model(
        folder="SheetSage2",
        repository="m-a-p/SheetSage2",
        revision="fc5537d158e6045d5f45b3410c831fce638ca4c1",
        gigabytes=0.23,
        files=(
            "__init__.py",
            "audio_sheetsage2.py",
            "chord_spelling_sheetsage2.py",
            "config.json",
            "configuration_mert2.py",
            "configuration_sheetsage2.py",
            "durations_sheetsage2.py",
            "exports_sheetsage2.py",
            "generation_sheetsage2.py",
            "io_sheetsage2.py",
            "labels_sheetsage2.py",
            "midi_sheetsage2.py",
            "model.safetensors",
            "modeling_mert2.py",
            "modeling_sheetsage2.py",
            "notation_sheetsage2.py",
            "pipeline_sheetsage2.py",
            "processing_sheetsage2.py",
            "processor_config.json",
            "rendering_sheetsage2.py",
            "schema_sheetsage2.py",
            "tensors_sheetsage2.py",
            "tokenization_sheetsage2.py",
        ),
    ),
    Model(
        folder="MERT-v2-FullSong",
        repository="m-a-p/MERT-v2-FullSong",
        revision="ef3b0e441d17b9f6ecd3b031d8d6d2d8f25fc683",
        gigabytes=2.53,
        files=(
            "config.json",
            "configuration_mert2.py",
            "model.safetensors",
            "modeling_mert2.py",
            "preprocessor_config.json",
        ),
    ),
)


class SongError(Exception):
    """A problem the user can fix; the message says how."""


# Decisions over plain data


def folder_name(title: str) -> str:
    name = re.sub(r"[/:\\\x00-\x1f]+", " ", title).strip(" .")
    if not name:
        raise SongError("The title needs at least one letter or number.")
    return " ".join(name.split())


def plan_key(text: str) -> str:
    """Spell a key the way the model's plan does: 'Bb major' becomes 'B♭ major'."""
    match = re.fullmatch(r"([A-Ga-g])([#♯b♭]?)\s*(major|maj|minor|min|m)?", text.strip())
    if not match:
        raise SongError(f'key = "{text}" is not a key. Try "A minor", "Bb major" or "F# minor".')
    note, accidental, mode = match.groups()
    accidental = {"b": "♭", "♯": "#"}.get(accidental, accidental)
    return f"{note.upper()}{accidental} {'minor' if mode in ('minor', 'min', 'm') else 'major'}"


def sung_lines(lyrics: str) -> list[str]:
    """The lines a singer would sing: everything except blanks and [Section] tags."""
    lines = (line.strip() for line in lyrics.splitlines())
    return [line for line in lines if line and not re.fullmatch(r"\[[^\]]*\]", line)]


def is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def checked_score(text: str, name: str) -> str:
    """The score, once it is sure the model would read all of it."""
    lines = [line.split("%")[0].strip() for line in text.splitlines()]
    key = next((index for index, line in enumerate(lines) if line.startswith("K:")), None)
    if key is None:
        raise SongError(f'{name} has no key. An ABC score needs a line such as "K:Gm" before its notes.')
    music = [line for line in lines[key + 1 :] if line and not re.match(r"[A-Za-z]:", line)]
    # The model drops whatever follows the last bar line without saying so.
    if not music or not re.search(r"(\||\|\]|:\|)$", music[-1]):
        raise SongError(f"{name} must have notes after its K: line and end with a bar line (|).")
    return text.strip()


def generation_options(song: dict, lyrics: str, score: str = "") -> dict:
    """Check song.toml and turn it into the model's options, without a seed."""
    unknown = sorted(set(song) - set(FIELDS))
    if unknown:
        raise SongError(f"song.toml has unknown settings: {', '.join(unknown)}. Known: {', '.join(FIELDS)}.")
    for name, value in song.items():
        wrong_bool = isinstance(value, bool) and name != "score"
        if wrong_bool or not isinstance(value, FIELDS[name]):
            raise SongError(f"song.toml: {name} has the wrong type of value ({value!r}).")
    description = song.get("description", "").strip()
    if not description:
        raise SongError(
            "song.toml has no description. Say what a listener would hear: genre, voice, instruments, mood."
        )
    lyrics = lyrics.strip()
    length = len(description) + len(lyrics)
    if length > MAX_TEXT:
        raise SongError(f"Description and lyrics are {length} characters together; the model reads at most {MAX_TEXT}.")
    limits = {"duration": (1, MAX_SECONDS), "bpm": (20, 300), "beats_per_bar": (2, 12)}
    for name, (low, high) in limits.items():
        if name in song and not low <= song[name] <= high:
            raise SongError(f"song.toml: {name} must be from {low} to {high}, not {song[name]}.")
    if "language" in song and not re.fullmatch(r"[a-z]{2,3}", song["language"]):
        raise SongError('song.toml: language must be a code such as "en" or "fr".')
    options = {"caption": description, "lyrics": lyrics, "abc": bool(song.get("score", False))}
    if score:
        options["score"] = score
    if "key" in song:
        options["keyscale"] = plan_key(song["key"])
    if "beats_per_bar" in song:
        options["timesignature"] = str(song["beats_per_bar"])
    options.update({name: song[name] for name in ("duration", "bpm", "language") if name in song})
    return options


def is_seed(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value < 2**32


def choose_seeds(configured: list, seeds: list[int] | None, takes: int | None, draw) -> list[int]:
    """Command-line seeds win, then a number of random takes, then song.toml, then one random take."""
    chosen = seeds or ([draw() for _ in range(takes)] if takes else configured or [draw()])
    if not all(is_seed(seed) for seed in chosen):
        raise SongError("Seeds must be whole numbers from 0 to 4294967295.")
    return chosen


def take_number(filename: str) -> int | None:
    match = re.match(r"take-(\d+)-", filename)
    return int(match[1]) if match else None


def next_take(filenames) -> int:
    return max((number for name in filenames if (number := take_number(name))), default=0) + 1


def input_notes(options: dict) -> list[str]:
    """Things that are allowed but often surprise people."""
    notes = []
    sung = sung_lines(options["lyrics"])
    if not sung:
        notes.append("No sung lyrics: this will be an instrumental.")
    elif options.get("duration") and options["duration"] / len(sung) < 2:
        notes.append(f"{len(sung)} sung lines in {options['duration']:g} s is tight; lines may be rushed or dropped.")
    if options.get("score") and not options.get("duration"):
        notes.append("There is a score but no duration, so the song may end before the score does.")
    return notes


def was_cut_off(events: list[dict]) -> bool:
    """Whether the music hit its length limit instead of reaching its own ending."""
    endings = [event for event in events if event["event"] == "stage_end" and event.get("stage") == "music"]
    return bool(endings) and endings[-1].get("reason") == "length"


def ending_start(length: float, rewind: float, kept: float) -> float:
    """Where to start a new ending: never inside the part being kept, nor in the song's first half."""
    return max(kept, length / 2, length - rewind)


def ends_loud(audio, samples: int) -> bool:
    """Whether the last samples are still near the level of the whole song."""
    import numpy as np

    song, tail = (float(np.sqrt(np.mean(np.square(part)))) for part in (audio, audio[-samples:]))
    return tail > song * 10 ** (-QUIET_DROP_DB / 20)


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
        raise SongError(
            f"The model files need {left:.1f} GB more and {SPARE_GB} GB to spare, but only {free:.1f} GB of disk is free."
        )
    return round(left, 1)


# Files


def song_folder(library: Path, title: str) -> Path:
    folder = library / folder_name(title)
    if not (folder / "song.toml").is_file():
        raise SongError(f'No song at {folder}. Create it with: song.py new "{title}"')
    return folder


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError as error:
        raise SongError(f"{path.name} is not UTF-8 text. Save it again as UTF-8.") from error


def read_song(folder: Path) -> tuple[dict, dict]:
    """The settings as written, and the checked model options."""
    try:
        song = tomllib.loads(read_text(folder / "song.toml"))
    except tomllib.TOMLDecodeError as error:
        raise SongError(f"song.toml cannot be read: {error}") from error
    words = folder / "lyrics.txt"
    return song, generation_options(song, read_text(words) if words.is_file() else "", read_score(folder, song))


def read_score(folder: Path, song: dict) -> str:
    """The score song.toml names, or nothing when the model writes its own or none."""
    name = song.get("score")
    if not isinstance(name, str):
        return ""
    path = folder / name
    if not path.is_file():
        raise SongError(f"song.toml: there is no score {path}.")
    return checked_score(read_text(path), path.name)


def drive_of(path: Path) -> str | None:
    """The name of the external drive that a path is on, if it is on one."""
    return path.parts[2] if path.parts[:2] == ("/", "Volumes") and len(path.parts) > 2 else None


def check_attached(folder: Path):
    """The models may be behind a link to an external drive. Without it, stop: a download must not take their place."""
    place = folder.resolve()
    drive = drive_of(place)
    if drive and not Path("/Volumes", drive).is_dir():
        raise SongError(
            f'The model files are on the drive "{drive}", which is not attached. Attach it and run this again. '
            "Nothing was downloaded."
        )
    for link in (folder, *folder.parents):
        if link.is_symlink() and not link.exists():
            raise SongError(f"{link} is a link to {link.readlink()}, which is not there. Nothing was downloaded.")


def missing_files(folder: Path, model: Model) -> list[str]:
    check_attached(folder)
    paths = {name: folder / model.folder / name for name in model.files}
    return [name for name, path in paths.items() if not path.is_file() or not path.stat().st_size]


def check_folder(folder: Path):
    """Find out now, not after a long render, that nothing can be saved here."""
    nearest = next(path for path in (folder.absolute(), *folder.absolute().parents) if path.exists())
    if not nearest.is_dir():
        raise SongError(f"Cannot save in {folder}: {nearest} is a file, not a folder.")
    if not os.access(nearest, os.W_OK | os.X_OK):
        raise SongError(f"Cannot save in {folder}: no permission to write in {nearest}.")


def partial_files(folder: Path, needed: tuple[Model, ...]) -> list[Path]:
    """Halves of files, from a download that is running or was stopped. The next one cannot use them."""
    return [path for model in needed for path in (folder / model.folder / ".cache").rglob("*.incomplete")]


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
        raise SongError(f"There is no model folder {folder}. Create it to download into it, or leave out --models.")
    used = any(not path.name.startswith(".") for path in folder.iterdir())
    known = (folder / LOCK).exists() or any(len(missing_files(folder, model)) < len(model.files) for model in needed)
    if used and not known:
        raise SongError(f"{folder} holds other files and no model. Give --models an empty folder, or leave it out.")


def missing_gigabytes(folder: Path, needed: tuple[Model, ...]) -> float:
    """How much a run would download first: 0 when every model file is there."""
    if not any(missing_files(folder, model) for model in needed):
        return 0
    if folder not in (MODELS, TRANSCRIBER):
        check_custom_folder(folder, needed)
    check_folder(folder)
    nearest = next(path for path in (folder.absolute(), *folder.absolute().parents) if path.exists())
    total = sum(model.gigabytes for model in needed)
    present = gigabytes(folder / model.folder / name for model in needed for name in model.files)
    free = shutil.disk_usage(nearest).free / 1e9 + gigabytes(partial_files(folder, needed))
    return gigabytes_to_download(total, present, free)


def download_missing(folder: Path, needed: tuple[Model, ...]):
    """Fetch the model files that are not there yet. If it stops, the next run fetches only the rest."""
    left = missing_gigabytes(folder, needed)
    if not left:
        return
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / LOCK).open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise SongError(f"Another command is downloading to {folder}. Run this again when it is done.") from error
        for path in partial_files(folder, needed):
            path.unlink()
        say(f"Model files are missing. Downloading {left:g} GB from Hugging Face to {folder}, this once...")
        for model in needed:
            if names := missing_files(folder, model):
                download(folder / model.folder, model, names, lock)
    say("Model files are complete.")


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
                        say(f"  {done:.1f} of {model.gigabytes:g} GB of {model.repository}")
            except BaseException:
                process.kill()
                raise
        log.seek(0)
        reason = failure_reason(log.read())
    if process.returncode or missing_files(target, alone[0]):
        raise SongError(
            f"The download from huggingface.co/{model.repository} did not finish: {reason}. "
            "Once that is put right, run the same command again; it fetches only the files still missing."
        )


def read_takes(folder: Path) -> list[dict]:
    takes = []
    for path in folder.glob("take-*.json"):
        try:
            takes.append(json.loads(path.read_text(encoding="utf-8")))
        except ValueError as error:
            raise SongError(f"{path} is damaged. Move it out of the folder; its audio is not affected.") from error
    return sorted(takes, key=lambda take: take["take"])


# The model


def say(message: str):
    print(message, file=sys.stderr, flush=True)


class Studio:
    """The loaded models, kept for all the takes of one command."""

    def __init__(self, folder: Path, models: Path):
        # Everything comes from the local model folder; never fetch a file mid-song.
        os.environ["HF_HUB_OFFLINE"] = "1"
        # Do not pick up settings saved by an installed ACE Music app.
        os.environ["XDG_CONFIG_HOME"] = str(folder / ".work")
        from acemusic.backend import add_model_arguments, worker_commands
        from acemusic.pipeline import Pipeline

        self.folder = folder
        self.work = folder / ".work"
        self.work.mkdir(exist_ok=True)
        parser = argparse.ArgumentParser()
        add_model_arguments(parser)
        arguments = parser.parse_args(["--models", str(models), "--backend", "mlx", "--lm-backend", "mlx"])
        say("Loading the models...")
        self.pipeline = Pipeline(worker_commands(arguments), self.work / "logs", quiet=True)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.pipeline.close()

    def new_session(self, options: dict):
        from acemusic.options import validate_options

        return self._session_class()(self.work, validate_options({**options, "fixed_window": True}))

    def retake_session(self, session_id: str, seed: int, seconds: float):
        try:
            return self._session_class().restore(self.work, session_id).fork(self.work, seed, seconds)
        except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
            raise SongError(f"The take's working files are missing or damaged: {error}. Render a new take.") from error

    def _ends_well(self, session) -> bool:
        from acemusic.audio_output import committed_pcm
        from acemusic.timeline import SAMPLE_RATE

        return not was_cut_off(session.events) and not ends_loud(committed_pcm(session.pcm), SAMPLE_RATE // 10)

    def _find_ending(self, session, kept: float):
        """Write the last seconds again until the music dies away by itself.

        Returns the session to keep and where its new ending starts, or the same session and None.
        """
        from acemusic.timeline import SAMPLE_RATE

        if self._ends_well(session):
            return session, None
        length = session.timeline.committed / SAMPLE_RATE
        for attempt, rewind in enumerate(ENDING_REWINDS, 1):
            start = ending_start(length, rewind, kept)
            say(f"  The song stops abruptly; writing a new ending from {start:.0f} s (try {attempt})")
            other = session.fork(self.work, (session.options["seed"] + attempt) % 2**32, start)
            # Only the limit moves. The plan keeps the length asked for, so the song still aims for it.
            other.options.update(duration=None, max_duration=min(length + OVERRUN_SECONDS, MAX_SECONDS))
            other.save()
            try:
                self._run(other)
            except SongError as error:
                say(f"  {error}")
                continue
            if self._ends_well(other):
                shutil.rmtree(self.work / session.id)
                return other, round(start, 2)
            shutil.rmtree(self.work / other.id)
        return session, None

    def _run(self, session):
        self._generate(session)
        if session.status != "complete":
            errors = [event["message"] for event in session.events if event["event"] == "error"]
            reason = errors[-1] if errors else session.status
            raise SongError(f"The take did not finish: {reason}. Logs: {self.work / 'logs'}")

    def _generate(self, session):
        """Run the models. Ctrl-C or TERM cancels the song; otherwise the pipeline would wait for its end."""
        interrupted = False

        def cancel(*_):
            nonlocal interrupted
            interrupted = True
            # The cancel takes locks this thread may hold.
            Thread(target=session.request_cancel, daemon=True).start()

        previous = {stop: signal.signal(stop, cancel) for stop in (signal.SIGINT, signal.SIGTERM)}
        try:
            self.pipeline.run(session)
        finally:
            for stop, handler in previous.items():
                signal.signal(stop, handler)
        if interrupted:
            raise KeyboardInterrupt

    @staticmethod
    def _session_class():
        from acemusic.session import Session

        class ReportingSession(Session):
            """Prints the plan and the audio made so far as the song is generated."""

            reported = 0.0

            def emit(self, event, **fields):
                super().emit(event, **fields)
                if event == "metadata":
                    plan = fields["metadata"]
                    names = ("bpm", "keyscale", "timesignature", "duration", "language")
                    say("  Plan: " + ", ".join(f"{name} {plan[name]}" for name in names if plan.get(name)))
                elif event == "audio" and not fields.get("retained"):
                    seconds = fields["end"] / fields["sample_rate"]
                    if seconds - self.reported >= 15:
                        self.reported = seconds
                        say(f"  {seconds:.0f} s of audio")

            def new_branch(self, root, options):
                return type(self)(root, options)

        return ReportingSession

    def record(self, session, song: dict, audio_format: str, origin: dict | None = None) -> dict:
        """Generate one take, then save its audio, score and settings."""
        from acemusic.audio_output import committed_pcm, write_audio
        from acemusic.timeline import SAMPLE_RATE

        started = time.monotonic()
        self._run(session)
        seed = session.options["seed"]
        session, new_ending = self._find_ending(session, origin["at"] if origin else 0)
        ending = "rewritten" if new_ending is not None else "natural" if self._ends_well(session) else "abrupt"
        if ending == "abrupt":
            say("  No try ended well, so the take keeps its abrupt ending")
        number = next_take(path.name for path in self.folder.iterdir())
        name = f"take-{number:02d}-seed{seed}"
        path = self.folder / f"{name}.{audio_format}"
        try:
            audio = committed_pcm(session.pcm)
            write_audio(audio, path, audio_format)
        except (OSError, RuntimeError, ValueError) as error:
            path.unlink(missing_ok=True)
            raise SongError(f"The song was made but not saved: {error}. The raw audio is {session.pcm}") from error
        score = session.state.get("abc")
        if score:
            (self.folder / f"{name}.abc").write_text(score, encoding="utf-8")
        take = {
            "take": number,
            "seed": seed,
            "seconds": round(len(audio) / SAMPLE_RATE, 2),
            "ending": ending,
            "ending_from": new_ending,
            "render_seconds": round(time.monotonic() - started, 1),
            "file": path.name,
            "score_file": f"{name}.abc" if score else None,
            "made": datetime.now().astimezone().isoformat(timespec="seconds"),
            "retake_of": origin,
            "song": song,
            "lyrics": session.options["lyrics"],
            "plan": session.state.get("metadata", {}),
            "session": session.id,
        }
        # A half-written record would hide the take, so it appears only when complete.
        partial = self.folder / f".{name}.json"
        partial.write_text(json.dumps(take, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        partial.replace(self.folder / f"{name}.json")
        say(f"  Saved {path} ({take['seconds']:g} s, made in {take['render_seconds']:g} s)")
        return take


# Commands


def new(args):
    folder = args.library / folder_name(args.title)
    if (folder / "song.toml").exists():
        raise SongError(f"{folder} already has a song. Edit its song.toml, or choose another title.")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "song.toml").write_text(TEMPLATE, encoding="utf-8")
    if not (folder / "lyrics.txt").exists():
        (folder / "lyrics.txt").write_text("", encoding="utf-8")
    say(f'Created {folder}. Fill in song.toml and lyrics.txt, then: song.py check "{args.title}"')
    return {"folder": str(folder)}


def check(args):
    folder = song_folder(args.library, args.title)
    song, options = read_song(folder)
    choose_seeds(song.get("seeds", []), None, None, lambda: 0)
    notes = input_notes(options)
    left = missing_gigabytes(args.models, (ACE,))
    say("Inputs are valid.")
    if left:
        say(f"The first run will download {left:g} GB of model files to {args.models}.")
    else:
        say("Models found.")
    for note in notes:
        say(f"Note: {note}")
    return {"folder": str(folder), "options": options, "notes": notes, "download_gb": left}


def render(args):
    folder = song_folder(args.library, args.title)
    song, options = read_song(folder)
    seeds = choose_seeds(song.get("seeds", []), args.seeds, args.takes, lambda: secrets.randbits(32))
    for note in input_notes(options):
        say(f"Note: {note}")
    download_missing(args.models, (ACE,))
    takes = []
    with Studio(folder, args.models) as studio:
        for index, seed in enumerate(seeds, 1):
            say(f"Take {index} of {len(seeds)}, seed {seed}")
            takes.append(studio.record(studio.new_session({**options, "seed": seed}), song, args.format))
    return {"folder": str(folder), "takes": takes}


def retake(args):
    folder = song_folder(args.library, args.title)
    source = next((take for take in read_takes(folder) if take["take"] == args.take), None)
    if source is None:
        raise SongError(f'There is no take {args.take}. See them with: song.py list "{args.title}"')
    if not 0 < args.at < source["seconds"]:
        raise SongError(f"--at must be inside the take, which is {source['seconds']:g} s long.")
    if not (folder / ".work" / source["session"] / "state.npz").is_file():
        raise SongError(
            f"The working files of take {args.take} are gone, so it cannot be continued. Render a new take."
        )
    seeds = choose_seeds([], args.seeds, args.takes, lambda: secrets.randbits(32))
    origin = {"take": args.take, "at": args.at}
    download_missing(args.models, (ACE,))
    takes = []
    with Studio(folder, args.models) as studio:
        for index, seed in enumerate(seeds, 1):
            say(f"Retake {index} of {len(seeds)}, seed {seed}, keeping {args.at:g} s of take {args.take}")
            session = studio.retake_session(source["session"], seed, args.at)
            takes.append(studio.record(session, source["song"], args.format, origin))
    return {"folder": str(folder), "takes": takes}


def cover(args):
    folder = song_folder(args.library, args.title)
    if not args.recording.is_file():
        raise SongError(f"There is no recording {args.recording}.")
    path = folder / f"{folder_name(args.recording.stem)}.abc"
    if path.exists():
        raise SongError(f"{path} already exists. Use it, or move it away to transcribe the recording again.")
    download_missing(args.models, SHEETSAGE)
    say("Writing down the melody and chords...")
    result = transcription(args.models, args.recording)
    path.write_text(result["abc"].rstrip() + "\n", encoding="utf-8")
    for warning in result["warnings"]:
        say(f"Note: {warning}")
    say(f"Saved {path}. Look it over, then put these lines in song.toml:")
    say(f"  score = {json.dumps(path.name, ensure_ascii=False)}\n  duration = {result['seconds']:g}")
    return {"score_file": str(path), "seconds": result["seconds"], "warnings": result["warnings"]}


def transcription(models: Path, recording: Path) -> dict:
    script = Path(__file__).with_name("transcribe.py")
    command = ["uv", "run", "--locked", "--script", script, models.absolute(), recording.absolute()]
    done = subprocess.run(command, capture_output=True, text=True, check=False)
    if done.returncode:
        raise SongError(f"The recording could not be transcribed: {failure_reason(done.stderr)}.")
    return json.loads(done.stdout)


def list_takes(args):
    folder = song_folder(args.library, args.title)
    takes = read_takes(folder)
    for take in takes:
        origin = take["retake_of"]
        note = f"  (take {origin['take']} up to {origin['at']:g} s)" if origin else ""
        say(f"{take['take']:3}  seed {take['seed']:<10}  {take['seconds']:6.1f} s  {take['file']}{note}")
    if not takes:
        say(f'No takes yet. Make one with: song.py render "{args.title}"')
    return {"folder": str(folder), "takes": takes}


def positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return value


def parse(argv=None):
    parser = argparse.ArgumentParser(
        prog="song.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("title", help="the song's title, which names its folder")
    shared.add_argument("--library", type=Path, default=LIBRARY, help=f"folder of songs (default: {LIBRARY})")
    shared.add_argument("--json", action="store_true", help="print the result as JSON on standard output")
    model = argparse.ArgumentParser(add_help=False)
    model.add_argument(
        "--models", type=Path, default=MODELS, help=f"model folder; missing files are downloaded (default: {MODELS})"
    )
    making = argparse.ArgumentParser(add_help=False)
    count = making.add_mutually_exclusive_group()
    count.add_argument("--takes", type=positive, help="make this many takes with random seeds")
    count.add_argument("--seeds", type=int, nargs="+", help="make one take for each of these seeds")
    making.add_argument("--format", choices=FORMATS, default="flac")
    commands = parser.add_subparsers(required=True, metavar="COMMAND")

    def add(name, action, help_text, *parents):
        command = commands.add_parser(name, help=help_text, description=help_text, parents=[shared, *parents])
        command.set_defaults(action=action)
        return command

    add("new", new, "[Mutates] Create a song folder with its input files")
    add("check", check, "Check the models and a song's inputs; makes nothing", model)
    add("render", render, "[Mutates] Make takes of a song; never overwrites one", model, making)
    again = add("retake", retake, "[Mutates] Keep the start of a take and write the rest again", model, making)
    again.add_argument("take", type=positive, help="number of the take to continue from")
    again.add_argument("--at", type=float, required=True, help="seconds to keep")
    covering = add("cover", cover, "[Mutates] Write the melody and chords of a recording to a score")
    covering.add_argument("recording", type=Path, help="audio file to take the melody and chords from")
    covering.add_argument(
        "--models", type=Path, default=TRANSCRIBER, help=f"SheetSage2 folder, 2.8 GB (default: {TRANSCRIBER})"
    )
    add("list", list_takes, "Show a song's takes")
    return parser.parse_args(argv)


def main():
    args = parse()
    # A shell starts background jobs with Ctrl-C ignored, and a timeout sends TERM. Both must stop cleanly.
    for stop in (signal.SIGINT, signal.SIGTERM):
        signal.signal(stop, signal.default_int_handler)
    try:
        result = args.action(args)
    except SongError as error:
        say(f"Error: {error}")
        return 1
    except KeyboardInterrupt:
        say("Stopped. Finished takes are saved.")
        return 130
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
