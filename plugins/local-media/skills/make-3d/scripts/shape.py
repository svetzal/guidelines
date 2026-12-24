#!/usr/bin/env -S uv run --locked --script
# /// script
# requires-python = ">=3.13,<3.14"
# dependencies = [
#     "numpy>=2.3,<3",
#     "pillow>=13,<14",
#     "pyobjc-framework-quartz>=12,<13",
#     "pyobjc-framework-vision>=12,<13",
#     "scikit-image>=0.26,<1",
#     "scipy>=1.16,<2",
# ]
# ///
"""Turn a picture of one object into a 3D model on this Mac, with TRELLIS.2.

  shape.py make fox.png --name fox                       a coloured model, as a GLB file
  shape.py make fox.png --quality draft --count 3        quick tries with other seeds
  shape.py check fox.png                                 test the picture and show its cut-out; makes nothing
  shape.py look fox-01-seed7.glb                         the model from eight sides, as one picture
  shape.py look fox-01-seed7.glb --turn 120 --tilt 20    one side, larger
  shape.py export fox-01-seed7.glb --to 3mf --height 80  a closed solid to print, 80 mm high
  shape.py export fox-01-seed7.glb --to usdz             to view in the Finder or on an iPhone

Models are numbered and never overwritten. The settings that made each one, with its seed, are
saved beside it as JSON. The first run downloads the model, 9.6 GB, and its engine. After that,
nothing here uses the network.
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
from contextlib import contextmanager
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import NamedTuple

LIBRARY = Path.home() / "Documents" / "3D Models"
PREVIEWS = Path(tempfile.gettempdir()) / "make-3d"
SHARE = Path.home() / ".local" / "share" / "make-3d"
QUALITY = {
    "draft": {"resolution": 512},
    "standard": {"resolution": 1024},
    "best": {"resolution": 1536},
}
FINISH = {  # how the surface takes the light; the model itself gives the whole object about one shine
    "natural": {},
    "satin": {"roughness_scale": 0.7},
    "gloss": {"roughness_scale": 0.4, "clearcoat": 1.0},
}
FACES = 10_000, 2_000_000
TEXTURES = (512, 1024, 2048, 4096)
SMALL_SUBJECT = 500  # pixels along the longest side; the model sees 1024
MAX_SIDE = 2048  # of the picture that is sent
SOLID = 128  # an alpha above this is part of the subject
SHEET = ((0, 5), (45, 15), (90, 5), (135, 15), (180, 5), (270, 5), (20, 70), (200, -60))  # turn and tilt of each view
VIEW = 480  # pixels along each side of a view
MOVIES = {".mp4", ".mov", ".m4v", ".mkv", ".webm"}
SPARE_GB = 5  # disk space to leave free after a download
PROGRESS_SECONDS = 30
RETRY_SECONDS = (2, 10, 30, 60, 120, 120)  # waits between tries that bring nothing, before giving up
LOCK = ".make-3d.lock"  # its own name: it also shows that this script filled a folder
PART = ".part"
STOPS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)


class Remote(NamedTuple):
    """One file of a fixed version, with what proves that it arrived whole."""

    name: str
    url: str
    size: int
    sha256: str


class Pack(NamedTuple):
    """A model: a folder and the files it must hold."""

    folder: Path
    files: tuple[Remote, ...]


HUB = "https://huggingface.co/ddalcu/TRELLIS.2-4B-MLX-Serve-8bit/resolve/2bb5c0e7999b0e44c476af70768686da4ae1a240/"


def remotes(hub: str, *files: tuple[str, int, str]) -> tuple[Remote, ...]:
    return tuple(Remote(name, hub + name, size, sha256) for name, size, sha256 in files)


MODEL = Pack(
    SHARE / "models" / "trellis2-4b-mlx-serve-8bit",
    remotes(
        HUB,
        (
            "microsoft/TRELLIS-image-large/ckpts/ss_dec_conv3d_16l8_fp16.json",
            245,
            "646781293f1cda74720de85d1cef50a957fb4aebd9a4bd014e454e32f2330ac5",
        ),
        (
            "ckpts/slat_flow_img2shape_dit_1_3B_1024_bf16.json",
            569,
            "aeafbde01403810ce1e94e01950b343d3264237199afa061dbe16d6970340eb4",
        ),
        (
            "ckpts/slat_flow_img2shape_dit_1_3B_512_bf16.json",
            569,
            "7a442f900efcb611a1c743a115857a0d4256b88187dae4b296e892b9ffe30614",
        ),
        (
            "ckpts/slat_flow_imgshape2tex_dit_1_3B_1024_bf16.json",
            569,
            "e5c094ac836b7d6f2201e5deae6226e0c74d836ee6ffdbb6e238e5e20fb838a5",
        ),
        (
            "ckpts/slat_flow_imgshape2tex_dit_1_3B_512_bf16.json",
            569,
            "6125cb2296ce1d625062beeb652be46a637c25510394bae0a2ebacf4d7caa837",
        ),
        (
            "ckpts/ss_flow_img_dit_1_3B_64_bf16.json",
            578,
            "a384f8763027a0253b436b96503f035a124949c6500c238f8183d0bea01fde63",
        ),
        (
            "ckpts/shape_dec_next_dc_f16c32_fp16.json",
            686,
            "4a404793e81704ecd9bc2dd7292cff7677353693ad8f193d0372f8c6498d9d14",
        ),
        (
            "ckpts/tex_dec_next_dc_f16c32_fp16.json",
            709,
            "9ba22595606a2a1d890145b0ec7185bcd0508f48310b83ccaeb9586ebdc48f6f",
        ),
        ("dinov3/config.json", 744, "ddff6baae91342d13e32be99bc6f20423b243c09eb4a58541c9c9ea0d17d7847"),
        ("LICENSE", 1_140, "d9a1b1e30d633d5732ea18e3cba9538d293ebc53e1a9e4e96ab739e0c5c4f1cb"),
        ("pipeline.json", 4_186, "222c359ab1ed9bc6735a640a34f95d47f8681b9bc4aaa101bfb80274676253c6"),
        ("dinov3/LICENSE.md", 7_503, "25d122eb8f5b880fd23c736fb6ea8018ee45c12237e00b8a86d14c653904999e"),
        (
            "microsoft/TRELLIS-image-large/ckpts/ss_dec_conv3d_16l8_fp16.safetensors",
            147_591_972,
            "1c76d4a40519aa2d711cc263a8404105231ac26db31d946bed48b84fee79009a",
        ),
        ("dinov3/model.safetensors", 606_300_359, "b851c21a503de1a07b720ee5f6005bb4a85251141a56160be0d7159f5d2c9ddc"),
        (
            "ckpts/tex_dec_next_dc_f16c32_fp16.safetensors",
            948_458_812,
            "97ea69addea2ecd9312910f5f548234665eef51c088386180b7cd5b258645e3c",
        ),
        (
            "ckpts/shape_dec_next_dc_f16c32_fp16.safetensors",
            948_490_494,
            "e3b718d3e43e4f8780e9a24ac6fff231811a67e3b058e336e10fe654c911d581",
        ),
        (
            "ckpts/ss_flow_img_dit_1_3B_64_bf16.safetensors",
            1_390_076_993,
            "3d4714fbf65af84c3c8fcab37bef1abf89e0bf8e9d827d6f409de061f5b9679e",
        ),
        (
            "ckpts/slat_flow_img2shape_dit_1_3B_1024_bf16.safetensors",
            1_390_224_500,
            "5b3e2a0945c2f48c5ad38cd7966a6274f184e1fab60ef42b8541a85d70860abc",
        ),
        (
            "ckpts/slat_flow_img2shape_dit_1_3B_512_bf16.safetensors",
            1_390_224_500,
            "7401144d3a189ac8fb5d2aa6dda97a1250883f796999d103aeb1557426556b68",
        ),
        (
            "ckpts/slat_flow_imgshape2tex_dit_1_3B_1024_bf16.safetensors",
            1_390_322_804,
            "2ebf45e17bb0535d4cc420cd2ac0f51bf59c8af39d056490641dbeeef9009eca",
        ),
        (
            "ckpts/slat_flow_imgshape2tex_dit_1_3B_512_bf16.safetensors",
            1_390_322_804,
            "2d99d57c1cd78c4a79d83e7fef0f341297a8416c266f06325d14ff9c79014c45",
        ),
    ),
)
ENGINE_VERSION = "26.12.6"
ENGINE = SHARE / "engine" / f"mlx-serve-{ENGINE_VERSION}"
VIDEO_ENGINE = SHARE.with_name("make-video") / "engine" / ENGINE.name  # the same one, if make-video fetched it
ENGINE_FILE = Remote(
    "mlx-serve.tar.gz",
    f"https://github.com/ddalcu/mlx-serve/releases/download/v{ENGINE_VERSION}/mlx-serve-bin-macos-arm64.tar.gz",
    135_698_319,
    "0fc4cddd1fdb2ec8735685be384a15e49909de6186fb05c8b172ffdd93635fdf",
)


class ShapeError(Exception):
    """A problem the user can fix; the message says how."""


# Decisions over plain data


def file_stem(text: str) -> str:
    """A short, plain file name from a title or the name of the picture."""
    words = re.findall(r"[^\W_]+", text.lower())
    return "-".join(words[:6])[:60] or "model"


def next_number(stem: str, filenames) -> int:
    # The disk ignores case, so a renamed "Canoe-01" also counts for "canoe".
    pattern = re.compile(re.escape(stem) + r"-(\d+)-seed\d+\.", re.IGNORECASE)
    return max((int(match[1]) for name in filenames if (match := pattern.match(name))), default=0) + 1


def choose_seeds(seeds: list[int] | None, count: int, draw) -> list[int]:
    chosen = seeds or [draw() for _ in range(count)]
    if not all(0 <= seed < 2**32 for seed in chosen):
        raise ShapeError("Seeds must be whole numbers from 0 to 4294967295.")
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
        raise ShapeError(
            f"The download needs {needed / 1e9:.1f} GB and {SPARE_GB} GB to spare, "
            f"but only {free / 1e9:.1f} GB of disk is free."
        )


def subject_notes(box: tuple[int, int, int, int] | None, size: tuple[int, int]) -> list[str]:
    """What the box round the subject says about the picture; refuse one with no subject."""
    if box is None:
        raise ShapeError("The picture is fully transparent, so there is no subject in it.")
    left, top, right, bottom = box
    notes = []
    sides = [
        name
        for name, touches in (
            ("left", left == 0),
            ("top", top == 0),
            ("right", right == size[0]),
            ("bottom", bottom == size[1]),
        )
        if touches
    ]
    if sides:
        notes.append(f"The subject reaches the {' and '.join(sides)} edge. If it is cut off there, the model is too.")
    if (longest := max(right - left, bottom - top)) < SMALL_SUBJECT:
        notes.append(f"The subject is only {longest} pixels long, so expect little detail. 1000 or more is best.")
    return notes


def check_faces(faces: int):
    if not FACES[0] <= faces <= FACES[1]:
        raise ShapeError(f"--faces must be from {FACES[0]:,} to {FACES[1]:,}, not {faces:,}.")


def request_body(picture: bytes, settings: dict, seed: int) -> dict:
    return {"image": base64.b64encode(picture).decode(), "seed": seed, "stream": True, **settings}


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


def nearest_folder(folder: Path) -> Path:
    return next(path for path in (folder.absolute(), *folder.absolute().parents) if path.exists())


def check_folder(folder: Path):
    """Find out now, not after a long render, that nothing can be saved here."""
    nearest = nearest_folder(folder)
    if not nearest.is_dir():
        raise ShapeError(f"Cannot save in {folder}: {nearest} is a file, not a folder.")
    if not os.access(nearest, os.W_OK | os.X_OK):
        raise ShapeError(f"Cannot save in {folder}: no permission to write in {nearest}.")


def load_picture(path: Path):
    """The picture as a viewer shows it: upright, in sRGB, with its transparency."""
    from PIL import Image, ImageCms, ImageOps

    if not path.is_file():
        raise ShapeError(f"There is no file at {path}.")
    if path.suffix.lower() in MOVIES:
        raise ShapeError(f"{path} is a video. Save one sharp frame first: ffmpeg -ss SECONDS -i FILE -frames:v 1 a.png")
    try:
        with Image.open(path) as opened:
            profile = opened.info.get("icc_profile")
            image = ImageOps.exif_transpose(opened)
            image.load()
    except (OSError, Image.DecompressionBombError) as error:
        raise ShapeError(
            f'Cannot read {path} as a picture. To convert it: sips -s format png "{path}" --out converted.png'
        ) from error
    if image.mode.startswith("I;16"):
        image = image.point(lambda value: value / 256).convert("L")
    elif image.mode in ("I", "F"):
        raise ShapeError(f"{path} stores raw measurements, not a picture. Export it as an ordinary PNG first.")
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
    if alpha:
        image.putalpha(alpha)
    return image


def as_png(image) -> bytes:
    data = BytesIO()
    image.save(data, format="PNG")
    return data.getvalue()


def cut_out(image, path: Path):
    """The subject on a transparent background, as macOS finds it. The picture does not leave this Mac."""
    import objc
    import Quartz
    import Vision
    from Foundation import NSData
    from PIL import Image

    data = as_png(image)
    with objc.autorelease_pool():
        source = NSData.dataWithBytes_length_(data, len(data))
        handler = Vision.VNImageRequestHandler.alloc().initWithData_options_(source, None)
        request = Vision.VNGenerateForegroundInstanceMaskRequest.alloc().init()
        done, error = handler.performRequests_error_([request], None)
        if not done:
            raise ShapeError(f"macOS could not look for the subject of {path}: {error.localizedDescription()}")
        found = (request.results() or [None])[0]
        if found is None or not found.allInstances().count():
            raise ShapeError(
                f"No clear subject was found in {path}. Use a picture of one object on a plain background, "
                "or cut it out yourself and save it as a PNG with transparency."
            )
        mask, error = found.generateScaledMaskForImageForInstances_fromRequestHandler_error_(
            found.allInstances(), handler, None
        )
        if mask is None:
            raise ShapeError(f"macOS could not cut out the subject of {path}: {error.localizedDescription()}")
        Quartz.CVPixelBufferLockBaseAddress(mask, Quartz.kCVPixelBufferLock_ReadOnly)
        try:
            width, height = Quartz.CVPixelBufferGetWidth(mask), Quartz.CVPixelBufferGetHeight(mask)
            row = Quartz.CVPixelBufferGetBytesPerRow(mask)
            shares = bytes(Quartz.CVPixelBufferGetBaseAddress(mask).as_buffer(row * height))
        finally:
            Quartz.CVPixelBufferUnlockBaseAddress(mask, Quartz.kCVPixelBufferLock_ReadOnly)
        count = found.allInstances().count()
    alpha = Image.frombuffer("F", (width, height), shares, "raw", "F", row, 1).point(lambda share: share * 255)
    result = image.convert("RGB")
    result.putalpha(alpha.convert("L"))
    return result, count


def prepare_subject(path: Path) -> tuple[bytes, list[str]]:
    """The subject of a picture, cut out, as the model wants it; and notes on it."""
    image, notes = load_picture(path), []
    if max(image.size) > MAX_SIDE:
        image.thumbnail((MAX_SIDE, MAX_SIDE))
    if image.mode == "RGBA" and image.getchannel("A").getextrema()[0] < SOLID:
        notes.append("The picture has a transparent background, so that is used as the outline of the subject.")
    else:
        image, count = cut_out(image, path)
        if count > 1:
            notes.append(f"{count} separate things were found, and all are used. Check the cut-out.")
    box = image.getchannel("A").point(lambda value: 255 if value > SOLID else 0).getbbox()
    return as_png(image), notes + subject_notes(box, image.size)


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
        raise ShapeError(
            f'The model files are on the drive "{drive}", which is not attached. Attach it and run this again. '
            "Nothing was downloaded."
        )
    for link in (folder, *folder.parents):
        if link.is_symlink() and not link.exists():
            raise ShapeError(f"{link} is a link to {link.readlink()}, which is not there. Nothing was downloaded.")


def missing(folder: Path, files) -> list[Remote]:
    check_attached(folder)
    sizes = sizes_in(folder, files)
    return [file for file in files if sizes.get(file.name) != file.size]


def engine_folder() -> Path:
    """Where the engine is or will be: the copy that make-video fetched will do."""
    return next((folder for folder in (ENGINE, VIDEO_ENGINE) if (folder / "mlx-serve").is_file()), ENGINE)


def engine_files() -> tuple[Remote, ...]:
    return () if (engine_folder() / "mlx-serve").is_file() else (ENGINE_FILE,)


def download_left(pack: Pack) -> int:
    """How many bytes a run would download first: 0 when everything is there."""
    lacking = missing(*pack)
    if lacking and pack != MODEL:
        check_custom_folder(pack)
    left = 0
    for place, files in ((pack.folder, lacking), (ENGINE.parent, engine_files())):
        if files:
            check_folder(place)
            left += bytes_to_download(files, sizes_in(place, files), sizes_in(place, files, PART))
    check_room(left, shutil.disk_usage(nearest_folder(pack.folder)).free)
    return left


def check_custom_folder(pack: Pack):
    """A typing error must not start a download of many gigabytes, or replace the files of another model."""
    folder = pack.folder
    if not folder.is_dir():
        raise ShapeError(f"There is no model folder {folder}. Create it to download into it, or leave out --model.")
    if (folder / LOCK).exists():  # this script has downloaded to it before
        return
    sizes = sizes_in(folder, pack.files)
    used = any(not path.name.startswith(".") for path in folder.iterdir())
    if used and (not sizes or holds_another_model(pack.files, sizes)):
        raise ShapeError(f"{folder} holds other files, not this model. Give --model an empty folder, or leave it out.")


def download_missing(pack: Pack):
    """Fetch what is not there yet. A stopped download carries on where it was."""
    left = download_left(pack)
    if not (missing(*pack) or engine_files()):
        return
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
                raise ShapeError(
                    f"Another command is downloading to {place}. Run this again when it is done."
                ) from error
            for file in missing(place, files):
                (place / file.name).parent.mkdir(parents=True, exist_ok=True)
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
            raise ShapeError(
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
        raise ShapeError(f"{file.name} arrived damaged and was removed. Run the same command again to fetch it again.")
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
            raise ShapeError(f"The engine archive {archive} does not hold mlx-serve. Delete it and run this again.")
        if ENGINE.exists():
            shutil.rmtree(ENGINE)
        found.parent.rename(ENGINE)
        if not Path(work).exists():
            Path(work).mkdir()  # the archive had no folder of its own, so the work folder itself moved
    archive.unlink()


def read_model(path: Path):
    from mesh import read_glb

    if not path.is_file():
        raise ShapeError(f"There is no model at {path}.")
    try:
        return read_glb(path.read_bytes())
    except OSError as error:
        raise ShapeError(f"Cannot read {path}: {error.strerror}.") from error
    except ValueError as error:
        raise ShapeError(f"Cannot read {path}: {error}.") from error


def store(data: bytes, record: dict, folder: Path, stem: str) -> dict:
    """Save the model and its settings under the next free number."""
    folder.mkdir(parents=True, exist_ok=True)
    number = next_number(stem, (path.name for path in folder.iterdir()))
    while True:
        model = folder / f"{stem}-{number:02d}-seed{record['seed']}.glb"
        try:
            target = model.open("xb")
            break
        except FileExistsError:  # another run took the name first
            number += 1
    try:
        with target:
            target.write(data)
        record = {"file": str(model.resolve()), **record}
        settings = json.dumps(record, ensure_ascii=False, indent=2) + "\n"
        model.with_suffix(".json").write_text(settings, encoding="utf-8")
    except BaseException:
        model.unlink(missing_ok=True)
        raise
    return record


def save_model(data: bytes, record: dict, folder: Path, stem: str) -> dict:
    try:
        return store(data, record, folder, stem)
    except OSError as error:  # the disk filled up or went away: do not lose a long render
        kept = store(data, record, Path(tempfile.mkdtemp(prefix="make-3d-rescued-")), stem)["file"]
        raise ShapeError(f"Cannot save in {folder}: {error.strerror}. The model is safe in {kept}: move it.") from error


@contextmanager
def new_file(path: Path):
    """A temporary path to write to, which gets this name, or the first numbered one that is free, once it is whole."""
    check_folder(path.parent)
    target = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".make-3d-", dir=path.parent) as work:
            draft = Path(work) / path.name
            target = claim(path)
            yield draft, target
            draft.replace(target)
    except BaseException as error:
        if target:
            target.unlink(missing_ok=True)
        if isinstance(error, OSError):
            raise ShapeError(f"Cannot save in {path.parent}: {error.strerror or error}.") from error
        raise


def claim(path: Path) -> Path:
    """Take a name with an empty file, so that no other run can take it too."""
    number, chosen = 2, path
    while True:
        try:
            chosen.open("xb").close()
            return chosen
        except FileExistsError:
            chosen, number = path.with_stem(f"{path.stem}-{number}"), number + 1


# The model


@contextmanager
def running_engine(model: Path):
    """The engine as a private process that only this Mac can reach, stopped when the work is done."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    command = [str(engine_folder() / "mlx-serve"), "--model", str(model.resolve()), "--serve", "--host", "127.0.0.1"]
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
    raise ShapeError(f"The engine did not start: {failure_reason(read_log(log))}.")


def generate(port: int, body: dict, log) -> bytes:
    """Send one request, report its progress and return the finished GLB file."""
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=None)  # a dead engine closes this
    try:
        connection.request("POST", "/v1/3d/generations", json.dumps(body), {"Content-Type": "application/json"})
        response = connection.getresponse()
        if response.status != 200:
            raise ShapeError(f"The engine refused the request: {response.read(2000).decode(errors='replace')}")
        said, said_stage = 0.0, ""
        for line in response:
            if not line.startswith(b"data: {"):
                continue
            event = json.loads(line[6:])
            if event["type"] == "error":
                # The engine can give an old, wrong message here (seen in 26.12.6); its log has the true one.
                raise ShapeError(f"The engine stopped: {event['message']}. Its log says: {failure_reason(log())}.")
            if event["type"] == "complete":
                return base64.b64decode(event["data"])
            stage = event.get("stage", "").removeprefix("trellis-")
            if stage != said_stage or time.monotonic() - said >= PROGRESS_SECONDS:
                count = f" {event['step']} of {event['total']}" if event.get("total", 0) > 1 else ""
                say(f"  {stage}{count}")
                said, said_stage = time.monotonic(), stage
    except (OSError, http.client.HTTPException) as error:
        raise ShapeError(f"The engine stopped without an answer: {failure_reason(log())}.") from error
    finally:
        connection.close()
    raise ShapeError(f"The engine stopped without an answer: {failure_reason(log())}.")


# Commands


def say(message: str):
    print(message, file=sys.stderr, flush=True)


def prepare_inputs(args) -> dict:
    """Test everything a run needs except the model, and return it."""
    check_folder(args.folder)
    check_faces(args.faces)
    picture, notes = prepare_subject(args.picture)
    settings = {"decimation_target": args.faces, "texture_size": args.texture}
    if args.steps:
        settings["steps"] = args.steps
    return {
        "picture": picture,
        "notes": notes,
        "stem": file_stem(args.name or args.picture.stem),
        "seeds": choose_seeds(args.seeds, args.count, lambda: secrets.randbits(32)),
        "settings": QUALITY[args.quality] | settings | FINISH[args.finish],
    }


def check(args) -> dict:
    inputs = prepare_inputs(args)
    pack = MODEL._replace(folder=args.model) if args.model else MODEL
    left = download_left(pack)
    cutout = save_picture(on_pink(inputs["picture"]), PREVIEWS, f"{inputs['stem']}-cutout.png")
    for note in inputs["notes"]:
        say(f"Note: {note}")
    ready = not (missing(*pack) or engine_files())
    found = "Model found." if ready else f"The first run will download {left / 1e9:.1f} GB to {pack.folder}."
    say(f"The picture can be used. {found}")
    say(f"Look at the cut-out: {cutout}. All that is pink is left out.")
    return {
        "cutout": str(cutout.resolve()),
        "notes": inputs["notes"],
        "settings": inputs["settings"],
        "download_gb": round(left / 1e9, 1),
    }


def on_pink(cutout: bytes):
    """The cut-out on a colour that few subjects have, so that mistakes show."""
    from PIL import Image

    image = Image.open(BytesIO(cutout))
    ground = Image.new("RGB", image.size, (255, 0, 200))
    ground.paste(image, mask=image.getchannel("A"))
    return ground


def make(args) -> dict:
    """Make one model for each seed."""
    inputs = prepare_inputs(args)
    pack = MODEL._replace(folder=args.model) if args.model else MODEL
    for note in inputs["notes"]:
        say(f"Note: {note}")
    download_missing(pack)
    made = []
    say(f"Starting the engine: {args.quality} quality, {args.faces:,} faces")
    with running_engine(pack.folder) as (port, log):
        for index, seed in enumerate(inputs["seeds"], 1):
            say(f"Model {index} of {len(inputs['seeds'])}, seed {seed}")
            started = time.monotonic()
            data = generate(port, request_body(inputs["picture"], inputs["settings"], seed), log)
            record = {
                "seed": seed,
                "picture": str(args.picture.resolve()),
                "quality": args.quality,
                "finish": args.finish,
                **inputs["settings"],
                "note": "AI-generated with TRELLIS.2",
                "model": pack.folder.name,
                "engine": ENGINE.name,
                "render_seconds": round(time.monotonic() - started),
                "made": datetime.now().astimezone().isoformat(timespec="seconds"),
            }
            made.append(save_model(data, record, args.folder, inputs["stem"]))
            say(f"Saved {made[-1]['file']} (took {record['render_seconds'] / 60:.1f} min)")
    return {"models": made}


def draw_sheet(model, views):
    """These views of a model as one picture, four in a row."""
    from concurrent.futures import ThreadPoolExecutor

    from PIL import Image

    from mesh import draw

    with ThreadPoolExecutor(3) as pool:
        drawn = list(pool.map(lambda view: draw(model, view[0], view[1], VIEW, view[2]), views))
    sheet = Image.new("RGB", (4 * VIEW, -(-len(views) // 4) * VIEW))
    for place, image in enumerate(drawn):
        sheet.paste(image, (place % 4 * VIEW, place // 4 * VIEW))
    return sheet


def save_picture(picture, folder: Path, name: str) -> Path:
    with new_file(folder / name) as (draft, target):
        draft.write_bytes(as_png(picture))
    return target


def look(args) -> dict:
    """Draw a model from several sides, or from one, for someone who cannot open it."""
    from mesh import draw, size_of

    model = read_model(args.glb)
    folder = args.folder or PREVIEWS
    if args.turn is None and args.tilt is None:
        views = [(turn, tilt, args.plain) for turn, tilt in SHEET] + [(turn, tilt, True) for turn, tilt in SHEET[:4]]
        picture, name = draw_sheet(model, views), "sheet"
    else:
        turn, tilt = args.turn or 0, args.tilt or 0
        picture, name = draw(model, turn, tilt, 1200, args.plain), f"turn{turn:g}-tilt{tilt:g}"
    target = save_picture(picture, folder, f"{args.glb.stem}-{name}{'-plain' if args.plain else ''}.png")
    width, height, depth = size_of(model)
    say(f"{len(model.faces):,} faces. Width to height to depth: {width / height:.2f} : 1 : {depth / height:.2f}")
    say(f"Saved {target}")
    return {"picture": str(target.resolve()), "faces": len(model.faces), "proportions": [width, height, depth]}


def export(args) -> dict:
    """Save a model as a solid for a 3D printer, or as a file that Apple devices show."""
    from mesh import is_closed, size_of, solid, standing, write_3mf, write_usdz

    if not 1 <= args.height <= 5000:
        raise ShapeError(f"--height is in millimetres, from 1 to 5000, not {args.height:g}.")
    model = read_model(args.glb)
    folder = args.folder or args.glb.parent
    about, notes, picture = "AI-generated with TRELLIS.2", [], None
    with new_file(folder / f"{args.glb.stem}.{args.to}") as (draft, target):
        if args.to == "usdz":
            if model.colour is None or model.uv is None:
                raise ShapeError(f"{args.glb} has no colours. Only models that this script made can become USDZ.")
            write_usdz(draft, model, args.height, about)
            ready = model._replace(points=model.points[:, [0, 2, 1]])
        else:
            say("Closing and filling the model...")
            ready, repair = solid(model)
            if not is_closed(ready.faces):
                raise ShapeError(f"{args.glb} could not be made into a closed solid. Try another seed.")
            views = [(turn, tilt, True) for turn, tilt in SHEET]
            picture = save_picture(draw_sheet(ready, views), PREVIEWS, f"{target.stem}-solid.png")
            ready = standing(ready, args.height)
            notes = repair_notes(repair, max(size_of(ready)))
            write_3mf(draft, ready, args.glb.stem, about)
    width, depth, height = (side * args.height / size_of(ready)[2] for side in size_of(ready))
    for note in notes:
        say(f"Note: {note}")
    say(f"Saved {target}: {width:.0f} mm wide, {depth:.0f} mm deep, {height:.0f} mm high")
    if picture:
        say(f"Look at the solid: {picture}")
    return {
        "file": str(target.resolve()),
        "picture": str(picture) if picture else None,
        "size_mm": [round(side, 1) for side in (width, depth, height)],
        "notes": notes,
    }


def repair_notes(repair, longest_mm: float) -> list[str]:
    notes = []
    if repair.thin:
        which = "the model" if repair.bodies == 1 else f"{repair.thin} of its {repair.bodies} parts"
        notes.append(f"Thin all over, or a shell that could not be filled: {which}. Look before you print.")
    if repair.gap:
        notes.append(
            f"An opening of up to {repair.gap * longest_mm:.1f} mm was closed so that the inside could be filled."
        )
    if repair.bodies > 1:
        notes.append(f"It has {repair.bodies} separate parts that do not touch. A part in the air needs supports.")
    if repair.dropped:
        notes.append(f"Tiny loose bits were left out: {repair.dropped}.")
    return notes


def positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return value


def parse(argv=None):
    parser = argparse.ArgumentParser(
        prog="shape.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("picture", type=Path, help="picture of one object, whole and seen a little from the side")
    shared.add_argument("--quality", choices=QUALITY, default="standard", help="default: standard")
    count = shared.add_mutually_exclusive_group()
    count.add_argument("--count", type=positive, default=1, help="models to make, with random seeds (default: 1)")
    count.add_argument("--seeds", type=int, nargs="+", help="make one model for each of these seeds")
    shared.add_argument(
        "--faces", type=int, default=300_000, help="triangles to keep, 10000 to 2000000 (default: 300000)"
    )
    shared.add_argument("--texture", type=int, choices=TEXTURES, default=2048, help="side of the colour map in pixels")
    shared.add_argument("--finish", choices=FINISH, default="natural", help="how the surface shines (default: natural)")
    shared.add_argument("--steps", type=int, choices=range(1, 51), metavar="1-50", help="default: 12, as published")
    shared.add_argument("--name", help="start of the file names (default: the name of the picture)")
    shared.add_argument("--folder", type=Path, default=LIBRARY, help=f"where to save (default: {LIBRARY})")
    shared.add_argument(
        "--model", type=Path, help=f"model folder; missing files are downloaded (default: {MODEL.folder})"
    )
    output = argparse.ArgumentParser(add_help=False)
    output.add_argument("--json", action="store_true", help="print the result as JSON on standard output")
    commands = parser.add_subparsers(required=True, metavar="COMMAND")

    def add(name, action, help_text, *parents):
        command = commands.add_parser(name, help=help_text, description=help_text, parents=[*parents, output])
        command.set_defaults(action=action)
        return command

    add("make", make, "[Mutates] Make 3D models from a picture", shared)
    add("check", check, "Check the model and the picture, and save the cut-out to look at; makes no model", shared)
    looking = add("look", look, "Draw a GLB model from eight sides as one picture")
    looking.add_argument("glb", type=Path)
    looking.add_argument(
        "--turn", type=float, metavar="DEGREES", help="draw one view, from this far to your right round the model"
    )
    looking.add_argument("--tilt", type=float, metavar="DEGREES", help="draw one view from above, or below if negative")
    looking.add_argument("--plain", action="store_true", help="in grey, without colours, to judge the shape")
    looking.add_argument("--folder", type=Path, help="where to save the picture (default: a temporary folder)")
    exporting = add("export", export, "[Mutates] Save a GLB model as a solid to print, or for Apple devices")
    exporting.add_argument("glb", type=Path)
    exporting.add_argument("--to", choices=("3mf", "usdz"), default="3mf", help="default: 3mf, for a 3D printer")
    exporting.add_argument("--height", type=float, default=80, metavar="MM", help="height in millimetres (default: 80)")
    exporting.add_argument("--folder", type=Path, help="where to save (default: beside the model)")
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
    except ShapeError as error:
        say(f"Error: {error}")
        return 1
    except KeyboardInterrupt:
        say("Stopped. Finished models are saved.")
        return 130
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
