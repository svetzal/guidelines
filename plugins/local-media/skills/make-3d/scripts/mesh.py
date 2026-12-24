"""The geometry behind shape.py: read a model, draw it, make it solid, and write it for a printer or a viewer.

Lengths are in the units of the model, whose longest side is about 1, unless a name says millimetres.
"""

import json
import struct
import zipfile
from io import BytesIO
from pathlib import Path
from typing import BinaryIO, NamedTuple

import numpy as np
from PIL import Image

NUMBERS = {5121: "u1", 5123: "<u2", 5125: "<u4", 5126: "<f4"}
WIDTHS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3}
BACKGROUND = 0.88
LIGHT = np.array([-0.4, 0.6, 0.7]) / np.linalg.norm([-0.4, 0.6, 0.7])
CELLS = 320  # along the longest side of a solid
SMALLEST_BODY = 0.002  # of the largest one; smaller loose bits are left out of a solid
SMALLEST_HOLLOW = 0.01  # of all hollow space; smaller pockets are creases on the outside
THIN = 1.5  # times its wall; a part with less in it is thin all over, or a shell that did not fill
SMALLEST_GAP = 2  # cells on each side; the least that is tried
WIDEST_GAP = 0.05  # of the longest side; a wider opening is taken to be part of the design


class Mesh(NamedTuple):
    points: np.ndarray  # N x 3, Y up
    faces: np.ndarray  # M x 3 indices, counter-clockwise seen from outside
    uv: np.ndarray | None = None  # N x 2, from the top left
    colour: Image.Image | None = None
    roughness: float = 0.6
    clearcoat: float = 0


class Repair(NamedTuple):
    gap: float  # the widest opening that was closed, as a part of the longest side; 0 for none
    bodies: int
    dropped: int  # loose bits left out
    thin: int  # parts that are thin all over, by design or because the inside could not be told from the outside


def read_glb(data: bytes) -> Mesh:
    """The mesh of a binary glTF file, with its colours. Only a file with one plain mesh is read, as this skill makes."""
    if data[:4] != b"glTF" or len(data) < 28:
        raise ValueError("it is not a GLB file")
    try:
        length = struct.unpack("<I", data[12:16])[0]
        scene, binary = json.loads(data[20 : 20 + length]), data[28 + length :]
        parts = [part for mesh in scene["meshes"] for part in mesh["primitives"]]
        if len(parts) != 1:
            raise ValueError(f"it has {len(parts)} parts, not one")
        if any(key in node for node in scene.get("nodes", []) for key in ("matrix", "scale", "rotation")):
            raise ValueError("its parts are turned or scaled")
        part = parts[0]
        if part.get("mode", 4) != 4:
            raise ValueError("it is not made of separate triangles")
        points = _numbers(scene, binary, part["attributes"]["POSITION"])
        faces = _numbers(scene, binary, part["indices"]).reshape(-1, 3).astype(np.int64)
        if not len(faces) or faces.max() >= len(points):
            raise ValueError("its triangles are missing or damaged")
        if not np.isfinite(points).all() or np.ptp(points[:, 1]) <= 0:
            raise ValueError("it has no height")
        uv = part["attributes"].get("TEXCOORD_0")
        material = scene["materials"][part["material"]] if "material" in part else {}
        return Mesh(
            points.astype(np.float64),
            faces,
            None if uv is None else _numbers(scene, binary, uv).astype(np.float64),
            _colours(scene, binary, material),
            *_shine(scene, binary, material),
        )
    except (KeyError, IndexError, ValueError, TypeError, AttributeError, struct.error, OSError) as error:
        raise ValueError(f"its mesh is stored in a way this script does not read ({error})") from error


def _numbers(scene: dict, binary: bytes, index: int) -> np.ndarray:
    entry = scene["accessors"][index]
    view = scene["bufferViews"][entry["bufferView"]]
    kind, width = NUMBERS[entry["componentType"]], WIDTHS[entry["type"]]
    if view.get("byteStride", 0) not in (0, width * np.dtype(kind).itemsize):
        raise ValueError("interleaved values")
    start = view.get("byteOffset", 0) + entry.get("byteOffset", 0)
    return np.frombuffer(binary, kind, entry["count"] * width, start).reshape(entry["count"], width)


def _colours(scene: dict, binary: bytes, material: dict) -> Image.Image | None:
    texture = material.get("pbrMetallicRoughness", {}).get("baseColorTexture")
    return texture and _picture(scene, binary, texture)


def _shine(scene: dict, binary: bytes, material: dict) -> tuple[float, float]:
    """One roughness and one clear coat for the whole surface: the models vary little over it."""
    surface = material.get("pbrMetallicRoughness", {})
    roughness = surface.get("roughnessFactor", 1)
    if texture := surface.get("metallicRoughnessTexture"):
        roughness *= np.asarray(_picture(scene, binary, texture))[:, :, 1].mean() / 255
    coat = material.get("extensions", {}).get("KHR_materials_clearcoat", {})
    return float(roughness), float(coat.get("clearcoatFactor", 0))


def _picture(scene: dict, binary: bytes, texture: dict) -> Image.Image:
    view = scene["bufferViews"][scene["images"][scene["textures"][texture["index"]]["source"]]["bufferView"]]
    start = view.get("byteOffset", 0)
    return Image.open(BytesIO(binary[start : start + view["byteLength"]])).convert("RGB")


def corners(mesh: Mesh) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    a, b, c = (mesh.points[mesh.faces[:, corner]] for corner in range(3))
    return a, b, c


def size_of(mesh: Mesh) -> tuple[float, float, float]:
    return tuple(np.ptp(mesh.points, axis=0).tolist())


def scatter(weights: np.ndarray, seed: int = 0) -> tuple[np.ndarray, np.ndarray]:
    """Random points on triangles, this many on each: the triangle of each point and its three corner weights."""
    owner = np.repeat(np.arange(len(weights)), weights)
    along, across = np.random.default_rng(seed).random((2, len(owner)), dtype=np.float32)
    root = np.sqrt(along)
    return owner, np.stack([1 - root, root * (1 - across), root * across])


# Drawing


def turned(points: np.ndarray, turn: float, tilt: float) -> np.ndarray:
    """The points as a camera sees them after a walk of so many degrees to the right round the model, and up."""
    around, up = np.radians([turn, tilt])
    spin = np.array([[np.cos(around), 0, -np.sin(around)], [0, 1, 0], [np.sin(around), 0, np.cos(around)]])
    lift = np.array([[1, 0, 0], [0, np.cos(up), -np.sin(up)], [0, np.sin(up), np.cos(up)]])
    return points @ (lift @ spin).T


def draw(mesh: Mesh, turn: float, tilt: float, size: int, plain: bool = False) -> Image.Image:
    """The model from one side, in its colours or in plain grey, which shows the shape better."""
    side = size * 2  # drawn at twice the size, then halved, for smooth edges
    seen = turned(mesh.points, turn, tilt)
    low, high = seen.min(0), seen.max(0)
    seen = (seen - (low + high) / 2) * (side * 0.94 / max(*(high - low)[:2], 1e-9))  # fills the frame from any side
    x, y = seen[:, 0] + side / 2, side / 2 - seen[:, 1]
    a, b, c = mesh.faces.T
    area = ((x[c] - x[a]) * (y[b] - y[a]) - (x[b] - x[a]) * (y[c] - y[a])) / 2
    front = area > 0
    a, b, c, area = a[front], b[front], c[front], area[front]
    owner, weight = scatter(np.ceil(area * 6).astype(int) + 1)
    a, b, c = a[owner], b[owner], c[owner]

    def between(values):
        return sum((part * values[corner].T).T for part, corner in zip(weight, (a, b, c), strict=True))

    place = between(y).astype(int).clip(0, side - 1) * side + between(x).astype(int).clip(0, side - 1)
    order = np.argsort(between(seen[:, 2]))
    nearest = np.full(side * side, -1)
    nearest[place[order]] = order  # the last one written, the nearest, stays
    drawn = nearest >= 0
    dots = nearest[drawn]
    a, b, c, weight = a[dots], b[dots], c[dots], weight[:, dots]
    normals = _normals(seen, mesh.faces)
    facing = between(normals)
    facing /= np.linalg.norm(facing, axis=1, keepdims=True) + 1e-9
    colour = np.full((len(dots), 3), 0.75)
    if not plain and mesh.uv is not None and mesh.colour is not None:
        pixels = np.asarray(mesh.colour)
        spot = between(mesh.uv) % 1 * [pixels.shape[1], pixels.shape[0]]
        colour = (pixels[spot[:, 1].astype(int), spot[:, 0].astype(int)] / 255.0) ** 2.2 * 1.5
    light = 0.35 + 0.75 * np.clip(facing @ LIGHT, 0, 1) + 0.15 * np.clip(facing[:, 2], 0, 1)
    canvas = np.full((side * side, 3), BACKGROUND)
    canvas[drawn] = np.clip(colour * light[:, None], 0, 1) ** (1 / 2.2)
    whole = Image.fromarray((canvas.reshape(side, side, 3) * 255).astype(np.uint8))
    return whole.resize((size, size), Image.Resampling.LANCZOS)


def _normals(points: np.ndarray, faces: np.ndarray) -> np.ndarray:
    """The direction each point faces. Points that a texture seam splits count as one."""
    a, b, c = (points[faces[:, corner]] for corner in range(3))
    across = np.cross(b - a, c - a)
    _, same = np.unique(points, axis=0, return_inverse=True)
    same = same.reshape(-1)
    total = [np.bincount(same[faces.reshape(-1)], np.repeat(across[:, axis], 3)) for axis in range(3)]
    return np.stack(total, 1)[same]


# A solid to print


def solid(mesh: Mesh, cells: int = CELLS) -> tuple[Mesh, Repair]:
    """One closed surface with a filled inside, from a model that is only a thin, cracked skin.

    The skin is thickened by one cell so that cracks close, openings are plugged if that makes an inside, and
    all that the outside air cannot reach is filled.
    """
    from scipy import ndimage
    from skimage.measure import marching_cubes

    low, high = mesh.points.min(0), mesh.points.max(0)
    cell = (high - low).max() / cells
    widest = int(WIDEST_GAP * cells)
    margin = widest + 4
    shape = np.ceil((high - low) / cell).astype(int) + 2 * margin + 1
    skin = _skin_points(mesh._replace(points=(mesh.points - low) / cell + margin))
    field = _distance(skin, shape) - 1
    wall = field < 0

    inside, gap = _filled(skin, wall, widest)
    parts, bodies = _bodies(inside)
    places, thin = ndimage.find_objects(parts), 0
    for body in bodies:  # one crack in one part must not leave that part a shell
        place = places[body - 1]
        own = parts[place] == body
        shell = own & wall[place]
        if own.sum() > THIN * shell.sum():
            continue
        if len(bodies) > 1:
            cells_of = tuple(np.rint(skin).astype(int).T)
            points = skin[parts[cells_of] == body] - [side.start for side in place] + margin
            filled, own_gap = _filled(points, np.pad(shell, margin), widest)
            own = filled[(slice(margin, -margin),) * 3]
            inside[place] |= own
            gap = max(gap, own_gap)
        thin += bool(own.sum() <= THIN * shell.sum())
    field[inside & ~wall] = -1
    field[~inside] = np.maximum(field[~inside], 1e-3)

    parts, bodies = _bodies(inside)
    dropped = parts.max() - len(bodies)
    field[inside & ~np.isin(parts, bodies)] = 1
    points, faces, _, _ = marching_cubes(field, 0)
    points = (points - margin) * cell + low
    repair = Repair(2 * (gap + 1) / cells if gap else 0, len(bodies), int(dropped), thin)
    return Mesh(points.astype(np.float64), faces.astype(np.int64)), repair


def _bodies(inside: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The number of the part that each cell belongs to, and the numbers of the parts that are more than crumbs."""
    from scipy import ndimage

    parts, _ = ndimage.label(inside)
    sizes = np.bincount(parts.ravel())[1:]
    return parts, np.nonzero(sizes > SMALLEST_BODY * sizes.max())[0] + 1


def _filled(skin: np.ndarray, wall: np.ndarray, widest: int) -> tuple[np.ndarray, int]:
    """The wall with all that it shuts off from the outside air, and how far openings were closed for that, in cells."""
    from scipy import ndimage

    plugged = wall
    parts, _ = ndimage.label(~wall)
    enclosed = int((parts != parts[0, 0, 0]).sum() - wall.sum())
    gap, expected = _gap_to_close(skin, wall.shape, widest)
    if gap == SMALLEST_GAP and enclosed > expected / 2:
        gap = 0  # nothing is open
    if gap:
        away = ndimage.distance_transform_edt(~wall)
        parts, _ = ndimage.label(away > gap)
        sizes = np.bincount(parts.ravel())
        sizes[[0, parts[0, 0, 0]]] = 0
        hollow = np.isin(parts, np.nonzero(sizes > SMALLEST_HOLLOW * max(sizes.sum(), 1))[0])
        if hollow.any():
            plugged = wall | (ndimage.distance_transform_edt(~hollow) <= gap + 0.5)
        else:
            gap = 0
    parts, _ = ndimage.label(~plugged)
    return parts != parts[0, 0, 0], gap


def _skin_points(mesh: Mesh) -> np.ndarray:
    a, b, c = corners(mesh)
    area = np.linalg.norm(np.cross(b - a, c - a), axis=1) / 2
    owner, weight = scatter(np.ceil(area * 8).astype(int) + 2)
    return weight[0][:, None] * a[owner] + weight[1][:, None] * b[owner] + weight[2][:, None] * c[owner]


def _distance(skin: np.ndarray, shape: np.ndarray) -> np.ndarray:
    """How far each cell is from the skin, exact near it and 3 elsewhere."""
    from scipy import ndimage
    from scipy.spatial import cKDTree

    touched = np.zeros(shape, bool)
    touched[tuple(np.rint(skin).astype(int).T)] = True
    near = np.argwhere(ndimage.binary_dilation(touched, np.ones((3, 3, 3), bool), iterations=2))
    distance, _ = cKDTree(skin).query(near, workers=-1, distance_upper_bound=3.5)
    field = np.full(shape, 3, np.float32)
    field[tuple(near.T)] = np.minimum(distance, 3)
    return field


def _gap_to_close(skin: np.ndarray, shape: np.ndarray, widest: int) -> tuple[int, int]:
    """How far to thicken the skin, in cells, for the inside to be cut off from the air, and how large that inside is.

    Found on a grid of half the detail: the inside appears all at once when the last opening closes.
    """
    from scipy import ndimage

    touched = np.zeros([(side + 1) // 2 + 1 for side in shape], bool)
    touched[tuple(np.rint(skin / 2).astype(int).T)] = True
    away = ndimage.distance_transform_edt(~touched)
    enclosed = [0]
    for step in range(widest // 2 + 1):
        parts, _ = ndimage.label(away > step)
        enclosed.append(int((parts != parts[0, 0, 0]).sum() - (away <= step).sum()))
    step = int(np.argmax(np.diff(enclosed)))
    return max(2 * step + 1, SMALLEST_GAP), enclosed[step + 1] * 8


def is_closed(faces: np.ndarray) -> bool:
    """Whether each edge joins exactly two triangles, one in each direction."""
    edges = np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])
    count = faces.max() + 1
    there, back = edges[:, 0] * count + edges[:, 1], edges[:, 1] * count + edges[:, 0]
    return len(np.unique(there)) == len(there) and np.array_equal(np.sort(there), np.sort(back))


# Files


def standing(mesh: Mesh, height_mm: float) -> Mesh:
    """The model in millimetres, Z up as printers have it, standing on zero at this height."""
    points = mesh.points[:, [0, 2, 1]] * [1, -1, 1]
    low, high = points.min(0), points.max(0)
    return mesh._replace(points=(points - low) * (height_mm / (high - low)[2]))


def write_3mf(target: Path | BinaryIO, mesh: Mesh, title: str, about: str):
    """A 3MF file, which says that its unit is the millimetre. Slicers open it."""
    points = "\n".join(f'<vertex x="{x:.4f}" y="{y:.4f}" z="{z:.4f}"/>' for x, y, z in mesh.points.tolist())
    faces = "\n".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in mesh.faces.tolist())
    model = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">\n'
        f'<metadata name="Title">{_xml(title)}</metadata>\n<metadata name="Description">{_xml(about)}</metadata>\n'
        f'<resources><object id="1" type="model" name="{_xml(title)}"><mesh>\n<vertices>\n{points}\n</vertices>\n'
        f"<triangles>\n{faces}\n</triangles>\n</mesh></object></resources>\n"
        '<build><item objectid="1"/></build>\n</model>\n'
    )
    kinds = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>\n'
    )
    links = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Target="/3D/3dmodel.model" Id="rel0" '
        'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>\n'
    )
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=4) as package:
        package.writestr("[Content_Types].xml", kinds)
        package.writestr("_rels/.rels", links)
        package.writestr("3D/3dmodel.model", model)


def _xml(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def write_usdz(target: Path | BinaryIO, mesh: Mesh, height_mm: float, about: str):
    """A USDZ file, which the Finder, Preview, iPhone and iPad show. Its unit is the centimetre."""
    points = (mesh.points - [0, mesh.points[:, 1].min(), 0]) * (height_mm / 10 / np.ptp(mesh.points[:, 1]))
    layer = f"""#usda 1.0
(
    defaultPrim = "Model"
    metersPerUnit = 0.01
    upAxis = "Y"
    doc = {json.dumps(about)}
)
def Xform "Model" (kind = "component")
{{
    def Mesh "Shape" (prepend apiSchemas = ["MaterialBindingAPI"])
    {{
        uniform token subdivisionScheme = "none"
        rel material:binding = </Model/Look>
        point3f[] points = [{_tuples(points)}]
        int[] faceVertexCounts = [{", ".join(["3"] * len(mesh.faces))}]
        int[] faceVertexIndices = [{", ".join(map(str, mesh.faces.reshape(-1).tolist()))}]
        normal3f[] normals = [{_tuples(_unit(_normals(points, mesh.faces)))}] (interpolation = "vertex")
        texCoord2f[] primvars:st = [{_tuples(mesh.uv * [1, -1] + [0, 1])}] (interpolation = "vertex")
    }}
    def Material "Look"
    {{
        token outputs:surface.connect = </Model/Look/Surface.outputs:surface>
        def Shader "Surface"
        {{
            uniform token info:id = "UsdPreviewSurface"
            color3f inputs:diffuseColor.connect = </Model/Look/Colour.outputs:rgb>
            float inputs:roughness = {mesh.roughness:.3f}
            float inputs:clearcoat = {mesh.clearcoat:.3f}
            token outputs:surface
        }}
        def Shader "Colour"
        {{
            uniform token info:id = "UsdUVTexture"
            asset inputs:file = @colour.png@
            token inputs:sourceColorSpace = "sRGB"
            float2 inputs:st.connect = </Model/Look/Place.outputs:result>
            float3 outputs:rgb
        }}
        def Shader "Place"
        {{
            uniform token info:id = "UsdPrimvarReader_float2"
            string inputs:varname = "st"
            float2 outputs:result
        }}
    }}
}}
"""
    colour = BytesIO()
    mesh.colour.save(colour, "PNG")
    with zipfile.ZipFile(target, "w", zipfile.ZIP_STORED) as package:
        for name, data in (("model.usda", layer.encode()), ("colour.png", colour.getvalue())):
            entry = zipfile.ZipInfo(name)
            # The format wants each file to start at a multiple of 64 bytes; an unused field fills the space.
            header = package.fp.tell() + 30 + len(name)
            space = -(header + 4) % 64
            entry.extra = struct.pack("<HH", 0x1986, space) + bytes(space)
            package.writestr(entry, data)


def _unit(vectors: np.ndarray) -> np.ndarray:
    return vectors / (np.linalg.norm(vectors, axis=1, keepdims=True) + 1e-12)


def _tuples(rows: np.ndarray) -> str:
    form = "(" + ", ".join(["%.5f"] * rows.shape[1]) + ")"
    return ", ".join(form % tuple(row) for row in rows.tolist())
