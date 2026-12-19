# editit-studio v2 — what changed from absorbed v1 and why

Evidence from the first 3-way test (legacy vs pure Cinetic v3 vs absorbed v1):

- **Cinetic v3 felt better overall** (story, pacing, shorts) — so Cinetic craft is now the
  primary directing layer for Flow A too, not just a reference shelf.
- **Legacy's one win was its motion graphics** (designed cards/stat inserts/plates), not its
  captions or its tooling. v2 makes a designed graphic layer mandatory in both aspects.
- **Absorbed v1 failed on execution**, not ingredients: it abandoned the engine in favour of
  ad-hoc ffmpeg, had no graphic system, and spent its run re-implementing tools the legacy
  manual named but never shipped (`editit-qc`, `editit-style-check`, `qa_video.py`,
  `check_timeline.py`, `mix.py`, `master.py`).

## v2 changes

1. **Thin, decisive SKILL.md** (~200 lines): one binding order P1→P8 with exact commands,
   the project facts (Gujarati speech, FHD 60 both aspects, mixed source fps), and the
   quality bars. Craft references are read on demand, not up front.
2. **Shipped, tested tools** (all in `scripts/`, tested end-to-end on real footage):
   `editit_intake.py`, `editit_asr.py`, `editit_lint.py`, `editit_conform.py`,
   `editit_assemble.py`, `editit_sfx.py`, `editit_mix.py`, `editit_qc.py`, plus
   `_editit.py` shared helpers.
3. **Gujarati defaults**: ASR command preset `--lang gu --task translate`, English
   captions timed on word timestamps, mistranslation check against picture.
4. **One picture path**: linted timeline → per-beat CFR-60 all-intra conforms (both aspects
   from one plan, 9:16 reframe driven by per-beat `focus_x`/`fit`) → assemble → burn
   graphics/captions → encode → mix/master → mux. Blender 5.3 renders 3D/procedural
   motion-graphic plates and end cards (and VSE remains available for layered compositing).
5. **Graphic layer mandatory**: title plate, chapter/time chips, keyword-pill captions,
   1–2 stat/emphasis cards, punch-ins, end card — in both aspects.
6. **Built-in measurable QA**: `editit_qc.py deliver` gates the decoded export (specs,
   decode, loudness, TP, black, freeze, silence, cut alignment, caption coverage, Style DNA,
   acts) and `review.py --web` + `tempo.py` cover cadence and weak seconds.
7. **Audio is measured, not guessed**: `editit_mix.py` normalises speech, ducks music,
   places SFX, masters to −14 LUFS / ≤ −1 dBTP with an evidence loop (loudnorm linear mode
   silently misses when the premix peaks over 0 dBFS — the custom gain+limiter loop passes).
8. **`pipeline.md` tool names mapped** to the shipped scripts; single-agent runs execute
   phases inline in order (no subagent requirement).
9. **Rebuild source is kept** in `work/` (timelines, scripts, plates, mix reports) — v1
   deleted 4.9 GB including its source.
