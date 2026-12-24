# Prompts with reference pictures, videos and sounds

With `--ref-image`, `--ref-video` or `--ref-audio`, H3 uses its second model and a longer prompt layout. Read `prompts.md` first: shots, camera, speech and lettering work the same way here. MiniMax's own guide, with a full example, is [ref-en.txt](https://github.com/MiniMax-AI/MiniMax-H3/blob/main/skills/h3-prompt-writing/references/ref-en.txt).

## Labels

The prompt calls each file by a label. Each kind is counted from 1, in the order of the options. `check` prints which file has which label.

| Label | Is |
| --- | --- |
| `<Picture 1>` | the first `--ref-image` |
| `<Video 1>` | the first `--ref-video` |
| `<Audio 1>` | the first `--ref-audio`. With `--ref-video-sound`, the sounds of the videos are counted first |
| `<Subject 1>` | something you define from the files: a person, a place, an object, a garment, a style, a movement |

Use subjects for what you want to copy. A subject can take its look from one file and its movement from another. Use `<Picture N>` by itself only for a picture that is a real frame of the clip or a storyboard. Use `<Video N>` by itself only for a whole video that is changed, carried on, or copied for its camera and cuts.

## The six parts

All six, in this order, with an empty line between them:

```text
subject_definitions:
<Subject 1> is the woman in <Picture 1>, with a brown bun, a grey T-shirt and a green apron.
<Subject 2> is the bakery front in <Picture 2>, with dark wooden panels and a lit window.
<Audio 1> is the voice-timbre reference for <Subject 1> (S1).

summary:
[reference generation + audio reference] The target video shows <Subject 1> in front of <Subject 2>. She offers a loaf to someone beside the camera, in the voice of <Audio 1>.

retention_analysis:
<Subject 1> (appears in [Shot 1]): fully_preserved - her face, bun, T-shirt and apron are kept.
<Subject 2> (appears in [Shot 1]): fully_preserved - the panels and the lit window are kept.
<Audio 1>: reference - her voice follows its timbre, and its words are not used.

detailed_description:
The target video is live-action, in soft morning light.
[Shot 1] A medium shot frames <Subject 1>, the woman with the brown bun, grey T-shirt and green apron, in front of <Subject 2> ... <Subject 1> (S1), in the voice referenced from <Audio 1>, says, <d>[English] Take it. It's the last one.</d>

overall_soundscape:
A quiet street, with water dripping from a gutter.

non_diegetic_music:
N/A
```

- **`subject_definitions`**: one line for each label that the clip uses, with the file it comes from and the features to keep. Look at the picture or video first and name what you see.
- **`summary`**: the kind of task in square brackets, then the clip in a few sentences.
- **`retention_analysis`**: one line for each label, with a marker and what is kept.
- **`detailed_description`**: the main part, 350 to 500 words for a full clip. State the style before `[Shot 1]`, not after it. Repeat the visible features where a subject first appears.
- The last two parts are the same as without references.

### Kinds of task

Join those that apply with ` + `.

| Write | When |
| --- | --- |
| `reference generation` | a file guides a person, place, style, movement, camera or storyboard |
| `keyframe completion` | a picture is a real frame of the clip |
| `video editing` | a video is changed. Start the summary with `The target video is an edited version of <Video 1>.` |
| `video continuation` | the clip goes on from a video |
| `audio reuse` | the sound itself is heard in the clip |
| `audio reference` | only its voice, style, beat or texture is followed |

### Markers

- For a subject, picture or video: `fully_preserved`, `partially_preserved` (some of it changes), `attribute_transfer` (its features move to something else) or `weak_reference` (only the general feel).
- For a sound: `fully_copy` (it is the whole soundtrack), `partially_copy`, `reference` (only its character) or `weak_reference`.

## Recipes

- **A person in a new scene:** `--ref-image`. Give one clear, well-lit picture, or several from other angles, and name them all in one definition: `<Subject 1> is the man in <Picture 1> and <Picture 2>, ...`.
- **A picture as the first or last frame:** define `<Picture 1> is the first frame of [Shot 1], showing ...`, and write `the shot begins from <Picture 1>`. For an exact start without other references, `--first` is the better tool.
- **Style only:** define the style as the subject: `<Subject 1> is the visual style of <Picture 1>, a loose ink and watercolour drawing ...`, with the marker `weak_reference` or `attribute_transfer`.
- **Movement from a video:** `<Subject 1> is the woman whose look comes from <Picture 1> and whose walk comes from <Video 1>.`
- **Camera and cuts from a video:** `<Video 1> is the camera and pacing reference`, with `<Video 1> (camera movement): weak_reference - ...`.
- **Change a video:** `--ref-video`, and `--ref-video-sound` to keep its sound. Describe the whole result, both what changes and what stays, with the same cut times.
- **Carry on a video:** cut out its last seconds first, because only the start of a reference is used: `ffmpeg -sseof -3.05 -i walk.mp4 end.mp4`. The model uses 2.33, 3.04, 3.75, 4.46 or 5.17 seconds (0.71 more each time) and drops the rest, so other lengths lose the very end. Check the note that the script prints. Then describe what happens next.
- **A voice:** `--ref-audio` with 5 to 15 seconds of one clear voice and nothing else. Tie it to its speaker with `(S1)`. The words you want go inside `<d>` as always.
- **Music:** `<Audio 1> is directly reused as the complete audience-only score.` under `non_diegetic_music` for the recording itself, or `The score follows the style of <Audio 1>` for something like it.
