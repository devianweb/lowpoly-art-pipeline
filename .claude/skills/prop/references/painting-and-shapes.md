# Painting & Procedural Shapes Guide

## 1. Building in code (`tools/asset_shapes.py`)

Every recipe defines `build()` returning an `asset_shapes.Model(seed=...)` in metres, `Z` up, front facing `-Y`, resting on `Z = 0` (or with `grip` below `Z = 0` for held weapons). Every primitive tags its faces with a `part` name so `paint(f)` can match `f.part` directly.

| Primitive | Best for | Key args |
|---|---|---|
| `m.box(part, size, at, turn, bevel, wobble, taper, cuts)` | Planks, chests, walls, handles, iron bands | `cuts` adds segments along X so `wobble` bends planks naturally |
| `m.beam(part, a, b, width, depth, bevel, wobble, taper)` | Timbers, braces, rafters between two points | Auto-orients from `a` to `b` |
| `m.post(part, a, b, width, depth, bevel, taper)` | Splayed table/chair legs | Cuts top and bottom level so legs stand flat |
| `m.lathe(part, profile, at, turn, sides, wobble)` | Barrels, candles, pots, pommels, bottles | `profile` is `[(radius, z), ...]`; radius `0` makes a point |
| `m.rock(part, size, at, turn, points)` | Stones, boulders, cobbles | Convex hull of jittered points, flat underside |
| `m.crag(part, size, at, turn, points, square, taper, cut, wear, lean)` | Cliffs, ore seams, dressed stone blocks | `square` blends sphere (`1`) to box (`0.3`); `cut` slices a flat face |
| `m.prism(part, outline, thick, at, turn, bevel, wobble)` | Flat cut-outs, axe/sword blades, shields, signs | `outline` is `[(x, z), ...]` extruded along `Y` |
| `m.sheet(part, rows, thick)` | Cloth, parchment, roofs, curved panels | `thick=0` creates a single-sided sheet |
| `m.ribbon(part, path, width, height)` | Painted/drawn lines over a surface (maps, straps) | `height(x, y)` conforms the ribbon to the surface |
| `m.tube(part, path, radii, sides, cap, point, rough, flat, spin)` | Branches, roots, ropes, horns, handles | Parallel-transport frame avoids twisting |
| `m.trunk(part, path, radii, roots, reach, sides, twist)` | Tree trunks & stumps with flared roots | Call `m.rest()` afterwards to ground root tips |
| `m.leaf(part, path, widths, fold, both, up)` | Grass blades, ferns, reeds | `both=False` needs double-sided/alpha-scissor material |
| `m.hoop(part, section, at, turn, sides)` | Barrel hoops, rings, collars, wheel rims | Sweeps a 2D cross-section around Z |
| `m.loft(parts, rings, base, tip)` | Custom organic hulls, vessels, torsos | Loops wound anticlockwise from above |

## 2. Vertex-colour painting (`tools/asset_finish.py`)

`asset_finish.py paint` computes per-face lighting from:
- face normal against an overhead key light (`LIGHT`),
- ray-cast ambient occlusion (`f.shade`, 0 open -> 1 tucked in),
- subtle low-frequency 3D noise (`f.noise(scale, seed)`).

Then it maps that light value onto the dark-to-light step of the ramp returned by your `paint(f)` function, and stores it in Blender's `Col` corner colour attribute.

### Paint-pass rules

The first paint pass is rarely enough. Loop until the sheet matches the concept:
1. Run `paint` and open the generated sheet (concept + 3 flat views + 1 studio-lit view).
2. List what's wrong **part by part** (too dark/light, wrong ramp, noisy facets, missing wear/accents, awkward joins).
3. Fix the worst items in `finish.py` and re-run `paint`.

### Practical tips

- **Compare flat views with the concept, never the lit view.** Concept sheets are evenly lit; comparing against a studio-lit render makes you over-brighten everything.
- **Use `panels=True` for flat manufactured surfaces** (boards, blades, dressed stone) so adjacent coplanar triangles don't split into mismatched shades.
- **Use `open=("part_name",)`** on wide horizontal surfaces that have small props sitting on them (tabletops, maps), otherwise one small prop darkens the entire big triangle under it.
- **Hide joins between parts** with a ferrule, collar, iron band, or lip rather than leaving raw intersecting faces.
- **Snap each part only to its own material's ramp.** Don't let bright highlights on iron jump into the bone/cloth ramp.
- **Rebuild broken geometry rather than painting over it.** Long sliver triangles can't hold small colour accents cleanly.
- **Use `tools/leaf_clumps.py` for trees and dense bushes.** Shingled leaf clumps with custom outward normals stay calm inside and ragged at the silhouette.
