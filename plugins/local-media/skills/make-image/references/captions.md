# Captions

FLUX 3 Image Klein was trained on long, plain captions. The maker's own tools never send it a short request: a second model first rewrites the request as a full caption, and results are "noticeably weaker" without that step. That second model is not installed here, so **you do its job**: turn the user's request into a caption in this form and pass it with `--prompt-file`.

This is a digest of Black Forest Labs' instructions for that step ([`pup_prompts_external_vlm.json`](https://github.com/black-forest-labs/flux-3-image-klein/blob/main/src/flux3/pup_prompts_external_vlm.json), Apache 2.0) and their [prompting guide](https://docs.bfl.ml/guides/prompting_summary). The guide is mostly about the larger FLUX 3 Image, which rewrites prompts itself, so its short example prompts do not suit this model.

## A new image

One block of English prose, 200 to 350 words, up to 500 for a crowded scene. No headings, lists or line breaks. In this order:

1. **Medium and light, as the opening words.** "Full-color outdoor photograph, eye-level medium-wide shot in late afternoon sunlight, showing..." See the table below.
2. **The place**: indoors or out, what kind, weather, where the light comes from, how hard and what colour it is.
3. **The subject**: what it is and does, materials, colours, state. For each person in focus: apparent ethnicity, gender, age range, skin, hair, each garment, pose, where they look. Whatever the request leaves open, decide. Left open, it comes out generic.
4. **The rest of the frame**, in a steady order: "On the left, ...", "In the foreground, ...", "Behind them, ...". Give everything a position and a relation to its neighbour.
5. **The background, briefly**: about 40 words. Things out of focus are only shapes and colours. Detail there makes the picture look flat and artificial.

Keep every fact in the request: counts, colours, wording, positions. Describe up to about ten of something one by one. Beyond that, give the exact number and the arrangement.

### Wording

- State what is there, flatly. Not "we can see", "appears", "this image shows", or "perhaps".
- Leave out praise and mood: stunning, dramatic, ultra-detailed, masterpiece, cinematic, cosy. Write the physical fact instead. "Joyful" is "mouth open in a laugh, eyes creased". "Golden hour" is a low sun from one side and long shadows.
- For a photograph, never write "photorealistic" or "realistic": those words lead to the look of a computer render. Write "Full-color outdoor photograph".
- Plain colour names, without "vibrant", "rich" or "vivid".
- Background blur only if it was asked for or the style needs it. To make something the focus, make it large and central.
- There is no negative prompt. "No people" becomes "an empty street". "No text" becomes "blank, unmarked walls".
- Do not mention the picture's shape or size. Plan for it: a wide image spreads things sideways, a tall one stacks them.

### Example

Request: "A man walking with his dog, afternoon sun". Black Forest Labs' caption:

> Full-color outdoor photograph, eye-level medium-wide shot in late afternoon sunlight, showing a man walking his dog along a neighborhood sidewalk. The low sun shines from the upper right, casting long shadows across the pavement and lighting the man's face and clothing with warm side light. Slightly left of center, a white man in his thirties with fair skin, short brown hair, and light stubble walks toward frame-left at an easy pace. He wears a faded olive overshirt over a plain grey T-shirt, dark blue jeans, and worn brown leather shoes. A canvas backpack hangs from one shoulder, and he looks down at the dog while holding a loose black leash in his right hand. Beside him on the right, a medium-sized golden retriever walks close to his leg, its cream-gold coat catching the sunlight. The dog wears a red fabric collar attached to the leash, with its head lowered toward the grass and its tail raised behind it. In the foreground, the concrete sidewalk is scattered with dry leaves and narrow cracks, bordered by a strip of uneven green lawn. Behind them, a row of modest houses, wooden fences, and leafy trees recedes into the background; parked cars form muted shapes beneath the trees. Sunlit foliage glows yellow-green along the right side, while shaded areas remain dull green and brown.

## Words the model knows

| To set | Write |
| --- | --- |
| Photograph | Full-color outdoor (or indoor) photograph, Studio photograph, Close-up photograph, Black and white photograph with visible film grain |
| Other medium | Flat vector illustration, Anime-style illustration, Watercolor illustration, Oil painting with thick brushstrokes, Digital painting, 3D computer-animated rendering, Pencil drawing, Comic book illustration |
| Era or stock | 2000s digicam with direct flash, 1980s print with warm color cast and soft focus, shot on Kodak Portra 400 with natural grain |
| Shot | extreme close-up, close-up, medium shot, full-body, wide shot, macro |
| Angle | eye-level, low angle, high angle, bird's-eye view, worm's-eye view, straight-on, over-the-shoulder, tilted (Dutch) angle |
| Lens | 24mm wide angle, 50mm, 85mm portrait, 135mm telephoto, fisheye, anamorphic |
| Focus | shallow depth of field (f/1.4 to f/2.8), everything sharp from front to back (f/8 to f/16), motion blur |
| Light, by source | window light, overcast daylight, hard midday sun, low sun, candle, neon, bare bulb, camera flash, softbox |
| Light, by direction | from the upper left, backlit with a bright rim, split across the face, triangle of light on the shadowed cheek (Rembrandt) |
| Layout | centered and symmetrical, off-center, large plain area on the left, seen through a doorway |
| Illustration line and colour | thick black outlines, no shading, limited palette of red, cream and navy, halftone dots, visible paper grain |

Take what the picture needs. One or two effects are plenty.

## Colours

Tie each colour to one named thing, and give both its name and its hex code: `a canvas apron in dark teal, color #1B6B6F`. For a gradient, give both ends: `a backdrop that runs from hot pink #FF0080 on the left to blue #0070F3 on the right`.

This model comes near a code, not onto it. Measured in tests:

| Asked for | Came out |
| --- | --- |
| `color #1B6B6F`, no name, on cloth | `#3E4841`, a grey-green |
| "teal, #1B6B6F" on cloth | `#3F7074` |
| "dark teal, color #1B6B6F" in a flat poster | `#245B5D` |
| "warm orange, color #E8A847" in a flat poster | `#DE7E2C`. The name pulled it away: the code is a golden amber |

So choose a name that truly fits the code. When a brand colour must be exact, tell the user it is only near, and correct it afterwards in an image editor.

## Lettering

- Only words inside double quotes come out right. Give the exact spelling and capitals, and `\n` for a line break: `reads "SALT\n&\nHUGS"`.
- Say where it is, then its weight, case, colour and style: `in bold white sans-serif capitals`, `hand-lettered in chalk`, `glowing red neon tubing`, `carved into the stone`. A font name works only as a comparison.
- If the picture needs text that nobody supplied, such as a menu, write the words yourself. "A menu with dishes" gives gibberish. Say that small print is illegible, or leave it out.
- Keep it short. For more than two pieces of text, give each a box: see `layouts.md`.

## An edit

The model redraws the whole picture, but holds what the prompt tells it to hold. Look at the image first and name things as they really look. There are two forms.

**A short command**, 40 to 90 words, for changing, removing or recolouring something that is already there. Say which thing, its finished state, then what stays:

> Change the color of the kneeling woman's canvas apron from dark green to teal blue, color #1B6B6F, including the straps, pocket and lower folds, with the light and shadow falling across it as before. Change the wording on the dark wooden sign on the back wall from "BACK SOON" to "OPEN LATE", matching the original's font, size, white paint and perspective. Keep the woman, the bicycle, the tools and the rest of the garage untouched.

**A full caption**, 100 to 200 words, for adding something, changing the light or season, or anything that touches much of the picture: "Create a photograph preserving the first image exactly as the canvas: keep the same ..." with the main things and their places, then the change, then "Keep unchanged ..." with the rest. Black Forest Labs' caption for "put a red bandana around the dog's neck", shortened:

> Create a photograph preserving the first image exactly as the canvas: keep the same golden retriever seated in the same position on the broad beach, with its body facing forward, front paws planted in the sand, head held near-frontally, and calm direct gaze toward the camera. Add a red triangular bandana tied securely around the dog's neck, with the knot centered beneath its chin and the two pointed ends resting over the wet chest fur, with natural folds and contact shadows. Keep unchanged the pale gray-beige sand, scattered shells and footprints, the calm ocean horizon, and the layered gray-blue storm clouds. Preserve the same eye-level camera position, square composition, subdued overcast daylight, colors and perspective.

Both forms were tried on the apron and sign above, with one seed. Both changed the sign and kept everything else in place. Only the short command clearly changed the apron. If a change does not take, describe less of what stays and name the old and the new state.

| To | Say |
| --- | --- |
| Remove | what goes, and what is there instead: "filling in the wall, desk and chair behind him" |
| Replace or recolour | which one, by looks and place, and what it becomes: "the second car from the left is now #C0392B" |
| Change lettering | the new words in quotes, "in the same font, size, colour and perspective" |
| Change light, season or weather | the full new state: snow on which surfaces, which windows glow, colour of the sky |
| Restyle | the new medium with its line, colour and texture, and "keep the proportions and layout" |

When several similar things match, or a position must be exact, use boxes: see `layouts.md`.

## Several images

Refer to "the first image", "the second image". Put the scene, or the image whose shape you want, first. Give each one a job, and say how the parts meet:

> Create a photograph preserving the first image exactly as the canvas: [what stays]. Print the golden retriever from the second image onto the front of the mug, replacing only its plain white surface. Depict [the dog], but omit the beach, ocean and sky. It follows the mug's curve and takes the same low sunlight.

- **Subject or product**: list the features that must survive, such as face, clothes, shape and label.
- **Style**: "Re-create the first image in the style of the second", then name that style's palette, line and texture.
- **Material**: the shape from one image, the surface from another.
