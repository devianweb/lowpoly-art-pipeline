---
name: prop
description: Making, changing, repainting, checking, or exporting any 3D prop, weapon, tool, furniture, rock, plant, tree, or building in the low-poly vertex-colour pipeline. Use before writing or editing an art-src finish.py or clumps.py, generating a prop concept prompt, or exporting a GLB.
---

# Prop Workflow

**Read first:** `STYLE.md` and `pipeline.json`. If `STYLE.md` still has the starter template banner, suggest running `style-setup` first. For painting tricks, `asset_shapes.py` primitives, and prompt templates, read `references/painting-and-shapes.md` and `references/prompt-templates.md`.

Copy from the nearest working recipe: `art-src/example_crate/finish.py` for joinery/weapons/buildings, `art-src/example_stump/finish.py` for organic/natural things.

## The order

**STOP** means end your turn and wait for the user.

1. **Agree what it is:** purpose, real-world size in metres, and the 2–3 features that make it recognisable as a black silhouette at game camera distance.
2. **Concept picture (if needed):**
   - Plain geometric things (crate, table, barrel, plank wall) can be built directly from a description.
   - Natural, unusual, or showpiece props get a concept prompt using the template in `STYLE.md` §4 (see `references/prompt-templates.md`), saved as `art-src/<name>/prompt.md`. **STOP** for the user to generate the image.
   - Check the returned sheet (variants distinct, orthographic, no ground shadow, close to palette) and crop the chosen take to `art-src/<name>/front.png`.
3. **Build the shape** in `art-src/<name>/finish.py` using `tools/asset_shapes.py` (or clean a raw mesh). Run `clean` and `preview`.
4. **Show it unpainted** (`_clay.png` sheet, beside the concept if there is one). **STOP.** Skip only for a tiny tweak to an already-approved shape.
5. **Paint it in passes:** write `RAMPS` (strictly hexes from `pipeline.json`) and `paint(f)` in `finish.py`, run `paint`, inspect the sheet part-by-part, list what's wrong, fix the worst issues, and repeat. The first pass is almost never good enough. Run `asset_compare.py` if there is a concept image.
6. **Show it painted** (the 4-view sheet). **STOP.** Wait for user sign-off before exporting.
7. **Register & export:**
   - Add the model's kind to `tools/asset_check.json` under `"models"` (e.g. `"barrel*": "prop"`).
   - Run `export` (which automatically runs `tools/asset_check.py` and refuses to write if there are errors).
   - Fix every error; fix every warning or record a deliberate exception with `python tools/asset_check.py --accept <model> <check> "<reason>"`.
8. **Check in engine:** drop the `.glb` into the game at real camera distance and lighting.

## What goes wrong (hard-won lessons)

- **Too dark in-game (especially night/moody scenes):** Compare **flat** renders against the concept, never a studio-lit render—lit renders look darker and trick you into painting too pale, or vice versa.
- **Leaves or bushes reading as boulders:** Solid spheres/icospheres read as rocks. Use `tools/leaf_clumps.py` for ragged shingled clumps, or `m.leaf()` blades.
- **Tangled plants rooted in one central point:** Reads as a pile of sticks. Lay stems across each other.
- **One-sided leaves vanishing from behind:** Single-sided geometry (`m.leaf(..., both=False)`) needs a double-sided / alpha-scissor material in the engine.
- **White or murky vertex colours in engine:**
  - **Godot:** Needs an external `.tres` with `vertex_color_use_as_albedo = true` and `vertex_color_is_srgb = false` (glTF exports `COLOR_0` in linear space; turning `is_srgb` on double-converts it to near-black). `asset_finish.py` generates this automatically when `project.engine == "godot"`.
  - **Unity / Unreal:** Use a material/shader that multiplies `Vertex Color` into `Base Color` (most default PBR shaders ignore vertex colour).
- **Detail smaller than a hand (at isometric/far camera):** Invisible at distance, wastes triangles, and causes pixel shimmer.
- **Thin bright lines (< ~2 cm wide):** Break up into noisy specks at distance. Make accents chunky enough to span multiple screen pixels.
- **Ambient occlusion darkening flat tabletops:** Put broad flat parts with small objects resting on them in `open=("tabletop", ...)` in `MODELS` so a tiny prop doesn't blacken the whole board.
- **Blotchy organic surfaces (bark/rock):** For flat-shaded props use `panels=True` on boards/blades/stone blocks; for organic surfaces that look sharded, smooth-shade and paint per-vertex instead of per-face.
- **Facing the wrong way:** Build facing `-Y` in Blender (exports as `-Z` forward in glTF, `+Y` up). Use `m.spin(180)` if a recipe was built facing `+Y`.

## Commands

Run from the repo root. Replace `blender` with `project.blender` from `pipeline.json`.

| Goal | Command |
|---|---|
| Build / clean mesh | `blender -b --factory-startup -P tools/asset_finish.py -- clean <name>` |
| Unpainted clay preview | `blender -b --factory-startup -P tools/asset_finish.py -- preview <name>` |
| Paint & render 4-view sheet | `blender -b --factory-startup -P tools/asset_finish.py -- paint <name>` |
| Compare outline vs concept | `blender -b --factory-startup -P tools/asset_compare.py -- <name>` |
| Export GLB (runs QA first) | `blender -b --factory-startup -P tools/asset_finish.py -- export <name>` |
| Leafy clumps (trees/bushes) | `blender -b --factory-startup -P tools/leaf_clumps.py -- <name>` |
| QA check all / one model | `python tools/asset_check.py [model_prefix_or_path.glb]` |
| Accept deliberate warning | `python tools/asset_check.py --accept <model> triangles "reason"` |

Useful flags on `asset_finish.py`: `--only <model>` (one variant), `--sheets <dir>` (where PNG sheets go), `--out <dir>` / `--game <dir>` (sandboxed test output), `--force` (overwrite existing `.blend`, hand-painted colours, or `.glb`).
