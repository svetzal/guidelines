---
name: make-3d
description: >
  Turn a picture of one object into a coloured 3D model (GLB) on this Mac with TRELLIS.2, using
  local MLX (no online service, no cost per model), and export it as a closed solid for a 3D
  printer (3MF) or for Apple devices (USDZ). Use when the user asks to make, generate or print a
  3D model, mesh, figurine, toy, game prop or miniature from a photo, drawing, picture or
  description, to turn an image into 3D, or to look at a model made here from all sides or prepare
  it for a 3D printer. Not for parts with exact sizes, threads or fits (a CAD
  program such as SolidCraft), charts, rooms or landscapes, animation, or flat images
  (make-image).
license: MIT
compatibility: Requires macOS 14 or later on Apple Silicon, uv, and 10 GB of disk for the model
metadata:
  version: "1.1.0"
  author: Stacey Vetzal
---

# Make 3D

One script, `scripts/shape.py`, starts the [mlx-serve](https://github.com/ddalcu/mlx-serve) engine for the length of one command, makes the models and stops it. No service stays running, and only this Mac can reach the engine while it runs. It needs a Mac with Apple Silicon and `uv`. Tested on an M4 Max with 128 GB of memory; smaller Macs are untested.

```bash
SHAPE=~/.claude/skills/make-3d/scripts/shape.py   # or the folder this skill is installed in
$SHAPE check fox.png                                    # cuts out the object to look at, makes nothing
$SHAPE make fox.png --quality draft --count 3 --name fox
$SHAPE make fox.png --name fox
$SHAPE look fox-01-seed7.glb                            # eight sides as one picture
$SHAPE look fox-01-seed7.glb --turn 120 --tilt 20       # one side, larger
$SHAPE export fox-01-seed7.glb --to 3mf --height 80     # a solid to print, 80 mm high
$SHAPE export fox-01-seed7.glb --to usdz                # for the Finder, iPhone and iPad
```

Models go to `~/Documents/3D Models/` as `name-NN-seedS.glb`, with the picture, seed and settings in a `.json` beside each. Nothing is overwritten. `--folder` saves elsewhere, `--seeds 42 43` repeats or fixes seeds, `--json` gives a result to read.

- **Quality:** `draft` to try pictures and seeds, `standard` (default) for a model to keep, `best` for the model's largest size. In one test `best` made fine parts such as lamps and bolts a little sharper, but it was not clearly better than `standard`. A `draft` has softer details, and its colours can be wrong.
- **Finish:** `--finish natural` (default) keeps the shine that the model chose. In tests that was from matt (a resin fox) to half glossy (a toy tractor), and nearly the same over the whole object. `satin` makes it shinier. `gloss` is car paint, glazed china or wet plastic. The finish covers everything, so shiny paint also means shiny tyres, and gloss shows every bump. A 3D print has no use for it.
- **Triangles:** `--faces` from 10,000 to 2,000,000, default 300,000. That suits prints and renders. For a game or a web page, use 20,000 to 50,000: the colour map keeps much of the detail.
- **Colour map:** `--texture` 512, 1024, 2048 (default) or 4096 pixels. Smaller makes a smaller file.
- **Steps:** `--steps` 1 to 50. Leave it at 12, the published value, unless a test shows a gain. Time grows with it.

The model takes a picture only: no text, no second view, no pose. **Read `references/pictures.md` before you choose or make the picture.**

## Who may use it

TRELLIS.2 is under the MIT License. It uses DINOv3 by Meta to read the picture, and the [DINOv3 License](https://ai.meta.com/resources/models-and-libraries/dinov3-license/) allows commercial use but forbids military, weapons, nuclear and espionage use, and use against trade controls. Tell the user this before the first download if the project comes near any of those.

- Do not make a likeness of a real person without their clear consent, and never one that demeans. Use no picture of anyone who may be under 18.
- Characters, toys and product designs belong to someone. A copy for the shelf at home and a copy to sell are different things: ask when the picture shows someone else's design.
- Do not make weapons or parts of them.

## Models

The first run downloads the model (9.6 GB) from Hugging Face to `~/.local/share/make-3d/models/trellis2-4b-mlx-serve-8bit`, and the engine (0.1 GB) from GitHub to `~/.local/share/make-3d/engine`, unless `make-video` has fetched the same engine. No account is needed. **Tell the user the size before that run**, and run it in the background. `check` never downloads. It says how much is missing.

- Both are fixed versions, and each file is checked when it arrives.
- A dropped connection is tried again. A stopped download carries on from where it was with the next run.
- After that, nothing uses the network or leaves the Mac.
- To keep the model elsewhere, create a folder and pass it with `--model` on every command. A folder that does not exist, or that holds other files, is refused.
- To keep the files on an external drive, move the `models` folder of `~/.local/share/make-3d` there and put a link to it in its place. While the drive is not attached, every command stops, says so and downloads nothing. Ask the user to attach it. Do not remove the link or pass another folder to get round it: that would download everything again.
- To free the space, delete `~/.local/share/make-3d`. It holds nothing of the user's.

## Workflow

1. Ask what the model is for if the request leaves it open: a print (how tall?), a game or a render.
2. Get the picture right first, with `references/pictures.md`. It takes minutes and decides the result. Without a picture, make one with `make-image`.
3. Run `check` and **look at the cut-out it saves.** What is pink is left out. Parts that are missing there are missing from the model, and a shadow or a table that is still there becomes solid.
4. Make a `draft` with `--count 3`. Each seed invents another back.
5. Run in the background, one command at a time, and nothing else heavy on the GPU.
6. **Look at every model before you show it**, with `look`. It draws eight sides in colour and four in grey, where the shape shows better. Check the back, the underside, thin parts, and that nothing floats or is joined that should not be. The first view is not always the front.
7. Make the best one in `standard` with the same picture and `--seeds` with its seed. In tests that kept the shape and the proportions, with finer details and truer colours. Look at it again.
8. Give the user a link to each file, show the picture from `look`, and name any flaw you see.

## Printing

`export --to 3mf --height MM` turns the model into one closed solid of that height, standing on its base. The GLB cannot be printed as it is: it is a thin skin with cracks. The script saves a picture of the solid. **Look at it**, because closing a hole can also fill a gap that belongs there. It prints notes on what it closed, loose parts and bits it left out.

- The 3MF has the shape without colours. The USDZ has the colours and the finish, and no repair. Detail finer than about 1/300 of the longest side is lost: 0.3 mm on a print of 80 mm.
- Tell the user to open it in the slicer and look at the layers before printing. Overhangs need supports, and parts thinner than about 1 mm break. Print larger, or make the picture again with thicker parts.
- The base is not perfectly flat. Sink it 0.3 mm into the plate, or cut it flat in the slicer.
- Sizes are what the picture suggests. Nothing made here fits a real part or bears a load.
- A toy for a small child needs more care than a model gives: small parts and thin parts come off.

## Time

Measured on an M4 Max with 128 GB that was also busy with other work, for one model, without the few seconds of loading:

| Job | Time |
| --- | --- |
| `draft` | 1.5 to 2 minutes |
| `standard` | 8 to 14 minutes |
| `best` | 16 minutes |
| `look`, eight sides | 10 to 25 seconds |
| `export --to 3mf` | 15 to 30 seconds |

Ctrl-C or `kill` stops a run cleanly and keeps the finished models. The Mac does not go to sleep by itself during a run. If the lid is closed, the run pauses, and it continues when the Mac wakes.

## When something fails

- `No clear subject was found`: use a plainer background, or cut the object out and save it as a PNG with transparency.
- `The engine refused the request ...` with a word about memory: close other programs, or use a lower quality. The engine wants about 6 GB of free memory for `draft`, 23 GB for `standard` and 36 GB for `best`.
- No progress for many minutes: a subject with thousands of thin parts. Stop it and use a simpler picture.
- `Thin all over, or a shell that could not be filled`: the object has a wide opening, or it is a thin thing by design. A cup is meant to be like that. Otherwise, try another seed.
- `The download ... did not finish`: check the network and run the same command again.
- `Cannot save in ...`: a finished model is kept, and the message says where.
- `shape.py` pins mlx-serve 26.12.6. To upgrade, change `ENGINE_VERSION` and the size and checksum of `ENGINE_FILE`, run the tests with the command at the top of `test_shape.py`, then make one `draft` and one `standard` and export both ways.
- Known advisory on 2026-12-23: Pillow 13.0.0 (CVE-2026-137940, no fixed version listed). It reads the pictures you give, so use only pictures from a source you trust. Check it when upgrading.

## Credit

[TRELLIS.2](https://github.com/microsoft/TRELLIS.2) is by Microsoft, and DINOv3 is by Meta. The [8-bit MLX version](https://huggingface.co/ddalcu/TRELLIS.2-4B-MLX-Serve-8bit) and mlx-serve are by David Dalcu.
