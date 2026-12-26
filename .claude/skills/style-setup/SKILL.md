---
name: style-setup
description: First-time setup or reconfiguring a game's art style, colour palette, target engine, Blender path, and character rig for the low-poly prop and animation pipeline. Use whenever the user says "set up my art style", "get started", "configure the pipeline", or wants to change STYLE.md or pipeline.json.
---

# Style Setup

Run this as a short, friendly **back-and-forth interview** with the user—one group of questions at a time, never a wall of 20 questions. Your goal is to turn the starter `STYLE.md` and `pipeline.json` into a bespoke style bible and working Blender pipeline for *their* game.

**STOP** means end your turn and wait for the user's answer.

## Step 1: Visual identity & camera

Ask the user:
1. **What kind of game is it?** (setting, mood, lighting—e.g. cozy sunlit island, grim night-time dungeon, retro PS1 sci-fi, vibrant low-poly fantasy)
2. **How close is the camera?** (e.g. isometric ~12 m away, third-person over-the-shoulder, first-person). Explain briefly that camera distance decides how chunky silhouettes must be and how small details can get before they disappear into pixels.
3. **Do they have 1–3 reference images or reference games?** Invite them to drop/paste images or name games.

**STOP** for their answers.

## Step 2: Colour palette

This pipeline uses **vertex-coloured low-poly meshes** snapped strictly to a small set of dark-to-light **material ramps** (typically 3–5 shades per material, 20–50 total colours). Fewer colours make every asset look like it belongs to the same game.

- If the user provided reference images, inspect them and propose 5–8 material ramps (e.g. `wood`, `stone`, `metal`, `foliage`, `cloth`, `skin`/`fur`, `accent`) with sRGB hex codes running **dark -> light**.
- If not, propose a cohesive starting palette matching their mood and lighting.
- Note any lighting rule (e.g. *"always at night -> keep surfaces slightly paler than a daytime palette so they don't turn black"* or *"bright daylight -> keep darks warm/cool rather than pure black"*).

Show the proposed ramps clearly and **STOP** for sign-off or tweaks.

## Step 3: Environment, engine & Blender check

Ask the user:
1. **Target engine:** `godot`, `unity`, `unreal`, or `generic` (plain GLB).
2. **Where should recipes and exported `.glb` files live?** (Defaults: `art-src/` for recipes + `.blend`, `assets/props/` and `assets/animations/` for exports.)
3. **Where is Blender installed?** (Try checking common paths or `blender --version` first so they don't have to hunt for it.)
4. **Will they use the animation workflow?** If yes, ask whether they're using **Quaternius UAL** (CC0, works out of the box), **Mixamo**, **Rigify**, or a **custom rigged `.glb`/`.blend`**. If they already have a character file, offer to run `tools/inspect_rig.py` on it to auto-map the bone names.

**STOP** for their answers (or run the Blender version check right away if you already know the path).

## Step 4: Write `STYLE.md`, `pipeline.json`, and `tools/asset_check.json`

1. Update **`pipeline.json`**:
   - `project.name`, `project.engine`, `project.blender`, `project.art_src_dir`, `project.export_dir`, `project.animations_dir`, `project.default_props_dir`
   - `palette`: the approved ramps (lowercase 6-char hexes, dark to light)
   - `rig`: `body_glb`, `outfit_glb` (if any), `fps`, and `bones` (if they gave a character model, run `blender -b --factory-startup -P tools/inspect_rig.py -- <model>` and paste the verified bone map)
2. Rewrite **`STYLE.md`** completely (removing the starter template banner):
   - Visual identity, mood, lighting, camera distance, silhouette & surface rules, scale conventions
   - Palette table matching `pipeline.json`
   - Triangle guides matching `tools/asset_check.json` (adjust budgets for camera distance: closer camera = slightly higher budgets)
   - **Customised prompt templates** in §4 with their exact art style, lighting, and palette hexes baked in—ready to copy straight into Gemini (for prop concept sheets) and Google Flow (for animation reference videos)
3. If `project.engine == "godot"`, ensure `art-src/.gdignore` exists so Godot doesn't import source `.blend` files.

## Step 5: Verify end-to-end

Offer to run a quick smoke test on `example_crate` (using their Blender path) to prove `clean -> paint -> export -> asset_check` works cleanly on their machine:

```bash
"<blender>" -b --factory-startup -P tools/asset_finish.py -- clean example_crate --out _verify --force
"<blender>" -b --factory-startup -P tools/asset_finish.py -- paint example_crate --out _verify --sheets _verify --force
```

(Note: if their new palette doesn't include `example_crate`'s starter hexes, either update `example_crate/finish.py`'s `RAMPS` to their wood/metal ramps or note that their own first prop will use their palette.)

Show the result and tell them they're ready—to make a prop just describe it, or to animate a move just name it!
