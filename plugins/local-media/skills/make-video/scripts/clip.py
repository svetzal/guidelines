#!/usr/bin/env -S uv run --locked --script
# /// script
# requires-python = ">=3.13,<3.14"
# dependencies = ["pillow>=13,<14"]
# ///
"""Make short videos with sound on this Mac with MiniMax H3.

  clip.py make --prompt-file canoe.txt --seconds 5 --name canoe
  clip.py make --prompt-file canoe.txt --quality draft --count 3
  clip.py make --first porch.png --prompt-file wind.txt         start from a picture
  clip.py make --first closed.png --last open.png --prompt-file flower.txt
  clip.py make --first canoe-01-seed7.mp4 --prompt-file next.txt     carry on from a clip
  clip.py make --ref-image anna.png --ref-audio voice.wav --prompt-file cafe.txt      copy a look, a voice
  clip.py make --ref-video walk.mp4 --prompt-file snow.txt      copy or change a video
  clip.py check --first porch.png --prompt-file wind.txt        test the inputs; makes nothing
  clip.py look canoe-01-seed7.mp4                               a sheet of frames to look at

Clips are numbered and never overwritten. The settings that made each one, with its seed,
are saved beside it as JSON. The first run downloads the model, 70 GB. Reference pictures,
videos and sounds need a second model, 35 GB more. After that, nothing here uses the network.
The model's licence does not cover the EU, the UK, South Korea or the USA, for making clips or
for showing them.
"""

import argparse
import base64
import fcntl
import hashlib
import http.client
import json
import os
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
import wave
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

LIBRARY = Path.home() / "Movies" / "MiniMax H3"
SHARE = Path.home() / ".local" / "share" / "make-video"
SHAPES = {"wide": (16, 9), "landscape": (4, 3), "square": (1, 1), "portrait": (3, 4), "tall": (9, 16)}
SIZES = {
    "wide": (960, 544),
    "landscape": (736, 544),
    "square": (544, 544),
    "portrait": (544, 736),
    "tall": (544, 960),
    "wide-hd": (1344, 768),
    "landscape-hd": (1024, 768),
    "square-hd": (768, 768),
    "portrait-hd": (768, 1024),
    "tall-hd": (768, 1344),
}
# The time for a clip grows almost with the square of its area, so a draft of the same shape is smaller.
DRAFT_SIZES = {
    "wide": (640, 352),
    "landscape": (480, 352),
    "square": (352, 352),
    "portrait": (352, 480),
    "tall": (352, 640),
}
QUALITY = {
    "draft": {"turbo": True, "steps": 4},
    "standard": {"steps": 30, "fast": True},
    "best": {"steps": 30, "fast": False},
}
STEP = 32
MIN_SIDE = 256
MAX_PIXELS = 1344 * 768
FPS = 24
MIN_SECONDS, MAX_SECONDS = 2, 15
MAX_RAW_BYTES = 768 * 1024 * 1024  # the engine returns no clip larger than this
FIELDS = ("integrated_multimodal_description:", "overall_soundscape:", "non_diegetic_music:")
REFERENCE_FIELDS = (
    "subject_definitions:",
    "summary:",
    "retention_analysis:",
    "detailed_description:",
    "overall_soundscape:",
    "non_diegetic_music:",
)
MAX_REFERENCES = {"image": 9, "video": 3, "audio": 3}
MAX_FILES = 12  # over all kinds together
REFERENCE_SECONDS = 2, 15  # the shortest one, and the most for all of one kind together
MAX_REFERENCE_SIDE = 2048  # the engine uses no more of the short side of a picture
LENGTH_SLACK = 0.6  # seconds; a clip of 5 is made 5.17 long, and so are its references
MAX_REQUEST_BYTES = 500_000_000
SOUND_RATE = 32_000  # what the model hears
NO_REFERENCES = {"images": [], "videos": [], "audios": [], "labels": {}}
MOVIES = {".mp4", ".mov", ".m4v", ".mkv", ".webm"}
SPARE_GB = 5  # disk space to leave free after a download
PROGRESS_SECONDS = 30
RETRY_SECONDS = (2, 10, 30, 60, 120, 120)  # waits between tries that bring nothing, before giving up
LOCK = ".download.lock"
PART = ".part"
STOPS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)


class Remote(NamedTuple):
    """One file of a fixed version, with what proves that it arrived whole."""

    name: str
    url: str
    size: int
    sha256: str


class Pack(NamedTuple):
    """One of the two H3 models: a folder and the files it must hold."""

    folder: Path
    files: tuple[Remote, ...]


HUB = "https://huggingface.co/ddalcu/"
FRAMES_HUB = HUB + "MiniMax-H3-FL2VA-MLX-Serve-8bit/resolve/64314cde0ac6d90f132bc94ae58e0c82f77396c6/"
REFERENCES_HUB = HUB + "MiniMax-H3-REF2VA-MLX-Serve-8bit/resolve/407a9355cd49a5c70ece453e2ae9613b0db45d09/"


def remotes(hub: str, *files: tuple[str, int, str]) -> tuple[Remote, ...]:
    return tuple(Remote(name, hub + name, size, sha256) for name, size, sha256 in files)


# The two models differ in one large file. The rest is the same, byte for byte, and is stored once.
SHARED_FILES = remotes(
    FRAMES_HUB,
    ("tokenizer_config.json", 11_003, "a07e942ac874baa13758de8d1fbdb186683cc03416b5589e1b6671c6b3057c68"),
    ("LICENSE", 17_604, "59b99642b95ea21630e311198ddbfffbfe05aadba0c2f5d884cbdf4efcc90f44"),
    ("merges.txt", 1_671_839, "599bab54075088774b1733fde865d5bd747cbcc7a547c5bc12610e874e26f5e3"),
    ("vocab.json", 2_776_833, "ca10d7e9fb3ed18575dd1e277a2579c16d108e32f27439684afa0e10b1440910"),
    ("tokenizer.json", 7_032_403, "a5d85b6dcc535e6b93115a9ef287e6132fdbf30270da6218194ba742261173c7"),
    ("audio_vae.safetensors", 605_254_808, "8e505d95dd1561d47abd43d4238fd40d9bb1ae9e147ed0a4cba778d76ae4db48"),
    ("turbo_lora.safetensors", 779_849_816, "5a6eeba171cf183020a4ad48774bb2968f29f8168afd6ec17a04987f3528b4ea"),
    ("video_vae.safetensors", 5_207_808_496, "7c1f131492e7eddacaac9069a61b81bdd39de5cc96561e677c5eab1cdce5e522"),
    ("text_encoder.safetensors", 28_222_741_760, "79514b061aa0acbeb802bbe37e4853f1b0d0e6fe7fad4f61624057201773bf56"),
)
FRAMES_MODEL = Pack(
    SHARE / "models" / "minimax-h3-fl2va-mlx-serve-8bit",
    remotes(
        FRAMES_HUB,
        ("config.json", 724, "add27928e87c54c6a88901d8a8c177df47691661e455f6747bc8916cee6149ec"),
        ("NOTICE", 552, "3ea3c60ee64954fc0898e68b7534e3613ba74586256aec6edad557b7f217c7c6"),
        ("MODIFICATIONS.md", 1_630, "3439a033d427a8b3225640fad4dc76787496982ee4565deafc556852a7af902a"),
    )
    + SHARED_FILES
    + remotes(
        FRAMES_HUB,
        ("transformer.safetensors", 35_248_980_296, "eb619c2537c3557aeb94cfcc63754bccf63e3942401ad541104d059b073fdb76"),
    ),
)
REFERENCES_MODEL = Pack(
    SHARE / "models" / "minimax-h3-ref2va-mlx-serve-8bit",
    remotes(
        REFERENCES_HUB,
        ("config.json", 726, "44be4dab923f105d708785ed4715e47eade37fe74f5c0a902c862aa6075a8265"),
        ("NOTICE", 121, "154fe7fbdf198395d53c57d6786b2fbf7e63a083ff70843c5ef78c0c7303d91a"),
        ("MODIFICATIONS.md", 1_107, "30176e7b10deb8c369ede038f13f3676a67d5c6f508e5e77c26f5ce25c059a6e"),
    )
    + SHARED_FILES
    + remotes(
        REFERENCES_HUB,
        ("transformer.safetensors", 35_248_980_518, "76a2003f331c1230ccb149ba3bb8275ace458d64bd19f2f0e4dfabedd1740bf8"),
    ),
)
PACKS = (FRAMES_MODEL, REFERENCES_MODEL)
ENGINE_VERSION = "26.12.6"
ENGINE = SHARE / "engine" / f"mlx-serve-{ENGINE_VERSION}"
ENGINE_FILE = Remote(
    "mlx-serve.tar.gz",
    f"https://github.com/ddalcu/mlx-serve/releases/download/v{ENGINE_VERSION}/mlx-serve-bin-macos-arm64.tar.gz",
    135_698_319,
    "0fc4cddd1fdb2ec8735685be384a15e49909de6186fb05c8b172ffdd93635fdf",
)


class ClipError(Exception):
    """A problem the user can fix; the message says how."""


# Decisions over plain data


def parse_size(text: str, quality: str) -> tuple[int, int]:
    """A named shape, smaller for a draft, or WIDTHxHEIGHT."""
    if quality == "draft" and text in DRAFT_SIZES:
        return DRAFT_SIZES[text]
    if text in SIZES:
        return SIZES[text]
    match = re.fullmatch(r"(\d+)x(\d+)", text.lower())
    if not match:
        raise ClipError(f'Size "{text}" is not known. Use {", ".join(SIZES)}, or WIDTHxHEIGHT such as 960x544.')
    width, height = int(match[1]), int(match[2])
    if width % STEP or height % STEP:
        near = "x".join(str(max(STEP, round(side / STEP) * STEP)) for side in (width, height))
        raise ClipError(f"Width and height must be multiples of {STEP}. The nearest to {text} is {near}.")
    if min(width, height) < MIN_SIDE:
        raise ClipError(f"Each side must be at least {MIN_SIDE} pixels, not {text}.")
    if width * height > MAX_PIXELS:
        raise ClipError(f"{text} is too large. The most is {MAX_PIXELS:,} pixels, such as 1344x768.")
    return width, height


def shape_of(width: int, height: int) -> str:
    """The named shape that cuts least from a picture."""
    ratio = width / height
    return max(
        SHAPES,
        key=lambda name: min(ratio * SHAPES[name][1] / SHAPES[name][0], SHAPES[name][0] / SHAPES[name][1] / ratio),
    )


def part_cut_off(picture: tuple[int, int], size: tuple[int, int]) -> float:
    """How much of a picture is lost when it fills the frame: 0 to 1."""
    ratio, wanted = picture[0] / picture[1], size[0] / size[1]
    return 1 - min(ratio, wanted) / max(ratio, wanted)


def frames_for(seconds: float) -> int:
    """The nearest length the model can make: 17k + 5 frames, at 24 a second."""
    if not MIN_SECONDS <= seconds <= MAX_SECONDS:
        raise ClipError(f"A clip can last from {MIN_SECONDS} to {MAX_SECONDS} seconds, not {seconds:g}.")
    return 17 * round((seconds * FPS - 5) / 17) + 5


def check_total(frames: int, size: tuple[int, int]):
    most = MAX_RAW_BYTES // (size[0] * size[1] * 3)
    if frames > most:
        raise ClipError(
            f"At {size[0]}x{size[1]} a clip can last {most / FPS:.0f} seconds. Use fewer or a smaller size."
        )


def shot_times(prompt: str) -> list[float]:
    """When each cut happens, in seconds, as the prompt gives it."""
    return [
        int(minute) * 60 + float(second)
        for minute, second in re.findall(r"\[Shot \d+\]\s*At (\d+):(\d+(?:\.\d+)?)", prompt)
    ]


def check_shots(prompt: str, seconds: float):
    times = shot_times(prompt)
    if times != sorted(set(times)):
        raise ClipError("The cut times in the prompt must each be later than the one before.")
    if times and times[-1] >= seconds:
        raise ClipError(f"The prompt cuts at {times[-1]:g} s, but the clip lasts {seconds:.2f} s.")


def prompt_notes(prompt: str, fields=FIELDS) -> list[str]:
    """What a working prompt still lacks to follow the layout the model was trained on."""
    notes = [f'The prompt has no "{field}" part.' for field in fields if field not in prompt]
    if len(notes) < len(fields) and "[Shot 1]" not in prompt:
        notes.append('The description has no "[Shot 1]".')
    return notes


def reference_labels(images: list, videos: list[tuple], audios: list) -> dict[str, str]:
    """The label by which the prompt calls each file, in the order the engine counts them.

    Each video comes with whether its sound is used. That sound takes an Audio number, before the separate sounds.
    """
    labels = {f"Picture {number}": str(path) for number, path in enumerate(images, 1)}
    sounds = []
    for number, (path, with_sound) in enumerate(videos, 1):
        labels[f"Video {number}"] = str(path)
        if with_sound:
            sounds.append(f"the sound of {path}")
    return labels | {f"Audio {number}": str(path) for number, path in enumerate([*sounds, *audios], 1)}


def label_notes(prompt: str, labels: dict[str, str]) -> list[str]:
    """Refuse a label that stands for nothing; report references that the prompt does not use or explain."""
    used = set(re.findall(r"<((?:Picture|Video|Audio) \d+)>", prompt))
    if unknown := sorted(used - set(labels)):
        given = ", ".join(f"<{label}>" for label in labels) or "none"
        raise ClipError(f"The prompt uses <{unknown[0]}>, but there is no such reference. Given: {given}.")
    notes = [f"The prompt never mentions <{label}>, {path}." for label, path in labels.items() if label not in used]
    definitions = prompt.partition("summary:")[0]
    subjects = sorted(set(re.findall(r"<Subject \d+>", prompt)) - set(re.findall(r"<Subject \d+>", definitions)))
    return notes + [f"{subject} is used, but not defined under subject_definitions." for subject in subjects]


def check_counts(**counts: int):
    for kind, count in counts.items():
        if count > MAX_REFERENCES[kind]:
            raise ClipError(f"The model takes at most {MAX_REFERENCES[kind]} reference {kind} files, not {count}.")
    if sum(counts.values()) > MAX_FILES:
        raise ClipError(f"The model takes at most {MAX_FILES} reference files in all, not {sum(counts.values())}.")


def check_shortest(path: Path, seconds: float):
    if seconds < REFERENCE_SECONDS[0]:
        raise ClipError(f"{path} lasts {seconds:.1f} s. A reference must last at least {REFERENCE_SECONDS[0]} s.")


def check_longest(kind: str, lengths: list[float]):
    """Hold the parts used of all references of one kind to the limit that MiniMax gives."""
    most = REFERENCE_SECONDS[1]
    if (total := sum(lengths)) > most + LENGTH_SLACK:
        raise ClipError(
            f"The parts used of the reference {kind} files last {total:.1f} s together, and the most is {most} s. "
            "Cut out what matters first: ffmpeg -ss START -t SECONDS -i FILE CUT-FILE"
        )


def check_request_size(files: list[bytes]):
    """The engine refuses a request over 512 MB; the files travel in it as base64."""
    if (total := sum(len(data) for data in files) * 4 / 3) > MAX_REQUEST_BYTES:
        raise ClipError(f"The references are too large together ({total / 1e6:.0f} MB). Use fewer or smaller ones.")


def is_other_model(sizes: dict[str, int], files, others) -> bool:
    """Whether a folder has a file that belongs to the other model and not to this one."""
    own = {file.name: file.size for file in files}
    return any(sizes.get(file.name) == file.size != own.get(file.name) for file in others)


def reference_frames(available: int, wanted: int) -> int:
    """How many frames of a reference the engine will use: no more than the clip has, and 17k + 5."""
    frames = min(available, wanted)
    return frames - (frames - 5) % 17 if frames >= 5 else 0


def with_pictures(prompt: str, seconds: float, first: bool, last: bool) -> str:
    """The prompt under the fixed opening line that tells the model where each picture belongs."""
    if not (first or last) or prompt.startswith(("For the target video,", "How the reference pictures align")):
        return prompt
    shot = max((int(number) for number in re.findall(r"\[Shot (\d+)\]", prompt)), default=1)
    align = "How the reference pictures align with the target video — "
    if first and last:
        line = (
            f"{align}Picture 1 (from Shot 1) aligns with the 0.00-second mark of the target video; "
            f"Picture 2 (from Shot {shot}) aligns with the {seconds:.2f}-second mark of the target video."
        )
    elif first:
        line = "For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced."
    else:
        line = f"{align}<Picture 1> (from [Shot {shot}]) aligns with the {seconds:.2f}-second mark of the target video."
    return f"{line}\n\n{prompt}"


def file_stem(text: str) -> str:
    """A short, plain file name from a title or the first words of a description."""
    text = re.sub(r"^(.*detailed_description:)?.*?\[Shot 1\]", "", text, count=1, flags=re.DOTALL)
    words = re.findall(r"[^\W_]+", text.lower())
    return "-".join(words[:6])[:60] or "clip"


def next_number(stem: str, filenames) -> int:
    # The disk ignores case, so a renamed "Canoe-01" also counts for "canoe".
    pattern = re.compile(re.escape(stem) + r"-(\d+)-seed\d+\.", re.IGNORECASE)
    return max((int(match[1]) for name in filenames if (match := pattern.match(name))), default=0) + 1


def choose_seeds(seeds: list[int] | None, count: int, draw) -> list[int]:
    chosen = seeds or [draw() for _ in range(count)]
    if not all(0 <= seed < 2**32 for seed in chosen):
        raise ClipError("Seeds must be whole numbers from 0 to 4294967295.")
    return chosen


def bytes_to_download(files, whole: dict[str, int], parts: dict[str, int]) -> int:
    """What is left, given the size of each file and of each unfinished part that is there."""
    lacking = [file for file in files if whole.get(file.name) != file.size]
    return sum(file.size - (part if (part := parts.get(file.name, 0)) <= file.size else 0) for file in lacking)


def holds_another_model(files, whole: dict[str, int]) -> bool:
    """Whether a folder has files of these names that a download would destroy."""
    return any(whole.get(file.name, file.size) != file.size for file in files)


def check_room(needed: int, free: int):
    if needed and needed / 1e9 + SPARE_GB > free / 1e9:
        raise ClipError(
            f"The download needs {needed / 1e9:.1f} GB and {SPARE_GB} GB to spare, "
            f"but only {free / 1e9:.1f} GB of disk is free."
        )


def request_body(inputs: dict, seed: int) -> dict:
    width, height = inputs["size"]
    body = {"prompt": inputs["prompt"], "width": width, "height": height, "num_frames": inputs["frames"]}
    body |= {"seed": seed, "stream": True, **QUALITY[inputs["quality"]]}
    for name in ("first", "last"):
        if inputs[name]:
            body[f"{name}_frame_image"] = as_text(inputs[name])
    if images := inputs["images"]:
        body |= {"ref_images": [as_text(image) for image in images], "ref_image_size": inputs["detail"]}
    if videos := inputs["videos"]:
        body["ref_videos"] = [
            {"frames": [as_text(frame) for frame in frames]} | ({"audio": as_text(sound)} if sound else {})
            for frames, sound in videos
        ]
    if audios := inputs["audios"]:
        body["ref_audios"] = [as_text(audio) for audio in audios]
    return body


def as_text(data: bytes) -> str:
    return base64.b64encode(data).decode()


def is_final(reason: str) -> bool:
    """Whether the server's answer will be the same next time: a 4xx that is not "wait" or "slow down"."""
    match = re.search(r"returned error: (4\d\d)", reason)
    return bool(match) and match[1] not in ("408", "429")


def failure_reason(log: str) -> str:
    """The last line of the engine's output that reports an error."""
    lines = [line.strip() for line in log.splitlines() if line.strip()]
    errors = [line for line in lines if re.search(r"error|failed|refused|abort", line, re.IGNORECASE)]
    return (errors or lines or ["no reason given"])[-1][:300].rstrip(".")


# Files


def read_prompt(text: str | None, path: Path | None) -> str:
    if path:
        try:
            text = path.read_text(encoding="utf-8-sig")
        except OSError as error:
            raise ClipError(f"Cannot read {path}: {error.strerror}.") from error
        except UnicodeDecodeError as error:
            raise ClipError(f"{path} is not UTF-8 text. Save it again as UTF-8.") from error
    prompt = (text or "").strip()
    try:
        prompt.encode("utf-8")
    except UnicodeEncodeError as error:
        raise ClipError("The prompt is not UTF-8 text. Put it in a UTF-8 file and use --prompt-file.") from error
    if not prompt:
        raise ClipError("The prompt is empty. Describe what happens in the clip, and what is heard.")
    return prompt


def nearest_folder(folder: Path) -> Path:
    return next(path for path in (folder.absolute(), *folder.absolute().parents) if path.exists())


def check_folder(folder: Path):
    """Find out now, not after a long render, that nothing can be saved here."""
    nearest = nearest_folder(folder)
    if not nearest.is_dir():
        raise ClipError(f"Cannot save in {folder}: {nearest} is a file, not a folder.")
    if not os.access(nearest, os.W_OK | os.X_OK):
        raise ClipError(f"Cannot save in {folder}: no permission to write in {nearest}.")


def check_tools():
    """Find out now, not after a long render, that ffmpeg cannot save a clip."""
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            raise ClipError(f"{tool} is not installed. Install it with: brew install ffmpeg")
    trial = "color=size=64x64:rate=24:duration=0.1", "anullsrc=duration=0.1"
    done = run_tool(
        *("ffmpeg", "-v", "error", "-f", "lavfi", "-i", trial[0], "-f", "lavfi", "-i", trial[1]),
        *("-c:v", "libx264", "-c:a", "aac", "-f", "null", "-"),
    )
    if done.returncode:
        raise ClipError("This ffmpeg cannot make H.264 video with AAC sound. Install a full one: brew install ffmpeg")


def run_tool(*command, **options) -> subprocess.CompletedProcess:
    return subprocess.run([str(part) for part in command], check=False, capture_output=True, **options)


def last_frame(movie: Path, folder: Path) -> Path:
    picture = folder / "last-frame.png"
    for start in (["-sseof", "-1"], []):  # the sound may run on past the picture; then read it all
        options = ("-i", movie, "-map", "0:v:0", "-vf", "scale=iw*sar:ih,setsar=1", "-update", "1", "-y", picture)
        done = run_tool("ffmpeg", "-v", "error", *start, *options)
        if picture.exists():
            return picture
    raise ClipError(f"Cannot read the last frame of {movie}: {failure_reason(done.stderr.decode(errors='replace'))}.")


def picture_length(movie: Path) -> float:
    """How long the moving picture lasts, in seconds; the sound may run on after it."""
    probe = ["ffprobe", "-v", "error", "-select_streams", "v:0", "-of", "csv=p=0", "-show_entries"]
    for entry in ("stream=duration", "format=duration"):
        try:
            return float(run_tool(*probe, entry, movie).stdout.decode().strip().rstrip(","))
        except ValueError:
            pass
    raise ClipError(f"{movie} is not a video that ffmpeg can read.")


def load_picture(path: Path):
    """The picture as a viewer shows it: upright, in sRGB, with any transparency on white."""
    from io import BytesIO

    from PIL import Image, ImageCms, ImageOps

    if not path.is_file():
        raise ClipError(f"There is no file at {path}.")
    if path.suffix.lower() in MOVIES:
        with tempfile.TemporaryDirectory(prefix="make-video-") as work:
            return load_picture(last_frame(path, Path(work)))
    try:
        with Image.open(path) as opened:
            profile = opened.info.get("icc_profile")
            image = ImageOps.exif_transpose(opened)
            image.load()
    except (OSError, Image.DecompressionBombError) as error:
        raise ClipError(
            f'Cannot read {path} as a picture. To convert it: sips -s format png "{path}" --out converted.png'
        ) from error
    if image.mode.startswith("I;16"):
        image = image.point(lambda value: value / 256).convert("L")
    elif image.mode in ("I", "F"):
        raise ClipError(f"{path} stores raw measurements, not a picture. Export it as an ordinary PNG first.")
    alpha = image.convert("RGBA").getchannel("A") if image.has_transparency_data else None
    if image.mode not in ("RGB", "CMYK", "L"):
        image = image.convert("L" if image.mode in ("1", "LA") else "RGB")
    if profile:
        try:
            source = ImageCms.ImageCmsProfile(BytesIO(profile))
            image = ImageCms.profileToProfile(image, source, ImageCms.createProfile("sRGB"), outputMode="RGB")
        except (ImageCms.PyCMSError, OSError):
            pass  # A damaged profile: the plain colours are the best there is.
    image = image.convert("RGB")
    return Image.composite(image, Image.new("RGB", image.size, "white"), alpha) if alpha else image


def load_reference_picture(path: Path) -> bytes:
    """The whole picture as PNG, no larger than the engine can use."""
    from io import BytesIO

    if path.suffix.lower() in MOVIES:
        raise ClipError(f"{path} is a video. Give it with --ref-video.")
    image = load_picture(path)
    scale = MAX_REFERENCE_SIDE / min(image.size)
    if scale < 1:
        image = image.resize([round(side * scale) for side in image.size])
    data = BytesIO()
    image.save(data, format="PNG")
    return data.getvalue()


def load_reference_video(path: Path, wanted: int, size: tuple[int, int]) -> list[bytes]:
    """The start of a video as JPEG frames, as long as the clip and with no more pixels than it."""
    fit = f"min(1,sqrt({size[0] * size[1]}/(iw*sar*ih)))"
    width, height = (f"max({STEP},round({side}*{fit}/{STEP})*{STEP})" for side in ("iw*sar", "ih"))
    with tempfile.TemporaryDirectory(prefix="make-video-") as work:
        done = run_tool(
            *("ffmpeg", "-v", "error", "-i", path, "-map", "0:v:0", "-frames:v", wanted),
            *(
                "-vf",
                f"fps={FPS},scale=w='{width}':h='{height}':flags=lanczos:out_color_matrix=bt601:out_range=pc,setsar=1",
                "-q:v",
                "2",
            ),
            f"{work}/%05d.jpg",
        )
        frames = [frame.read_bytes() for frame in sorted(Path(work).glob("*.jpg"))]
    if not frames:
        raise ClipError(f"Cannot read {path} as a video: {failure_reason(done.stderr.decode(errors='replace'))}.")
    if done.returncode:
        reason = failure_reason(done.stderr.decode(errors="replace"))
        raise ClipError(
            f"{path} is damaged after {len(frames) / FPS:.1f} s: {reason}. Repair it or cut out a good part."
        )
    check_shortest(path, len(frames) / FPS)
    return frames[: reference_frames(len(frames), wanted)]


def load_sound(path: Path, seconds: float | None = None) -> bytes:
    """The sound of a file as stereo samples of 16 bits. Empty when it has none.

    With a length, it is the sound of a video: cut to that, and kept in step with a picture that starts before it.
    """
    cut = ("-af", "aresample=async=1:first_pts=0", "-t", f"{seconds:.6f}") if seconds else ()
    command = ("ffmpeg", "-v", "error", "-i", path, "-map", "0:a:0?", "-ac", "2", "-ar", SOUND_RATE, *cut)
    return run_tool(*command, "-f", "s16le", "-").stdout


def sound_seconds(samples: bytes) -> float:
    return len(samples) / (SOUND_RATE * 4)


def as_wav(samples: bytes) -> bytes:
    from io import BytesIO

    data = BytesIO()
    with wave.open(data, "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(SOUND_RATE)
        wav.writeframes(samples)
    return data.getvalue()


def is_hdr(movie: Path) -> bool:
    probe = ("ffprobe", "-v", "error", "-select_streams", "v:0", "-of", "csv=p=0", "-show_entries")
    return run_tool(*probe, "stream=color_transfer", movie).stdout.decode().strip() in ("arib-std-b67", "smpte2084")


def fill_frame(image, size: tuple[int, int]) -> bytes:
    """The middle of the picture at exactly the size of the clip, as PNG."""
    from io import BytesIO

    from PIL import Image, ImageOps

    data = BytesIO()
    ImageOps.fit(image, size, Image.Resampling.LANCZOS).save(data, format="PNG")
    return data.getvalue()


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
        raise ClipError(
            f'The model files are on the drive "{drive}", which is not attached. Attach it and run this again. '
            "Nothing was downloaded."
        )
    for link in (folder, *folder.parents):
        if link.is_symlink() and not link.exists():
            raise ClipError(f"{link} is a link to {link.readlink()}, which is not there. Nothing was downloaded.")


def missing(folder: Path, files) -> list[Remote]:
    check_attached(folder)
    sizes = sizes_in(folder, files)
    return [file for file in files if sizes.get(file.name) != file.size]


def engine_files() -> tuple[Remote, ...]:
    return () if (ENGINE / "mlx-serve").is_file() else (ENGINE_FILE,)


def twin(file: Remote, folder: Path) -> Path | None:
    """The same file in the folder of the other model, where a hard link can share it."""
    disk = nearest_folder(folder).stat().st_dev
    for pack in PACKS:
        found = pack.folder / file.name
        if pack.folder != folder and file in pack.files and found.is_file():
            facts = found.stat()
            if facts.st_size == file.size and facts.st_dev == disk:
                return found
    return None


def share(source: Path, target: Path) -> bool:
    """Let two names hold one file. False when the disk cannot do that."""
    target.unlink(missing_ok=True)
    try:
        target.hardlink_to(source)
    except OSError:
        return False
    target.with_name(target.name + PART).unlink(missing_ok=True)
    return True


def download_left(pack: Pack) -> int:
    """How many bytes a run would download first: 0 when everything is there."""
    lacking = missing(*pack)
    if lacking and pack not in PACKS:
        check_custom_folder(pack)
    left = 0
    for place, files in ((pack.folder, lacking), (ENGINE.parent, engine_files())):
        if files:
            check_folder(place)
            files = [file for file in files if not twin(file, place)]
            left += bytes_to_download(files, sizes_in(place, files), sizes_in(place, files, PART))
    check_room(left, shutil.disk_usage(nearest_folder(pack.folder)).free)
    return left


def check_custom_folder(pack: Pack):
    """A typing error must not start a download of many gigabytes, or replace the files of another model."""
    folder = pack.folder
    if not folder.is_dir():
        raise ClipError(f"There is no model folder {folder}. Create it to download into it, or leave out --model.")
    sizes = sizes_in(folder, pack.files)
    if any(is_other_model(sizes, pack.files, other.files) for other in PACKS):
        raise ClipError(
            f"{folder} holds the other H3 model. Clips with references and clips without need a folder each."
        )
    if (folder / LOCK).exists():  # this script has downloaded to it before
        return
    used = any(not path.name.startswith(".") for path in folder.iterdir())
    if used and (not sizes or holds_another_model(pack.files, sizes)):
        raise ClipError(f"{folder} holds other files, not this model. Give --model an empty folder, or leave it out.")


def download_missing(pack: Pack):
    """Fetch what is not there yet. A stopped download carries on where it was."""
    if not (missing(*pack) or engine_files()):
        return
    left = download_left(pack)
    if left:
        say(f"Downloading {max(left / 1e9, 0.1):.1f} GB to {pack.folder}, this once...")
    for place, files in ((ENGINE.parent, engine_files()), (pack.folder, missing(*pack))):
        if not files:
            continue
        place.mkdir(parents=True, exist_ok=True)
        with (place / LOCK).open("w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise ClipError(
                    f"Another command is downloading to {place}. Run this again when it is done."
                ) from error
            for file in missing(place, files):
                source = twin(file, place)
                if not (source and share(source, place / file.name)):
                    fetch(file, place, lock)
            if place == ENGINE.parent:
                unpack_engine()
    if left:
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
            raise ClipError(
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
        raise ClipError(f"{file.name} arrived damaged and was removed. Run the same command again to fetch it again.")
    part.rename(target)


def stay_awake(process: subprocess.Popen):
    """Keep the Mac from sleeping while this process lives. This ends by itself."""
    subprocess.Popen(["caffeinate", "-i", "-w", str(process.pid)], stdin=subprocess.DEVNULL)


def run_download(command: list[str], part: Path, file: Remote, lock) -> str:
    """Run curl once and return what went wrong, if anything did."""
    with tempfile.TemporaryFile("w+") as log:
        with subprocess.Popen(command, stdout=log, stderr=log, pass_fds=[lock.fileno()]) as process:
            stay_awake(process)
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


def unpack_engine():
    archive = ENGINE.parent / ENGINE_FILE.name
    with tempfile.TemporaryDirectory(dir=ENGINE.parent) as work:
        with tarfile.open(archive) as packed:
            packed.extractall(work, filter="data")
        found = next(Path(work).rglob("mlx-serve"), None)
        if not found:
            raise ClipError(f"The engine archive {archive} does not hold mlx-serve. Delete it and run this again.")
        if ENGINE.exists():
            shutil.rmtree(ENGINE)
        found.parent.rename(ENGINE)
        if not Path(work).exists():
            Path(work).mkdir()  # the archive had no folder of its own, so the work folder itself moved
    archive.unlink()


def save_clip(answer: dict, record: dict, folder: Path, stem: str) -> dict:
    """Save the clip and its settings under the next free number."""
    with tempfile.TemporaryDirectory(prefix="make-video-") as work:
        finished = encode_movie(answer, Path(work))
        try:
            return store(finished, record, folder, stem)
        except OSError as error:  # the disk filled up or went away: do not lose a long render
            rescue = Path(tempfile.mkdtemp(prefix="make-video-rescued-"))
            kept = store(finished, record, rescue, stem)["file"]
            raise ClipError(
                f"Cannot save in {folder}: {error.strerror}. The clip is safe in {kept}: move it."
            ) from error


def store(finished: Path, record: dict, folder: Path, stem: str) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    number = next_number(stem, (path.name for path in folder.iterdir()))
    while True:
        movie = folder / f"{stem}-{number:02d}-seed{record['seed']}.mp4"
        try:
            target = movie.open("xb")
            break
        except FileExistsError:  # another run took the name first
            number += 1
    try:
        with target, finished.open("rb") as source:
            shutil.copyfileobj(source, target)
        record = {"file": str(movie.resolve()), **record}
        settings = json.dumps(record, ensure_ascii=False, indent=2) + "\n"
        movie.with_suffix(".json").write_text(settings, encoding="utf-8")
    except BaseException:
        movie.unlink(missing_ok=True)
        raise
    return record


def encode_movie(answer: dict, work: Path) -> Path:
    """Join the raw frames and sound from the engine into an MP4 that any player opens."""
    movie, sound = work / "clip.mp4", work / "sound.wav"
    command = ["ffmpeg", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24"]
    command += ["-s", f"{answer['width']}x{answer['height']}", "-r", str(answer["fps"]), "-i", "-"]
    if answer.get("audio_data"):
        with wave.open(str(sound), "wb") as wav:
            wav.setnchannels(answer["audio_channels"])
            wav.setsampwidth(2)
            wav.setframerate(answer["audio_sample_rate"])
            wav.writeframes(base64.b64decode(answer["audio_data"]))
        command += ["-i", str(sound), "-c:a", "aac", "-b:a", "256k"]
    command += [
        "-vf",
        "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setparams=color_primaries=bt709:color_trc=bt709",
        "-c:v",
        "libx264",
        "-crf",
        "16",
    ]
    command += ["-preset", "slow", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]
    command += ["-metadata", "comment=AI-generated with MiniMax H3", "-movflags", "+faststart", str(movie)]
    done = run_tool(*command, input=base64.b64decode(answer["data"]))
    if done.returncode:
        raise ClipError(f"ffmpeg could not save the clip: {failure_reason(done.stderr.decode(errors='replace'))}.")
    return movie


# The model


@contextmanager
def running_engine(model: Path):
    """The engine as a private process that only this Mac can reach, stopped when the work is done."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    command = [str(ENGINE / "mlx-serve"), "--model", str(model.resolve()), "--serve", "--host", "127.0.0.1"]
    command += ["--port", str(port), "--no-plugins", "--log-file", "off"]
    with tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as log:
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log, stderr=log)
        try:
            stay_awake(process)
            wait_until_ready(process, port, log)
            yield port, lambda: read_log(log)
        finally:
            for stop in STOPS:  # a second Ctrl-C must not leave the engine running
                signal.signal(stop, signal.SIG_IGN)
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def read_log(log) -> str:
    log.seek(0)
    return log.read()


def wait_until_ready(process, port: int, log):
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        if process.poll() is not None:
            break
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            connection.request("GET", "/health")
            if connection.getresponse().status == 200:
                return
        except OSError:
            pass
        finally:
            connection.close()
        time.sleep(0.5)
    raise ClipError(f"The engine did not start: {failure_reason(read_log(log))}.")


def generate(port: int, body: dict, log) -> dict:
    """Send one request, report its progress and return the finished frames and sound."""
    connection = http.client.HTTPConnection(
        "127.0.0.1", port, timeout=None
    )  # one step can take an hour; a dead engine closes this
    try:
        data = json.dumps(body).encode()
        connection.request("POST", "/v1/video/generations", data, {"Content-Type": "application/json"})
        response = connection.getresponse()
        if response.status != 200:
            raise ClipError(f"The engine refused the request: {response.read(2000).decode(errors='replace')}")
        said, said_stage = 0.0, ""
        for line in response:
            if not line.startswith(b"data: {"):
                continue
            event = json.loads(line[6:])
            if event["type"] == "error":
                # The engine can give an old, wrong message here (seen in 26.12.6); its log has the true one.
                raise ClipError(f"The engine stopped: {event['message']}. Its log says: {failure_reason(log())}.")
            if event["type"] == "complete":
                return event
            stage = event.get("stage", "")
            if stage != said_stage or time.monotonic() - said >= PROGRESS_SECONDS:
                count = f" {event['step']} of {event['total']}" if event.get("total") else ""
                say(f"  {stage}{count}")
                said, said_stage = time.monotonic(), stage
    except (OSError, http.client.HTTPException) as error:
        raise ClipError(f"The engine stopped without an answer: {failure_reason(log())}.") from error
    finally:
        connection.close()
    raise ClipError(f"The engine stopped without an answer: {failure_reason(log())}.")


# Commands


def say(message: str):
    print(message, file=sys.stderr, flush=True)


def chosen_pack(args) -> Pack:
    """The model that can do what is asked, in the folder that is asked for."""
    pack = REFERENCES_MODEL if args.ref_image or args.ref_video or args.ref_audio else FRAMES_MODEL
    return pack._replace(folder=args.model) if args.model else pack


def prepare_references(args, frames: int, size: tuple[int, int], prompt: str) -> tuple[dict, list[str]]:
    """Read the reference files; return them with their labels, and notes on them."""
    images = [load_reference_picture(path) for path in args.ref_image]
    videos, used, audios, notes = [], [], [], []
    for path in args.ref_video:
        pictures = load_reference_video(path, frames, size)
        seconds = len(pictures) / FPS
        if (length := picture_length(path)) > seconds + 1.5 / FPS:
            notes.append(f"Only the first {seconds:.2f} of the {length:.2f} s of {path} are used.")
        if is_hdr(path):
            notes.append(f"{path} is an HDR video, so its colours may come out pale. Export it as SDR for true ones.")
        # The engine does not cut a sound to its pictures, so this does.
        sound = load_sound(path, seconds) if args.ref_video_sound else b""
        if args.ref_video_sound and not sound:
            notes.append(f"{path} has no sound.")
        videos.append((pictures, as_wav(sound) if sound else None))
        used.append((path.resolve(), bool(sound)))
    for path in args.ref_audio:
        sound = load_sound(path)
        if not sound:
            raise ClipError(f"{path} has no sound that ffmpeg can read.")
        check_shortest(path, sound_seconds(sound))
        audios.append(sound)
    check_longest("video", [len(pictures) / FPS for pictures, _ in videos])
    check_longest("audio", [sound_seconds(sound) for sound in audios])
    audios = [as_wav(sound) for sound in audios]
    check_request_size([*images, *audios, *(data for pictures, sound in videos for data in (*pictures, sound or b""))])
    labels = reference_labels(
        [path.resolve() for path in args.ref_image], used, [path.resolve() for path in args.ref_audio]
    )
    references = {"images": images, "videos": videos, "audios": audios, "labels": labels}
    return references, notes + label_notes(prompt, labels)


def shape_guide(args, pictures: dict):
    """The picture whose shape the clip takes, if there is one."""
    if args.ref_video and not args.size:
        with tempfile.TemporaryDirectory(prefix="make-video-") as work:
            return load_picture(last_frame(args.ref_video[0], Path(work)))
    return pictures["first"] or pictures["last"]


def prepare_inputs(args) -> dict:
    """Test everything a run needs except the model, and return it."""
    check_tools()
    check_folder(args.folder)
    prompt = read_prompt(args.prompt, args.prompt_file)
    check_counts(image=len(args.ref_image), video=len(args.ref_video), audio=len(args.ref_audio))
    with_references = bool(args.ref_image or args.ref_video or args.ref_audio)
    if with_references and (args.first or args.last):
        raise ClipError(
            "--first and --last do not work with references. Give the picture with --ref-image, "
            "and say in the prompt that the shot begins from it, or ends on it."
        )
    if args.ref_video_sound and not args.ref_video:
        raise ClipError("--ref-video-sound needs a --ref-video.")
    for path in (*args.ref_image, *args.ref_video, *args.ref_audio):
        if not path.is_file():
            raise ClipError(f"There is no file at {path}.")
    if REFERENCE_FIELDS[0] in prompt and not with_references:
        raise ClipError(f'The prompt has a "{REFERENCE_FIELDS[0]}" part, but no reference is given.')
    pictures = {name: load_picture(path) if (path := getattr(args, name)) else None for name in ("first", "last")}
    guide = shape_guide(args, pictures)
    size = parse_size(args.size or (shape_of(*guide.size) if guide else "wide"), args.quality)
    frames = frames_for(args.seconds)
    check_total(frames, size)
    seconds = frames / FPS
    check_shots(prompt, seconds)
    notes = prompt_notes(prompt, REFERENCE_FIELDS if with_references else FIELDS)
    for name, image in pictures.items():
        if image and (lost := part_cut_off(image.size, size)) >= 0.05:
            notes.append(f"The {name} picture has another shape: {lost:.0%} of it, at its edges, is cut off.")
        if image and (image.width < size[0] * 0.75 or image.height < size[1] * 0.75):
            notes.append(f"The {name} picture is smaller than the clip and will look soft.")
    references, reference_notes = (
        prepare_references(args, frames, size, prompt) if with_references else (NO_REFERENCES, [])
    )
    return {
        "prompt": with_pictures(prompt, seconds, bool(pictures["first"]), bool(pictures["last"])),
        "stem": file_stem(args.name or prompt),
        "size": size,
        "frames": frames,
        "quality": args.quality,
        "detail": args.ref_detail,
        "seeds": choose_seeds(args.seeds, args.count, lambda: secrets.randbits(32)),
        "notes": notes + reference_notes,
        **{name: fill_frame(image, size) if image else None for name, image in pictures.items()},
        **references,
    }


def describe(inputs: dict) -> str:
    width, height = inputs["size"]
    return f"{width}x{height}, {inputs['frames'] / FPS:.2f} s, {inputs['quality']} quality"


def report(inputs: dict):
    for label, path in inputs["labels"].items():
        say(f"<{label}> is {path}")
    for note in inputs["notes"]:
        say(f"Note: {note}")


def check(args) -> dict:
    inputs = prepare_inputs(args)
    pack = chosen_pack(args)
    left = download_left(pack)
    report(inputs)
    ready = not (missing(*pack) or engine_files())
    found = "Model found." if ready else f"The first run will download {left / 1e9:.1f} GB to {pack.folder}."
    say(f"Inputs are valid: {describe(inputs)}. {found}")
    return {
        "size": inputs["size"],
        "seconds": round(inputs["frames"] / FPS, 2),
        "prompt": inputs["prompt"],
        "references": inputs["labels"],
        "notes": inputs["notes"],
        "download_gb": round(left / 1e9, 1),
    }


def make(args) -> dict:
    """Make one clip for each seed."""
    inputs = prepare_inputs(args)
    pack = chosen_pack(args)
    report(inputs)
    download_missing(pack)
    made = []
    say(f"Starting the engine: {describe(inputs)}")
    with running_engine(pack.folder) as (port, log):
        for index, seed in enumerate(inputs["seeds"], 1):
            say(f"Clip {index} of {len(inputs['seeds'])}, seed {seed}")
            started = time.monotonic()
            answer = generate(port, request_body(inputs, seed), log)
            record = {
                "seed": seed,
                "width": answer["width"],
                "height": answer["height"],
                "frames": answer["frames"],
                "seconds": round(answer["frames"] / FPS, 2),
                "quality": args.quality,
                **QUALITY[args.quality],
                "prompt": inputs["prompt"],
                "first": str(args.first.resolve()) if args.first else None,
                "last": str(args.last.resolve()) if args.last else None,
                "references": inputs["labels"],
                "ref_detail": args.ref_detail if inputs["images"] else None,
                "consent": args.consent,
                "model": pack.folder.name,
                "engine": ENGINE.name,
                "render_seconds": round(time.monotonic() - started),
                "made": datetime.now().astimezone().isoformat(timespec="seconds"),
            }
            made.append(save_clip(answer, record, args.folder, inputs["stem"]))
            say(f"Saved {made[-1]['file']} (took {record['render_seconds'] / 60:.1f} min)")
    return {"clips": made}


def look(args) -> dict:
    """Save a sheet of frames from a clip, or one full frame, for someone who cannot play it."""
    check_tools()
    if not args.clip.is_file():
        raise ClipError(f"There is no clip at {args.clip}.")
    length = picture_length(args.clip)
    if args.at is not None and not 0 <= args.at < length:
        raise ClipError(f"--at must be from 0 to {length:.2f}, the length of the clip in seconds.")
    folder = args.folder or Path(tempfile.gettempdir()) / "make-video"
    check_folder(folder)
    folder.mkdir(parents=True, exist_ok=True)
    if args.at is None:
        picture = folder / f"{args.clip.stem}-sheet.png"
        pick = f"fps={12 / length},scale=480:480:force_original_aspect_ratio=decrease,tile=3x4:padding=6"
        options = ["-i", args.clip, "-vf", pick]
    else:
        picture = folder / f"{args.clip.stem}-at-{args.at:g}s.png"
        options = ["-ss", max(0, min(args.at, length - 1.5 / FPS)), "-i", args.clip]
    unfinished = picture.with_suffix(".part.png")
    done = run_tool("ffmpeg", "-v", "error", *options, "-frames:v", "1", "-y", unfinished)
    if done.returncode or not unfinished.exists():
        raise ClipError(f"ffmpeg could not read {args.clip}: {failure_reason(done.stderr.decode(errors='replace'))}.")
    unfinished.replace(picture)
    sound = run_tool("ffmpeg", "-i", args.clip, "-vn", "-af", "volumedetect", "-f", "null", "-").stderr.decode()
    levels = dict(re.findall(r"(mean|max)_volume: (-?[\d.]+) dB", sound))
    say(f"{length:.2f} s. Sound: " + (f"loudest {levels['max']} dB, mean {levels['mean']} dB" if levels else "none"))
    say(f"Saved {picture}" + ("" if args.at is not None else f": 12 frames, one every {length / 12:.2f} s"))
    return {"picture": str(picture.resolve()), "seconds": length, "sound_db": {k: float(v) for k, v in levels.items()}}


def positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return value


def parse(argv=None):
    parser = argparse.ArgumentParser(
        prog="clip.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    shared = argparse.ArgumentParser(add_help=False)
    prompt = shared.add_mutually_exclusive_group(required=True)
    prompt.add_argument("--prompt", help="what happens in the clip and what is heard")
    prompt.add_argument("--prompt-file", type=Path, help="text file holding the prompt")
    shared.add_argument("--first", type=Path, metavar="FILE", help="picture to start on, or a clip to carry on from")
    shared.add_argument("--last", type=Path, metavar="FILE", help="picture to end on")
    for kind, about in (
        ("image", "picture of a person, thing, place or style to copy: <Picture 1> in the prompt"),
        ("video", "video to change, carry on, or copy a look or movement from: <Video 1>"),
        ("audio", "voice, music or sound to copy: <Audio 1>; a video gives its sound"),
    ):
        repeat = f"{about}; repeat for more, up to {MAX_REFERENCES[kind]}"
        shared.add_argument(f"--ref-{kind}", type=Path, metavar="FILE", action="append", default=[], help=repeat)
    shared.add_argument("--ref-video-sound", action="store_true", help="use the sound of the reference videos as well")
    shared.add_argument(
        "--ref-detail",
        choices=("match", "max"),
        default="match",
        help="reference pictures at the size of the clip, or as large as the model takes, which is slower (default: match)",
    )
    shared.add_argument(
        "--consent", metavar="WHO", help="who agreed, when a reference is a real person; kept in the JSON"
    )
    shared.add_argument("--seconds", type=float, default=5, help=f"{MIN_SECONDS} to {MAX_SECONDS} (default: 5)")
    shared.add_argument("--size", help=f"{', '.join(SIZES)}, or WIDTHxHEIGHT (default: the picture's shape, or wide)")
    shared.add_argument("--quality", choices=QUALITY, default="standard", help="default: standard")
    count = shared.add_mutually_exclusive_group()
    count.add_argument("--count", type=positive, default=1, help="clips to make, with random seeds (default: 1)")
    count.add_argument("--seeds", type=int, nargs="+", help="make one clip for each of these seeds")
    shared.add_argument("--name", help="start of the file names (default: the first words of the description)")
    shared.add_argument("--folder", type=Path, default=LIBRARY, help=f"where to save (default: {LIBRARY})")
    shared.add_argument(
        "--model", type=Path, help=f"model folder; missing files are downloaded (default: one in {SHARE / 'models'})"
    )
    output = argparse.ArgumentParser(add_help=False)
    output.add_argument("--json", action="store_true", help="print the result as JSON on standard output")
    commands = parser.add_subparsers(required=True, metavar="COMMAND")

    def add(name, action, help_text, *parents):
        command = commands.add_parser(name, help=help_text, description=help_text, parents=[*parents, output])
        command.set_defaults(action=action)
        return command

    add("make", make, "[Mutates] Make clips from a description, and from pictures if given", shared)
    add("check", check, "Check the model and the inputs of make; makes nothing", shared)
    looking = add("look", look, "Save frames of a clip as one picture to look at")
    looking.add_argument("clip", type=Path)
    looking.add_argument("--at", type=float, metavar="SECONDS", help="save this one frame at full size instead")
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
    except ClipError as error:
        say(f"Error: {error}")
        return 1
    except KeyboardInterrupt:
        say("Stopped. Finished clips are saved.")
        return 130
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
