# Low-Poly Art & Animation Pipeline

Agent-driven Blender pipeline for **procedural low-poly, vertex-coloured props** and **video-referenced, code-keyed animations**.

## Skills

| Task | Skill |
|---|---|
| First-time setup or changing art style, palette, engine, or rig | `.claude/skills/style-setup/SKILL.md` |
| Making, changing, repainting, or exporting a 3D prop, weapon, plant, or building | `.claude/skills/prop/SKILL.md` |
| Making, changing, or checking character/creature animations | `.claude/skills/animate/SKILL.md` |

## Rules

- **Read `STYLE.md` and `pipeline.json` first.** If `STYLE.md` still has the starter template banner, offer to run `style-setup` before building assets.
- **Pause at `STOP` gates.** Show unpainted geometry before painting, painted sheets before exporting, and rendered clips before committing.
- **Never animate from imagination.** Use a library clip (e.g. Quaternius UAL) or trace from a reference video (generated from a start-frame render of the character, or self-filmed).
- **Keep sources separate from exports.** Recipes and `.blend` files live in `art-src/<name>/`; finished `.glb` files go to `assets/...` (configured in `pipeline.json`).
- **Always run `tools/asset_check.py`** (props) or **`tools/clip_check.py`** (animations) before calling an asset done.
