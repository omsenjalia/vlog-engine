---
name: vlog-engine
description: Vlog Engine (editit-studio v2) — raw vlog footage to finished FHD 60 fps longform (16:9) and shortform (9:16) videos, directed by Cinetic Studio v3 craft standards and executed with shipped editit tools (intake, Gujarati ASR, CFR-60 beat conform, timeline lint, motion-graphics plates, mix/master, decoded-export QA). Use for raw-footage auto-edits, vlog edits, launch/product films, motion graphics and master review.
---

# Vlog Engine (`vlog-engine`, formerly editit-studio v2)

**What this is.** Cinetic Studio v3's directing craft is the base (story, pacing, shorts, type, sound direction — `references/craft/`). The `scripts/editit_*.py` tools are ours: every step a Flow A edit needs is a working command, so you spend your time on *the edit*, not on rebuilding tooling. Legacy `references/pipeline.md` supplies the mandatory numeric gates and the **motion-graphics quality bar** (graphics are where legacy beat Cinetic — build a real graphic layer, not captions alone). Blender 5.3 (MCP / headless EEVEE) renders 3D / procedural motion-graphic plates and end cards.

## Project facts — read before anything else

- **Speech is Gujarati.** Transcribe with `editit_asr.py --lang gu --task translate` (English meaning + word timestamps) — forced-English or untuned models give garbage/loops. Burned-in captions are concise English translations timed to word timestamps; fix ASR mistranslations against the picture (sem 1/2, names, "Super!/Best!").
- **Deliverables are FHD @ 60 fps, both from one edit pass:** longform 1920×1080 and shortform 1080×1920.
- Sources are mixed (1080p/4K, 30/59.94/120/240 fps, VFR, HEVC). Never edit raw sources: conform with `editit_conform.py` (CFR 60, all-intra). Watch for source freezes / black dips (`editit_intake.py` warns) and cut around them.
- No `assets/` folder here: download cleared assets on demand and log source + licence in `output/CREDITS.md`; `editit_sfx.py` gives an original licence-free SFX kit.

## How to work (binding order)

**Read only what the step needs:** `references/craft/launch.md` (story, pacing, type, sound) + `references/craft/effects.md` (motion toolbox + weak-second review) before planning; `references/craft/type-and-vfx.md` for typography/graphics; `references/craft/tools.md` for Cinetic tool commands. `references/pipeline.md` = mandatory gates. Do not read everything up front.

### P1 — Intake, transcript, apples-to-apples analysis

1. `python <S>/editit_intake.py --clips footage --work work --sheet-every 4` → `work/intake.json`, `work/intake.md`, contact sheets. **Actually look at the sheets** (`look_at_image`, 5–8 s each tile): note who/where/what happens, best hook moments, b-roll, dark/weak shots. Read every warning (VFR, freezes, black spans).
2. `python <S>/editit_asr.py --clips footage --out work/asr --lang gu --task translate --model medium` (use `small` if medium stalls; add `--only 1.mp4 2.mp4` to re-run specific clips). Read the transcripts: these are your story.
3. `python <S>/editit_qc.py clips --clips footage --intake work/intake.json --out work/g1_qc.json` — knows which clips are `at_risk`/`unusable`.
4. Optional musical pulse: `python <S>/rhythm.py <music.wav> --out work/score` (Cinetic tool) for beat grids.

### P2 — Story, hook, graphics plan, Style DNA (cinetic-first)

- **Story before shots.** One sentence: what day/feeling is this vlog? Build the arc from transcript + sheets: cold-open **hook in the first 2–3 s** (the most striking moment, never footage head by default) → morning/setup → the meat (work/projects/plans) → break/escape → payoff (food/people/result, held long enough to land) → outro/end card.
- **Longform** (target 2:30–4:00): keep only beats that move the story; cut dead air, retakes, filler. A new visual every 2–4 s (cut, punch-in, b-roll, graphic, reframe); never more than ~6 s unchanged. Re-hook at section starts (chapter chips: e.g. `01 · MORNING`). ~30–50 beats.
- **Shortform** (target 60–75 s, 18–25 beats): not a trailer of longform — a compressed re-edit of the strongest beats with its own rhythm, hook < 2 s, faster cuts (1–2.5 s), 1–3-word caption cards, build → escalation → payoff. Same cut plan/world/grade/music.
- **Cinetic direction rules that decide quality:** every action shows before/during/after; hold readable beats long enough; nothing stops dead (slow drift / push-in, exponential ease; `logScale` zooms); one place to read (one centred sans-serif line, regular/medium; avoid giant stacks/serifs/neon clutter); one world (one palette, one type voice, one grade); guide the eye across every change; score-before-picture feel (cut to the music's pulse, land accents on beats).
- **Motion-graphics plan (the legacy win — mandatory graphic layer).** Design a small kit and use it consistently in BOTH aspects: hook title plate, chapter/time chips (10:30-style), keyword-pill captions (1 highlighted token per card), 1–2 stat/emphasis cards (e.g. "7:00 → 5:00", "5:13 long / 0:57 short"), punch-in zoom accents on key lines, end card (logo + tagline + CTA over blurred/dimmed footage, holds to the last frame). Mix live-action graphics with 2–3 designed motion moments (animated card/3D plaque/kinetic type) rendered as plates. Build plates with Skia/Cinetic (`lettering.py`, `kinetic.py`, `motion.py`, `fx.py`, `stage.py`) or **Blender 5.3 EEVEE headless** for 3D/procedural inserts (ProRes 4444 / PNG alpha, frame-quantised). Type/colour rules: sans-serif; captions legible on a phone (text height ≥ ~4% of frame height in 9:16, ≥ ~3.2% in 16:9; contrast ≥ 7:1; safe zones: keep text out of the top 15% and bottom 12% of 9:16); entrances ≈ 0.35–0.45 s easeOutCubic; stills drift 1.10→1.02; graphics never cover a face.
- **Grade plan:** correct first (per-clip white balance → exposure → contrast/sat), one global look after (warm golden-hour filmic here); lift dark screen-recording/indoor beats; no clip should read near-black.
- **Style DNA:** write `work/style_dna*.json` with measurable fields (`references/style_dna.schema.json`), e.g. fps == 60, lufs range [-14.5,-13.5], true_peak <= -1.0, duration range, caption_words_max <= 3 (9:16), hook_s <= 3, trailing_black == false, black_windows <= 0, silence_windows <= 0. Embed under `style_dna` in each timeline.

### P3 — Timelines + lint (blocks build)

Write `work/timeline_long.json` and `work/timeline_short.json` per `references/timeline-schema.md` (frame-quantised seconds at 60 fps, contiguous beats, source in/out per beat, `focus_x`/`fit` per beat for 9:16, absolute-time captions/graphics/sfx). Then:

```
python <S>/editit_lint.py --timeline work/timeline_long.json --clips footage --intake work/intake.json --fps-expected 60
python <S>/editit_lint.py --timeline work/timeline_short.json --clips footage --intake work/intake.json --fps-expected 60
```

Fix until **LINT PASS** on both (0 errors). Warnings are yours to judge.

### P4 — Build: conforms, graphic plates, picture

```
python <S>/editit_conform.py beats --clips footage --timeline work/timeline_long.json  --out work/beats_long  --jobs 4
python <S>/editit_conform.py beats --clips footage --timeline work/timeline_short.json --out work/beats_short --jobs 4
```
That writes per-beat CFR-60 all-intra `<id>.mp4` + `<id>.wav` (9:16 uses `focus_x`/`focus_y`, `fit: crop|blurfill` — check face framing on stills and fix `focus_x` values before continuing; `blurfill` is for screen recordings).

Render the graphic plates (transparent PNG/ProRes 4444 sequences, frame-quantised, exact caption/graphic times; Skia script or Blender EEVEE). Keep the generator scripts in `work/` — they are the rebuild source.

Assemble + bake:
1. `python <S>/editit_assemble.py --timeline work/timeline_long.json --beats work/beats_long --out work/base_long.mp4` (and short) — verify frames == plan.
2. Burn grade + graphic plates + captions over the base with ffmpeg (`overlay` with `enable='between(t,a,b)'`, per-beat `eq/curves/colorbalance`, `zoompan` punch-ins) or, if layered compositing keyframes are needed, Blender VSE on the same beats — then final encode: H.264 High L4.2, `-crf 17` (or 18), 60 fps CFR, yuv420p, `bt709` tags (primaries/transfer/matrix/range tv), `+faststart`. Convert 4K/30 sources already via conforms; never ship 30 fps or VFR.

### P5 — Draft + review gate

Low-res/fast draft (crf 24) of both + contact sheets from the decoded draft (`ffmpeg -vf "fps=1/3,scale=320:-1,tile=5x4"`), **review with `look_at_image`** and fix: dead beats, dark frames, caption collisions, focus misses, graphic overlap. `python <S>/tempo.py draft.mp4 --out work/pace.json` — tighten any accidental dead seconds (keep intentional holds).

### P6–P7 — Sound, master, final QA (numbers, not adjectives)

```
python <S>/editit_qc.py deliver --video output/long.mp4 --timeline work/timeline_long.json --out output/QA_long.md  --json work/qa_long.json
python <S>/editit_qc.py deliver --video output/short.mp4 --timeline work/timeline_short.json --out output/QA_short.md --json work/qa_short.json
python <S>/review.py output/long.mp4 --web        # Cinetic master review (cadence, audio, script, colour tags)
```
Fix and re-render until both reports say **RESULT: PASS** and every Style DNA rule passes. Review contact sheets of the *decoded exports* with `look_at_image` (hook, captions, chips, end card, 9:16 face-safety, dark frames). Rebuild and recheck fixes.

### P8 — Audio mix + deliver

1. SFX: `python <S>/editit_sfx.py --out work/sfx` (original kit; override any role with a better cleared recording). 1–4 standout effects per section, most cuts silent; place cues in the timeline ~80 ms before their picture event (frame-numbered `at_s`).
2. Music: pick a cleared track with a clear pulse (or synthesize original with numpy like a score), store source/licence, loop/crossfade in the mixer, duck under speech.
3. Mix + master: `python <S>/editit_mix.py build --timeline work/timeline_long.json --beats work/beats_long --music work/music.wav --sfx-dir work/sfx --out work/audio_long.wav --report work/audio_long.json` (and short). This normalises speech per beat, ducks the bed −14 dB, places SFX, and masters to −14 LUFS / ≤ −1 dBTP (prints evidence).
4. Mux: `python <S>/editit_mix.py mux --video work/pic_long.mp4 --audio work/audio_long.wav --out output/vlog_longform_16x9.mp4` (and short).
5. Deliver in `output/`: both MP4s, `QA_REPORT.md` (both aspects), `CREDITS.md` (music/SFX/fonts/assets + licences), `SHA256SUMS.txt`, sidecar `.srt` if captions exist. Keep rebuild source in `work/` (timelines, scripts, plates, mix reports) — do not delete it.

## Iron rules

1. Gates before beauty claims: no final encode before P5 draft review; no claim without a measured number or a file.
2. All-intra CFR-60 beat conforms only; `scene.frame_end`/beat end exclusive; audio length == video length (mux reports delta).
3. QA always probes the decoded export (`editit_qc.py deliver`, `review.py`, `ffprobe`), never the plan. `review.py --web` errors must be empty.
4. Audio: SFX ≈80 ms lead, duck −15…−25 dB (mixer uses −14 dB bed-relative + duck), master −14 ±0.5 LUFS / ≤ −1 dBTP after AAC mux.
5. Clean endings: no trailing black, last frame is end card/outro hold; no dead air ≥0.7 s at −38 dB.
6. Never ship captions alone — the graphic layer (title, chips, keyword pills, cards, end card) must be present in both aspects; motion graphics are the bar legacy set.
7. Licence every third-party asset in `CREDITS.md`; never use unlicensed tracks.

## Tool map (`<S>` = this skill's `scripts/` folder)

| Need | Tool |
|---|---|
| Intake: probe, glitch scan, contact sheets | `editit_intake.py` |
| Gujarati ASR → English + word timestamps | `editit_asr.py --lang gu --task translate` |
| G1 clip QC (luma/clip/sharpness/motion/freezes) | `editit_qc.py clips` |
| CFR-60 all-intra per-beat conforms (16:9 & 9:16) | `editit_conform.py beats` |
| Whole-clip CFR conforms + 48k audio | `editit_conform.py clips` |
| Timeline linter | `editit_lint.py` |
| Beat concatenation | `editit_assemble.py` |
| Original SFX kit | `editit_sfx.py` |
| Mix / duck / master / mux | `editit_mix.py build` / `mux` |
| Master QA gate + Style DNA + report | `editit_qc.py deliver` |
| Cinetic master review | `scripts/review.py film.mp4 --web` |
| Pace / weak-second check | `scripts/tempo.py` |
| Music/FX shortlist, credits, A-B listen | `scripts/sound.py`, `listen.py` |
| Beat grid | `scripts/rhythm.py` |
| Motion/type primitives (plates) | `scripts/fx.py`, `motion.py`, `kinetic.py`, `lettering.py`, `stage.py` |
| Reference motion study | `scripts/study.py` |
| Blender 5.3 headless | `"/c/Program Files/Blender Foundation/Blender 5.3/blender.exe" -b` (MCP socket `127.0.0.1:9876` if GUI open) |

## References

- `references/timeline-schema.md` — timeline JSON schema (beats, captions, graphics, sfx, focus, style_dna)
- `references/tools-editit.md` — every editit tool command + options
- `references/style_dna.schema.json` — Style DNA rule format + Flow A starter profile
- `references/craft/launch.md`, `directing.md`, `effects.md`, `type-and-vfx.md`, `tools.md`, `catalog.json` — Cinetic Studio v3 (MIT, vendored; see `UPSTREAM.md`)
- `references/pipeline.md` — full P0–P8 manual, gates G1–G7, failure modes (tool names mapped to shipped scripts)
- `V2-CHANGES.md` — what changed from absorbed v1 and why
