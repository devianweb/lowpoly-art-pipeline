"""Measure a painted model against its concept art, and draw one outline over the other.

  blender -b --factory-startup -P tools/asset_compare.py -- <name> [--only <model>] [--sheets DIR]

It finds the angle the concept was drawn from by trying them, turns the model that way, and says where its outline
sticks out or falls short, and how its proportions, thickness and colours differ. The sheet it writes is, for each
view: the concept, the model from there, and the two outlines (red: only the concept's, blue: only the model's).

These are hints to look at, never a pass or a fail: a concept is one side of a thing, often drawn a little wrong,
and some differences are meant (collision sizes, thicker stems, the palette). It changes nothing.

A recipe can give the views itself, for a concept drawn from known sides: (picture, turn, tilt) in degrees, turn 0
being its front, 90 its left side (+X), 180 its back; tilt is how far above it the eye is.

  "my_asset": dict(..., views=[("front.png", 0, 0), ("side.png", 270, 0), ("back.png", 180, 0)])
"""
import argparse
import math
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True
import asset_finish as finish
import pipeline_config as cfg

SMALL, LARGE = 128, 480     # pixels a side: to look for the angle, and to measure
BACKGROUND = 0.075          # how far from the picture's edge colour something must be to count as drawn
OFTEN = 0.02                # a patch this share of the concept's size is worth a mention
ROWS, COLUMNS = ("top", "middle", "bottom"), ("left", "centre", "right")


def ramps():
    return [(name, tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)))
            for name, steps in cfg.palette_ramps().items() for h in steps if len(h) == 6]


def oklab(rgb):
    c = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    lms = np.cbrt(c @ np.array([[0.4122, 0.2119, 0.0883], [0.5363, 0.6807, 0.2817], [0.0514, 0.1074, 0.6300]]))
    return lms @ np.array([[0.2105, 1.9780, 0.0259], [0.7936, -2.4286, 0.7828], [-0.0041, 0.4506, -0.8087]])


def drawn(picture):
    """Where a concept's picture isn't background: a flat one, the colour of its edges."""
    edge = np.concatenate([picture[0], picture[-1], picture[:, 0], picture[:, -1]])
    far = np.linalg.norm(picture - np.median(edge, axis=0), axis=2) > BACKGROUND
    grown = np.pad(far, 1).astype(int)          # lone specks go
    near = sum(np.roll(grown, (y, x), (0, 1)) for y in (-1, 0, 1) for x in (-1, 0, 1))[1:-1, 1:-1]
    return far & (near >= 4)


def framed(mask, side, picture=None):
    """The drawn part, centred in a square with its own proportions, at a size both outlines share."""
    ys, xs = np.nonzero(mask)
    if not len(ys):
        raise finish.Problem("found nothing drawn: is the background plain?")
    top, left, h, w = ys.min(), xs.min(), np.ptp(ys) + 1, np.ptp(xs) + 1
    scale = side * 0.62 / math.sqrt(h * w)
    scale = min(scale, side * 0.98 / max(h, w))
    at = (np.arange(side) + 0.5 - side / 2) / scale
    y, x = np.floor(at + top + h / 2).astype(int), np.floor(at + left + w / 2).astype(int)
    inside = ((y >= 0) & (y < mask.shape[0]))[:, None] & ((x >= 0) & (x < mask.shape[1]))[None]
    y, x = np.clip(y, 0, mask.shape[0] - 1), np.clip(x, 0, mask.shape[1] - 1)
    small = mask[y][:, x] & inside
    return small, None if picture is None else np.where(small[..., None], picture[y][:, x], 0.8), w / h


class Eye:
    """Pictures of the model from any side, in its painted colours."""

    def __init__(self, obj):
        self.points = np.array([obj.matrix_world @ v.co for v in obj.data.vertices])
        self.scene = scene = bpy.context.scene
        scene.render.engine = "BLENDER_WORKBENCH"
        scene.display.shading.color_type, scene.display.shading.light = "VERTEX", "FLAT"
        scene.display.render_aa = "OFF"
        scene.render.film_transparent = True
        scene.view_settings.view_transform = "Standard"
        scene.render.image_settings.color_mode = "RGBA"
        for other in scene.objects:
            other.hide_render = other != obj
        self.lens = bpy.data.cameras.new("Eye")
        self.lens.type, self.lens.clip_end = "ORTHO", 1000
        self.camera = bpy.data.objects.new("Eye", self.lens)
        scene.collection.objects.link(self.camera)
        scene.camera = self.camera
        self.folder = tempfile.TemporaryDirectory()

    def look(self, turn, tilt, side):
        a, b = math.radians(turn), math.radians(tilt)
        back = Vector((math.sin(a) * math.cos(b), -math.cos(a) * math.cos(b), math.sin(b)))
        q = back.to_track_quat("Z", "Y")
        flat = self.points @ np.array(q.to_matrix())
        low, high = flat.min(axis=0), flat.max(axis=0)
        self.lens.ortho_scale = 1.04 * max(high[0] - low[0], high[1] - low[1])
        middle = (low + high) / 2
        self.camera.location = q @ Vector((middle[0], middle[1], high[2] + 5))
        self.camera.rotation_euler = q.to_euler()
        render = self.scene.render
        render.resolution_x = render.resolution_y = side
        render.filepath = str(Path(self.folder.name) / "eye.png")
        bpy.ops.render.render(write_still=True)
        image = bpy.data.images.load(render.filepath, check_existing=False)
        image.colorspace_settings.name = "Non-Color"
        values = np.empty(side * side * 4, dtype=np.float32)
        image.pixels.foreach_get(values)
        bpy.data.images.remove(image)
        rows = values.reshape(side, side, 4)[::-1]
        return rows[..., 3] > 0.5, rows[..., :3]


def overlap(a, b):
    return (a & b).sum() / max(1, (a | b).sum())


def find_angle(eye, target):
    """The turn and tilt whose outline fits best: a coarse look round the front, then closer."""
    def score(turn, tilt):
        return overlap(framed(eye.look(turn, tilt, SMALL)[0], SMALL)[0], target)

    tried = {(turn, tilt): score(turn, tilt) for turn in range(-60, 61, 20) for tilt in (0, 15, 30, 50)}
    for step in (10, 5):
        turn, tilt = max(tried, key=tried.get)
        for a in (turn - step, turn, turn + step):
            for b in (tilt - step, tilt, tilt + step):
                if 0 <= b <= 80 and (a, b) not in tried:
                    tried[a, b] = score(a, b)
    return max(tried, key=tried.get)


def thickness(mask):
    """The typical width of what's drawn, as a share of the picture: how deep in its points lie."""
    left, depth, total = mask.copy(), 0, 0.0
    while left.any():
        depth += 1
        total += left.sum()
        left = left & np.roll(left, 1, 0) & np.roll(left, -1, 0) & np.roll(left, 1, 1) & np.roll(left, -1, 1)
    return 4 * total / max(1, mask.sum()) / mask.shape[0]


def places(patch, whole):
    """The ninths of the picture where a difference gathers, biggest first."""
    ys, xs = np.nonzero(whole)
    rows = np.linspace(ys.min(), ys.max() + 1, 4).astype(int)
    columns = np.linspace(xs.min(), xs.max() + 1, 4).astype(int)
    found = []
    for i in range(3):
        for j in range(3):
            share = patch[rows[i]:rows[i + 1], columns[j]:columns[j + 1]].sum() / whole.sum()
            if share > OFTEN:
                found.append((share, "middle" if i == j == 1 else f"{ROWS[i]} {COLUMNS[j]}"))
    return ", ".join(f"{where} {100 * share:.0f}%" for share, where in sorted(found, reverse=True)[:4]) or "nowhere much"


def colours(picture, mask, palette):
    lab = oklab(picture[mask])
    if not palette:
        return {}, float(lab[:, 0].mean())
    steps = oklab(np.array([c for _, c in palette]))
    nearest = np.concatenate([((part[:, None] - steps[None]) ** 2).sum(axis=2).argmin(axis=1) for part in np.array_split(lab, 1 + len(lab) // 20000)])
    share = {}
    for i, n in zip(*np.unique(nearest, return_counts=True)):
        share[palette[i][0]] = share.get(palette[i][0], 0) + n / len(nearest)
    return share, float(lab[:, 0].mean())


def view(eye, path, angle, palette):
    """One view's row of the sheet, and what to say about it."""
    picture = finish.pixels(path)
    mask = drawn(picture)
    if angle is None:
        angle = find_angle(eye, framed(mask, SMALL)[0])
        found = "best fit"
    else:
        found = "as given"
    want, wanted, broad = framed(mask, LARGE, picture)
    have, shown, wide = framed(*(lambda m, p: (m, LARGE, p))(*eye.look(*angle, LARGE)))
    share, light = colours(wanted, want, palette)
    ours, lit = colours(shown, have, palette)
    thick = thickness(have) / thickness(want)
    lines = [f"from {angle[0]} round, {angle[1]} up ({found}): outlines overlap {100 * overlap(want, have):.0f}%",
             f"  falls short: {places(want & ~have, want)}", f"  sticks out:  {places(have & ~want, want)}"]
    if abs(wide / broad - 1) > 0.06:
        lines.append(f"  {100 * abs(wide / broad - 1):.0f}% too {'wide' if wide > broad else 'narrow'} for its height")
    if abs(thick - 1) > 0.12:
        lines.append(f"  its parts are {100 * abs(thick - 1):.0f}% {'thicker' if thick > 1 else 'thinner'}")
    if abs(lit - light) > 0.05:
        lines.append(f"  {'lighter' if lit > light else 'darker'} overall ({lit:.2f}, the concept {light:.2f})")
    off = [(ours.get(k, 0) - share.get(k, 0), k) for k in {*share, *ours}]
    off = [f"{k} {100 * share.get(k, 0):.0f}% -> {100 * ours.get(k, 0):.0f}%" for d, k in sorted(off, key=lambda x: -abs(x[0])) if abs(d) > 0.10]
    if off:
        lines.append(f"  colours: {', '.join(off[:4])}")
    both = np.full((LARGE, LARGE, 3), 0.93)
    both[want & have], both[want & ~have], both[have & ~want] = (0.62, 0.62, 0.62), (0.85, 0.20, 0.15), (0.15, 0.35, 0.85)
    return np.concatenate([wanted, shown, both], axis=1), lines


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(prog="asset_compare.py", description="Measure painted models against their concepts.")
    parser.add_argument("asset", help="its folder in art-src/, or a path to one")
    parser.add_argument("--only", help="just this model of the asset's")
    parser.add_argument("--sheets", help="where the pictures go (default: the temp folder)")
    args = parser.parse_args(argv)
    folder = cfg.art_src_dir() / args.asset
    folder = folder if folder.is_dir() else Path(args.asset).resolve()
    models, _, _ = finish.read_recipe(folder)
    if args.only and args.only not in models:
        raise finish.Problem(f"no {args.only} in the recipe: it has {', '.join(models)}")
    sheets = Path(args.sheets) if args.sheets else Path(tempfile.gettempdir()) / "asset_finish"
    sheets.mkdir(parents=True, exist_ok=True)
    palette = ramps()
    for name in [args.only] if args.only else models:
        with finish.naming(name):
            r = models[name]
            if name.endswith("_bark"):
                print(f"[compare] {name}: skipped, its concept shows the leaves too")
                continue
            views = r.get("views") or ([(r["concept"], None, None)] if "concept" in r else [])
            if not views:
                print(f"[compare] {name}: skipped, it has no concept")
                continue
            obj = finish.open_model(folder, name)
            if not obj.data.color_attributes:
                raise finish.Problem("not painted yet")
            eye, rows = Eye(obj), []
            for picture, turn, tilt in views:
                row, lines = view(eye, folder / picture, None if turn is None else (turn, tilt), palette)
                rows.append(row)
                print("\n".join(f"[compare] {name}: {line}" for line in lines))
            sheet = np.concatenate(rows)
            image = bpy.data.images.new("Sheet", sheet.shape[1], sheet.shape[0])
            image.colorspace_settings.name = "Non-Color"
            image.pixels.foreach_set(np.dstack([sheet, np.ones(sheet.shape[:2])])[::-1].astype(np.float32).ravel())
            image.filepath_raw, image.file_format = str(sheets / f"{name}_compare.png"), "PNG"
            image.save()
            print(f"[compare] {name}: {sheets / f'{name}_compare.png'}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        main()
    except finish.Problem as problem:
        print(f"[compare] ERROR: {problem}")
        sys.exit(1)
    except Exception:
        import traceback
        traceback.print_exc()
        sys.exit(1)
