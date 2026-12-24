---
name: make-image
description: >
  Make or edit images on this Mac with the FLUX 3 Image Klein model, using local MLX (no
  online service, no cost per image). Use when the user asks to generate, draw or make a
  picture, photo, illustration, poster or mock-up locally or with FLUX, to change, restyle,
  extend or remove something in an existing image or photo, or to combine several images
  into one. Not for blog post images (blog-image-generator), slide images
  (presentation-image-generator), charts and diagrams made from data, exact vector logos, or
  video.
license: MIT
compatibility: Requires macOS on Apple Silicon, uv, and 9.9 GB of disk for the model
metadata:
  version: "1.1.0"
  author: Stacey Vetzal
---

# Make image

One script, `scripts/picture.py`, loads the model, makes the images and exits. No service stays running. It needs a Mac with Apple Silicon and `uv`. Tested on an M4 Max with 128 GB of memory; smaller Macs are untested. It never sends an image anywhere.

```bash
PIC=~/.claude/skills/make-image/scripts/picture.py   # or the folder this skill is installed in
$PIC make --prompt-file canoe.txt --size wide --name canoe
$PIC make --prompt-file poster.txt --size portrait --count 4 --name poster
$PIC edit photo.jpg --prompt-file night.txt --name porch-night
$PIC edit shop.png canoe.png --prompt-file canoe-at-shop.txt     # several images into one
$PIC check photo.jpg --prompt-file night.txt     # tests the inputs, makes nothing
```

Images go to `~/Pictures/FLUX/` as `name-NN-seedS.png`, with the prompt, seed and settings in a `.json` beside each. Nothing is overwritten and originals are never changed. `--folder` saves elsewhere, `--seeds 42 43` repeats or fixes seeds, `--json` gives a result to read.

Sizes: `square` 1024x1024 (default), `landscape` 1248x832, `portrait` 832x1248, `wide` 1360x768, `tall` 768x1360, or any `WIDTHxHEIGHT` in multiples of 16 up to 2048x2048. An edit follows the first image's shape unless `--size` is given.

## Models

The first run that needs them downloads the model files (9.9 GB) from Hugging Face to `~/.local/share/make-image/models/flux-3-image-klein-mflux-q8`. No account is needed. **Tell the user the size before that run**, and run it in the background: at 10 MB/s, 10 GB takes about 17 minutes. `check` never downloads. It says how much is missing.

- The files come from one fixed version, so results do not change when the makers update a model.
- A stopped download continues with the next run. Files that were finished are kept, and an unfinished one starts again.
- After that, nothing uses the network or leaves the Mac.
- To keep the files elsewhere, create a folder and pass it with `--model` on every command. A folder that does not exist, or that holds only other files, is refused, so a typing error cannot start a download.
- To keep the files on an external drive, move the `models` folder of `~/.local/share/make-image` there and put a link to it in its place. While the drive is not attached, every command stops, says so and downloads nothing. Ask the user to attach it. Do not remove the link or pass another folder to get round it: that would download everything again.
- To free the space, delete the folder. It holds nothing of the user's.

## Workflow

1. Settle the subject, purpose and shape. Ask only for what the request leaves open.
2. Turn the request into a full caption (below), save it in a file and pass it with `--prompt-file`.
3. Run in the background, one command at a time: two at once compete for the GPU.
4. **Open every image and look at it before you show it.** Check hands, faces, object counts, and spell out all lettering against what was asked. An edit can damage lettering that was right: in testing, "MORNING" came back as "MORNIING".
5. Give the user a link to each file, and name any flaw you see.
6. Follow the feedback. Nearly right: more seeds. Wrong content or style: rewrite the prompt. One wrong detail: `edit` that image, with layout boxes to hold the rest.

## Writing the prompt

**Read `references/captions.md` before the first image of a session.** The model was trained on long, plain captions, and a short request often comes out generic or muddled. In a test with one seed, "a woman repairing a bicycle in her garage" gave broken handlebars and a stray wheel; the full caption gave a sound bicycle and nearly every detail asked for.

- A new image needs 200 to 350 words in one block: medium and light first ("Full-color indoor photograph, eye-level medium shot..."), then place, subject, the rest of the frame with positions, and a brief background.
- State visible facts. Leave out praise and mood words, and never write "photorealistic" for a photograph.
- Put lettering in double quotes, and say where it goes and how it looks.
- For an exact colour, give its name and its code: "dark teal, color #1B6B6F".
- For an edit, a short command (40 to 90 words) is best for changing something already there: which thing, its old and new state, what stays. Use a full caption for additions and for changes of light or season.
- With several images, say "the first image", "the second image", and what to take from each.
- Describe a style by its palette, line and texture. Do not name a living artist.
- There is no negative prompt. Say what is there, not what is missing.
- To place elements exactly, or to remove, move or replace one of several similar things, read `references/layouts.md`.

## Time

Measured on an M4 Max with 128 GB, one run each:

| Job | Time |
| --- | --- |
| New image, 1024x1024 | about 1.5 minutes |
| Edit of one image, 1024x1024 | about 4 minutes |
| Two images combined, 1248x832 | 7.5 minutes, with a song rendering at the same time |
| `edit --full-size`, 2711x1531 | 30 minutes, with a song rendering for part of it |

An edit shrinks its images to 1 megapixel first. Use `--full-size` (one image, up to 4 megapixels) only for a final version. Avoid running this and `make-music` together: each slows the other. Ctrl-C or `kill` stops a run cleanly and keeps the finished images.

## Using the images

The [FLUX Kommunity License](https://huggingface.co/black-forest-labs/flux-3-image-klein/resolve/main/LICENSE.md) allows commercial use of the images by a company that, with its affiliates, has under US$5M in annual revenue. Read it before commercial use. Its conditions include:

- Someone reviews each image for unlawful or infringing content before it is shared.
- AI-made images are disclosed as such where the law requires it.
- The images may not be used to improve a similar AI model. Surveillance, biometric and military uses are barred.

Do not put a real person in a situation that did not happen, or alter how they look in a way that could mislead.

## When something fails

- `The download ... did not finish`: check the network and run the same command again.
- The first run after `uv cache clean` downloads the Python packages again. Making images needs no network.
- `picture.py` pins mflux 0.25.0. To upgrade, change the version in its header, run `uv lock --script picture.py --upgrade`, run the tests with the command at the top of `test_picture.py`, then make one image and one edit.
- Known advisories on 2026-12-23: Pillow 13.0.0 (CVE-2026-137940, no fixed version listed) and transformers 5.24.1 (CVE-2026-145808, only affects its web server, which is not used here; mflux does not yet allow the fixed version). Check both when upgrading.

## Credit

The caption and layout guidance in `references/` is adapted from Black Forest Labs' FLUX 3 material, under the Apache License 2.0. Each file names its source.
