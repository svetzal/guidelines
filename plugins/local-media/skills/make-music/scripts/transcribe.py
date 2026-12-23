#!/usr/bin/env -S uv run --locked --script
# /// script
# requires-python = ">=3.13,<3.14"
# dependencies = [
#   "torch", "torchaudio", "transformers>=5", "safetensors", "numpy", "scipy",
#   "soundfile", "mir_eval", "pretty_midi", "mido",
# ]
# ///
"""Write the melody and chords of a recording as an ABC score, with SheetSage2.

song.py cover runs this in a process of its own, because SheetSage2 needs PyTorch and the
music model does not. It expects the model files song.py has already downloaded, uses no
network, and prints one JSON object: abc, seconds and warnings.

  transcribe.py MODELS RECORDING
"""

import contextlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

os.environ |= {"HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "PYTORCH_ENABLE_MPS_FALLBACK": "1"}


def read_audio(recording: Path):
    import soundfile

    try:
        return soundfile.read(recording, dtype="float32", always_2d=True)
    except soundfile.LibsndfileError:
        # M4A and other formats that libsndfile does not read.
        with tempfile.TemporaryDirectory() as folder:
            decoded = Path(folder) / "decoded.wav"
            command = ["ffmpeg", "-v", "error", "-nostdin", "-i", str(recording), "-vn", str(decoded)]
            subprocess.run(command, check=True)
            return soundfile.read(decoded, dtype="float32", always_2d=True)


def transcribe(models: Path, recording: Path) -> dict:
    import torch
    from transformers import AutoModel

    audio, rate = read_audio(recording)
    device = "mps" if torch.backends.mps.is_available() else "cpu"
    # The model's code comes from the fixed version song.py downloaded, not from the network.
    model = AutoModel.from_pretrained(
        str(models / "SheetSage2"), trust_remote_code=True, base_model_path=str(models / "MERT-v2-FullSong")
    )
    model = model.eval().to(device)

    def progress(event):
        # Without this, the memory of discarded buffers piles up on the GPU.
        if device == "mps" and event.get("stage") == "decoding":
            torch.mps.synchronize()
            torch.mps.empty_cache()

    result = model.transcribe(audio.T, sampling_rate=rate, progress=progress)
    if not result.get("abc"):
        raise RuntimeError(result.get("abc_error") or "no melody was found in the recording")
    return {
        "abc": result["abc"],
        "seconds": round(len(audio) / rate, 2),
        "warnings": [str(warning) for warning in result.get("warnings") or []],
    }


def main():
    models, recording = (Path(argument) for argument in sys.argv[1:3])
    with contextlib.redirect_stdout(sys.stderr):
        result = transcribe(models, recording)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
