# editit tool reference

`<S>` = this skill's `scripts/` directory (quote it: it contains no spaces in testing,
but absolute paths keep it safe). Python 3.10+, ffmpeg/ffprobe, numpy/scipy/soundfile/opencv;
faster-whisper + soundfile for ASR. All commands run from the project folder.

## editit_intake.py — P1 probe, glitch scan, contact sheets
```
python <S>/editit_intake.py --clips footage --work work --sheet-every 4
```
Writes `work/intake.json`, `work/intake.md`, `work/sheets/<clip>.jpg`. Flags VFR,
no-audio, frozen spans (`freezedetect`), black spans, long silences. One decode pass
per clip for the scan + one for the sheet. Review the sheets with `look_at_image`.

## editit_asr.py — P1 transcript (word timestamps, cached)
```
python <S>/editit_asr.py --clips footage --out work/asr --lang gu --task translate --model medium
python <S>/editit_asr.py ... --only 1.mp4 2.mp4 --force      # re-run specific clips
```
`--lang gu --task translate` = Gujarati speech → English text with word times.
Writes `work/asr/<clip>.json` (`segments[].words = [[word, start_s, end_s], ...]`).
Cached: existing files are skipped unless `--force`. `--model small` when medium stalls.

## editit_qc.py — G1 clip QC + master delivery gate
```
python <S>/editit_qc.py clips --clips footage --intake work/intake.json --out work/g1_qc.json
python <S>/editit_qc.py deliver --video output/long.mp4 --timeline work/timeline_long.json \
    --out output/QA_long.md --json work/qa_long.json
```
`clips`: usable / at_risk / unusable per source with luma, clipped %, sharpness,
motion, freeze/black fractions.
`deliver`: probes the decoded MP4 and gates resolution, fps CFR, codec, colour tags,
full decode, audio stream, a/v length delta, loudness, true peak, black windows,
freeze spans, dead air, opening/closing luma, cut alignment vs planned boundaries
(±80 ms), caption coverage, optional loudness arc (`acts`), optional Style DNA.
Writes the markdown report + JSON metrics; exit 1 on FAIL. `--skip-cuts` to skip
the frame-diff cut check (slow on long videos).

## editit_lint.py — P3 timeline linter (blocks build)
```
python <S>/editit_lint.py --timeline work/timeline_long.json --clips footage --intake work/intake.json --fps-expected 60 --out work/lint_long.json
```
Checks schema, frame quantization, continuity, source spans against intake,
caption geometry/word limits per aspect, graphics/sfx, Style DNA structure.
Exit 1 on errors.

## editit_conform.py — CFR-60 all-intra conforms
```
# per-beat clips driven by a linted timeline (both aspects) -> <out>/<id>.mp4 + <id>.wav
python <S>/editit_conform.py beats --clips footage --timeline work/timeline_long.json --out work/beats_long --jobs 4
# whole-clip conforms + audio48 (analysis/preview use)
python <S>/editit_conform.py clips --clips footage --out work/conform --height 1080
```
Options: `--crf 20` (default), `--preset veryfast`, `--force`, `--jobs`.
`beats` applies `focus_x`/`focus_y`, `fit: crop|blurfill` for 9:16 and writes WAVs
(48 kHz stereo, exact beat length; silent WAV when `source.audio` is false).

## editit_assemble.py — concatenate beat clips
```
python <S>/editit_assemble.py --timeline work/timeline_long.json --beats work/beats_long --out work/base_long.mp4 [--crf 16] [--copy]
```
Frame-exact concat (verifies frames == plan). Default re-encodes once at `--crf`;
`--copy` stream-copies the all-intra packets.

## editit_sfx.py — original SFX kit (no licence)
```
python <S>/editit_sfx.py --out work/sfx
```
Writes whoosh, pop, impact, riser, chime, click, swipe (48 kHz stereo WAV). Override
any role with a cleared recording of the same filename.

## editit_mix.py — mix, master, mux
```
python <S>/editit_mix.py build --timeline work/timeline_long.json --beats work/beats_long \
    --music work/music.wav --sfx-dir work/sfx --out work/audio_long.wav --report work/audio_long.json
python <S>/editit_mix.py mux --video work/pic_long.mp4 --audio work/audio_long.wav --out output/long.mp4
```
`build`: per-beat speech RMS normalise (`--speech-rms-target -20`), 75 Hz HPF, music bed
looped with crossfade (RMS `--music-gain-db -8` relative to speech), duck `--duck-db -14`
(25 ms attack / 400 ms release, loudness-triggered), SFX placed at `at_s`, gain +
look-ahead limiter master loop to `--target-lufs -14` and `--tp -1.0 dBTP` (ceiling
`--tp`), measured with ebur128 and printed; exits 1 if the master misses.
`mux`: video stream copy + AAC 320k 48 kHz stereo, audio padded to picture length,
`+faststart`; reports a/v delta and post-mux loudness.

## Cinetic tools (vendored, unchanged — full reference in references/craft/tools.md)
```
python <S>/review.py output/long.mp4 --web            # master review (cadence/audio/script/colour)
python <S>/review.py --plan edit.json --seconds 30 --fps 60
python <S>/tempo.py draft.mp4 --out work/pace.json     # weak-second scan
python <S>/study.py reference.mp4 ...                  # reference motion study
python <S>/rhythm.py music.wav --bpm 100 --out work/score
python <S>/sound.py suggest music --prefer "golden hour lofi" --shortlist 4
python <S>/listen.py ...                               # equal-loudness A/B
```
Python modules for plates/type: `fx.py`, `motion.py`, `kinetic.py`, `lettering.py`, `stage.py`.
