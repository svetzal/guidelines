#!/usr/bin/env -S uv run --locked --script
# /// script
# requires-python = ">=3.13,<3.14"
# dependencies = ["mflux==0.25.0", "huggingface-hub"]
# ///
"""Make and edit images on this Mac with FLUX 3 Image Klein.

  picture.py make --prompt "A red canoe on a still lake at dawn, mist, photograph"
  picture.py make --prompt-file poster.txt --size portrait --count 4 --name poster
  picture.py edit photo.jpg --prompt "The same porch at night, lit by paper lanterns"
  picture.py edit dog.png scarf.png --prompt "The dog from the first image wearing the scarf"
  picture.py check photo.jpg --prompt-file night.txt      test the inputs; makes nothing

Images are numbered and never overwritten. The settings that made each one, with its
seed, are saved beside it as JSON. The image file itself carries no prompt or file paths.
The first run downloads the model, 9.9 GB. After that, nothing here uses the network.
"""

import argparse
import fcntl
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
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

LIBRARY = Path.home() / "Pictures" / "FLUX"
MODEL = Path.home() / ".local" / "share" / "make-image" / "models" / "flux-3-image-klein-mflux-q8"
SIZES = {
    "square": (1024, 1024),
    "landscape": (1248, 832),
    "portrait": (832, 1248),
    "wide": (1360, 768),
    "tall": (768, 1360),
}
STEP = 16
MIN_SIDE, MAX_SIDE = 256, 4096
MAX_PIXELS = 2048 * 2048
EDIT_PIXELS = 1024 * 1024
MAX_IMAGES = 10
SPARE_GB = 2  # disk space to leave free after a download
PROGRESS_SECONDS = 30
LOCK = ".download.lock"
# The model reads 4096 tokens and silently drops the rest. Some go to the chat template around the prompt.
MAX_TOKENS = 4096 - 32


class Model(NamedTuple):
    """Files from one fixed version of a public Hugging Face repository."""

    folder: str
    repository: str
    revision: str
    gigabytes: float
    files: tuple[str, ...]


FLUX = Model(
    folder="",
    repository="mflux-community/flux-3-image-klein-mflux-q8",
    revision="7e46237dea3999a9792959f5e000aeb1b9f9e7df",
    gigabytes=9.9,
    files=(
        "text_encoder/0.safetensors",
        "text_encoder/1.safetensors",
        "text_encoder/chat_template.jinja",
        "text_encoder/model.safetensors.index.json",
        "text_encoder/tokenizer.json",
        "text_encoder/tokenizer_config.json",
        "transformer/0.safetensors",
        "transformer/1.safetensors",
        "transformer/2.safetensors",
        "transformer/model.safetensors.index.json",
        "vae/0.safetensors",
        "vae/model.safetensors.index.json",
    ),
)


class PictureError(Exception):
    """A problem the user can fix; the message says how."""


# Decisions over plain data


def parse_size(text: str) -> tuple[int, int]:
    """A named shape, or WIDTHxHEIGHT."""
    if text in SIZES:
        return SIZES[text]
    match = re.fullmatch(r"(\d+)x(\d+)", text.lower())
    if not match:
        raise PictureError(f'Size "{text}" is not known. Use {", ".join(SIZES)}, or WIDTHxHEIGHT such as 1280x720.')
    width, height = int(match[1]), int(match[2])
    if width % STEP or height % STEP:
        near = "x".join(str(max(STEP, round(side / STEP) * STEP)) for side in (width, height))
        raise PictureError(f"Width and height must be multiples of {STEP}. The nearest to {text} is {near}.")
    if not (MIN_SIDE <= min(width, height) and max(width, height) <= MAX_SIDE):
        raise PictureError(f"Each side must be from {MIN_SIDE} to {MAX_SIDE} pixels, not {text}.")
    if width * height > MAX_PIXELS:
        raise PictureError(f"{text} is too large. The most is {MAX_PIXELS:,} pixels, such as 2048x2048.")
    return width, height


def fit_within(width: int, height: int, pixels: int) -> tuple[int, int]:
    """The same shape with at most this many pixels; never larger than the original."""
    scale = min(1.0, math.sqrt(pixels / (width * height)))
    return max(1, int(width * scale)), max(1, int(height * scale))


def file_stem(text: str) -> str:
    """A short, plain file name from a title or the first words of a prompt."""
    words = re.findall(r"[^\W_]+", text.lower())
    return "-".join(words[:6])[:60] or "image"


def next_number(stem: str, filenames) -> int:
    # The disk ignores case, so a renamed "Poster-01" also counts for "poster".
    pattern = re.compile(re.escape(stem) + r"-(\d+)-seed\d+\.", re.IGNORECASE)
    return max((int(match[1]) for name in filenames if (match := pattern.match(name))), default=0) + 1


def choose_seeds(seeds: list[int] | None, count: int, draw) -> list[int]:
    chosen = seeds or [draw() for _ in range(count)]
    if not all(0 <= seed < 2**32 for seed in chosen):
        raise PictureError("Seeds must be whole numbers from 0 to 4294967295.")
    return chosen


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
        raise PictureError(
            f"The model files need {left:.1f} GB more and {SPARE_GB} GB to spare, but only {free:.1f} GB of disk is free."
        )
    return round(left, 1)


# Files


def read_prompt(text: str | None, path: Path | None) -> str:
    if path:
        try:
            text = path.read_text(encoding="utf-8-sig")
        except OSError as error:
            raise PictureError(f"Cannot read {path}: {error.strerror}.") from error
        except UnicodeDecodeError as error:
            raise PictureError(f"{path} is not UTF-8 text. Save it again as UTF-8.") from error
    prompt = (text or "").strip()
    try:
        prompt.encode("utf-8")
    except UnicodeEncodeError as error:
        raise PictureError("The prompt is not UTF-8 text. Put it in a UTF-8 file and use --prompt-file.") from error
    if not prompt:
        raise PictureError("The prompt is empty. Describe the finished image: subject, setting, light and style.")
    return prompt


def check_folder(folder: Path):
    """Find out now, not after a long render, that nothing can be saved here."""
    nearest = next(path for path in (folder.absolute(), *folder.absolute().parents) if path.exists())
    if not nearest.is_dir():
        raise PictureError(f"Cannot save in {folder}: {nearest} is a file, not a folder.")
    if not os.access(nearest, os.W_OK | os.X_OK):
        raise PictureError(f"Cannot save in {folder}: no permission to write in {nearest}.")


def drive_of(path: Path) -> str | None:
    """The name of the external drive that a path is on, if it is on one."""
    return path.parts[2] if path.parts[:2] == ("/", "Volumes") and len(path.parts) > 2 else None


def check_attached(folder: Path):
    """The models may be behind a link to an external drive. Without it, stop: a download must not take their place."""
    place = folder.resolve()
    drive = drive_of(place)
    if drive and not Path("/Volumes", drive).is_dir():
        raise PictureError(
            f'The model files are on the drive "{drive}", which is not attached. Attach it and run this again. '
            "Nothing was downloaded."
        )
    for link in (folder, *folder.parents):
        if link.is_symlink() and not link.exists():
            raise PictureError(f"{link} is a link to {link.readlink()}, which is not there. Nothing was downloaded.")


def missing_files(folder: Path, model: Model) -> list[str]:
    check_attached(folder)
    paths = {name: folder / model.folder / name for name in model.files}
    return [name for name, path in paths.items() if not path.is_file() or not path.stat().st_size]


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
        raise PictureError(f"There is no model folder {folder}. Create it to download into it, or leave out --model.")
    used = any(not path.name.startswith(".") for path in folder.iterdir())
    known = (folder / LOCK).exists() or any(len(missing_files(folder, model)) < len(model.files) for model in needed)
    if used and not known:
        raise PictureError(f"{folder} holds other files and no model. Give --model an empty folder, or leave it out.")


def missing_gigabytes(folder: Path, needed: tuple[Model, ...]) -> float:
    """How much a run would download first: 0 when every model file is there."""
    if not any(missing_files(folder, model) for model in needed):
        return 0
    if folder != MODEL:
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
            raise PictureError(
                f"Another command is downloading to {folder}. Run this again when it is done."
            ) from error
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
        raise PictureError(
            f"The download from huggingface.co/{model.repository} did not finish: {reason}. "
            "Once that is put right, run the same command again; it fetches only the files still missing."
        )


def count_tokens(model: Path, prompt: str) -> int:
    from tokenizers import Tokenizer

    path = model / "text_encoder" / "tokenizer.json"
    try:
        tokenizer = Tokenizer.from_file(str(path))
    except Exception as error:  # the library raises nothing more specific
        raise PictureError(f"The model file {path} is damaged: {error}. Restore the model folder.") from error
    return len(tokenizer.encode(prompt).ids)


def load_image(path: Path):
    """The picture as a viewer shows it: upright, in sRGB, with any transparency on white."""
    from io import BytesIO

    from PIL import Image, ImageCms, ImageOps

    try:
        with Image.open(path) as opened:
            profile = opened.info.get("icc_profile")
            image = ImageOps.exif_transpose(opened)
            image.load()
    except FileNotFoundError as error:
        raise PictureError(f"There is no image at {path}.") from error
    except Image.DecompressionBombError as error:
        raise PictureError(f"{path} has too many pixels to open safely. Make it smaller first.") from error
    except OSError as error:
        raise PictureError(
            f'Cannot read {path} as an image. To convert it: sips -s format png "{path}" --out converted.png'
        ) from error
    if image.mode.startswith("I;16"):
        image = image.point(lambda value: value / 256).convert("L")
    elif image.mode in ("I", "F"):
        raise PictureError(f"{path} stores raw measurements, not a picture. Export it as an ordinary PNG first.")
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


def check_length(model: Path, prompt: str) -> int:
    tokens = count_tokens(model, prompt)
    if tokens > MAX_TOKENS:
        raise PictureError(f"The prompt is {tokens} tokens; the model reads at most {MAX_TOKENS}. Shorten it.")
    return tokens


def prepare_inputs(args) -> dict:
    """Test everything a run needs except the model, and return it."""
    from PIL import Image

    check_folder(args.folder)
    prompt = read_prompt(args.prompt, args.prompt_file)
    if len(args.images) > MAX_IMAGES:
        raise PictureError(f"The model takes at most {MAX_IMAGES} images, not {len(args.images)}.")
    if args.full_size and len(args.images) > 1:
        raise PictureError("--full-size works with one image. With several, the model always uses 1 megapixel of each.")
    limit = MAX_PIXELS if args.full_size else EDIT_PIXELS
    images = []
    for path in args.images:
        image = load_image(path)
        fitted = fit_within(*image.size, limit)
        if min(fitted) < 64:
            raise PictureError(f"{path} is too small or too narrow. Each side needs at least 64 pixels at 1 megapixel.")
        images.append(image if fitted == image.size else image.resize(fitted, Image.Resampling.LANCZOS))
    size = parse_size(args.size) if args.size else None
    if not size and not images:
        size = SIZES["square"]
    return {
        "prompt": prompt,
        "images": images,
        "size": size,
        "seeds": choose_seeds(args.seeds, args.count, lambda: secrets.randbits(32)),
    }


def write_new(path: Path, data: bytes):
    """Write a file that must not exist yet, and leave nothing behind on failure."""
    with path.open("xb") as file:
        try:
            file.write(data)
        except BaseException:
            path.unlink()
            raise


def save_picture(image, record: dict, folder: Path, stem: str) -> dict:
    """Save the image and its settings under the next free number."""
    from io import BytesIO

    data = BytesIO()
    image.save(data, format="PNG")
    try:
        folder.mkdir(parents=True, exist_ok=True)
        number = next_number(stem, (path.name for path in folder.iterdir()))
        while True:
            picture = folder / f"{stem}-{number:02d}-seed{record['seed']}.png"
            try:
                write_new(picture, data.getvalue())
                break
            except FileExistsError:  # another run took the name first
                number += 1
        record = {"file": str(picture.resolve()), **record}
        settings = json.dumps(record, ensure_ascii=False, indent=2) + "\n"
        picture.with_suffix(".json").write_text(settings, encoding="utf-8")
    except OSError as error:
        raise PictureError(f"Cannot save in {folder}: {error.strerror}.") from error
    return record


# The model


def load_model(model: Path, editing: bool):
    # Everything comes from the local model folder; only download_missing uses the network.
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ.setdefault("TQDM_MININTERVAL", "10")
    from mflux.models.common.config import ModelConfig
    from mflux.models.flux3.variants import Flux3Klein, Flux3KleinEdit

    kind = Flux3KleinEdit if editing else Flux3Klein
    return kind(model_config=ModelConfig.flux3_image_klein(), model_path=str(model))


def generate(flux, inputs: dict, seed: int, references: list[Path]):
    from mflux.utils.exceptions import StopImageGenerationException

    options = {"seed": seed, "prompt": inputs["prompt"]}
    if references:
        options["image_paths"] = references
    if inputs["size"]:
        options["width"], options["height"] = inputs["size"]
    try:
        return flux.generate_image(**options).image
    except StopImageGenerationException as error:  # mflux's name for Ctrl-C
        raise KeyboardInterrupt from error


# Commands


def say(message: str):
    print(message, file=sys.stderr, flush=True)


def check(args) -> dict:
    inputs = prepare_inputs(args)
    left = missing_gigabytes(args.model, (FLUX,))
    tokens = None if missing_files(args.model, FLUX) else check_length(args.model, inputs["prompt"])
    size = "x".join(map(str, inputs["size"])) if inputs["size"] else "the shape of the first image"
    if left:
        say(f"Inputs are valid. Size: {size}. The first run will download {left:g} GB to {args.model}.")
        say("The length of the prompt can only be checked after that.")
    else:
        say(f"Model found and inputs are valid. Prompt: {tokens} tokens. Size: {size}.")
    return {"tokens": tokens, "size": inputs["size"], "images": len(inputs["images"]), "download_gb": left}


def make(args) -> dict:
    """Make one image for each seed, from the prompt and any images given."""
    inputs = prepare_inputs(args)
    download_missing(args.model, (FLUX,))
    check_length(args.model, inputs["prompt"])
    stem = file_stem(args.name or inputs["prompt"])
    say("Loading the model...")
    flux = load_model(args.model, editing=bool(inputs["images"]))
    made = []
    with tempfile.TemporaryDirectory(prefix="make-image-") as work:
        references = [Path(work) / f"{index}.png" for index in range(len(inputs["images"]))]
        for path, image in zip(references, inputs["images"], strict=True):
            image.save(path)
        for index, seed in enumerate(inputs["seeds"], 1):
            say(f"Image {index} of {len(inputs['seeds'])}, seed {seed}")
            started = time.monotonic()
            image = generate(flux, inputs, seed, references)
            record = {
                "seed": seed,
                "width": image.width,
                "height": image.height,
                "prompt": inputs["prompt"],
                "images": [str(path.resolve()) for path in args.images],
                "full_size": args.full_size,
                "model": args.model.name,
                "seconds": round(time.monotonic() - started, 1),
                "made": datetime.now().astimezone().isoformat(timespec="seconds"),
            }
            made.append(save_picture(image, record, args.folder, stem))
            say(f"Saved {made[-1]['file']} ({image.width}x{image.height}, {record['seconds']:g} s)")
    return {"images": made}


def positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return value


def parse(argv=None):
    parser = argparse.ArgumentParser(
        prog="picture.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    shared = argparse.ArgumentParser(add_help=False)
    prompt = shared.add_mutually_exclusive_group(required=True)
    prompt.add_argument("--prompt", help="description of the finished image")
    prompt.add_argument("--prompt-file", type=Path, help="text file holding the prompt")
    shared.add_argument("--size", help=f"{', '.join(SIZES)}, or WIDTHxHEIGHT in multiples of {STEP}")
    count = shared.add_mutually_exclusive_group()
    count.add_argument("--count", type=positive, default=1, help="images to make, with random seeds (default: 1)")
    count.add_argument("--seeds", type=int, nargs="+", help="make one image for each of these seeds")
    shared.add_argument(
        "--model", type=Path, default=MODEL, help=f"model folder; missing files are downloaded (default: {MODEL})"
    )
    shared.add_argument("--json", action="store_true", help="print the result as JSON on standard output")
    saving = argparse.ArgumentParser(add_help=False)
    saving.add_argument("--name", help="start of the file names (default: the first words of the prompt)")
    saving.add_argument("--folder", type=Path, default=LIBRARY, help=f"where to save (default: {LIBRARY})")
    full_size = argparse.ArgumentParser(add_help=False)
    full_size.add_argument(
        "--full-size",
        action="store_true",
        help="use the image at up to 4 megapixels instead of 1; one image only, much slower",
    )
    commands = parser.add_subparsers(required=True, metavar="COMMAND")

    def add(name, action, help_text, *parents):
        command = commands.add_parser(name, help=help_text, description=help_text, parents=[shared, *parents])
        command.set_defaults(action=action, images=[], full_size=False)
        return command

    add("make", make, "[Mutates] Make images from a description", saving)
    editing = add(
        "edit", make, "[Mutates] Make new images from existing ones, which stay as they are", saving, full_size
    )
    editing.add_argument("images", type=Path, nargs="+", metavar="IMAGE", help=f"1 to {MAX_IMAGES} images")
    checking = add("check", check, "Check the model and inputs of either command; makes nothing", saving, full_size)
    checking.add_argument("images", type=Path, nargs="*", metavar="IMAGE", help="images to edit, if any")
    return parser.parse_args(argv)


def main() -> int:
    args = parse()
    # A shell starts background jobs with Ctrl-C ignored, and a timeout sends TERM. Both must stop cleanly.
    for stop in (signal.SIGINT, signal.SIGTERM):
        signal.signal(stop, signal.default_int_handler)
    try:
        result = args.action(args)
    except PictureError as error:
        say(f"Error: {error}")
        return 1
    except KeyboardInterrupt:
        say("Stopped. Finished images are saved.")
        return 130
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
