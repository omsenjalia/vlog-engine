# Vlog Engine

**Raw vlog footage in → finished FHD 60 fps longform (16:9) + shortform (9:16) videos out — one edit pass.**
An agent skill (successor to the edit.it Studio v2 "absorbed" experiment) that puts **Cinetic Studio v3
directing craft** at the centre, with a shipped, tested toolchain for every step a real vlog edit needs,
plus a mandatory motion-graphics layer and evidence-based QA on the decoded exports.

> **Status: work in progress.** Built after a 3-way vlog edit test (legacy pipeline vs pure Cinetic Studio v3
> vs merged skill). The tools are tested end-to-end on a real clip; a full 11-clip edit is the next milestone.
> Small improvements are meant to be made here, one tweak at a time.

## What's inside

```
SKILL.md                    # the binding workflow (P1→P8 with exact commands)
references/
  craft/                    # Cinetic Studio v3 craft refs (MIT, vendored): launch, directing, effects, type-and-vfx, tools, music catalog
  pipeline.md               # full P0–P8 manual + gates (legacy edit.it manual, tool names mapped)
  timeline-schema.md        # timeline.json schema (beats, captions, graphics, sfx, focus, style_dna)
  tools-editit.md           # command reference for every editit_* script
  style_dna.schema.json     # Style DNA rule format + Flow A starter profiles
scripts/
  editit_intake.py          # P1: probe clips, freeze/black/silence scan, contact sheets
  editit_asr.py             # P1: faster-whisper word timestamps (Gujarati → English: --lang gu --task translate)
  editit_qc.py              # G1 clip QC + P6/P7 master QA gate (specs, decode, loudness, black, cuts ±80 ms, captions, Style DNA)
  editit_lint.py            # P3: timeline linter (blocks build on errors)
  editit_conform.py         # P4: CFR-60 all-intra per-beat clips + wavs, 16:9 and 9:16 (focus_x / fit crop|blurfill)
  editit_assemble.py        # P4: frame-exact beat concat (verifies frames == plan)
  editit_sfx.py             # P8: original synthesised SFX kit (no licence)
  editit_mix.py             # P8: speech RMS norm, ducked music bed, SFX cues, gain+limiter master → -14 LUFS / ≤ -1 dBTP, mux
  _editit.py                # shared helpers
  review.py tempo.py study.py rhythm.py sound.py listen.py fx.py fx_preview.py kinetic.py lettering.py motion.py stage.py
                            # Cinetic Studio v3 tools (MIT, vendored verbatim — see UPSTREAM.md)
UPSTREAM.md                 # Cinetic Studio v3 source commit + MIT attribution
LICENSE.txt                 # MIT (Cinetic Studio v3, Copyright (c) 2026 Leonxlnx)
V2-CHANGES.md               # what changed from the first absorbed attempt and why
```

## Requirements

- **Python 3.10+** with `numpy`, `scipy`, `opencv-python-headless`, `soundfile` (and `faster-whisper` for ASR;
  `skia-python`, `uharfbuzz` optional for type plates).
- **FFmpeg 6+ / ffprobe** with libx264.
- **Blender 5.3** (optional) for 3D / procedural motion-graphics plates and end cards (headless `blender -b`, or MCP socket `127.0.0.1:9876`).

## Install (agent skill)

Copy this folder as a skill into where your agent looks:

| Agent | Global path |
|---|---|
| OpenCode | `~/.config/opencode/skills/vlog-engine/` |
| Claude Code (and T3 Code Claude threads) | `~/.claude/skills/vlog-engine/` |
| Cross-tool / Codex / T3 Code | `~/.agents/skills/vlog-engine/` |
| Antigravity (App / IDE / CLI) | `~/.gemini/config/skills/vlog-engine/` (CLI also reads `~/.gemini/antigravity-cli/skills/`, `~/.gemini/skills/`) |

```sh
git clone https://github.com/omsenjalia/vlog-engine.git
cp -r vlog-engine ~/.agents/skills/vlog-engine
cp -r vlog-engine ~/.config/opencode/skills/vlog-engine
cp -r vlog-engine ~/.gemini/config/skills/vlog-engine
cp -r vlog-engine ~/.claude/skills/vlog-engine
```

## Quick start (Flow A vlog edit)

```sh
S=<skill>/scripts
python $S/editit_intake.py --clips footage --work work --sheet-every 4          # probe, glitch scan, contact sheets
python $S/editit_asr.py --clips footage --out work/asr --lang gu --task translate --model medium
python $S/editit_qc.py clips --clips footage --intake work/intake.json --out work/g1_qc.json
# ... plan story/graphics/Style DNA, write work/timeline_long.json + timeline_short.json (references/timeline-schema.md)
python $S/editit_lint.py --timeline work/timeline_long.json --clips footage --intake work/intake.json --fps-expected 60
python $S/editit_conform.py beats --clips footage --timeline work/timeline_long.json --out work/beats_long --jobs 4
python $S/editit_assemble.py --timeline work/timeline_long.json --beats work/beats_long --out work/base_long.mp4
# ... render graphic/caption plates (Skia or Blender EEVEE), burn + encode final picture
python $S/editit_sfx.py --out work/sfx
python $S/editit_mix.py build --timeline work/timeline_long.json --beats work/beats_long --music work/music.wav --sfx-dir work/sfx --out work/audio_long.wav
python $S/editit_mix.py mux --video work/pic_long.mp4 --audio work/audio_long.wav --out output/long.mp4
python $S/editit_qc.py deliver --video output/long.mp4 --timeline work/timeline_long.json --out output/QA_long.md
```

## Design principles

1. **Craft first:** story, hook (<3 s), pace (new visual every 2–4 s), one world, always in motion, one place to read — Cinetic v3 rules.
2. **Graphics are mandatory:** title plate, chapter/time chips, keyword-pill captions, stat cards, punch-ins, end card — in both aspects.
3. **Gates are measured on decoded exports**, never quoted from the plan.
4. **One picture path:** linted timeline → per-beat CFR-60 all-intra conforms → assemble → burn plates/graphics → encode → mix/master → mux.
5. **No dead tool names:** every tool the skill names is shipped in `scripts/`.
6. **Keep the rebuild source** (timelines, plate scripts, mix reports) with the deliverables.

## Credits & licence

- Cinetic Studio v3 references and tools: MIT, Copyright (c) 2026 Leonxlnx — see `LICENSE.txt` and `UPSTREAM.md`.
- edit.it / Vlog Engine additions: MIT.

## Related

- [omsenjalia/edit.it](https://github.com/omsenjalia/edit.it) — research, legacy pipeline and the 4-way test harness
- [omsenjalia/cinetic](https://github.com/omsenjalia/cinetic) — fork of Cinetic Studio v3 (personal video-editor base)
