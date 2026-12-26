"""Shapes to build a prop from in code, for a recipe's build function (see asset_finish.py).

  def table():
      m = Model()
      m.box("plank", (2.0, 0.24, 0.06), at=(0, 0, 0.87), bevel=0.01)
      m.lathe("candle", [(0.03, 0), (0.028, 0.09)], at=(0.8, 0.4, 0.9))
      return m

Metres, Z up, the front towards -Y, the ground at 0. Every shape is given a part name, which its
faces keep, so the paint function can go by f.part. Turns are degrees round X, Y and Z.
"""
import math
import random

import bmesh
from mathutils import Euler, Matrix, Vector


def place(at, turn=(0, 0, 0)):
    return Matrix.Translation(at) @ Euler([math.radians(a) for a in turn]).to_matrix().to_4x4()


class Model:
    def __init__(self, seed=1):
        self.bm = bmesh.new()
        self.layer = self.bm.faces.layers.int.new("part")
        self.parts = []
        self.sheets = set()    # parts with no underside, so their open edges aren't holes
        self.rng = random.Random(seed)

    def _add(self, part, shape, matrix=Matrix()):
        """Copy a shape in, facing outwards and named, and throw the shape away."""
        if part not in self.parts:
            self.parts.append(part)
        if part not in self.sheets:
            bmesh.ops.recalc_face_normals(shape, faces=shape.faces)
        bmesh.ops.triangulate(shape, faces=shape.faces)
        verts = {v: self.bm.verts.new(matrix @ v.co) for v in shape.verts}
        for f in shape.faces:
            self.bm.faces.new([verts[v] for v in f.verts])[self.layer] = self.parts.index(part)
        shape.free()

    def box(self, part, size, at=(0, 0, 0), turn=(0, 0, 0), bevel=0.0, wobble=0.0, taper=1.0, cuts=0, matrix=None):
        """A box about its middle. taper narrows its +Z end; cuts divide its length (X), for wobble to bend.
        matrix places it instead of at and turn."""
        shape = bmesh.new()
        rings = []
        for i in range(cuts + 2):
            x = (i / (cuts + 1) - 0.5) * size[0]
            rings.append([shape.verts.new((x * (taper if z > 0 else 1), y * size[1] / 2 * (taper if z > 0 else 1),
                                           z * size[2] / 2)) for y, z in ((-1, -1), (1, -1), (1, 1), (-1, 1))])
        shape.faces.new(rings[0])
        shape.faces.new(rings[-1])
        for a, b in zip(rings, rings[1:]):
            for k in range(4):
                shape.faces.new((a[k], a[(k + 1) % 4], b[(k + 1) % 4], b[k]))
        for v in shape.verts:
            v.co += Vector([self.rng.uniform(-wobble, wobble) for _ in range(3)])
        bmesh.ops.recalc_face_normals(shape, faces=shape.faces)
        if bevel:
            corners = [e for e in shape.edges if e.calc_face_angle(0) > 0.6]
            bmesh.ops.bevel(shape, geom=corners, offset=bevel, segments=1, affect="EDGES")
        self._add(part, shape, matrix or place(at, turn))

    def beam(self, part, a, b, width, depth, bevel=0.0, wobble=0.0, taper=1.0):
        """A timber from a to b: width across, depth in the plane it leans in. taper narrows the b end."""
        a, b = Vector(a), Vector(b)
        along = (b - a).normalized()
        across = along.cross(Vector((0, 0, 1)))
        across = across.normalized() if across.length > 1e-4 else Vector((1, 0, 0))
        turn = Matrix((across, along.cross(across), along)).transposed().to_4x4()
        self.box(part, (width, depth, (b - a).length), bevel=bevel, wobble=wobble, taper=taper,
                 matrix=Matrix.Translation((a + b) / 2) @ turn)

    def post(self, part, a, b, width, depth, bevel=0.0, taper=1.0):
        """A leg from a up to b, however it leans, its ends cut level: it stands flat. width is X, depth Y."""
        a, b = Vector(a), Vector(b)
        lean = Matrix.Identity(4)
        lean[0][2], lean[1][2] = (b.x - a.x) / (b.z - a.z), (b.y - a.y) / (b.z - a.z)
        self.box(part, (width, depth, b.z - a.z), bevel=bevel, taper=taper, matrix=Matrix.Translation((a + b) / 2) @ lean)

    def lathe(self, part, profile, at=(0, 0, 0), turn=(0, 0, 0), sides=8, wobble=0.0):
        """Turned about its Z: profile is (radius, height) from the bottom. A radius of 0 makes a point."""
        shape = bmesh.new()
        rings = []
        for radius, z in profile:
            if radius == 0:
                rings.append([shape.verts.new((0, 0, z))])
            else:
                rings.append([shape.verts.new((radius * math.cos(math.tau * k / sides) + self.rng.uniform(-wobble, wobble),
                                               radius * math.sin(math.tau * k / sides) + self.rng.uniform(-wobble, wobble),
                                               z)) for k in range(sides)])
        for a, b in zip(rings, rings[1:]):
            for k in range(sides):
                j = (k + 1) % sides
                corners = [a[k % len(a)], a[j % len(a)], b[j % len(b)], b[k % len(b)]]
                shape.faces.new(list(dict.fromkeys(corners)))
        for ring in (rings[0], rings[-1]):
            if len(ring) > 1:
                shape.faces.new(ring)
        self._add(part, shape, place(at, turn))

    def rock(self, part, size, at=(0, 0, 0), turn=(0, 0, 0), points=14):
        """A chunky stone filling this size, sitting on its at."""
        shape = bmesh.new()
        for i in range(points):    # spread evenly over a ball, then knocked about
            z = 1 - 2 * (i + 0.5) / points
            r, a = math.sqrt(1 - z * z), i * 2.39996
            p = Vector((r * math.cos(a), r * math.sin(a), z)) * self.rng.uniform(0.82, 1.0)
            shape.verts.new((p.x * size[0] / 2, p.y * size[1] / 2, max(p.z, -0.6) * size[2] / 1.6))
        bmesh.ops.convex_hull(shape, input=shape.verts)
        for v in [v for v in shape.verts if not v.link_faces]:
            shape.verts.remove(v)
        low = min(v.co.z for v in shape.verts)
        self._add(part, shape, place(at, turn) @ Matrix.Translation((0, 0, -low)))

    def crag(self, part, size, at, turn=0, points=60, square=0.55, taper=0.80, cut=0.0, wear=0.05, lean=(0, 0)):
        """A weathered block: a ball squared off (square: 1 a ball, less a box), narrower at the top, in flat facets.
        cut slices its +X side off upright, that far in from the edge."""
        shape = bmesh.new()
        for i in range(points):
            z = 1 - 2 * (i + 0.5) / points
            r, a = math.sqrt(1 - z * z), i * 2.39996 + self.rng.uniform(-0.1, 0.1)
            p = Vector((r * math.cos(a), r * math.sin(a), z))
            p = Vector([math.copysign(abs(c) ** square, c) for c in p]) * (1 - self.rng.uniform(0, wear))
            high = (p.z + 1) / 2
            thin = 1 - (1 - taper) * high ** 1.4
            shape.verts.new((p.x * thin * size[0] / 2 + lean[0] * high, p.y * thin * size[1] / 2 + lean[1] * high, high * size[2]))
        bmesh.ops.convex_hull(shape, input=shape.verts)
        for v in [v for v in shape.verts if not v.link_faces]:
            shape.verts.remove(v)
        if cut:
            geom = [*shape.verts, *shape.edges, *shape.faces]
            cuts = bmesh.ops.bisect_plane(shape, geom=geom, plane_co=(size[0] / 2 - cut, 0, 0), plane_no=(1, 0, 0.06), clear_outer=True)
            bmesh.ops.contextual_create(shape, geom=[g for g in cuts["geom_cut"] if isinstance(g, bmesh.types.BMEdge)])
        low = min(v.co.z for v in shape.verts)
        self._add(part, shape, place(at, (0, 0, turn)) @ Matrix.Translation((0, 0, -low)))

    def sheet(self, part, rows, thick=0.0):
        """A surface through rows of points (left to right, then front to back). thick gives it an underside."""
        shape = bmesh.new()
        grid = [[shape.verts.new(p) for p in row] for row in rows]
        top = [shape.faces.new((a[i], a[i + 1], b[i + 1], b[i])) for a, b in zip(grid, grid[1:]) for i in range(len(a) - 1)]
        if thick:
            under = {v: shape.verts.new(v.co - Vector((0, 0, thick))) for row in grid for v in row}
            rim = [e for e in shape.edges if e.is_boundary]
            for f in top:
                shape.faces.new([under[v] for v in reversed(f.verts)])
            for e in rim:
                a, b = e.verts
                shape.faces.new((a, b, under[b], under[a]))
        else:
            self.sheets.add(part)
        self._add(part, shape)

    def loft(self, parts, rings, base=None, tip=None):
        """A skin through closed loops, each with as many points, anticlockwise from above: up the outside,
        in over the top, down the inside. parts names each band between two loops, and last the lid that
        closes it, rising to tip if given. base names the underside. For trunks and other grown things."""
        for part in [*parts, *([base] if base else [])]:
            if part not in self.parts:
                self.parts.append(part)
        loops = [[self.bm.verts.new(p) for p in ring] for ring in rings]
        faces = []
        n = len(rings[0])

        def face(part, *corners):
            f = self.bm.faces.new(corners)
            f[self.layer] = self.parts.index(part)
            faces.append(f)

        def middle(loop):
            return self.bm.verts.new(sum((v.co for v in loop), Vector()) / n)

        for part, a, b in zip(parts, loops, loops[1:]):
            for k in range(n):
                face(part, a[k], a[(k + 1) % n], b[(k + 1) % n], b[k])
        lid = self.bm.verts.new(tip) if tip else middle(loops[-1])
        for k in range(n):
            face(parts[-1], loops[-1][k], loops[-1][(k + 1) % n], lid)
        if base:
            under = middle(loops[0])
            for k in range(n):
                face(base, loops[0][(k + 1) % n], loops[0][k], under)
        bmesh.ops.triangulate(self.bm, faces=faces)

    def tube(self, part, path, radii, sides=6, cap=None, point=False, rough=0.0, flat=1.0, spin=0.0):
        """A round thing along a path of points: branch, bone, rope, thorn. radii is one, or one per point.
        cap names its two ends if they differ; point brings the last to a point; rough knocks its girth about;
        flat squashes it across its own upright; spin turns it about itself, in degrees."""
        path = [Vector(p) for p in path]
        radii = radii if isinstance(radii, (list, tuple)) else [radii] * len(path)
        first = (path[1] - path[0]).normalized()
        side = first.cross(Vector((0, 0, 1)))
        side = side.normalized() if side.length > 0.05 else Vector((1, 0, 0))
        rings = []
        for i, p in enumerate(path):
            along = (path[min(i + 1, len(path) - 1)] - path[max(i - 1, 0)]).normalized()
            side = (side - along * side.dot(along)).normalized()    # carried along, so it never twists
            up = along.cross(side)
            ring = []
            for k in range(sides):
                a = math.tau * k / sides + math.radians(spin)
                r = radii[i] * (1 + self.rng.uniform(-rough, rough))
                ring.append(p + side * r * math.cos(a) + up * r * flat * math.sin(a))
            rings.append(ring)
        cap = cap or part
        if point:
            tip, rings = path[-1], rings[:-1]
            self.loft([part] * len(rings), rings, base=cap, tip=tip)
        else:
            self.loft([part] * (len(rings) - 1) + [cap], rings, base=cap)

    def prism(self, part, outline, thick, at=(0, 0, 0), turn=(0, 0, 0), bevel=0.0, wobble=0.0, matrix=None):
        """A flat shape cut out of a board: outline is (x, z) points, standing up, thick through Y."""
        shape = bmesh.new()
        front, back = [[shape.verts.new((x + self.rng.uniform(-wobble, wobble), y, z + self.rng.uniform(-wobble, wobble)))
                        for x, z in outline] for y in (-thick / 2, thick / 2)]
        shape.faces.new(front)
        shape.faces.new(back)
        for i in range(len(outline)):
            j = (i + 1) % len(outline)
            shape.faces.new((front[i], front[j], back[j], back[i]))
        bmesh.ops.recalc_face_normals(shape, faces=shape.faces)
        if bevel:
            rim = [e for e in shape.edges if abs(e.verts[0].co.y - e.verts[1].co.y) < thick / 2]
            bmesh.ops.bevel(shape, geom=rim, offset=bevel, segments=1, affect="EDGES")
        self._add(part, shape, matrix or place(at, turn))

    def leaf(self, part, path, widths, fold=0.25, both=False, up=(0, 0, 1)):
        """A blade or leaf along a path, folded down its middle: widths is one per point, 0 at the tip.
        fold is how far its edges stand above its rib, as a share of its width. both gives it an underside;
        without, its material must draw both sides (double-sided / alpha-scissor)."""
        path, up = [Vector(p) for p in path], Vector(up)
        shape = bmesh.new()
        rows = []
        for i, (p, w) in enumerate(zip(path, widths)):
            along = (path[min(i + 1, len(path) - 1)] - path[max(i - 1, 0)]).normalized()
            side = along.cross(up)
            side = side.normalized() if side.length > 0.05 else Vector((1, 0, 0))
            lift = side.cross(along) * w * fold
            rows.append([shape.verts.new(p)] if w == 0 else
                        [shape.verts.new(q) for q in (p - side * w / 2 + lift, p, p + side * w / 2 + lift)])
        faces = []
        for a, b in zip(rows, rows[1:]):
            for k in (0, 1):
                corners = [a[min(k, len(a) - 1)], a[min(k + 1, len(a) - 1)], b[min(k + 1, len(b) - 1)], b[min(k, len(b) - 1)]]
                faces.append(list(dict.fromkeys(corners)))
        for f in faces:
            shape.faces.new(f)
        if both:
            under = {v: shape.verts.new(v.co) for v in list(shape.verts)}
            for f in faces:
                shape.faces.new([under[v] for v in reversed(f)])
        self.sheets.add(part)
        self._add(part, shape)

    def limb(self, part, stations, sides=8, face=(0, -1, 0), cap=None, tip=None, turn=0.0):
        """A skin along stations, for an arm, leg or tail: each is (middle, half width, half depth). Depth is
        measured the way face looks, so a thigh can be deeper than it's wide."""
        middles, face = [Vector(s[0]) for s in stations], Vector(face)
        rings = []
        for i, (_, wide, deep) in enumerate(stations):
            along = (middles[min(i + 1, len(middles) - 1)] - middles[max(i - 1, 0)]).normalized()
            out = (face - along * along.dot(face)).normalized()
            side = out.cross(along)
            rings.append([middles[i] + side * wide * math.cos(a) + out * deep * math.sin(a)
                          for a in (math.tau * k / sides + math.radians(turn) for k in range(sides))])
        self.loft([part] * len(rings), rings, base=cap or part, tip=Vector(tip) if tip else None)

    def muscle(self, part, a, b, wide, deep, face, sides=6, full=0.5):
        """A spindle from a to b, half sunk in the skin and standing out of it the way face looks. full is how
        far along it's fattest."""
        a, b = Vector(a), Vector(b)
        self.limb(part, [(a.lerp(b, t), wide * w, deep * w)
                         for t, w in ((0, 0.25), (full * 0.5, 0.80), (full, 1.0), ((1 + full) / 2, 0.72), (1, 0.2))], sides, face)

    def tuft(self, part, at, out, way, long, wide, thick=0.32, curl=0.0):
        """A lock of fur in 8 triangles, pointed at both ends: rooted at a point on the skin, lying the way it's
        combed. out is away from the body; curl lifts its tip that way, as a share of its length."""
        out, way = Vector(out).normalized(), Vector(way)
        way = (way - out * way.dot(out)).normalized()
        side, at = out.cross(way), Vector(at)
        if part not in self.parts:
            self.parts.append(part)
        p = at + way * long * 0.30 + out * curl * long * 0.3
        new = self.bm.verts.new
        root, tip = new(at - way * long * 0.22 - out * wide * 0.12), new(at + way * long + out * curl * long)
        ring = [new(q) for q in (p + side * wide / 2, p + out * wide * thick, p - side * wide / 2, p - out * wide * thick * 0.7)]
        for k in range(4):
            for corners in ((ring[k], ring[(k + 1) % 4], tip), (ring[(k + 1) % 4], ring[k], root)):
                self.bm.faces.new(corners)[self.layer] = self.parts.index(part)

    def plate(self, part, at, look, tilt, outline, thick):
        """A thin flat piece lying on a surface, as an eye on a face: outline is (across, up) points round its
        middle, anticlockwise; look is the way it faces; tilt turns it about that, in degrees."""
        at, look = Vector(at), Vector(look).normalized()
        across = Vector((0, 0, 1)).cross(look).normalized()
        up = look.cross(across)
        a = math.radians(tilt)
        across, up = across * math.cos(a) + up * math.sin(a), up * math.cos(a) - across * math.sin(a)
        rings = [[at + look * d + across * x + up * z for x, z in outline] for d in (-0.02, thick)]
        self.loft([part, part], rings, base=part, tip=at + look * thick * 1.6)

    def trunk(self, part, path, radii, roots, reach, sides=9, twist=0.0, root=None, cap=None, point=False):
        """A tree's trunk up a path, ridged and turning about itself (twist, in degrees a metre), with roots
        running reach out over the ground. Its foot is at z 0; call rest() after."""
        path, rng = [Vector(p) for p in path], self.rng
        rings, ridge = [], [rng.uniform(0.86, 1.10) for _ in range(sides)]
        for i, (p, r) in enumerate(zip(path, radii)):
            along = (path[min(i + 1, len(path) - 1)] - path[max(i - 1, 0)]).normalized()
            across = Vector((1, 0, 0)) - along * along.x
            across.normalize()
            up = along.cross(across)
            turn = math.radians(twist * p.z)
            rings.append([p + (across * math.cos(a) + up * math.sin(a)) * r * n * rng.uniform(0.96, 1.04)
                          for n, a in ((n, math.tau * k / sides + turn) for k, n in enumerate(ridge))])
        rings[0] = [Vector((q.x, q.y, 0)) for q in rings[0]]
        tip, rings = (path[-1], rings[:-1]) if point else (None, rings)
        self.loft([part] * (len(rings) - (0 if point else 1)), rings, base=part, **({"tip": tip} if point else {}))
        if not point:
            self.tube(cap or part, [path[-1] - (path[-1] - path[-2]).normalized() * 0.02, path[-1] + (path[-1] - path[-2]).normalized() * radii[-1] * 0.35], [radii[-1] * 0.9, radii[-1] * 0.4], sides=6, rough=0.15)
        foot, r = path[0], radii[0]
        for k in range(roots):
            a = math.tau * (k + rng.uniform(-0.18, 0.18)) / roots
            out, bend = reach * rng.uniform(0.75, 1.0), rng.uniform(-0.45, 0.45)
            at = lambda far, z, b=0: Vector((foot.x + math.cos(a + b) * far, foot.y + math.sin(a + b) * far, z))
            self.tube(root or part, [at(r * 0.50, r * 1.25), at(r * 0.98, r * 0.52), at(r + (out - r) * 0.30, r * 0.20), at(r + (out - r) * 0.65, r * 0.12, bend * 0.4), at(out, 0.0, bend)],
                      [r * 0.34, r * 0.42, r * 0.32, r * 0.21, 0], sides=5, point=True, rough=0.12)

    def rest(self):
        """Set it down: what's under the ground is flattened onto it, and a model that floats is lowered."""
        low = min(v.co.z for v in self.bm.verts)
        for v in self.bm.verts:
            v.co.z = max(0.0, v.co.z) if low < 0 else v.co.z - low

    def hoop(self, part, section, at=(0, 0, 0), turn=(0, 0, 0), sides=12):
        """A ring about its Z: section is the (radius, height) points of its cut end, all the way round."""
        shape = bmesh.new()
        rings = [[shape.verts.new((r * math.cos(math.tau * k / sides), r * math.sin(math.tau * k / sides), z))
                  for r, z in section] for k in range(sides)]
        for a, b in zip(rings, rings[1:] + rings[:1]):
            for i in range(len(section)):
                j = (i + 1) % len(section)
                shape.faces.new((a[i], a[j], b[j], b[i]))
        self._add(part, shape, place(at, turn))

    def spin(self, degrees):
        """Turn everything so far about the upright: e.g. build facing -Y and spin(180) if needed."""
        bmesh.ops.transform(self.bm, verts=self.bm.verts, matrix=place((0, 0, 0), (0, 0, degrees)))

    def ribbon(self, part, path, width, height):
        """A flat line drawn over a surface: path is (x, y) points, height(x, y) where the surface is."""
        points = [Vector(p) for p in path]
        rows = [[], []]
        for i, p in enumerate(points):
            along = (points[min(i + 1, len(points) - 1)] - points[max(i - 1, 0)]).normalized()
            side = Vector((-along.y, along.x)) * width / 2
            for row, q in zip(rows, (p - side, p + side)):
                row.append((q.x, q.y, height(q.x, q.y)))
        self.sheet(part, rows)
