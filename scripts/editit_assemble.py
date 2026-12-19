"""Assemble per-beat conforms into the picture base (frame-exact, deterministic).

    python editit_assemble.py --timeline work/timeline_long.json --beats work/beats_long \
        --out work/base_long.mp4 [--crf 16] [--copy]

Every beat clip was produced by `editit_conform.py beats` at the timeline's fps/size,
all-intra and frame-quantised, so simple concatenation reproduces the plan exactly.
Default re-encodes once at --crf (clean, single generation from the intermediates);
--copy streams-copies the beat packets (fastest, bigger file, CRF from conform).

Overlays / captions / grades are burned afterwards (Skia plates + ffmpeg filtergraph,
or Blender VSE if layered compositing is needed) -> final encode at CRF 17-19.
"""
from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _editit as E


def main():
    ap = argparse.ArgumentParser(description="edit.it beat assembler")
    ap.add_argument("--timeline", required=True)
    ap.add_argument("--beats", required=True, help="folder with <beat_id>.mp4 from editit_conform beats")
    ap.add_argument("--out", required=True)
    ap.add_argument("--crf", type=int, default=16)
    ap.add_argument("--preset", default="medium")
    ap.add_argument("--copy", action="store_true", help="stream-copy the all-intra beat packets")
    args = ap.parse_args()

    timeline = E.read_json(args.timeline)
    beats_dir = Path(args.beats)
    listing = []
    missing = []
    for b in timeline["beats"]:
        mp4 = beats_dir / f"{b['id']}.mp4"
        if not mp4.exists():
            if b.get("kind") in ("card", "text"):
                continue
            missing.append(b["id"])
            continue
        listing.append(f"file '{mp4.resolve().as_posix()}'")
    if missing:
        E.die(f"missing beat clips: {', '.join(missing)} (run editit_conform.py beats first)")
    if not listing:
        E.die("no beat clips to assemble")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    meta = timeline["meta"]
    fps = int(meta.get("fps", 60))
    with tempfile.TemporaryDirectory(prefix="editit_assemble_") as td:
        lst = Path(td) / "concat.txt"
        lst.write_text("\n".join(listing) + "\n", encoding="utf-8")
        if args.copy:
            cmd = [E.FFMPEG, "-hide_banner", "-v", "error", "-y", "-f", "concat", "-safe", "0",
                   "-i", str(lst), "-c", "copy", "-movflags", "+faststart", str(out)]
        else:
            cmd = [E.FFMPEG, "-hide_banner", "-v", "error", "-y", "-f", "concat", "-safe", "0",
                   "-i", str(lst), "-an", "-r", str(fps), "-fps_mode", "cfr",
                   "-c:v", "libx264", "-preset", args.preset, "-crf", str(args.crf),
                   "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)]
        code, log = E.run(cmd)
        if code != 0:
            E.die(f"assemble failed: {log[-400:]}")

    info = E.probe_clip(out)
    plan_dur = float(timeline["beats"][-1]["end_s"])
    plan_frames = int(round(plan_dur * fps))
    nb = info.get("nb_frames") or 0
    print(f"assembled {out}: {info['width']}x{info['height']} @ {info['fps']:.2f} fps, "
          f"{nb} frames, {info['duration_s']:.3f}s (plan {plan_frames} frames / {plan_dur:.3f}s)")
    if abs(nb - plan_frames) > 1 or abs(info["duration_s"] - plan_dur) > 0.05:
        print("WARN: assembled length differs from the plan — check beat conforms")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
