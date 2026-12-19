"""P1 intake: probe every clip, scan for source glitches, write contact sheets.

    python editit_intake.py --clips footage --work work --sheet-every 4

Outputs:
    <work>/intake.json      machine-readable manifest (durations, fps, audio, warnings)
    <work>/intake.md        human summary table
    <work>/sheets/<clip>.jpg  contact sheets for look_at_image review (1 tile every <sheet-every> s)

Why: sources in real vlogs are mixed resolution / fps / VFR and often contain
frozen frames or black dips (clip-1 freezes, clip-6 dark dip...). Finding them once,
here, lets the plan cut around them instead of shipping them.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _editit as E


def scan_glitches(path):
    """silencedetect + freezedetect + blackdetect in one decode pass."""
    out = {"silences": [], "freezes": [], "blacks": [], "longest_silence_s": 0.0}
    probe = E.probe_clip(path)
    cmd = [
        E.FFMPEG, "-hide_banner", "-nostats", "-i", str(path),
        "-vf", "freezedetect=n=-60dB:d=0.5,blackdetect=d=0.1:pic_th=0.98:pix_th=0.10",
    ]
    if probe["has_audio"]:
        cmd += ["-af", "silencedetect=noise=-35dB:d=0.35"]
    cmd += ["-f", "null", "-"]
    code, log = E.run(cmd)
    out["silences"] = E.parse_silences(log)
    if out["silences"]:
        out["longest_silence_s"] = max(
            round((s["end_s"] or 0) - s["start_s"], 3) for s in out["silences"]
        )
    out["freezes"] = E.parse_freezedetect(log)
    out["blacks"] = E.parse_blackdetect(log)
    return out


def make_sheet(path, out_jpg, every_s, cols=5, rows=4, tile_w=320, duration=0.0):
    fps = 1.0 / max(every_s, 0.5)
    n = cols * rows
    vf = (
        f"fps=1/{every_s},scale={tile_w}:-2:flags=bicubic,"
        f"drawtext=text='%{{pts\\:hms}}':x=6:y=6:fontsize=14:fontcolor=white:box=1:boxcolor=black@0.6,"
        f"tile={cols}x{rows}:padding=4:margin=4"
    )
    code, log = E.run([
        E.FFMPEG, "-hide_banner", "-v", "error", "-y", "-i", str(path),
        "-vf", vf, "-frames:v", "1", str(out_jpg),
    ])
    if code != 0 or not Path(out_jpg).exists():
        # drawtext can fail if libfreetype missing: retry without it
        vf2 = f"fps=1/{every_s},scale={tile_w}:-2:flags=bicubic,tile={cols}x{rows}:padding=4:margin=4"
        code, log = E.run([
            E.FFMPEG, "-hide_banner", "-v", "error", "-y", "-i", str(path),
            "-vf", vf2, "-frames:v", "1", str(out_jpg),
        ])
    return code == 0 and Path(out_jpg).exists()


def main():
    ap = argparse.ArgumentParser(description="edit.it P1 intake: probe clips, scan glitches, make contact sheets")
    ap.add_argument("--clips", required=True, help="folder of source clips")
    ap.add_argument("--work", default="work", help="work directory (default work)")
    ap.add_argument("--sheet-every", type=float, default=4.0, help="seconds between contact-sheet tiles")
    ap.add_argument("--no-sheets", action="store_true")
    ap.add_argument("--no-scan", action="store_true", help="skip silence/freeze/black scan")
    args = ap.parse_args()

    clips = E.list_clips(args.clips)
    if not clips:
        E.die(f"no video files in {args.clips}")
    work = Path(args.work)
    sheets = work / "sheets"
    sheets.mkdir(parents=True, exist_ok=True)

    manifest = {"clips": [], "total_duration_s": 0.0, "warnings": []}
    for clip in clips:
        info = E.probe_clip(clip)
        if not args.no_scan:
            gl = scan_glitches(clip)
            info["silences"] = gl["silences"]
            info["freezes"] = gl["freezes"]
            info["blacks"] = gl["blacks"]
            info["longest_silence_s"] = gl["longest_silence_s"]
        if info["vfr"]:
            manifest["warnings"].append(
                f"{clip.name}: VFR (r_frame_rate={info['r_frame_rate']:.2f}, avg={info['avg_frame_rate']:.2f}) — conform to CFR before VSE"
            )
        if not info["has_audio"]:
            manifest["warnings"].append(f"{clip.name}: no audio stream")
        if info.get("freezes"):
            fz = ", ".join(f"{z['start_s']:.2f}-{(z['end_s'] or 0):.2f}s" for z in info["freezes"][:6])
            manifest["warnings"].append(f"{clip.name}: frozen spans {fz}")
        if info.get("blacks"):
            bk = ", ".join(f"{z['start_s']:.2f}-{z['end_s']:.2f}s" for z in info["blacks"][:6])
            manifest["warnings"].append(f"{clip.name}: black spans {bk}")
        sheet_rel = None
        if not args.no_sheets:
            sj = sheets / f"{clip.stem}.jpg"
            if make_sheet(clip, sj, args.sheet_every, duration=info["duration_s"]):
                sheet_rel = str(sj.relative_to(work))
        info["sheet"] = sheet_rel
        manifest["clips"].append(info)
        manifest["total_duration_s"] = round(manifest["total_duration_s"] + info["duration_s"], 2)
        print(
            f"{clip.name}: {info['width']}x{info['height']} {info['fps']:.2f}fps "
            f"({info['video_codec']}) {info['duration_s']:.1f}s audio={'yes' if info['has_audio'] else 'NO'} "
            f"freezes={len(info.get('freezes', []))} blacks={len(info.get('blacks', []))}"
        )

    E.write_json(work / "intake.json", manifest)

    lines = [
        "# Intake summary", "",
        f"Total: {len(manifest['clips'])} clips, {manifest['total_duration_s']:.1f} s", "",
        "| clip | res | fps | VFR | dur s | audio | freezes | blacks | sheet |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for c in manifest["clips"]:
        lines.append(
            f"| {c['file']} | {c['width']}x{c['height']} | {c['fps']:.2f} | {'yes' if c['vfr'] else 'no'} "
            f"| {c['duration_s']:.1f} | {'yes' if c['has_audio'] else 'NO'} "
            f"| {len(c.get('freezes', []))} | {len(c.get('blacks', []))} | {c.get('sheet') or ''} |"
        )
    if manifest["warnings"]:
        lines += ["", "## Warnings", ""] + [f"- {w}" for w in manifest["warnings"]]
    (work / "intake.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"\nwrote {work / 'intake.json'} and {work / 'intake.md'}")
    for w in manifest["warnings"]:
        print("WARN:", w)


if __name__ == "__main__":
    main()
