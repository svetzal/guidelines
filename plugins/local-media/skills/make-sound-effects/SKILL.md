---
name: make-sound-effects
description: >
  Make sound effects and background sounds on this Mac, from a description with Stable Audio 3 or
  in time with a video with HunyuanVideo-Foley, using local MLX models (no online service, no cost
  per sound). Use when the user asks for a sound effect, foley, ambience, room tone, whoosh,
  impact, notification or game sound, a loop such as rain or an engine, or sound for a silent
  clip, or wants to see what is in a sound file. Not for songs, tunes or jingles (make-music),
  speech (make-speech), or cutting and mixing recordings that exist.
license: MIT
compatibility: Requires Apple Silicon, uv, 8 GB of disk for sounds from text and 7 GB more for video. Video needs ffmpeg
metadata:
  version: "1.0.0"
  author: Stacey Vetzal
---

# Make sound effects

One script, `scripts/sound.py`. It needs a Mac with Apple Silicon and `uv`, and ffmpeg for video. Tested on an M4 Max with 128 GB of memory; smaller Macs are untested.

```bash
SOUND=~/.claude/skills/make-sound-effects/scripts/sound.py   # or the folder this skill is installed in
$SOUND check --text "A heavy door slams" --seconds 3             # tests the inputs, makes nothing
$SOUND make --text "A heavy oak door slams shut in a stone hallway, long echo" --seconds 4 --count 4 --name door
$SOUND make --text "Steady rain on a tin roof" --seconds 20 --loop --count 4 --name rain
$SOUND make --text "Bright two-note bell chime for a phone app, clean, short decay" --seconds 1 --trim --count 8 --name chime
$SOUND make --video clip.mp4 --text "hammer blows on a nail" --draft --count 3
$SOUND look door-01-seed7.wav                                    # when there is sound, and a picture of it
```

Sounds go to `~/Music/Sound Effects/` as `name-NN-seedS.wav`, with the text, seed and settings in a `.json` beside each. For a video there is also a copy of the video with the new sound. Nothing is overwritten. `--folder` saves elsewhere, `--format m4a` makes smaller files, `--json` gives a result to read.

## Who may use it

Tell the user what applies before the first download.

- **Sounds from text:** Stable Audio 3 is under the [Stability AI Community License](https://stability.ai/community-license). It is free for people and organizations with less than US$1,000,000 of yearly revenue. For commercial use they must register on that page. The user owns the sounds, but may not use them to make or improve a general generative AI model. Its text reader is T5Gemma, under the [Gemma terms](https://ai.google.dev/gemma/terms).
- **Sounds for a video:** HunyuanVideo-Foley is under the [Tencent Hunyuan Community License](https://huggingface.co/tencent/HunyuanVideo-Foley/blob/main/LICENSE). It gives **no rights in the European Union, the United Kingdom or South Korea**, and the sounds may not be used there either. In public, say clearly that the sound is machine generated. It may not be used to improve another AI model, or for military purposes.
- Do not make sounds that are meant to deceive, such as a gunshot or an alarm passed off as a real recording.

## Sounds from text

Give the length with `--seconds`, 0.3 to 380. The model fills that time, so ask for what the sound needs: 1 to 2 for a click or a hit, 3 to 6 for one event with its echo, 15 or more for a background.

**Describe the source, the action and the place**, in English, in one or two sentences:

- What makes the sound, of which material and size: "a wooden desk drawer", not "a drawer".
- What it does and how it ends: "slammed shut", "short decay", "long echo".
- Where, and how near the microphone is: "close microphone, dry room", "far away across a valley".

More about texts:

- One to three words give weak results. In tests "Page turn" matched its text 0.06 on average, and "Turning one page of a large old book, dry paper rustle, close microphone" 0.44.
- **One event for each sound.** "A car horn honks once, then a dog barks, then a door slams" failed with all three seeds. Make three sounds and put them together. Two steps of one thing, such as a door that creaks and then slams, did work.
- **The model does not count.** Asked for two barks, a pause and one more, it gave four and two. Make several, pick by `look`, or make single sounds and put them together.
- It does not speak or sing words. Use `make-speech`.
- The script marks the text as a sound effect with the tag `TrackType: SFX`, which Stability AI advises. Write another tag, such as `TrackType: Instrument`, to replace it for a single instrument or a drum hit.

Options:

- **`--loop`** makes the end run into the start, so that the sound repeats without a gap. From 2 to 374 seconds. For steady sounds: rain, wind, engines, crowds. A single event repeats audibly.
- **`--trim`** cuts the silence at both ends. Use it for game and app sounds, which must start at once. The sound is then shorter than `--seconds`.
- **`--count 4`** makes four with other seeds. A sound takes about a second, so make several. `--seeds 7 8` repeats or fixes seeds.
- **`--avoid "voices, music"`** keeps out what creeps in. In tests it removed voices from a street. It did not remove what the text itself asks for, so leave that out of the text.
- **`--guidance`** 1 to 10. The default is 1, or 2 with `--avoid`. Above 3 the sound gets harsh, and at 7 it no longer fits the text.
- **`--steps`** Leave it at 8, as published. 4 and 16 gave no better match in tests, and 50 was worse.

The loudest moment of every sound is set to -1 dB. Set the balance between sounds in the editor or the game.

## Sounds for a video

`--video` watches the picture and makes a sound in time with it: in a test clip of a hammer, all 11 blows were within 0.1 s of the picture. It saves the sound, and a copy of the video in which the sound replaces the old one. The picture is not changed.

- `--text` says what is heard. It may be left out, but give it: it decides between things the picture leaves open. Keep it short, up to 50 words.
- `--draft` takes about half the time. The authors of the MLX version found it about as good as the full run. Try seeds with it.
- `--start` and `--seconds` choose a part, from 1 to 380 seconds. The rest of the copy is silent.
- `--avoid` replaces the default, "noisy, harsh". `--guidance` is 4.5 and `--steps` 50 as published.
- Video longer than 15 seconds is done in pieces that blend into each other. A cut between scenes is better made as two runs.
- The sound is mono, and it has no speech.

To keep the old sound of the video under the new one:

```bash
ffmpeg -i clip.mp4 -i clip-01-seed7.wav -filter_complex "[0:a][1:a]amix=inputs=2:normalize=0[a]" -map 0:v -map "[a]" -c:v copy -c:a aac_at both.mp4
```

`aac_at` is the AAC encoder of macOS. With ffmpeg 9.1, its own encoder `aac` never finished on some of these sounds.

With `--start`, take the sound from the copy of the video instead of the WAV: the WAV begins at that second.

## Choosing without listening

Each sound gets a **match**, from a third model (CLAP) that compares the sound with the text. Sounds made for another text got less than 0.12 in 19 of 20 tests. The right ones mostly got 0.2 to 0.5. Below 0.15 the script adds a note. A match says that the right kind of sound is there. It does not count events, and it does not hear whether a sound is beautiful. Compare it only between takes of the same text.

`look FILE` prints from when to when there is sound, and saves a picture: loudness above, pitch below. **Look at the picture before you hand over a sound.** Count the events, and check for a cut-off end, a hum or a second sound that nobody asked for. `--text` adds the match for any sound or video file. Then let the user listen and choose: give links to the best two or three.

## Models

The first run downloads what it needs from Hugging Face to `~/.local/share/make-sound-effects/models`: 6.6 GB for sounds from text, 7.1 GB more for video, or 7.9 GB if a video comes first. No account is needed. **Tell the user the size before that run**, and run it in the background. `check` never downloads. It says how much is missing.

- They are fixed versions, and each file is checked when it arrives.
- A dropped connection is tried again. A stopped download carries on from where it was with the next run.
- After that, nothing uses the network or leaves the Mac.
- To keep the models elsewhere, create a folder and pass it with `--models` on every command. A folder that does not exist, or that holds other files, is refused.
- To keep the files on an external drive, move the `models` folder of `~/.local/share/make-sound-effects` there and put a link to it in its place. While the drive is not attached, every command stops, says so and downloads nothing. Ask the user to attach it. Do not remove the link or pass another folder to get round it: that would download everything again.
- To free the space, delete `~/.local/share/make-sound-effects`. It holds nothing of the user's.

## Time

Measured on an M4 Max with 128 GB, for one sound. Loading the models adds 5 to 40 seconds to a run.

| Sound | Time |
| --- | --- |
| From text, up to 10 s long | 1 second |
| From text, 1, 3 and 6 minutes long | 6, 14 and 32 seconds |
| For a video of 5 s | 22 seconds; `--draft` 13 seconds |
| For a video of 20 s, `--draft` | 53 seconds |

When other work used the GPU, a draft for 5 s took up to 3 minutes. The makers of the MLX version measured 60 seconds for a video of 8 s on an M3 Max with 36 GB, and 35 with `--draft`. Sounds from text use about 8 GB of memory, and sounds for a video about 9 GB. Run it in the background, one command at a time.

Ctrl-C or `kill` stops a run cleanly and keeps the finished sounds.

## When something fails

- `It may not hold what the text says`: describe the sound more fully, and make more takes.
- `Its loudest moments are cut off`: another seed, or less `--guidance`.
- `The sound alone is in ...`: the sound is good, but it could not be put on this video. Convert the video to MP4 and make it again with the same `--seeds`.
- `The download ... did not finish`: check the network and run the same command again.
- `Cannot save in ...`: a finished sound is kept if there is room anywhere, and the message says where.
- `sound.py` pins mlx-audio 0.6.13. To upgrade, change the version, run `uv lock --script sound.py --upgrade`, run the tests with the command at the top of `test_sound.py`, then make one sound from text and one for a video with fixed seeds and compare.
- Known advisory on 2026-12-24: Pillow 13.0.0 (CVE-2026-137940, no fixed version listed). Use only videos from a source you trust. Check it when upgrading.

## Credit

[Stable Audio 3](https://github.com/Stability-AI/stable-audio-3) is by Stability AI; the notes on texts follow its [prompt guide](https://github.com/Stability-AI/stable-audio-3/blob/main/docs/guides/prompting.md). [HunyuanVideo-Foley](https://github.com/Tencent-Hunyuan/HunyuanVideo-Foley) is by Tencent; the [MLX port of HunyuanVideo-Foley](https://github.com/realAllenSong/hunyuanvideo-foley-mlx) is by realAllenSong. [CLAP](https://huggingface.co/laion/larger_clap_general) is by LAION. Both run in [mlx-audio](https://github.com/Blaizzy/mlx-audio).
