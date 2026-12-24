"""Run with: uv run --no-project --with pytest --with pillow --with numpy --with scipy --with scikit-image \
pytest -p no:cacheprovider test_shape.py"""

import json
import struct
import zipfile
from io import BytesIO
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from mesh import (
    Mesh,
    Repair,
    draw,
    is_closed,
    read_glb,
    size_of,
    solid,
    standing,
    write_3mf,
    write_usdz,
)
from shape import (
    FACES,
    FINISH,
    MODEL,
    QUALITY,
    Remote,
    ShapeError,
    bytes_to_download,
    check_faces,
    check_room,
    choose_seeds,
    drive_of,
    failure_reason,
    file_stem,
    holds_another_model,
    is_final,
    next_number,
    on_pink,
    repair_notes,
    request_body,
    subject_notes,
)

CUBE = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)], float)
CUBE_FACES = np.array(
    [
        *([0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1]),
        *([2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]),
    ]
)


def box(low=(0, 0, 0), high=(1, 1, 1), without=()) -> Mesh:
    faces = np.delete(CUBE_FACES, list(without), axis=0)
    return Mesh(np.array(low) + CUBE * (np.array(high) - np.array(low)), faces)


def joined(*meshes: Mesh) -> Mesh:
    starts = np.cumsum([0, *(len(mesh.points) for mesh in meshes)])
    faces = [mesh.faces + start for mesh, start in zip(meshes, starts, strict=False)]
    return Mesh(np.concatenate([mesh.points for mesh in meshes]), np.concatenate(faces))


def inside_out(mesh: Mesh) -> Mesh:
    return mesh._replace(faces=mesh.faces[:, ::-1])


def coloured() -> Mesh:
    """A box with a red left half and a blue right half on its colour map; the front shows both."""
    colour = Image.new("RGB", (64, 64), (255, 0, 0))
    colour.paste((0, 0, 255), (32, 0, 64, 64))
    mesh = box()
    return mesh._replace(uv=mesh.points[:, :2] * 0.98 + 0.01, colour=colour)


def volume(mesh: Mesh) -> float:
    a, b, c = (mesh.points[mesh.faces[:, corner]] for corner in range(3))
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6)


def glb(mesh: Mesh, **changes) -> bytes:
    picture = BytesIO()
    mesh.colour.save(picture, "PNG")
    blocks = [
        mesh.points.astype("<f4").tobytes(),
        mesh.uv.astype("<f4").tobytes(),
        mesh.faces.astype("<u4").tobytes(),
        picture.getvalue(),
    ]
    starts = np.cumsum([0, *map(len, blocks)]).tolist()
    scene = {
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": len(mesh.points), "type": "VEC3"},
            {"bufferView": 1, "componentType": 5126, "count": len(mesh.points), "type": "VEC2"},
            {"bufferView": 2, "componentType": 5125, "count": mesh.faces.size, "type": "SCALAR"},
        ],
        "bufferViews": [
            {"byteOffset": start, "byteLength": len(block)} for start, block in zip(starts, blocks, strict=False)
        ],
        "images": [{"bufferView": 3}],
        "textures": [{"source": 0}],
        "materials": [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}],
        "meshes": [
            {"primitives": [{"attributes": {"POSITION": 0, "TEXCOORD_0": 1}, "indices": 2, "material": 0}]},
        ],
    } | changes
    text = json.dumps(scene).encode()
    text += b" " * (-len(text) % 4)
    binary = b"".join(blocks)
    head = struct.pack("<4sIIII", b"glTF", 2, 28 + len(text) + len(binary), len(text), 0x4E4F534A)
    return head + text + struct.pack("<II", len(binary), 0x004E4942) + binary


# Models


def test_a_glb_is_read_with_its_shape_and_colours():
    made = coloured()
    found = read_glb(glb(made))
    assert np.allclose(found.points, made.points)
    assert np.array_equal(found.faces, made.faces)
    assert np.allclose(found.uv, made.uv)
    assert found.colour.getpixel((2, 2)) == (255, 0, 0)


@pytest.mark.parametrize("data", [b"", b"PK\3\4" + bytes(40), glb(coloured())[:200], glb(coloured(), meshes=[])])
def test_what_is_not_a_whole_glb_is_refused(data):
    with pytest.raises(ValueError, match=r"GLB|does not read"):
        read_glb(data)


TWO = {"meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 2}] * 2}]}
STRIP = {"meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 2, "mode": 5}]}]}
NO_MATERIAL = {"materials": [None]}


@pytest.mark.parametrize("changes", [TWO, STRIP, NO_MATERIAL, {"nodes": [{"mesh": 0, "scale": [1, 3, 1]}]}])
def test_a_glb_that_would_be_read_wrongly_is_refused(changes):
    with pytest.raises(ValueError, match="does not read"):
        read_glb(glb(coloured(), **changes))


def test_a_mesh_that_is_damaged_or_flat_is_refused():
    whole = coloured()
    with pytest.raises(ValueError, match="damaged"):
        read_glb(glb(whole._replace(faces=whole.faces + 5)))
    with pytest.raises(ValueError, match="height"):
        read_glb(glb(whole._replace(points=whole.points * [1, 0, 1])))


def test_the_finish_is_read_and_passed_on():
    coat = {"KHR_materials_clearcoat": {"clearcoatFactor": 1}}
    look = {"baseColorTexture": {"index": 0}, "roughnessFactor": 0.4}
    glossy = read_glb(glb(coloured(), materials=[{"pbrMetallicRoughness": look, "extensions": coat}]))
    assert (glossy.roughness, glossy.clearcoat) == (0.4, 1)
    file = BytesIO()
    write_usdz(file, glossy, 80, "")
    layer = zipfile.ZipFile(file).read("model.usda").decode()
    assert "inputs:roughness = 0.400" in layer
    assert "inputs:clearcoat = 1.000" in layer


def middle(image: Image.Image, across: float) -> tuple[int, int, int]:
    return image.getpixel((round(image.width * across), image.height // 2))


def test_a_drawing_shows_the_front_with_left_on_the_left():
    red, blue = (middle(draw(coloured(), 0, 0, 120), across) for across in (0.3, 0.7))
    assert red[0] > 150 > red[2]
    assert blue[2] > 150 > blue[0]


def test_the_back_is_seen_after_half_a_turn():
    left, right = (middle(draw(coloured(), 180, 0, 120), across) for across in (0.3, 0.7))
    assert left[2] > left[0]
    assert right[0] > right[2]


def test_a_quarter_turn_goes_to_the_right_of_the_viewer():
    assert middle(draw(coloured(), 90, 0, 120), 0.5)[2] > 100


def test_a_tilt_looks_from_above():
    half = joined(box(high=(1, 0.1, 1)), box((0, 0, 0), (1, 1, 0.1)))  # a floor with a wall at the back
    from_above, from_below = draw(half, 0, 80, 120, True), draw(half, 0, -80, 120, True)
    assert middle(from_above, 0.5) > middle(from_below, 0.5)


def test_the_nearer_part_hides_the_one_behind():
    colour = Image.new("RGB", (2, 1), (255, 0, 0))
    colour.putpixel((1, 0), (0, 0, 255))
    pair = joined(box(high=(1, 1, 0.1)), box((0, 0, 0.5), (1, 1, 0.6)))
    uv = np.repeat([[0.25, 0.5], [0.75, 0.5]], 8, axis=0)
    red, _, blue = middle(draw(pair._replace(uv=uv, colour=colour), 0, 0, 80), 0.5)
    assert blue > red


# Solids


def test_a_thin_shell_becomes_full():
    shell = joined(box(), inside_out(box((0.02,) * 3, (0.98,) * 3)))
    full, repair = solid(shell, cells=64)
    assert is_closed(full.faces)
    assert volume(shell) < 0.12
    assert volume(full) == pytest.approx((1 + 2 / 64) ** 3, rel=0.02)
    assert repair == Repair(0, 1, 0, 0)


def test_a_slit_is_closed_and_reported():
    """A box whose top is two lids with a slit between them."""
    top = [6, 7]
    lids = joined(box((0, 0.97, 0), (0.48, 1, 1)), box((0.52, 0.97, 0), (1, 1, 1)))
    full, repair = solid(joined(box(without=top), lids), cells=100)
    assert is_closed(full.faces)
    assert volume(full) > 0.95
    assert 0.04 <= repair.gap <= 0.1
    assert repair.thin == 0


def test_a_wide_opening_stays_open():
    """A cup is a cup: only its wall is solid."""
    cup, repair = solid(box(without=[6, 7]), cells=64)
    assert is_closed(cup.faces)
    assert volume(cup) < 0.3
    assert repair.thin == 1


def test_a_cracked_part_beside_a_whole_one_is_filled_too():
    side = 0.7
    lids = joined(box((1.5, 0.68, 0), (1.825, side, side)), box((1.875, 0.68, 0), (2.2, side, side)))
    cracked = joined(box((1.5, 0, 0), (2.2, side, side), without=[6, 7]), lids)
    full, repair = solid(joined(box(), cracked), cells=160)
    assert is_closed(full.faces)
    assert volume(full) > 0.95 * (1 + side**3)
    assert (repair.bodies, repair.thin) == (2, 0)
    assert repair.gap > 0


def test_a_part_that_cannot_be_filled_is_counted():
    cup = box((1.5, 0, 0), (2.2, 0.7, 0.7), without=[6, 7])
    full, repair = solid(joined(box(), cup), cells=128)
    assert is_closed(full.faces)
    assert (repair.bodies, repair.thin) == (2, 1)


def test_separate_parts_stay_and_crumbs_go():
    parts = joined(box(), box((1.5, 0, 0), (2, 0.5, 0.5)), box((1.2, 0.9, 0.9), (1.22, 0.92, 0.92)))
    full, repair = solid(parts, cells=128)
    assert is_closed(full.faces)
    assert (repair.bodies, repair.dropped) == (2, 1)
    assert volume(full) == pytest.approx((1 + 2 / 64) ** 3 + (0.5 + 2 / 64) ** 3, rel=0.02)


def test_an_open_or_folded_surface_is_not_closed():
    assert is_closed(CUBE_FACES)
    assert not is_closed(CUBE_FACES[1:])
    assert not is_closed(np.concatenate([CUBE_FACES[1:], CUBE_FACES[:1, ::-1]]))


def test_a_print_stands_upright_on_the_plate_at_the_height_asked():
    model = standing(box((-1, -2, -3), (1, 2, 3)), 80)
    assert np.allclose(model.points.min(0), 0)
    assert size_of(model) == pytest.approx((40, 120, 80))
    assert volume(model) > 0


# Files


def test_a_3mf_holds_the_model_in_millimetres():
    file = BytesIO()
    write_3mf(file, standing(box(), 80), 'Fox & "friends"', "AI-generated")
    with zipfile.ZipFile(file) as package:
        model = package.read("3D/3dmodel.model").decode()
        assert {"[Content_Types].xml", "_rels/.rels"} < set(package.namelist())
    assert 'unit="millimeter"' in model
    assert model.count("<vertex ") == 8
    assert model.count("<triangle ") == 12
    assert 'z="80.0000"' in model
    assert "Fox &amp; &quot;friends&quot;" in model


def test_a_usdz_is_stored_as_the_format_wants():
    file = BytesIO()
    write_usdz(file, coloured(), 80, 'say "AI-generated"')
    data = file.getvalue()
    with zipfile.ZipFile(file) as package:
        entries = package.infolist()
        layer = package.read("model.usda").decode()
    assert [entry.filename for entry in entries] == ["model.usda", "colour.png"]
    for entry in entries:
        name, extra = struct.unpack("<HH", data[entry.header_offset + 26 : entry.header_offset + 30])
        assert (entry.header_offset + 30 + name + extra) % 64 == 0
        assert entry.compress_type == zipfile.ZIP_STORED
    assert "(8.00000, 8.00000, 8.00000)" in layer
    assert "metersPerUnit = 0.01" in layer
    assert 'upAxis = "Y"' in layer


# Inputs


def test_a_subject_with_room_round_it_needs_no_note():
    assert subject_notes((100, 100, 900, 900), (1000, 1000)) == []


def test_a_cut_off_or_small_subject_is_noted():
    notes = subject_notes((0, 100, 400, 300), (1000, 300))
    assert "left and bottom edge" in notes[0]
    assert "400 pixels" in notes[1]


def test_a_picture_without_a_subject_is_refused():
    with pytest.raises(ShapeError, match="transparent"):
        subject_notes(None, (10, 10))


def test_what_is_left_out_is_pink():
    cutout = Image.new("RGBA", (4, 4), (9, 9, 9, 0))
    cutout.putpixel((1, 1), (10, 200, 30, 255))
    shown = on_pink(_png(cutout))
    assert shown.getpixel((1, 1)) == (10, 200, 30)
    assert shown.getpixel((3, 3)) == (255, 0, 200)


def _png(image) -> bytes:
    data = BytesIO()
    image.save(data, "PNG")
    return data.getvalue()


@pytest.mark.parametrize("faces", FACES)
def test_the_limits_of_faces_are_allowed(faces):
    check_faces(faces)


@pytest.mark.parametrize("faces", [FACES[0] - 1, FACES[1] + 1])
def test_too_few_or_too_many_faces_are_refused(faces):
    with pytest.raises(ShapeError, match="--faces"):
        check_faces(faces)


def test_a_request_carries_the_picture_the_seed_and_the_settings():
    body = request_body(b"abc", QUALITY["draft"] | FINISH["gloss"], 7)
    assert body == {
        "image": "YWJj",
        "seed": 7,
        "stream": True,
        "resolution": 512,
        "roughness_scale": 0.4,
        "clearcoat": 1.0,
    }


def test_repairs_are_told_in_millimetres():
    assert repair_notes(Repair(0, 1, 0, 0), 80) == []
    notes = " ".join(repair_notes(Repair(0.05, 3, 2, 1), 80))
    for part in ("4.0 mm", "3 separate parts", "left out: 2", "1 of its 3 parts"):
        assert part in notes


# Names, seeds and downloads


@pytest.mark.parametrize(
    ("text", "stem"),
    [("Red Fox!", "red-fox"), ("IMG_2041", "img-2041"), ("a b c d e f g", "a-b-c-d-e-f"), ("...", "model")],
)
def test_file_names_are_short_and_plain(text, stem):
    assert file_stem(text) == stem


def test_numbers_carry_on_from_the_highest():
    names = ["fox-01-seed7.glb", "Fox-04-seed9.json", "fox-cub-09-seed1.glb", "notes.txt"]
    assert next_number("fox", names) == 5
    assert next_number("hare", names) == 1


def test_seeds_are_drawn_or_taken_as_given():
    assert choose_seeds(None, 2, iter([5, 6]).__next__) == [5, 6]
    assert choose_seeds([7], 1, None) == [7]
    with pytest.raises(ShapeError):
        choose_seeds([-1], 1, None)


FILES = (Remote("a", "", 10, ""), Remote("b/c", "", 100, ""))


def test_a_download_counts_what_is_there():
    assert bytes_to_download(FILES, {}, {}) == 110
    assert bytes_to_download(FILES, {"a": 10}, {"b/c": 40}) == 60
    assert bytes_to_download(FILES, {"a": 9}, {"b/c": 400}) == 110


def test_a_folder_with_other_files_of_the_same_name_is_known():
    assert holds_another_model(FILES, {"a": 11})
    assert not holds_another_model(FILES, {"a": 10})


def test_a_full_disk_is_refused_before_the_download():
    check_room(int(9e9), int(15e9))
    with pytest.raises(ShapeError, match="disk"):
        check_room(int(9e9), int(12e9))


def test_only_a_lasting_refusal_ends_the_tries():
    assert is_final("The requested URL returned error: 404")
    assert not is_final("The requested URL returned error: 429")
    assert not is_final("Connection reset")


def test_the_reason_is_the_last_error_in_the_log():
    assert failure_reason("load failed: no memory.\nbye\n") == "load failed: no memory"
    assert failure_reason("") == "no reason given"


def test_the_model_files_are_told_apart():
    assert len({file.name for file in MODEL.files}) == len(MODEL.files)
    assert all(len(file.sha256) == 64 and file.url.endswith(file.name) for file in MODEL.files)


def test_the_drive_of_a_folder_is_known():
    assert drive_of(Path("/Volumes/Big Disk/models/one")) == "Big Disk"
    assert drive_of(Path("/Users/ann/Volumes/models")) is None
    assert drive_of(Path("/Volumes")) is None
