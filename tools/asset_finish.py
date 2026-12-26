"""Build a model from its recipe (or clean up a raw mesh), preview, paint, and export it to GLB.

  blender -b --factory-startup -P tools/asset_finish.py -- clean <name>
  blender -b --factory-startup -P tools/asset_finish.py -- preview <name>
  blender -b --factory-startup -P tools/asset_finish.py -- paint <name>
  blender -b --factory-startup -P tools/asset_finish.py -- export <name>
  ... -- paint <name> --only <model> --out some/folder

clean    build from code (or clean raw mesh) -> <model>.blend: scaled, on the ground, flat-shaded
preview  render an unpainted 4-view clay sheet beside the concept (for silhouette sign-off)
paint    colour that .blend from the palette in pipeline.json, and render it beside its concept
export   export <model>.blend -> <model>.glb after passing tools/asset_check.py

What's particular to an asset is its recipe, art-src/<name>/finish.py. Sizes are in metres:

  RAMPS = {"wood": "3a2a1e 4f3826 6b4a32 8a6444", "iron": "2e3136 464a50 6a6e74 93969a"}

  def paint_crate(f):
      return "iron" if f.part == "band" else "wood"

  GAME = "assets/props/example_crate"

  MODELS = {
      "example_crate": dict(build=make_crate, triangles=800, paint=paint_crate),
  }

  GAME       the folder its GLBs live in (default <default_props_dir>/<name> from pipeline.json).
             When engine == "godot", <name>_mat.tres is created there if missing.
  raw        raw mesh file to clean up instead of build, beside the recipe
  height     finished size; or width (X) or depth (Y) instead (exactly one, for raw meshes)
  triangles  triangle budget (for build: hard limit; for raw: decimation target)
  turn       degrees round the vertical, for raw meshes (default 0)
  grip       for a held weapon/tool: how far the origin sits above its lowest point (default 0, on the ground)
  drop       loose parts with less than this share of faces are dropped (raw meshes, default 0.01)
  shape      optional function(bm) to reshape a raw mesh before decimation
  concept    reference image filename beside the recipe
  views      explicit views for asset_compare.py: [(filename, turn_deg, tilt_deg), ...]
  build      function returning an asset_shapes.Model
  paint      function(Face) -> ramp name in RAMPS (dark to light; colours validated against pipeline.json)
  bends      optional dict of blend shapes: {"Drawn": build_fn}
  open       part names to shade as unoccluded (for broad flat surfaces with small objects on them)
  woven      ramp names exempt from single-face speckle cleanup
  panels     True to average light per coplanar panel (boards, blades, dressed stone)
  skyward    True to point vertex normals straight up (grass blades)

Nothing is overwritten unasked: clean won't replace a .blend, paint won't replace hand-edited colours,
and export won't replace a GLB without --force. A model with check errors is never exported.
"""
import argparse
import hashlib
import json
import math
import random
import runpy
import shutil
import sys
import tempfile
import traceback
from contextlib import contextmanager
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector, noise
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True
import asset_check
import pipeline_config as cfg

ROOT = cfg.ROOT
KEYS = {"raw", "height", "width", "depth", "triangles", "turn", "grip", "drop", "shape", "concept", "views", "paint", "build", "open", "panels", "woven", "skyward", "bends"}
AXES = {"width": 0, "depth": 1, "height": 2}

LIGHT = Vector((0.4, -0.3, 0.87)).normalized()    # mostly from above, slightly off-axis so vertical facets differ
REACH = 0.15        # AO ray reach, as a share of the model's longest side
SHADE = 0.9         # how much darker a fully tucked-in face gets
VARIETY = 0.09      # subtle per-patch light drift
PAINTED = "asset_finish_colours"    # fingerprint of colours written by paint


class Problem(Exception):
    """Something wrong with the recipe or the mesh, reported plainly rather than as a stack trace."""


def read_recipe(folder):
    path = folder / "finish.py"
    if not path.exists():
        raise Problem(f"no recipe at {path}")
    recipe = runpy.run_path(str(path))
    models, ramps = recipe.get("MODELS"), recipe.get("RAMPS", {})
    if not models:
        raise Problem(f"{path} has no MODELS")
    for name, r in models.items():
        if unknown := set(r) - KEYS:
            raise Problem(f"{name}: don't know {', '.join(sorted(unknown))}")
        if "concept" in r and not (folder / r["concept"]).exists():
            raise Problem(f"{name}: no {r['concept']} in {folder}")
        if gone := [v[0] for v in r.get("views", ()) if not (folder / v[0]).exists()]:
            raise Problem(f"{name}: no {', '.join(gone)} in {folder}")
        if missing := {"build" if "build" in r else "raw", "triangles"} - set(r):
            raise Problem(f"{name}: needs {', '.join(sorted(missing))}")
        if "build" in r:
            if spare := set(r) & {"raw", "shape", "drop", "turn", *AXES}:
                raise Problem(f"{name}: {', '.join(sorted(spare))} can't go with build, which makes it as it should be")
            continue
        if len(set(r) & set(AXES)) != 1:
            raise Problem(f"{name}: give exactly one of height, width or depth")
        if not (folder / r["raw"]).exists():
            raise Problem(f"{name}: no {r['raw']} in {folder}")
    ramps = {k: [c.lstrip("#").lower() for c in (v.split() if isinstance(v, str) else v)] for k, v in ramps.items()}
    allowed = cfg.palette_hexes()
    if allowed:
        for k, steps in ramps.items():
            if wrong := [c for c in steps if c not in allowed]:
                raise Problem(f"ramp {k}: {', '.join(wrong)} not in pipeline.json palette")
    default_game = f"{cfg.default_props_dir()}/{folder.name}"
    return models, ramps, recipe.get("GAME", default_game)


def bounds(bm):
    return (Vector(min(v.co[i] for v in bm.verts) for i in range(3)),
            Vector(max(v.co[i] for v in bm.verts) for i in range(3)))


def settle(bm):
    """The middle of its base to the origin."""
    low, high = bounds(bm)
    bmesh.ops.translate(bm, verts=bm.verts, vec=(-(low.x + high.x) / 2, -(low.y + high.y) / 2, -low.z))


def fit(bm, axis, length):
    """Scale evenly to this length along one axis, and settle it."""
    low, high = bounds(bm)
    bmesh.ops.scale(bm, verts=bm.verts, vec=[length / (high - low)[axis]] * 3)
    settle(bm)


def loose_parts(bm):
    """The faces of each unconnected part, biggest first."""
    parts, seen = [], set()
    for face in bm.faces:
        if face in seen:
            continue
        part, stack = [], [face]
        seen.add(face)
        while stack:
            f = stack.pop()
            part.append(f)
            for v in f.verts:
                for other in v.link_faces:
                    if other not in seen:
                        seen.add(other)
                        stack.append(other)
        parts.append(part)
    return sorted(parts, key=len, reverse=True)


def import_raw(path):
    """The raw file as one bmesh, its objects' transforms applied."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(path))
    bm = bmesh.new()
    for o in [o for o in bpy.data.objects if o.type == "MESH"]:
        o.data.transform(o.matrix_world)
        bm.from_mesh(o.data)
    if not bm.faces:
        raise Problem(f"{path.name} has no faces")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    return bm


def decimate(obj, target):
    """Collapse to at most the target, in a few passes."""
    for _ in range(4):
        count = len(obj.data.polygons)
        if count <= target:
            return
        mod = obj.modifiers.new("Decimate", "DECIMATE")
        mod.ratio = target / count
        mod.use_collapse_triangulate = True
        bpy.ops.object.modifier_apply(modifier=mod.name)
    if len(obj.data.polygons) > target * 1.02:
        raise Problem(f"stuck at {len(obj.data.polygons):,} triangles, wanted {target:,}. Thin leaves and stalks "
                      "won't collapse cleanly: build those parts in code")


def build(name, r):
    """The object a recipe's build function makes, alone in an empty scene, and notes on it."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    model = r["build"]()
    bm = model.bm
    if not bm.faces:
        raise Problem("its build function made nothing")
    if len(bm.faces) > r["triangles"]:
        raise Problem(f"{len(bm.faces):,} triangles, its limit is {r['triangles']:,}")
    low, high = bounds(bm)
    if abs(low.z + r.get("grip", 0)) > asset_check.GROUND_SLACK:
        raise Problem(f"its lowest point is {low.z:+.2f} m from the origin, expected {-r.get('grip', 0):.2f} (0, or grip below it)")
    size = high - low
    count = {}
    for f in bm.faces:
        part = model.parts[f[model.layer]]
        count[part] = count.get(part, 0) + 1
    notes = [f"{len(bm.faces):,} triangles, {size.x:.2f} x {size.y:.2f} x {size.z:.2f} m",
             ", ".join(f"{k} {n}" for k, n in sorted(count.items(), key=lambda x: -x[1]))]
    if holes := {model.parts[f[model.layer]] for e in bm.edges if not e.is_manifold for f in e.link_faces} - model.sheets:
        notes.append(f"WARNING: open or tangled edges in {', '.join(sorted(holes))}")
    if inside_out := {model.parts[p[0][model.layer]] for p in loose_parts(bm) if all(e.is_manifold for f in p for e in f.edges) and volume(p) < 0}:
        raise Problem(f"inside out: {', '.join(sorted(inside_out))}. Normals point inwards (a loop winds the wrong way)")
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.shade_flat()
    mesh["parts"] = json.dumps(model.parts)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    for shape, make in r.get("bends", {}).items():
        other = make()
        points = [v.co.copy() for v in other.bm.verts]
        if len(points) != len(mesh.vertices):
            raise Problem(f"{shape} has {len(points)} points and the model {len(mesh.vertices)}: build it from the same pieces")
        if not mesh.shape_keys:
            obj.shape_key_add(name="Basis")
        key = obj.shape_key_add(name=shape, from_mix=False)
        for at, p in zip(key.data, points):
            at.co = p
        key.value = 0
    return obj, notes


def volume(faces):
    """A closed piece's signed volume: negative if faces point inwards."""
    middle = faces[0].verts[0].co
    return sum((f.verts[0].co - middle).dot((f.verts[1].co - middle).cross(f.verts[2].co - middle)) for f in faces) / 6


def clean(folder, name, r):
    """Clean a raw mesh into a scaled, flat-shaded object on the ground."""
    bm = import_raw(folder / r["raw"])
    notes = []
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
    bmesh.ops.triangulate(bm, faces=bm.faces)
    raw_count = len(bm.faces)

    parts = loose_parts(bm)
    small = [p for p in parts[1:] if len(p) < r.get("drop", 0.01) * raw_count]
    if small:
        bmesh.ops.delete(bm, geom=[f for p in small for f in p], context="FACES")
        notes.append(f"threw away {len(small)} loose part(s): {', '.join(str(len(p)) for p in small)} faces")
    if len(parts) - len(small) > 1:
        notes.append(f"kept {len(parts) - len(small)} separate parts")

    bmesh.ops.rotate(bm, verts=bm.verts, matrix=Matrix.Rotation(math.radians(r.get("turn", 0)), 3, "Z"))
    side = next(k for k in AXES if k in r)
    wanted = r[side]
    fit(bm, AXES[side], wanted)
    if "shape" in r:
        r["shape"](bm)
        settle(bm)
        wanted = bounds(bm)[1][AXES[side]] - bounds(bm)[0][AXES[side]]

    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    decimate(obj, r["triangles"])

    bm = bmesh.new()
    bm.from_mesh(mesh)
    fit(bm, AXES[side], wanted)
    bmesh.ops.translate(bm, verts=bm.verts, vec=(0, 0, -r.get("grip", 0)))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if open_edges := sum(not e.is_manifold for e in bm.edges):
        notes.append(f"WARNING: {open_edges} open or tangled edges: look for holes")
    low, high = bounds(bm)
    bm.to_mesh(mesh)
    bm.free()
    mesh.shade_flat()

    size = high - low
    notes.insert(0, f"{raw_count:,} -> {len(mesh.polygons):,} triangles, {size.x:.2f} x {size.y:.2f} x {size.z:.2f} m")
    return obj, notes


class Face:
    """What a recipe's paint function can ask about a face."""

    def __init__(self, polygon, size, shade, part=None, points=()):
        self.part = part
        self.index = polygon.index
        self.x, self.y, self.z = polygon.center
        self.normal = polygon.normal.copy()
        self.points = points
        self.up = self.normal.z                       # 1 faces sky, 0 sideways, -1 ground
        self.radius = math.hypot(self.x, self.y)
        self.out = (self.normal.x * self.x + self.normal.y * self.y) / max(self.radius, 1e-6)
        self.angle = math.degrees(math.atan2(self.y, self.x))    # 0 is +X, -90 is front (-Y)
        self.shade = shade                            # 0 open, 1 fully occluded
        self.size = size

    def near(self, x, y, z, distance):
        return (Vector((self.x, self.y, self.z)) - Vector((x, y, z))).length < distance

    def noise(self, scale, seed=0):
        """Smooth patches about this many metres across, roughly -1 to 1."""
        return noise.noise(Vector((self.x, self.y, self.z)) / scale + Vector((17.3, 5.1, 9.7)) * (seed + 1))


def shades(mesh, reach):
    """Ambient occlusion per face: share of hemisphere rays that hit the model within reach."""
    tree = BVHTree.FromPolygons([v.co for v in mesh.vertices], [p.vertices for p in mesh.polygons])
    rng = random.Random(1)
    rays = [Vector([rng.gauss(0, 1) for _ in range(3)]).normalized() for _ in range(48)]
    found = []
    for p in mesh.polygons:
        ahead = [d for d in rays if d.dot(p.normal) > 0.1]
        start = p.center + p.normal * reach * 0.01
        found.append(sum(tree.ray_cast(start, d, reach)[0] is not None for d in ahead) / max(1, len(ahead)))
    return found


def tidy(mesh, regions, woven=()):
    """Replace lone speckle faces with their surrounding region, unless in woven."""
    sides = {}
    for p in mesh.polygons:
        for key in p.edge_keys:
            sides.setdefault(key, []).append(p.index)
    around = [[j for key in p.edge_keys for j in sides[key] if j != p.index] for p in mesh.polygons]
    new = list(regions)
    for i, near in enumerate(around):
        theirs = {regions[j] for j in near}
        if len(theirs) == 1 and regions[i] not in theirs and regions[i] not in woven:
            new[i] = theirs.pop()
    return new


def fingerprint(mesh):
    colours = mesh.color_attributes.get("Col")
    if not colours:
        return None
    values = np.empty(len(colours.data) * 4, dtype=np.float32)
    colours.data.foreach_get("color_srgb", values)
    return hashlib.sha1(np.round(values * 255).astype(np.uint8).tobytes()).hexdigest()


def material(mesh, name):
    """One material reading the vertex colour attribute Col."""
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    shader = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
    colour = next((n for n in nodes if n.type == "VERTEX_COLOR"), None) or nodes.new("ShaderNodeVertexColor")
    colour.layer_name = "Col"
    links.new(colour.outputs["Color"], shader.inputs["Base Color"])
    shader.inputs["Roughness"].default_value = 0.9
    mesh.materials.clear()
    mesh.materials.append(mat)


def panels(mesh, regions):
    """Group coplanar adjacent faces of the same region into panels."""
    side = list(range(len(mesh.polygons)))

    def root(i):
        while side[i] != i:
            i = side[i]
        return i

    seen = {}
    for p in mesh.polygons:
        for key in p.edge_keys:
            other = seen.setdefault(key, p.index)
            if other != p.index and regions[other] == regions[p.index] and mesh.polygons[other].normal.dot(p.normal) > 0.999:
                side[root(p.index)] = root(other)
    return [root(i) for i in range(len(side))]


def paint(obj, rule, ramps, set_name, in_the_open=(), whole_sides=False, woven=()):
    """Colour every face, returning area coverage summary."""
    mesh = obj.data
    size = Vector(obj.dimensions)
    shade = shades(mesh, REACH * max(size))
    names, layer = json.loads(mesh.get("parts", "[]")), mesh.attributes.get("part")
    parts = [names[layer.data[p.index].value] if names and layer else None for p in mesh.polygons]
    if unknown := set(in_the_open) - set(names):
        raise Problem(f"open names {', '.join(sorted(unknown))}, which it has no part called")
    shade = [0 if part in in_the_open else s for s, part in zip(shade, parts)]
    faces = [Face(p, size, s, part, [mesh.vertices[v].co for v in p.vertices]) for p, s, part in zip(mesh.polygons, shade, parts)]
    regions = [rule(f) for f in faces]
    if unknown := {str(r) for r in regions} - set(ramps):
        raise Problem(f"its paint function gave {', '.join(sorted(unknown))}, which isn't in RAMPS")
    regions = tidy(mesh, regions, woven)

    if old := mesh.color_attributes.get("Col"):
        mesh.color_attributes.remove(old)
    colours = mesh.color_attributes.new("Col", "FLOAT_COLOR", "CORNER")
    mesh.color_attributes.active_color = colours
    mesh.color_attributes.render_color_index = mesh.color_attributes.active_color_index
    values = np.ones((len(mesh.loops), 4), dtype=np.float32)
    area = {}
    lights = [0.5 + 0.5 * f.normal.dot(LIGHT) - SHADE * f.shade + VARIETY * f.noise(0.07 * max(size), 99) for f in faces]
    if whole_sides:
        sides, sums = panels(mesh, regions), {}
        for i, light, p in zip(sides, lights, mesh.polygons):
            total, weight = sums.get(i, (0, 0))
            sums[i] = (total + light * p.area, weight + p.area)
        lights = [sums[i][0] / max(sums[i][1], 1e-12) for i in sides]
    for light, p, region in zip(lights, mesh.polygons, regions):
        steps = ramps[region]
        step = steps[max(0, min(len(steps) - 1, int(light * len(steps))))]
        values[list(p.loop_indices), :3] = [int(step[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        area[region] = area.get(region, 0) + p.area
    colours.data.foreach_set("color_srgb", values.ravel())
    material(mesh, f"{set_name}_mat")
    mesh[PAINTED] = fingerprint(mesh)
    total = sum(area.values())
    return ", ".join(f"{k} {100 * a / total:.0f}%" for k, a in sorted(area.items(), key=lambda x: -x[1]))


def pixels(path):
    """Read an image as rows of RGB from top, 0-1 as stored."""
    image = bpy.data.images.load(str(path), check_existing=False)
    image.colorspace_settings.name = "Non-Color"
    values = np.empty(image.size[0] * image.size[1] * 4, dtype=np.float32)
    image.pixels.foreach_get(values)
    rows = values.reshape(image.size[1], image.size[0], 4)[::-1, :, :3].copy()
    bpy.data.images.remove(image)
    return rows


def compare(obj, concept, out, clay=False):
    """Render a sheet: optional concept, then front, three-quarter, back, and high-angle views.

    When painted (clay=False), the first three views are flat-lit so colours compare honestly with flat
    concept art, and the fourth is studio-lit so facets read clearly. When clay=True, all four are
    studio-lit single-colour clay for silhouette sign-off.
    """
    side = 480
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.display.shading.color_type = "SINGLE" if clay else "VERTEX"
    if clay:
        scene.display.shading.single_color = (0.72, 0.72, 0.72)
    scene.view_settings.view_transform = "Standard"
    scene.world = bpy.data.worlds.new("Sheet")
    scene.world.color = (0.6, 0.6, 0.6)
    scene.render.resolution_x = scene.render.resolution_y = side
    lens = bpy.data.cameras.new("Sheet")
    lens.type = "ORTHO"
    camera = bpy.data.objects.new("Sheet", lens)
    scene.collection.objects.link(camera)
    scene.camera = camera
    corners = [Vector(c) for c in obj.bound_box]
    middle = sum(corners, Vector()) / 8
    views = [Vector(d).normalized() for d in ((0, -1, 0.36), (0.8, -0.8, 0.5), (0, 1, 0.5), (-0.6, -0.8, 1.0))]
    turns = [d.to_track_quat("Z", "Y") for d in views]
    spread = [q.inverted() @ (v.co - middle) for q in turns for v in obj.data.vertices]
    lens.ortho_scale = 2.1 * max(max(abs(v.x), abs(v.y)) for v in spread)
    lens.clip_end = 1000
    tiles = []
    if concept:
        picture = pixels(concept)
        scale = side / max(picture.shape[:2])
        h, w = (max(1, int(n * scale)) for n in picture.shape[:2])
        small = picture[(np.arange(h) / scale).astype(int)][:, (np.arange(w) / scale).astype(int)]
        tile = np.full((side, side, 3), small[0, 0], dtype=np.float32)
        tile[(side - h) // 2:(side - h) // 2 + h, (side - w) // 2:(side - w) // 2 + w] = small
        tiles.append(tile)
    with tempfile.TemporaryDirectory() as folder:
        for i, (d, q) in enumerate(zip(views, turns)):
            scene.display.shading.light = "STUDIO" if (clay or i == 3) else "FLAT"
            camera.location = middle + d * 10 * max(obj.dimensions)
            camera.rotation_euler = q.to_euler()
            scene.render.filepath = str(Path(folder) / f"{i}.png")
            bpy.ops.render.render(write_still=True)
            tiles.append(pixels(scene.render.filepath))
    sheet = np.concatenate(tiles, axis=1)
    image = bpy.data.images.new("Sheet", sheet.shape[1], sheet.shape[0])
    image.colorspace_settings.name = "Non-Color"
    image.pixels.foreach_set(np.dstack([sheet, np.ones(sheet.shape[:2], np.float32)])[::-1].astype(np.float32).ravel())
    image.filepath_raw, image.file_format = str(out), "PNG"
    image.save()


def do_clean(args, folder, models, out):
    there = [n for n in models if (out / f"{n}.blend").exists()]
    if there and not args.force:
        raise Problem(f"{', '.join(n + '.blend' for n in there)} already in {out}. It may be painted: "
                      "use --out to write somewhere else, or --force to replace it")
    for name, r in models.items():
        with naming(name):
            _, notes = build(name, r) if "build" in r else clean(folder, name, r)
        bpy.ops.wm.save_as_mainfile(filepath=str(out / f"{name}.blend"))
        print(f"[finish] {name}: {notes[0]}")
        for note in notes[1:]:
            print(f"[finish]   {note}")


def open_model(out, name):
    path = out / f"{name}.blend"
    if not path.exists():
        raise Problem(f"no {path}: run clean first")
    bpy.ops.wm.open_mainfile(filepath=str(path))
    obj = bpy.data.objects.get(name)
    if not obj or obj.type != "MESH":
        raise Problem(f"no mesh called {name} in {path.name}")
    return obj


def do_preview(args, folder, models, out):
    sheets = Path(args.sheets) if args.sheets else Path(tempfile.gettempdir()) / "asset_finish"
    sheets.mkdir(parents=True, exist_ok=True)
    for name, r in models.items():
        with naming(name):
            obj = open_model(out, name)
            compare(obj, folder / r["concept"] if "concept" in r else None, sheets / f"{name}_clay.png", clay=True)
        print(f"[finish] {name}: preview {sheets / f'{name}_clay.png'}")


def do_paint(args, folder, models, ramps, out):
    for name, r in models.items():
        with naming(name):
            if "paint" not in r:
                raise Problem("its recipe has no paint function")
            mesh = open_model(out, name).data
            if mesh.color_attributes and not args.force and mesh.get(PAINTED) != fingerprint(mesh):
                raise Problem("has colours this script didn't put there. Use --force to paint over them")
    sheets = Path(args.sheets) if args.sheets else Path(tempfile.gettempdir()) / "asset_finish"
    sheets.mkdir(parents=True, exist_ok=True)
    for name, r in models.items():
        with naming(name):
            obj = open_model(out, name)
            covered = paint(obj, r["paint"], ramps, folder.name, r.get("open", ()), r.get("panels", False), r.get("woven", ()))
            if r.get("skyward"):
                obj.data.normals_split_custom_set_from_vertices([(0, 0, 1)] * len(obj.data.vertices))
        bpy.ops.wm.save_mainfile()
        compare(obj, folder / r["concept"] if "concept" in r else None, sheets / f"{name}.png")
        print(f"[finish] {name}: {covered}")
        print(f"[finish]   compare: {sheets / f'{name}.png'}")


TRES = """[gd_resource type="StandardMaterial3D" format=3]

[resource]
resource_name = "%s"
vertex_color_use_as_albedo = true
roughness = 0.9
"""


def do_export(args, folder, models, out, game):
    there = [n for n in models if (game / f"{n}.glb").exists()]
    if there and not args.force:
        raise Problem(f"{', '.join(n + '.glb' for n in there)} already in {game}. "
                      "Use --game to write somewhere else, or --force to replace it")
    settings = json.loads(asset_check.SETTINGS.read_text(encoding="utf-8"))
    colours = asset_check.palette()
    is_godot = cfg.engine() == "godot"
    tres = f"{folder.name}_mat.tres"
    with tempfile.TemporaryDirectory() as temp:
        temp = Path(temp)
        home = game
        if is_godot and not (game / tres).exists():
            (temp / tres).write_text(TRES % folder.name, encoding="utf-8", newline="\n")
            home = temp
        bad = []
        for name in models:
            with naming(name):
                obj = open_model(out, name)
                if obj.find_armature():
                    raise Problem("is rigged, and this would lose its skeleton: export rigged models via their rig script")
                for o in bpy.context.view_layer.objects:
                    o.select_set(o == obj)
                if not obj.select_get():
                    raise Problem("hidden in its .blend, so it can't be exported")
                obj.data.color_attributes.active_color = obj.data.color_attributes.get("Col")
                path = temp / f"{name}.glb"
                bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=True, export_yup=True,
                                          export_apply=not obj.data.shape_keys, export_vertex_color="ACTIVE",
                                          export_all_vertex_colors=False, export_texcoords=False,
                                          export_animations=False)
            errors, _ = asset_check.report(path, settings, colours, home / path.name)
            if errors:
                bad.append(name)
        if bad:
            raise Problem(f"{', '.join(bad)} failed the check, so nothing was exported")
        game.mkdir(parents=True, exist_ok=True)
        for path in sorted(temp.iterdir()):
            shutil.copyfile(path, game / path.name)
        if is_godot and home == temp:
            print(f"[finish] made {game / tres}")


@contextmanager
def naming(name):
    try:
        yield
    except Problem as e:
        raise Problem(f"{name}: {e}") from e


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(prog="asset_finish.py", description="Build/clean, preview, paint, and export low-poly props.")
    parser.add_argument("step", choices=["clean", "preview", "paint", "export"])
    parser.add_argument("asset", help="its folder in art-src/, or a path to one")
    parser.add_argument("--only", help="just this model of the asset's")
    parser.add_argument("--out", help="keep the .blends here, not beside the recipe")
    parser.add_argument("--game", help="export here, not to the recipe's folder")
    parser.add_argument("--sheets", help="where comparison/preview sheets go (default: system temp folder)")
    parser.add_argument("--force", action="store_true", help="replace an existing .blend, colours, or GLB")
    args = parser.parse_args(argv)

    folder = cfg.art_src_dir() / args.asset
    if not folder.is_dir():
        folder = Path(args.asset).resolve()
    models, ramps, game = read_recipe(folder)
    if args.only:
        if args.only not in models:
            raise Problem(f"no {args.only} in the recipe: it has {', '.join(models)}")
        models = {args.only: models[args.only]}
    out = Path(args.out).resolve() if args.out else folder
    out.mkdir(parents=True, exist_ok=True)
    if args.step == "clean":
        do_clean(args, folder, models, out)
    elif args.step == "preview":
        do_preview(args, folder, models, out)
    elif args.step == "paint":
        do_paint(args, folder, models, ramps, out)
    else:
        out, blends = Path(args.game).resolve() if args.game else ROOT / game, out
        do_export(args, folder, models, blends, out)
    print(f"[finish] {args.step}: {len(models)} done, in {out}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        main()
    except Problem as problem:
        print(f"[finish] ERROR: {problem}")
        sys.exit(1)
    except Exception:
        traceback.print_exc()
        sys.exit(1)
