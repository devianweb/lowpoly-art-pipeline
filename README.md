# Low-Poly Art & Animation Pipeline

An agent-driven Blender pipeline for making **procedural low-poly, vertex-coloured 3D props** and **video-referenced, code-keyed character/creature animations**—with automated render sheets, silhouette comparison, and QA checks.

Works out of the box with **Claude Code**, **Antigravity**, **Cursor**, and any coding agent that reads `AGENTS.md` / `.claude/skills/`.

## What's inside

- **Interactive art-style onboarding (`.claude/skills/style-setup/`)** — Tell your agent *"set up my art style"* and it will interview you (and optionally inspect reference images) to configure your palette, camera, triangle budgets, prompt templates, target engine, Blender path, and rig bone map.
- **Procedural prop workflow (`.claude/skills/prop/` + `tools/asset_*.py`)** — Build low-poly props, weapons, furniture, rocks, plants, and buildings in Python using Blender `bmesh`, paint them strictly onto your colour palette with facet & AO shading, inspect render sheets against concept art, QA-check triangles/scale/origin/palette, and export clean `.glb` files.
- **Video-to-code animation workflow (`.claude/skills/animate/` + `tools/clip_check.py`, `tools/anim_*.py`)** — Trace humanoid or creature moves from reference video (Google Flow or self-filmed) into clean Python keyframes with IK, wrist-roll optimization, planted-foot travel matching, automated self-intersection/sliding checks, and side-by-side comparison videos.
- **Working examples (`art-src/example_crate/`, `art-src/example_stump/`, `examples/anim_example.py`)** — Ready to run right away to verify your Blender setup.

## Prerequisites

1. **Blender 4.2+** (tested on Blender 5.3) — run headless via `blender -b --factory-startup -P ...`.
2. **Python 3.10+** — for `tools/asset_check.py` (standard library only, no pip packages required).
3. **ffmpeg** (optional) — needed only for video rendering & reference-frame extraction in `tools/clip_check.py` and `tools/anim_film.py`.
4. **An image / video generator** (optional) — e.g. Gemini for prop concept sheets and Google Flow (or your phone camera) for animation reference clips.

## Quick start

1. **Clone this repo** (or copy `.claude/`, `tools/`, `pipeline.json`, `STYLE.md`, and `AGENTS.md` into your existing game repo).
2. **Open it in your coding agent** and say:
   > *"Set up my art style"*
   The agent will walk you through configuring `STYLE.md` and `pipeline.json`, locate Blender, and optionally run an example build to verify everything works.
3. **Make a prop:**
   > *"Let's make a wooden tavern barrel, about 0.9 m tall"*
4. **Make an animation:**
   > *"Let's animate a two-handed axe overhead slam"*

## Manual CLI reference

Run commands from the repo root (replace `blender` with your full Blender path if it's not on `PATH`):

```bash
# 1. Build geometry from a recipe (art-src/<name>/finish.py)
blender -b --factory-startup -P tools/asset_finish.py -- clean example_crate

# 2. Paint onto your palette & render a 4-view comparison sheet
blender -b --factory-startup -P tools/asset_finish.py -- paint example_crate

# 3. Export GLB (runs asset_check automatically before writing)
blender -b --factory-startup -P tools/asset_finish.py -- export example_crate

# Compare silhouette against concept art (when concept/views are set in finish.py)
blender -b --factory-startup -P tools/asset_compare.py -- <name>

# Check all exported GLBs (or one file)
python tools/asset_check.py
python tools/asset_check.py assets/props/example_crate/example_crate.glb

# Check & film a rigged character/creature's animations
blender -b --factory-startup -P tools/clip_check.py -- path/to/rigged.glb measure
blender -b --factory-startup -P tools/clip_check.py -- path/to/rigged.glb poses sheet.png Run:side
blender -b --factory-startup -P tools/clip_check.py -- path/to/rigged.glb video preview.mp4 Run:side --beside ref.mp4
```

## Target engines

Set `"engine"` in `pipeline.json` to `"godot"`, `"unity"`, `"unreal"`, or `"generic"`:

- **Generic / Unity / Unreal:** Exports standard glTF Binary (`.glb`, `+Y` up, linear vertex colours in `COLOR_0`). Use a shader/material that multiplies vertex colour into base colour (albedo).
- **Godot 4:** Also generates `<name>_mat.tres` (`StandardMaterial3D` with `vertex_color_use_as_albedo = true` and `vertex_color_is_srgb = false`, since glTF stores `COLOR_0` in linear space) and verifies it in `asset_check.py`.

## Licence

MIT — copy, fork, and adapt freely for your own games.
