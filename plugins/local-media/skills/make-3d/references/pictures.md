# The picture decides

TRELLIS.2 builds what it sees and invents the rest: the back, the underside, whatever is hidden. A clear picture gives a clear model. No setting repairs a poor one.

## What a good picture shows

- **One object, whole.** Nothing cut off by the frame, a hand or another object. The model has no idea what is outside the frame.
- **From a little to one side and a little above.** That view shows the front, one side and the top. From straight ahead, the model has to guess the depth. A view from far above or below bends the proportions.
- **Even, soft light.** Shadows and bright spots end up painted on the model. Strong light from one side does it the most.
- **Sharp from front to back,** with the object at 1000 pixels or more along its longest side.
- **A plain background that differs from the object.** `check` cuts the object out with the subject finder of macOS. It is good, also on busy photos, but it can leave out a thin pole or keep a neighbour.
- **No shadow on the floor.** What is kept in the cut-out becomes solid. A shadow becomes a grey slab under the object.

## What comes out badly

| Subject | Why | Instead |
| --- | --- | --- |
| Glass, water, smoke, mirrors | The model makes opaque surfaces. A glass honey jar looked right from outside in `standard`, but it is solid and nothing shines through | Make it as an opaque thing and change the material in Blender or the game |
| Bright metal | Comes out as paint of that colour: gold in `standard`, cream in `draft` | Set the metal in Blender |
| Leafy plants, hair, fur, wire, mesh fences | Thousands of thin parts. The makers of mlx-serve warn that a leafy plant can keep the engine busy for tens of minutes | Simple, chunky, sculpted forms |
| Lettering and logos | Come out garbled. Large, sharp letters on a label became scribbles, repeated all round the jar | Add them in Blender or the slicer |
| A whole room or landscape | It is made for objects | Make the objects one by one |
| Parts that must fit or measure exactly | Every size is a guess | A CAD program such as SolidCraft |
| Two things side by side | `check` can keep both, and both are made, joined or apart | Crop or cut out the one you want |
| Moving parts | It is one surface | Make each part from its own picture |

## Make the picture with make-image

For something that does not exist yet, this is the best route, because the picture can be made to suit. Write a full caption as `make-image` explains, and put these in it:

- "Full-color studio product photograph, three-quarter view from slightly above eye level, of one small hand-painted resin figurine of..." The words figurine, die-cast toy or carved model give simple solid forms.
- "centred, with the whole figure in the frame and a wide margin of empty space on every side"
- "The background is one plain, even, very light grey surface with no horizon, no texture and no other objects." Use a dark or coloured one for a white object.
- "The light is soft and even from large diffusers on both sides, so there are no hard shadows."
- "Everything is in sharp focus from front to back. There is no text."
- Say what the hidden side looks like only if part of it shows. The 3D model never sees the text.

For a character that will be posed or animated, ask for a standing figure with the arms held away from the body and the legs apart. Limbs that touch are joined into one.

For a print, ask for what prints well: a flat base, thick legs, ears and tails, nothing thin that sticks out. The base must be visible: a caption with a base in it can still give a picture without one.

## From a photo of a real thing

Put it on a table away from the wall, in the shade or by a window with a thin curtain. Step back and zoom in, so that the near parts do not look too large. Move other things out of the frame. If `check` keeps too much, crop the photo. If it leaves a part out, use a background that differs more in colour, or cut the object out by hand and save it as a PNG with transparency: that is then used as it is.

`make-image` can also repair a photo first with `edit`: "Remove the background and the hand, and show the mug alone on a plain light grey surface." It redraws the whole picture, so small details change.
