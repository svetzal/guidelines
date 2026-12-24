#!/usr/bin/env -S uv run --locked --script
# /// script
# requires-python = ">=3.13,<3.14"
# dependencies = ["mlx-audio[v2a]==0.6.13", "numpy>=2.3,<3", "scipy>=1.16,<2", "torch>=2.9,<3"]
# ///
"""Make sound effects on this Mac, from a description or for a video.

  sound.py make --text "A wooden door creaks open, then slams shut" --seconds 6
  sound.py make --text "Steady rain on a tin roof" --seconds 20 --loop
  sound.py make --text "Soft two-note chime" --seconds 1 --trim --count 8 --name chime
  sound.py make --video clip.mp4 --text "footsteps on gravel"      a copy of the video with its sound
  sound.py check --video clip.mp4                                  test the inputs; makes nothing
  sound.py look door-01-seed7.wav                                  when there is sound, and a picture of it

Sounds are numbered and never overwritten. The settings that made each one, and how well it matches
the text, are saved beside it as JSON. The first sound from text downloads 6.6 GB of models, and the
first one for a video 7.1 GB, or 7.9 GB if it comes first. After that, nothing here uses the network.
"""

import argparse
import fcntl
import hashlib
import json
import math
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import wave
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import NamedTuple

LIBRARY = Path.home() / "Music" / "Sound Effects"
PREVIEWS = Path(tempfile.gettempdir()) / "make-sound-effects"
MODELS = Path.home() / ".local" / "share" / "make-sound-effects" / "models"
SHORTEST, LONGEST = 0.3, 380  # seconds that the text model can fill
SHORTEST_VIDEO = 1  # seconds
SHORTEST_LOOP = 2  # seconds
LOOP_LEAD, LOOP_TAIL = 1.5, 2.5  # seconds at the ends that are thrown away: the model fades its sounds in and out
LOOP_BLEND = 2  # seconds, at most, in which the end of a loop runs over into its start
STEPS = 8  # of the text model, as published; 50 made it worse
STEERED = 2.0  # guidance with --avoid; without guidance, the text model does not read what to avoid
WORDS = 170  # about as much as the text model reads
VIDEO_WORDS = 50  # about as much as the video model reads
VIDEO_STEPS, VIDEO_GUIDANCE = 50, 4.5  # as published
DRAFT = {"steps": 30, "solver": "ab2", "cfg_until": 0.8}
VIDEO_AVOID = "noisy, harsh"  # as published
VIDEO_RATE = 25  # pictures a second that the video model looks at
IN_MP4 = {"h264", "hevc", "av1", "vp9", "mpeg4"}  # kinds of picture that an MP4 file can hold
FRAME_SIDE = 512  # pixels of the shortest side that the video model looks at
PEAK = -1.0  # dB; how loud the loudest moment is made
SILENT = -40  # dB; a peak below this is no sound to make louder
QUIET = -50  # dB below the peak; what counts as silence at the ends
MATCH_RATE, MATCH_WINDOW, MATCH_WINDOWS = 48_000, 10, 6  # what the matching model hears at once, and how many of those
DOUBTFUL = 0.15  # a match below this is worth a note: in tests, 19 of 20 sounds for another text got less than 0.12
EFFECT = "TrackType: SFX, "  # a tag of the training data; with it, short texts more often gave the right sound
TAG = re.compile(r"\b[A-Z][a-z]+Type: *\w+,? *")
SPARE_GB = 3  # disk space to leave free after a download
PROGRESS_SECONDS = 30
RETRY_SECONDS = (2, 10, 30, 60, 120, 120)  # waits between tries that bring nothing, before giving up
LOCK = ".make-sound-effects.lock"  # its own name: it also shows that this script filled a folder
PART = ".part"
STOPS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)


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


TEXT = Pack(
    "stable-audio-3-medium",
    remotes(
        "mlx-community/stable-audio-3-medium",
        "834efd1f09288051f1b58e05de705ca298863da8",
        ("LICENSE.md", 11_852, "d6f6b1a4dce5c852bd6d7d9482d002baf0ccdb71e662250b73be9eec8764ee8d"),
        ("LICENSE_GEMMA.md", 10_541, "e77acc0d3163bb7534675045c584b4d04b387b529239fc4b3647da0a01ba4745"),
        ("NOTICE", 1_236, "f535c589becbea6a16c26629d10ebbf272318d3f08865f9981bd41060c951115"),
        ("config.json", 5_680, "8bcbf40398dbeb62839d9227c4ccd19570a4a0e6ad8e45dd1fe922eb58ced212"),
        ("model.safetensors", 4_611_480_840, "b35fe787ed9864097e334205c87f80f2f49a54708bd26741a0decd4ff1113a72"),
        ("model_config.json", 5_680, "8bcbf40398dbeb62839d9227c4ccd19570a4a0e6ad8e45dd1fe922eb58ced212"),
        ("t5gemma-b-b-ul2/config.json", 2_540, "575334409716886ac2952f5a275ed92868deef8a0ea560258d9970a431c6fb3a"),
        (
            "t5gemma-b-b-ul2/generation_config.json",
            156,
            "1068b94599a94ceea097dd3936819f108c2e70806d7c6cc5ec425610af347625",
        ),
        (
            "t5gemma-b-b-ul2/model.safetensors",
            1_183_022_944,
            "9b05ea5a4f211d023832f706fb2c0e83e4fc721b6da35ab69ceb0b55eb7800d3",
        ),
        (
            "t5gemma-b-b-ul2/special_tokens_map.json",
            636,
            "baec30ea10906f16adb8c18af7a34023002c1746542612b8b41c9f09e1351351",
        ),
        (
            "t5gemma-b-b-ul2/tokenizer.json",
            34_362_429,
            "7794135caa3ea73918949c902a781cc61dab674a4b59c17d85931c77c1114cbd",
        ),
        (
            "t5gemma-b-b-ul2/tokenizer.model",
            4_241_003,
            "61a7b147390c64585d6c3543dd6fc636906c9af3865a5548f27f31aee1d4c8e2",
        ),
        (
            "t5gemma-b-b-ul2/tokenizer_config.json",
            46_437,
            "9546baec0dfefec0e29873edea9488ecde153f846e18c06ea48cb44587bf408f",
        ),
    ),
)
VIDEO = Pack(
    "hunyuanvideo-foley-xxl-8bit",
    remotes(
        "mlx-community/HunyuanVideo-Foley-XXL-mlx-8bit",
        "ff71c52f427ea04c84941688e365718bdb6c3fc3",
        ("LICENSE", 15_544, "7334afd50a0fbca64182b5dadd33db5a09dc6c1756034aefba08a23c703c2a5c"),
        ("NOTICE", 2_533, "974052d83067e4c50314286e7fc7af68dd60edd9adf12cf0592f6f7d8e501901"),
        ("NOTICE-MLX-PORT", 1_414, "8e56fdd7405d340ac2b42ae4e950c9110acd6d748a3f5bdf0a27dc4bc670b913"),
        ("clap_text.safetensors", 496_242_216, "f17f94c41bc7c8dbc771fb3ad6d89a035bc44c6b042e9a211a57299d3c23ae2b"),
        ("clap_tokenizer/merges.txt", 456_318, "1ce1664773c50f3e0cc8842619a93edc4624525b728b188a9e0be33b7726adc5"),
        (
            "clap_tokenizer/special_tokens_map.json",
            280,
            "06e405a36dfe4b9604f484f6a1e619af1a7f7d09e34a8555eb0b77b66318067f",
        ),
        (
            "clap_tokenizer/tokenizer.json",
            2_108_774,
            "dc239041d98de27ffc3975473a1a23e3db4c937b23c138c38bbc66588bd247e5",
        ),
        (
            "clap_tokenizer/tokenizer_config.json",
            1_362,
            "e2eb445cfdbf4711de620cbdf10478b0423950799e85652d9f28da47066ab86d",
        ),
        ("clap_tokenizer/vocab.json", 798_293, "ed19656ea1707df69134c4af35c8ceda2cc9860bf2c3495026153a133670ab5e"),
        ("config.json", 454, "0c267a2ab4afb66892a1f97d8515185c993043ce8dc833b631afaa009bb663b0"),
        ("dac_decoder.safetensors", 301_935_007, "12dcf2ed3a84ca708f00436ec6f463a5cf2c66518a407b5d0a83387093c1407d"),
        ("model-00000.safetensors", 1_074_530_725, "fe459af2d660ae03f8eff57e197f84e55a2b0c8013d84bae456966323c0ed404"),
        ("model-00001.safetensors", 1_074_272_053, "a27b9dfdbb0449656f4b7519647e746b3dabc764760d3d933ba60b126ba4ff05"),
        ("model-00002.safetensors", 1_082_327_143, "369c0d625b27c89d19b36b29abcc43bac023fd20dbcfe7263fd5cd67f385a99a"),
        ("model-00003.safetensors", 1_083_321_618, "447815e9c0de9022065713438b8bd2ad8f0cc894e4a77fa16fe5f124c0ae3506"),
        ("model-00004.safetensors", 1_083_321_618, "2ba50947b6edd6c0dd901025b10a66e5efe57f04ebe25b5f2d36b33436705c07"),
        ("model-00005.safetensors", 66_185_149, "997798ff6e3030a950738f860ad804c637d2eea98d98d126ebd744e217272144"),
        ("model.safetensors.index.json", 139_571, "78eae2288d72a781eb27702caf5a788dfe58a20dfcda3e1f4aefe8e7778ac33f"),
        ("siglip2_vision.safetensors", 374_102_521, "56964e1f8d95d6ae2d44ea5d60ddf8f408514541553577505bff5ea2542a3dc3"),
        (
            "synchformer_visual.safetensors",
            487_422_762,
            "b2181ca75a4dd6e59087273e0749593e76e88193cb9d362b6f6174401c3aa1c2",
        ),
    ),
)
MATCH = Pack(
    "clap-general",
    remotes(
        "laion/larger_clap_general",
        "ada0c23a36c4e8582805bb38fec3905903f18b41",
        ("config.json", 643, "6268f76a067e3104bf9001e97d7dcc0fcfb16f3086cfb478ee72d95900d7fc1d"),
        ("merges.txt", 456_318, "1ce1664773c50f3e0cc8842619a93edc4624525b728b188a9e0be33b7726adc5"),
        ("preprocessor_config.json", 541, "9739f58296aa6f9ac18008fd0150fb2649bc554985fbde86d0a4041c882ac753"),
        ("pytorch_model.bin", 776_444_665, "314eb00cce6ad68d25237b8446b659ccdb136ed4672c1bca470f142f72455026"),
        ("special_tokens_map.json", 280, "06e405a36dfe4b9604f484f6a1e619af1a7f7d09e34a8555eb0b77b66318067f"),
        ("tokenizer.json", 2_108_774, "dc239041d98de27ffc3975473a1a23e3db4c937b23c138c38bbc66588bd247e5"),
        ("tokenizer_config.json", 1_362, "e2eb445cfdbf4711de620cbdf10478b0423950799e85652d9f28da47066ab86d"),
        ("vocab.json", 798_293, "ed19656ea1707df69134c4af35c8ceda2cc9860bf2c3495026153a133670ab5e"),
    ),
)
PACKS = (TEXT, VIDEO, MATCH)


class SoundError(Exception):
    """A problem the user can fix; the message says how."""


# Decisions over plain data


def file_stem(text: str) -> str:
    """A short, plain file name from a title or the description."""
    words = re.findall(r"[^\W_]+", TAG.sub("", text).lower())
    return "-".join(words[:6])[:60] or "sound"


def next_number(stem: str, filenames) -> int:
    # The disk ignores case, so a renamed "Door-01" also counts for "door".
    pattern = re.compile(re.escape(stem) + r"-(\d+)-seed\d+\.", re.IGNORECASE)
    return max((int(match[1]) for name in filenames if (match := pattern.match(name))), default=0) + 1


def with_tag(text: str) -> str:
    """The text as the model gets it: marked as a sound effect, unless it says itself what it is."""
    return text if TAG.search(text) else EFFECT + text


def choose_seeds(seeds: list[int] | None, count: int, draw) -> list[int]:
    chosen = seeds or [draw() for _ in range(count)]
    if not all(0 <= seed < 2**32 for seed in chosen):
        raise SoundError("Seeds must be whole numbers from 0 to 4294967295.")
    return chosen


def text_settings(args) -> dict:
    """What the text model is asked for; refuse what it cannot do."""
    if not args.text:
        raise SoundError("Describe the sound with --text, or give a video with --video.")
    if args.start or args.draft:
        raise SoundError("--start and --draft are only for a sound for a --video.")
    if args.seconds is None:
        raise SoundError("Say how long the sound is with --seconds. Most effects take 1 to 5, a background 15 or more.")
    room = LOOP_LEAD + LOOP_TAIL + LOOP_BLEND if args.loop else 0
    shortest = SHORTEST_LOOP if args.loop else SHORTEST
    if not shortest <= args.seconds <= LONGEST - room:
        raise SoundError(f"--seconds must be from {shortest:g} to {LONGEST - room:g}{' for a loop' * args.loop}.")
    if args.loop and args.trim:
        raise SoundError("--loop and --trim do not go together: a loop has no silence at its ends.")
    guidance = args.guidance or (STEERED if args.avoid else 1.0)
    if args.avoid and guidance == 1:
        raise SoundError("--avoid does nothing with --guidance 1. Leave out --guidance, or give 2.")
    return {
        "seconds": args.seconds,
        "steps": args.steps or STEPS,
        "guidance": guidance,
        "avoid": args.avoid,
        "loop": args.loop,
        "trim": args.trim,
    }


def video_settings(args, length: float) -> dict:
    """What the video model is asked for; refuse what it cannot do."""
    if args.loop or args.trim:
        raise SoundError(
            "--loop and --trim are only for a sound from text: the sound for a video must keep its length."
        )
    guidance = args.guidance or VIDEO_GUIDANCE
    if args.avoid and guidance == 1:
        raise SoundError("--avoid does nothing with --guidance 1. Leave out --guidance.")
    if length - args.start < SHORTEST_VIDEO:
        raise SoundError(
            f"The video is {length:.1f} s long. From --start on, it must have at least {SHORTEST_VIDEO} s."
        )
    seconds = length - args.start if args.seconds is None else args.seconds
    if not SHORTEST_VIDEO <= seconds <= length - args.start + 0.05:
        raise SoundError(f"--seconds must be from {SHORTEST_VIDEO} to {length - args.start:.1f}, what the video has.")
    if seconds > LONGEST:
        raise SoundError(f"That is {seconds:.0f} s of video. Do it in parts of up to {LONGEST}: --start and --seconds.")
    settings = {"steps": VIDEO_STEPS, "solver": "euler", "cfg_until": 1.0} | (DRAFT if args.draft else {})
    return {
        "start": args.start,
        "seconds": round(min(seconds, length - args.start), 3),
        **settings,
        **({"steps": args.steps} if args.steps else {}),
        "guidance": guidance,
        "avoid": VIDEO_AVOID if args.avoid is None else args.avoid,
    }


def notes_on_text(text: str, most: int = WORDS) -> list[str]:
    notes = []
    if (count := len(text.split())) > most:
        notes.append(f"The text has {count} words. The model reads about the first {most}.")
    if any(ord(letter) > 0x24F and letter.isalpha() for letter in text):
        notes.append("The model was trained on English descriptions. Translate the text for a better result.")
    return notes


def picture_length(stream: dict, whole: dict) -> float:
    """When the picture of a video ends, in seconds from the start of the file, from what ffprobe says of both."""
    start = float(stream.get("start_time") or 0) - float(whole.get("start_time") or 0)
    if stream.get("duration"):
        return start + float(stream["duration"])
    if tag := stream.get("tags", {}).get("DURATION"):  # MKV and WebM: hours:minutes:seconds, from the start of the file
        hours, minutes, seconds = tag.split(":")
        return int(hours) * 3600 + int(minutes) * 60 + float(seconds)
    return float(whole.get("duration") or 0)


def video_ending(suffix: str, codec: str) -> str:
    """The kind of file for a copy of a video: like the original if that can hold its picture and AAC sound."""
    if suffix.lower() == ".mov":
        return "mov"
    return "mp4" if codec in IN_MP4 else "mkv"


def decibels(value: float) -> float:
    return 20 * math.log10(max(value, 1e-6))


def make_loop(audio, count: int, blend: int):
    """The first samples of a longer sound, with what comes after them blended into the start, so that it can repeat."""
    import numpy as np

    turn = np.linspace(0, np.pi / 2, blend, dtype=np.float32)[:, None]
    loop = audio[:count].copy()
    loop[:blend] = audio[:blend] * np.sin(turn) + audio[count : count + blend] * np.cos(turn)
    return loop


def without_silence(audio, rate: int):
    """The sound without the silence at its ends, but with a moment to start and to die away."""
    import numpy as np

    loud = np.abs(audio).max(axis=1)
    heard = np.nonzero(loud > loud.max() * 10 ** (QUIET / 20))[0]
    if not len(heard):
        return audio
    return audio[max(0, heard[0] - rate // 200) : heard[-1] + rate // 20]


def soften_ends(audio, rate: int):
    """A very short fade at each end, so that a cut does not click."""
    import numpy as np

    audio = audio.copy()
    rise, fall = min(rate // 500, len(audio) // 10), min(rate // 20, len(audio) // 10)
    audio[:rise] *= np.linspace(0, 1, rise, dtype=np.float32)[:, None]
    audio[len(audio) - fall :] *= np.linspace(1, 0, fall, dtype=np.float32)[:, None]
    return audio


def finish(audio, rate: int, seconds: float, loop: bool, trim: bool) -> tuple:
    """Cut, loop and level what a model made. Gives the sound and how loud it was before."""
    count = round(seconds * rate)
    if loop:
        audio = make_loop(audio[round(LOOP_LEAD * rate) :], count, loop_blend(seconds, rate))
    else:
        audio = soften_ends(without_silence(audio[:count], rate) if trim else audio[:count], rate)
    peak = decibels(float(abs(audio).max()))
    return (audio * 10 ** ((PEAK - peak) / 20) if peak > SILENT else audio), peak


def in_place(audio, rate: int, start: float, length: float):
    """The sound with silence before and after it, to go with the whole of a video."""
    import numpy as np

    whole = np.zeros((round(length * rate), audio.shape[1]), np.float32)
    first = round(start * rate)
    part = audio[: len(whole) - first]
    whole[first : first + len(part)] = part
    return whole


def loop_blend(seconds: float, rate: int) -> int:
    return round(min(LOOP_BLEND, seconds / 4) * rate)


def seconds_to_make(settings: dict) -> float:
    """How long a sound to ask the text model for. It thinks in whole seconds, so ask for those and cut."""
    extra = LOOP_LEAD + LOOP_BLEND + LOOP_TAIL if settings["loop"] else 0
    return min(LONGEST, math.ceil(settings["seconds"] + extra))


def sounding(audio, rate: int, floor: float = -40) -> list[tuple[float, float]]:
    """From when to when there is sound: louder than this many dB below the peak, with pauses of 0.15 s or more."""
    import numpy as np

    step = rate // 50
    loud = np.abs(audio).max(axis=1)
    if not len(loud) or not loud.max():
        return []
    frames = [loud[at : at + step].max() for at in range(0, len(loud), step)]
    spans: list[list[int]] = []
    for at, level in enumerate(frames):
        if level <= loud.max() * 10 ** (floor / 20):
            continue
        if spans and at - spans[-1][1] <= 7:
            spans[-1][1] = at + 1
        else:
            spans.append([at, at + 1])
    return [(first * step / rate, min(last * step, len(loud)) / rate) for first, last in spans]


def windows(length: int, size: int, most: int) -> list[int]:
    """Where to start pieces of this size, evenly over the whole length."""
    count = min(most, math.ceil(length / size))
    return [round(at * (length - size) / (count - 1)) for at in range(count)] if count > 1 else [0]


def notes_on_sound(peak: float, clipped: float, match: float | None, spans: list) -> list[str]:
    notes = []
    if not spans or peak <= SILENT:
        return ["It is almost silent. Try another seed or another text."]
    if clipped > 0.001:
        notes.append("Its loudest moments are cut off, which can sound harsh. Try another seed, or less --guidance.")
    if match is not None and match < DOUBTFUL:
        notes.append(f"It may not hold what the text says (match {match:.2f}). Listen, or try other seeds.")
    return notes


def bytes_to_download(files, whole: dict[str, int], parts: dict[str, int]) -> int:
    """What is left, given the size of each file and of each unfinished part that is there."""
    lacking = [file for file in files if whole.get(file.name) != file.size]
    return sum(file.size - (part if (part := parts.get(file.name, 0)) <= file.size else 0) for file in lacking)


def holds_another_model(files, whole: dict[str, int]) -> bool:
    """Whether a folder has files of these names that a download would destroy."""
    return any(whole.get(file.name, file.size) != file.size for file in files)


def check_room(needed: int, free: int):
    if needed and needed / 1e9 + SPARE_GB > free / 1e9:
        raise SoundError(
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
        raise SoundError(f"Cannot save in {folder}: {nearest} is a file, not a folder.")
    if not os.access(nearest, os.W_OK | os.X_OK):
        raise SoundError(f"Cannot save in {folder}: no permission to write in {nearest}.")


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
        raise SoundError(
            f'The model files are on the drive "{drive}", which is not attached. Attach it and run this again. '
            "Nothing was downloaded."
        )
    for link in (folder, *folder.parents):
        if link.is_symlink() and not link.exists():
            raise SoundError(f"{link} is a link to {link.readlink()}, which is not there. Nothing was downloaded.")


def missing(folder: Path, files) -> list[Remote]:
    check_attached(folder)
    sizes = sizes_in(folder, files)
    return [file for file in files if sizes.get(file.name) != file.size]


def folder_of(pack: Pack, models: Path) -> Path:
    return models / pack.folder


def download_left(models: Path, packs) -> int:
    """How many bytes a run would download first: 0 when everything is there."""
    left = 0
    for pack in packs:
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
        raise SoundError(f"There is no model folder {models}. Create it to download into it, or omit --models.")
    if (models / LOCK).exists():
        return
    others = [path for path in models.iterdir() if not path.name.startswith(".")]
    folders = [models / pack.folder for pack in PACKS]
    known = any(folder in others for folder in folders)
    if (others and not known) or any(
        holds_another_model(pack.files, sizes_in(models / pack.folder, pack.files)) for pack in PACKS
    ):
        raise SoundError(
            f"{models} holds other files, not these models. Give --models an empty folder, or leave it out."
        )


def download_missing(models: Path, packs):
    """Fetch what is not there yet. A stopped download carries on where it was."""
    left = download_left(models, packs)
    if not any(missing(folder_of(pack, models), pack.files) for pack in packs):
        return
    models.mkdir(parents=True, exist_ok=True)
    with (models / LOCK).open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise SoundError(f"Another command is downloading to {models}. Try again when it is done.") from error
        say(f"Downloading {max(left / 1e9, 0.1):.1f} GB to {models}, this once...")
        for pack in packs:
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
            raise SoundError(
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
        raise SoundError(f"{file.name} arrived damaged and was removed. Run the same command again to fetch it again.")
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


def run_tool(*command) -> subprocess.CompletedProcess:
    try:
        return subprocess.run([*map(str, command)], stdin=subprocess.DEVNULL, capture_output=True, check=False)
    except FileNotFoundError as error:
        raise SoundError(f"{command[0]} is missing. Install it with: brew install ffmpeg") from error


def last_line(output: bytes) -> str:
    return (output.decode(errors="replace").strip().splitlines() or ["no reason given"])[-1].rstrip(".")


def look_at_video(path: Path) -> dict:
    """How long the picture of a video is, and of which kind."""
    if not path.is_file():
        raise SoundError(f"There is no file at {path}.")
    show = "stream=codec_name,start_time,duration:stream_tags=DURATION:stream_disposition=attached_pic"
    show += ":format=start_time,duration"
    command = ("ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", show, "-of", "json")
    done = run_tool(*command, f"file:{path.absolute()}")
    try:
        found = json.loads(done.stdout or "{}")
    except ValueError:
        found = {}
    stream = (found.get("streams") or [{}])[0]
    length = picture_length(stream, found.get("format", {}))
    if done.returncode or length <= 0 or stream.get("disposition", {}).get("attached_pic"):
        raise SoundError(f"Cannot find a moving picture in {path}. It may be damaged, or not a video.")
    return {"length": length, "ending": video_ending(path.suffix, stream.get("codec_name", ""))}


def small_copy(video: Path, start: float, seconds: float, target: Path):
    """The part of the video to look at, upright and small. Phones store a video on its side, with a note to turn it."""
    # Every moment of the file gets its picture first, so that the cut starts with the one that is on screen then.
    steady = f"fps={VIDEO_RATE}:start_time=0,tpad=stop=-1:stop_mode=clone"
    cut = f"trim=start={start}:duration={seconds},setpts=PTS-STARTPTS"
    side = f"scale='if(gt(iw,ih),-2,{FRAME_SIDE})':'if(gt(iw,ih),{FRAME_SIDE},-2)'"
    done = run_tool(
        *("ffmpeg", "-nostdin", "-v", "error", "-i", f"file:{video.absolute()}", "-map", "0:v:0", "-an"),
        *("-vf", f"{steady},{cut},{side}", "-pix_fmt", "yuv420p"),
        *("-c:v", "libx264", "-preset", "veryfast", "-crf", "12", target),
    )
    if done.returncode or not target.is_file():
        raise SoundError(f"Cannot read the picture of {video}: {last_line(done.stderr)}.")


def with_sound(video: Path, ending: str, m4a: bytes) -> bytes:
    """A copy of the video with this sound in place of its own. Nothing is encoded again."""
    with tempfile.TemporaryDirectory(prefix="make-sound-effects-") as work:
        track, target = Path(work) / "sound.m4a", Path(work) / f"video.{ending}"
        track.write_bytes(m4a)
        done = run_tool(
            *("ffmpeg", "-nostdin", "-v", "error", "-i", f"file:{video.absolute()}", "-i", track),
            *("-map", "0:v:0", "-map", "1:a:0", "-c", "copy", "-movflags", "+faststart", target),
        )
        if done.returncode:
            raise SoundError(f"ffmpeg could not put the sound on {video}: {last_line(done.stderr)}.")
        return target.read_bytes()


def wav_bytes(audio, rate: int) -> bytes:
    import numpy as np

    data = BytesIO()
    with wave.open(data, "wb") as file:
        file.setnchannels(audio.shape[1])
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
    return data.getvalue()


def as_m4a(audio, rate: int) -> bytes:
    """Smaller, with the converter that comes with macOS. The AAC encoder of ffmpeg 9.1 can hang on such sounds."""
    with tempfile.TemporaryDirectory(prefix="make-sound-effects-") as work:
        source, target = Path(work) / "sound.wav", Path(work) / "sound.m4a"
        source.write_bytes(wav_bytes(audio, rate))
        done = run_tool("/usr/bin/afconvert", "-f", "m4af", "-d", "aac", "-b", 96_000 * audio.shape[1], source, target)
        if done.returncode:
            raise SoundError(f"Cannot convert the sound to M4A: {last_line(done.stderr)}.")
        return target.read_bytes()


def save_sound(folder: Path, stem: str, record: dict, contents: dict[str, bytes]) -> dict:
    """Save a new sound; if its folder went away or is full, save it elsewhere rather than lose it."""
    try:
        return write_files(folder, stem, record, contents)
    except OSError as error:
        try:
            kept = write_files(Path(tempfile.mkdtemp(prefix="make-sound-effects-rescued-")), stem, record, contents)
        except OSError:
            raise SoundError(
                f"Cannot save in {folder}: {error.strerror}. Free some space, "
                f"then make this sound again with --seeds {record['seed']}."
            ) from error
        raise SoundError(
            f"Cannot save in {folder}: {error.strerror}. The sound is safe in {kept['file']}: move it."
        ) from error


def write_files(folder: Path, stem: str, record: dict, contents: dict[str, bytes]) -> dict:
    """Save files with one name and these endings, under the first number that is free for all of them."""
    folder.mkdir(parents=True, exist_ok=True)
    number = next_number(stem, (path.name for path in folder.iterdir()))
    while True:
        base, taken = folder / f"{stem}-{number:02d}-seed{record['seed']}", []
        paths = {ending: base.with_name(f"{base.name}.{ending}") for ending in (*contents, "json")}
        try:
            for path in paths.values():
                path.open("xb").close()
                taken.append(path)
            files = [str(paths[ending].resolve()) for ending in contents]
            record = {"file": files[0], "files": files, **record}
            settings = json.dumps(record, ensure_ascii=False, indent=2) + "\n"
            for ending, data in {**contents, "json": settings.encode()}.items():
                paths[ending].write_bytes(data)
            return record
        except BaseException as error:
            for path in taken:
                path.unlink(missing_ok=True)
            if not isinstance(error, FileExistsError):
                raise
            number += 1  # another run took the name first


# The models


def load_model(kind: str, folder: Path):
    os.environ["HF_HUB_OFFLINE"] = "1"  # everything is in the folder
    if kind == "music":
        from mlx_audio.music import load
    else:
        from mlx_audio.v2a import load
    return load(str(folder.resolve()))


class FromText:
    """Sounds from a description."""

    def __init__(self, models: Path):
        self.model = load_model("music", folder_of(TEXT, models))

    def __call__(self, inputs: dict, seed: int):
        import numpy as np

        settings = inputs["settings"]
        result = next(
            iter(
                self.model.generate(
                    with_tag(inputs["text"]),
                    duration=float(seconds_to_make(settings)),
                    steps=settings["steps"],
                    seed=seed,
                    cfg_scale=settings["guidance"],
                    negative_prompt=settings["avoid"],
                )
            )
        )
        return np.array(result.audio, dtype=np.float32), result.sample_rate


class FromVideo:
    """The sound for a video."""

    def __init__(self, models: Path):
        self.model = load_model("v2a", folder_of(VIDEO, models))

    def __call__(self, inputs: dict, seed: int):
        import numpy as np

        settings = inputs["settings"]
        with tempfile.TemporaryDirectory(prefix="make-sound-effects-") as work:
            clip = Path(work) / "clip.mp4"
            small_copy(inputs["video"], settings["start"], settings["seconds"], clip)
            result = next(
                iter(
                    self.model.generate(
                        str(clip),
                        inputs["text"] or "",
                        duration=settings["seconds"],
                        steps=settings["steps"],
                        guidance=settings["guidance"],
                        seed=seed,
                        solver=settings["solver"],
                        cfg_until=settings["cfg_until"],
                        negative_prompt=settings["avoid"],
                    )
                )
            )
        return np.array(result.audio, dtype=np.float32).reshape(-1, 1), result.sample_rate


class Matcher:
    """How well a sound fits a text: about 0 for another sound, mostly 0.2 to 0.5 for the right one."""

    def __init__(self, models: Path):
        from transformers import ClapModel, ClapProcessor, logging

        logging.set_verbosity_error()
        logging.disable_progress_bar()
        folder = str(folder_of(MATCH, models).resolve())
        self.model = ClapModel.from_pretrained(folder, local_files_only=True).eval()
        self.processor = ClapProcessor.from_pretrained(folder, local_files_only=True)

    def __call__(self, audio, rate: int, text: str) -> float:
        import numpy as np
        import torch
        from scipy.signal import resample_poly

        shared = math.gcd(rate, MATCH_RATE)
        # In 16 bits, as the file holds it: the model also reacts to what is far too soft to hear.
        audio = np.trunc(audio * 32767) / 32767
        sound = resample_poly(audio.mean(axis=1), MATCH_RATE // shared, rate // shared).astype(np.float32)
        size = MATCH_WINDOW * MATCH_RATE
        pieces = [sound[at : at + size] for at in windows(len(sound), size, MATCH_WINDOWS)]
        with torch.no_grad():
            words = self.processor(text=[text], return_tensors="pt", padding=True, truncation=True)
            wanted = self.model.get_text_features(**words).pooler_output
            heard = [
                self.model.get_audio_features(
                    **self.processor(audio=piece, sampling_rate=MATCH_RATE, return_tensors="pt")
                ).pooler_output
                for piece in pieces
            ]
            scores = [float(torch.nn.functional.cosine_similarity(wanted, each)) for each in heard]
        return round(sum(scores) / len(scores), 3)


# Commands


def say(message: str):
    print(message, file=sys.stderr, flush=True)


def prepare_inputs(args) -> dict:
    """Test everything a run needs except the models, and return it."""
    if args.text_file:
        try:
            args.text = args.text_file.read_text(encoding="utf-8")
        except (OSError, ValueError) as error:
            raise SoundError(f"Cannot read {args.text_file} as text.") from error
    args.text = " ".join((args.text or "").split())
    check_folder(args.folder)
    about = look_at_video(args.video) if args.video else None
    if about:
        settings = video_settings(args, about["length"])
    else:
        settings = text_settings(args)
    return {
        "text": args.text,
        "video": args.video,
        "about_video": about,
        "settings": settings,
        "stem": file_stem(args.name or (args.video.stem if args.video else args.text)),
        "seeds": choose_seeds(args.seeds, args.count, lambda: secrets.randbits(32)),
        "notes": notes_on_text(args.text, VIDEO_WORDS if args.video else WORDS),
    }


def packs_for(inputs: dict) -> tuple[Pack, ...]:
    """The models for a run. Without a text, there is nothing to match the sound with."""
    return (VIDEO if inputs["video"] else TEXT, *((MATCH,) if inputs["text"] else ()))


def check(args) -> dict:
    inputs = prepare_inputs(args)
    packs = packs_for(inputs)
    left = download_left(args.models, packs)
    ready = not any(missing(folder_of(pack, args.models), pack.files) for pack in packs)
    for note in inputs["notes"]:
        say(f"Note: {note}")
    found = "Models found." if ready else f"The first run will download {left / 1e9:.1f} GB to {args.models}."
    say(f"Inputs are valid: {inputs['settings']['seconds']:g} s. {found}")
    return {"settings": inputs["settings"], "notes": inputs["notes"], "download_gb": round(left / 1e9, 1)}


def make(args) -> dict:
    """Make one sound for each seed."""
    inputs = prepare_inputs(args)
    for note in inputs["notes"]:
        say(f"Note: {note}")
    stay_awake()
    download_missing(args.models, packs_for(inputs))
    say("Loading the models...")
    maker = (FromVideo if args.video else FromText)(args.models)
    matcher = Matcher(args.models) if inputs["text"] else None
    made = []
    for index, seed in enumerate(inputs["seeds"], 1):
        if args.video:
            say(f"Sound {index} of {len(inputs['seeds'])}, seed {seed}")
        made.append(make_one(maker, matcher, inputs, seed, args))
        about = f" (match {made[-1]['match']:.2f})" if matcher else ""
        say(f"Saved {made[-1]['file']}{about}")
        for note in made[-1]["notes"]:
            say(f"  Note: {note}")
    best = max(made, key=lambda each: each["match"]) if matcher and len(made) > 1 else None
    if best:
        say(f"The best match with the text: {best['file']}")
    return {"sounds": made, "best_match": best["file"] if best else None}


def make_one(maker, matcher, inputs: dict, seed: int, args) -> dict:
    settings, started = inputs["settings"], time.monotonic()
    raw, rate = maker(inputs, seed)
    clipped = float((abs(raw).max(axis=1) >= 1).mean())
    audio, peak = finish(raw, rate, settings["seconds"], settings.get("loop", False), settings.get("trim", False))
    match = matcher(audio, rate, TAG.sub("", inputs["text"])) if matcher else None
    spans = sounding(audio, rate)
    contents = {args.format: as_m4a(audio, rate) if args.format == "m4a" else wav_bytes(audio, rate)}
    problem = None
    if inputs["video"]:
        try:
            length, ending = inputs["about_video"]["length"], inputs["about_video"]["ending"]
            whole = in_place(audio, rate, settings["start"], length)
            contents = {ending: with_sound(inputs["video"], ending, as_m4a(whole, rate))} | contents
        except SoundError as error:  # the sound itself is still good
            problem = error
    record = {
        "seed": seed,
        "text": inputs["text"],
        "video": str(inputs["video"].resolve()) if inputs["video"] else None,
        **settings,
        "length": round(len(audio) / rate, 3),
        "match": match,
        "sound_from_to": [[round(first, 2), round(last, 2)] for first, last in spans],
        "notes": notes_on_sound(peak, clipped, match, spans),
        "about": "AI-generated",
        "model": packs_for(inputs)[0].folder,
        "render_seconds": round(time.monotonic() - started, 1),
        "made": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    saved = save_sound(args.folder, inputs["stem"], record, contents)
    if problem:
        raise SoundError(f"{problem} The sound alone is in {saved['file']}.") from problem
    return saved


def read_sound(path: Path):
    """The sound of any sound or video file, in stereo, with silence for as long as it starts after the picture."""
    import av
    import numpy as np

    if not path.is_file():
        raise SoundError(f"There is no file at {path}.")
    pieces = []
    try:
        with av.open(str(path)) as opened:
            track, sides = opened.streams.audio[0], min(2, opened.streams.audio[0].codec_context.channels)
            resampler = av.AudioResampler(format="flt", layout=("mono", "stereo")[sides - 1], rate=MATCH_RATE)
            late = float((track.start_time or 0) * track.time_base) - (opened.start_time or 0) / av.time_base
            for frame in (*opened.decode(track), None):
                pieces += [each.to_ndarray().reshape(-1, sides) for each in resampler.resample(frame)]
    except (av.FFmpegError, IndexError) as error:
        raise SoundError(f"Cannot find any sound in {path}.") from error
    if not sum(map(len, pieces)):
        raise SoundError(f"There is no sound in {path}.")
    silence = np.zeros((max(0, round(late * MATCH_RATE)), sides), np.float32)
    return np.repeat(np.concatenate([silence, *pieces]), 3 - sides, axis=1), MATCH_RATE


def save_picture(folder: Path, name: str, data: bytes) -> Path:
    """Save a picture under this name, or with the first number that is free."""
    folder.mkdir(parents=True, exist_ok=True)
    number = 1
    while True:
        target = folder / f"{name}{f'-{number}' if number > 1 else ''}.png"
        try:
            with target.open("xb") as file:
                file.write(data)
            return target
        except FileExistsError:
            number += 1


def look(args) -> dict:
    """Say when there is sound in a file and draw it, for someone who cannot listen."""
    sys.dont_write_bytecode = True  # leave nothing in the folder of the skill
    from picture import draw

    audio, rate = read_sound(args.sound)
    folder = args.folder or PREVIEWS
    check_folder(folder)
    seconds, peak = len(audio) / rate, decibels(float(abs(audio).max()))
    level = decibels(float((audio**2).mean() ** 0.5))
    spans = sounding(audio, rate)
    picture = BytesIO()
    draw(audio, rate).save(picture, format="PNG")
    try:
        target = save_picture(folder, args.sound.name, picture.getvalue())
    except OSError as error:
        raise SoundError(f"Cannot save in {folder}: {error.strerror}.") from error
    match = None
    if args.text:
        download_missing(args.models, (MATCH,))
        match = Matcher(args.models)(audio, rate, args.text)
    say(f"{seconds:.2f} s. Loudest {peak:.1f} dB, average {level:.1f} dB")
    say(f"Sound from-to, in seconds: {', '.join(f'{first:.2f}-{last:.2f}' for first, last in spans) or 'none'}")
    if match is not None:
        say(f"Match with the text: {match:.2f}")
    say(f"Saved {target}")
    return {
        "picture": str(target.resolve()),
        "seconds": round(seconds, 3),
        "peak_db": round(peak, 1),
        "average_db": round(level, 1),
        "sound_from_to": [[round(first, 2), round(last, 2)] for first, last in spans],
        "match": match,
    }


def number_in(kind, low, high):
    """An argument type: a number in this range."""

    def read(text: str):
        value = kind(text)
        if not low <= value <= high:
            raise argparse.ArgumentTypeError(f"must be from {low} to {high}")
        return value

    read.__name__ = "number"
    return read


def parse(argv=None):
    parser = argparse.ArgumentParser(
        prog="sound.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    shared = argparse.ArgumentParser(add_help=False)
    text = shared.add_mutually_exclusive_group()
    text.add_argument("--text", help="what is heard, in English; for a video it may be left out")
    text.add_argument("--text-file", type=Path, help="text file holding the description")
    shared.add_argument("--video", type=Path, metavar="FILE", help="make the sound for this video, in time with it")
    shared.add_argument(
        "--seconds",
        type=number_in(float, SHORTEST, LONGEST),
        help=f"length, {SHORTEST} to {LONGEST} (a video: default, to its end)",
    )
    shared.add_argument("--start", type=number_in(float, 0, 86400), default=0.0, help="second of the video to start at")
    count = shared.add_mutually_exclusive_group()
    count.add_argument("--count", type=number_in(int, 1, 100), default=1, help="sounds to make, with random seeds")
    count.add_argument("--seeds", type=int, nargs="+", help="make one sound for each of these seeds")
    shared.add_argument("--loop", action="store_true", help="make the end run into the start, to repeat without a gap")
    shared.add_argument("--trim", action="store_true", help="cut the silence at both ends")
    shared.add_argument("--avoid", metavar="TEXT", help="what should not be heard")
    shared.add_argument("--draft", action="store_true", help="for a video: about twice as fast")
    shared.add_argument(
        "--guidance",
        type=number_in(float, 1, 10),
        help=f"how strictly to follow the text (default: 1, {STEERED:g} with --avoid; a video: {VIDEO_GUIDANCE})",
    )
    shared.add_argument(
        "--steps", type=number_in(int, 1, 100), help=f"default: {STEPS}, as published (a video: {VIDEO_STEPS})"
    )
    shared.add_argument("--format", choices=("wav", "m4a"), default="wav", help="of the sound file (default: wav)")
    shared.add_argument("--name", help="start of the file names (default: from the text or the video)")
    shared.add_argument("--folder", type=Path, default=LIBRARY, help=f"where to save (default: {LIBRARY})")
    models = argparse.ArgumentParser(add_help=False)
    models.add_argument(
        "--models", type=Path, default=MODELS, help=f"model folder; missing files are downloaded (default: {MODELS})"
    )
    models.add_argument("--json", action="store_true", help="print the result as JSON on standard output")
    commands = parser.add_subparsers(required=True, metavar="COMMAND")

    def add(name, action, help_text, *parents):
        command = commands.add_parser(name, help=help_text, description=help_text, parents=[*parents, models])
        command.set_defaults(action=action)
        return command

    add("make", make, "[Mutates] Make sounds from a description or for a video", shared)
    add("check", check, "Check the models and the inputs; makes no sound", shared)
    looking = add("look", look, "Say when there is sound in a file, and draw it")
    looking.add_argument("sound", type=Path, metavar="FILE", help="a sound or a video")
    looking.add_argument("--text", help="also say how well the sound matches this description")
    looking.add_argument("--folder", type=Path, help="where to save the picture (default: a temporary folder)")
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
    except SoundError as error:
        say(f"Error: {error}")
        return 1
    except KeyboardInterrupt:
        say("Stopped. Finished sounds are saved.")
        return 130
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
