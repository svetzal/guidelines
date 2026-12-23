# Layout boxes

Use boxes to place elements exactly, or to change one part of an image and hold the rest. They are JSON, written in the prompt after the description. Put the whole prompt in a file and pass it with `--prompt-file`. Adapted from the [maker's guide](https://docs.bfl.ai/flux_3/flux3_image_bounding_boxes).

A box is `[top, left, bottom, right]`, in whole numbers from 0 to 1000, whatever the image's size or shape. From pixels: `top / height * 1000`, `left / width * 1000`, and so on.

## New image

Name each element in the description as `<name_1>`, then give one row for each:

```text
A flat poster with a black running figure <runner_1> centred on a yellow background <background_1>, under the headline <title_1>. [{"id": "background_1", "bbox": [0, 0, 1000, 1000], "desc": "Flat yellow with a fine paper grain."}, {"id": "runner_1", "bbox": [300, 200, 900, 800], "desc": "A black silhouette in mid-stride, facing left."}, {"id": "title_1", "bbox": [80, 150, 220, 850], "desc": "Bold black text reading \"RUN HOME\"."}]
```

Pass the `--size` that the boxes were planned for.

## Edit

The first image is `ref_image_0`, the second is `ref_image_1`. Say the change in words, say what stays the same, then list the rows:

| To | `from` | `src_bbox` | `tgt_bbox` |
| --- | --- | --- | --- |
| Keep | `"ref_image_0"` | its box | the same box |
| Move or resize | `"ref_image_0"` | its box | the new box |
| Add, replace or recolour | `null` | `null` | its box; `desc` says what it becomes |
| Remove | `"ref_image_0"` | its box | `null` |

```text
In <ref_image_0>, remove the orange cat <cat_1> and its shadow from the blanket <blanket_1>. Keep the rest of the image completely unchanged. [{"id": "cat_1", "from": "ref_image_0", "src_bbox": [265, 40, 855, 400], "tgt_bbox": null, "desc": "An orange cat."}, {"id": "blanket_1", "from": "ref_image_0", "src_bbox": [600, 0, 1000, 500], "tgt_bbox": [600, 0, 1000, 500], "desc": "A folded grey blanket."}]
```

## What makes it work

- Write the description as a full caption (see `captions.md`), but keep each element short there: "a wicker table <table_1>". Its looks go in its `desc`.
- `desc` says what the element is and looks like, never where it is. Describe people fully: age, skin, hair, each garment, pose, expression. For lettering, give the exact words in quotes and the type style.
- Name every row once in the description, each in its own angle brackets: "two chairs <chair_1> <chair_2>".
- One thing is one row. Up to about ten equal things can have a row each; a bigger group is one row with its count and arrangement.
- Draw each box tight around the whole thing. Boxes may overlap.
- Look at the image and measure the boxes. Do not guess them.
- Give a *Keep* row to each thing that must not move, and to all lettering, with the exact words in quotes.
- Give each line of text its own row.
- Boxes guide placement; they do not clip. Very small new elements (about 40 by 25 pixels) often fail to appear.
