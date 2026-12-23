# Writing prompts for MiniMax H3

H3 was trained on long, structured descriptions, written in English, with fixed field names. MiniMax's hosted service rewrites a short request into that form first. That rewriter is not part of the open model, so here you do its job.

MiniMax's own guide, with worked examples, is at <https://github.com/MiniMax-AI/MiniMax-H3/tree/main/skills/h3-prompt-writing>. This page gives the same rules in short form. The field names, labels and tags below must be copied exactly.

## The three parts

```text
integrated_multimodal_description: [Shot 1] Live-action, cinematic, a wide shot frames ...

overall_soundscape: ...

non_diegetic_music: ...
```

Keep this order, with an empty line between the parts.

- `integrated_multimodal_description` holds everything seen, and every sound that has a moment: actions, speech, singing, a radio in the room.
- `overall_soundscape` sums up the ambience and the sounds of actions in 1 to 4 sentences. Do not repeat the speech. Write `N/A` only for a clip that must be silent.
- `non_diegetic_music` is a score that only the audience hears: instruments, tempo and how it changes, in 1 to 3 sentences. Write `N/A` for no music.

## The description

Start `[Shot 1]` with the style, then the framing: `Live-action, cinematic, a medium shot frames ...`. Other styles are `2D-animated`, `3D CG`, `claymation`, `watercolor` and `vintage film`.

Then tell it in the order it happens. Give each person and thing its look, place and action. Say what can be seen or heard, not what it means or how it should feel. "Beautiful" and "epic" do nothing.

**Match the amount of action to the length.** One or two simple actions fill 5 seconds. Too many actions come out rushed or merged.

## Cuts

The first shot has no time. Each later shot starts with its number and the time of its cut:

```text
[Shot 2] At 00:03.000, the camera cuts to a close-up of ...
```

A cut should show something new. For a small change of angle or distance, move the camera instead. `clip.py` refuses cut times that are out of order or past the end.

## Camera

Write the move as a sentence, with its size and speed only when they matter:

> The camera pushes in with small amplitude at slow speed toward the letter in her hands.

| To get | Write |
| --- | --- |
| No movement | `holds a static shot` |
| Move forward or back | `pushes in`, `pulls out` |
| Change of focal length only | `zooms in`, `zooms out` |
| Turn on the spot | `pans left`, `pans right`, `tilts up`, `tilts down` |
| Slide sideways, rise or sink | `trucks left`, `trucks right`, `pedestals up`, `pedestals down` |
| Circle a subject | `moves in an arc shot around` |
| Follow a subject | `follows in a tracking shot` |
| See through someone's eyes | `POV` |
| Handheld or shock | `shakes slightly`, `shakes strongly` |
| Roll | `rolls clockwise`, `rolls counterclockwise` |

Size: `with small amplitude`, `with large amplitude`. Speed: `at slow speed`, `at fast speed`.

## Speech and singing

Give each voice a number, `(S1)`, `(S2)`, and keep it for the whole clip. Describe the voice where it first appears. Put only the language and the exact words inside the tag:

```text
The old man with a dry, unhurried voice (S1) says: <d>[English] It was never about the boat.</d>
```

- Two together: `The two children (S1,S2) shout together, <d>[English] Wait for us!</d>`
- Voice-over: `(S1) says in an off-screen voiceover: <d>...</d> while his lips remain completely closed.`
- A line that runs over a cut: put `<scenetrans>` where it breaks in both halves, and say that the voice continues across the cut.
- A line cut off by the end of the clip: end it with `<cutoff>`.
- Languages that MiniMax lists as stable: Arabic, Chinese, English, French, German, Italian, Japanese, Korean, Portuguese, Russian and Spanish.

Count the words. People speak about 2.5 words a second, so a 5-second clip holds about 10 words with room to breathe.

## Lettering

Put text that is visible in the scene in double quotes, and say what it is on: `a wooden sign reading "FRESH EGGS"`.

## Starting or ending on a picture

`clip.py` adds the line that says where each picture belongs on the timeline. Do not write it yourself.

**Describe the picture as well.** This engine gives the picture to the part that draws, and not to the part that reads your prompt. Look at the picture, then name in the prompt what is in it and where, so that the two agree.

- `--first`: say what is there, then what starts to move, then how it goes on.
- `--last`: make up a believable earlier moment, then lead to the picture, and say that the clip settles into it.
- Both: describe the change between them, not the two pictures. Use one shot. The closer the pictures are in place and framing, the smoother the clip.
- `--first CLIP`: start from its last moment, and repeat the look of each person, the place and the voice. The model knows nothing of the earlier clip except that one frame.
