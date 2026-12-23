---
name: make-video
description: >
  Make short videos with sound and speech on this Mac with the MiniMax H3 model, from a
  description, a starting picture, an ending picture or an earlier clip, using local MLX (no
  online service, no cost per clip). Use when the user asks to generate or make a video,
  clip, animation or moving scene locally or with H3 or Hailuo, to animate or bring a photo
  or image to life, to turn one picture into another, or to carry on a clip. Not for cutting,
  joining or converting existing video (ffmpeg), sound only (make-speech, make-music) or
  stills (make-image). The model's licence excludes the EU, UK, South Korea and USA.
license: MIT
compatibility: Requires macOS on Apple Silicon, uv, ffmpeg, and 70 GB of disk for the model
metadata:
  version: "1.0.1"
  author: Stacey Vetzal
---

# Make video

One script, `scripts/clip.py`, starts the [mlx-serve](https://github.com/ddalcu/mlx-serve) engine for the length of one command, makes the clips and stops it. No service stays running, and only this Mac can reach the engine while it runs. It needs a Mac with Apple Silicon, `uv` and `ffmpeg`. Tested on an M4 Max with 128 GB of memory; smaller Macs are untested.

```bash
CLIP=~/.claude/skills/make-video/scripts/clip.py   # or the folder this skill is installed in
$CLIP make --prompt-file canoe.txt --quality draft --count 2 --name canoe
$CLIP make --prompt-file canoe.txt --seconds 8 --size tall --name canoe
$CLIP make --first porch.png --prompt-file wind.txt --name porch      # start from a picture
$CLIP make --first bud.png --last bloom.png --prompt-file open.txt    # from one to another
$CLIP make --first canoe-01-seed7.mp4 --prompt-file next.txt          # carry on from a clip
$CLIP check --first porch.png --prompt-file wind.txt                  # tests the inputs, makes nothing
$CLIP look canoe-01-seed7.mp4                                         # 12 frames as one picture
```

Clips go to `~/Movies/MiniMax H3/` as `name-NN-seedS.mp4`, with the prompt, seed and settings in a `.json` beside each. Nothing is overwritten. `--folder` saves elsewhere, `--seeds 42 43` repeats or fixes seeds, `--json` gives a result to read.

- **Length:** `--seconds` from 2 to 15, default 5, at 24 frames a second. The model makes certain lengths only, so 5 becomes 5.17. MiniMax recommends 4 seconds or more.
- **Size:** `wide` 960x544 (default), `landscape` 736x544, `square` 544x544, `portrait` 544x736, `tall` 544x960. Add `-hd` for a short side of 768 pixels, the size the model was made for. A `draft` of a named shape is smaller, with a short side of 352. With a picture, the clip takes the nearest of these shapes and cuts off what does not fit.
- **Quality:** `draft` for trying ideas, `standard` (default) for a clip to keep, `best` for the same without the shortcuts that save time in `standard`. `best` is untested and slower.

## Who may use it

**The [MiniMax H3 licence](https://huggingface.co/MiniMaxAI/MiniMax-H3/blob/main/LICENSE) does not cover the EU, the UK, South Korea or the USA.** The model may not be used there, and neither the model nor its clips may be shown or sent there. Tell the user this before the first download, and again when a clip is meant for the public web, which reaches those places. Elsewhere, it includes these conditions:

- Clips put in public are clearly marked as machine-made. The script notes it in the file's details, which viewers do not see.
- The clips may not be used to improve another AI model.
- No impersonation without consent, no false information meant to harm, and no military use.
- A company with over US$20M in yearly revenue needs MiniMax's written permission.

Do not show a real person in something that did not happen, and do not animate a photo of a real person in a way that could mislead or demean.

## Models

The first run downloads the model (70 GB) from Hugging Face to `~/.local/share/make-video/models/minimax-h3-fl2va-mlx-serve-8bit`, and the engine (0.1 GB) from GitHub to `~/.local/share/make-video/engine`. No account is needed. **Tell the user the size and the licence limits before that run**, and run it in the background: at 20 MB/s, 70 GB takes about an hour. `check` never downloads. It says how much is missing.

- Both are fixed versions, and each file is checked when it arrives.
- A dropped connection is tried again. A stopped download carries on from where it was with the next run.
- After that, nothing uses the network or leaves the Mac.
- To keep the model elsewhere, create a folder and pass it with `--model` on every command. A folder that does not exist, or that holds other files, is refused.
- To free the space, delete `~/.local/share/make-video`. It holds nothing of the user's.

## Workflow

1. Settle the subject, the action, the shape, the length and where it will be shown. Ask only for what the request leaves open.
2. **Read `references/prompts.md`,** then write the request as a full H3 prompt in a file. The model was trained on that layout. A short request works, but the script notes what is missing.
3. For control over the look, make the opening still first with `make-image`, get it right, then pass it with `--first`. A still takes minutes and a clip takes much longer.
4. Run `check`. Then make a `draft` to test the action, the cuts and the speech.
5. Run in the background, one command at a time, and nothing else heavy on the GPU.
6. **Look at every clip before you show it.** `look` saves 12 frames as one picture; `--at 3.5` saves one frame at full size. Check faces, hands, objects that appear or vanish, and that each action happened. It also prints the loudness. Clips with only quiet ambience came out very quiet in testing, some below -50 dB on average. You cannot hear it: say so, and ask the user to listen.
7. Give the user a link to each file and name any flaw you see.
8. Wrong action: rewrite the prompt. Nearly right: another seed. Right in `draft`: make it in `standard`. That makes a new take, not a sharper copy: with the same seed, a test kept the scene and the shots but changed the face and the light. To hold on to a look, use `--first`.

## Time

Measured on an M4 Max with 128 GB, for one clip of 5 seconds, with loading:

| Job | Time |
| --- | --- |
| `draft`, 640x352 | 4 to 5 minutes, 7 in a run partly on battery |
| `standard`, 960x544 | 46 minutes |
| `standard`, 1344x768 (`wide-hd`) | about 2 hours, estimated from its first steps at 10 minutes each |

Time grows faster than length and size. For a first try, keep to 5 seconds at the default size. Ctrl-C or `kill` stops a run cleanly and keeps the finished clips. The Mac does not go to sleep by itself during a run. If the lid is closed, the run pauses, and it continues when the Mac wakes.

## Longer pieces

Make each shot as its own clip, or carry on from the last frame with `--first CLIP`. Voices and small details drift between clips, so a cut to a new view hides more than an exact continuation. To join clips of one size:

```bash
printf "file '%s'\n" "$PWD"/canoe-01-*.mp4 "$PWD"/next-01-*.mp4 > list.txt
ffmpeg -f concat -safe 0 -i list.txt -c copy joined.mp4
```

## When something fails

- `The engine refused the request ... does not fit in memory`: close other programs, or use a smaller size or fewer seconds. `draft` needs the least.
- `The download ... did not finish`: check the network and run the same command again.
- `Cannot save in ...`: the finished clip is kept, and the message says where.
- `clip.py` pins mlx-serve 26.12.6. To upgrade, change `ENGINE_VERSION` and the size and checksum of `ENGINE_FILE`, run the tests with the command at the top of `test_clip.py`, then make one clip from a prompt and one from a picture.
- Known advisory on 2026-12-23: Pillow 13.0.0 (CVE-2026-137940, no fixed version listed). It reads the pictures you give, so use only pictures from a source you trust. Check it when upgrading.

## Credit

MiniMax H3 is by MiniMax. The [8-bit MLX version](https://huggingface.co/ddalcu/MiniMax-H3-FL2VA-MLX-Serve-8bit) and mlx-serve are by David Dalcu. The adapter that `draft` uses is by [larryvrh](https://huggingface.co/larryvrh/MiniMax-H3-Turbo-Lora), under the Apache License 2.0.
