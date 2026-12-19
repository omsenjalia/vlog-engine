"""Conform sources to CFR 60 all-intra intermediates (VSE-safe) + 48 kHz audio.

Two modes:

  # per-beat conforms driven by a linted timeline (Flow A build: both aspects)
  python editit_conform.py beats --clips footage --timeline work/timeline_long.json --out work/beats_long
  python editit_conform.py beats --clips footage --timeline work/timeline_short.json --out work/beats_short

  # whole-clip conforms (analysis / reference / quick previews)
  python editit_conform.py clips --clips footage --out work/conform --height 1080

Why all-intra: long-GOP sources make VSE seeking land on the wrong frame (frozen cut
heads). Every beat is frame-quantised and encoded with -g 1 -bf 0, so the VSE strip
starts on exactly the frame the plan says. Beat mode also does the 9:16 reframe:
fit="crop" uses focus_x / focus_y (0..1, where the subject is), fit="blurfill"
puts the 16:9 picture on a blurred fill for screen recordings.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _editit as E


def even(x: float) -> int:
    v = int(round(x / 2.0)) * 2
    return max(2, v)


def conform_beats(args):
    timeline = E.read_json(args.timeline)
    meta = timeline["meta"]
    fps = int(meta.get("fps", 60))
    W, H = int(meta["width"]), int(meta["height"])
    clips_dir = Path(args.clips)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    source_audio_dir = Path(args.audio48) if args.audio48 else out_dir.parent / "audio48"

    probe_cache = {}

    def probe(clip_name):
        if clip_name not in probe_cache:
            probe_cache[clip_name] = E.probe_clip(clips_dir / clip_name)
        return probe_cache[clip_name]

    def build_beat(beat):
        bid = beat["id"]
        src = beat.get("source") or {}
        clip_name = src.get("clip")
        out_mp4 = out_dir / f"{bid}.mp4"
        out_wav = out_dir / f"{bid}.wav"
        if not clip_name:
            return bid, "skip", "no source"
        if out_mp4.exists() and out_wav.exists() and not args.force:
            return bid, "cached", str(out_mp4)
        clip_path = clips_dir / clip_name
        if not clip_path.exists():
            return bid, "error", f"missing {clip_path}"
        info = probe(clip_name)
        src_in = float(src["in_s"])
        src_out = float(src["out_s"])
        dur = float(beat["end_s"]) - float(beat["start_s"])
        n_frames = int(round(dur * fps))
        if n_frames <= 0:
            return bid, "error", "zero frames"
        src_dur = src_out - src_in
        if src_dur <= 0.01:
            return bid, "error", "empty source span"

        aspect_target = W / H
        aspect_src = info["width"] / max(info["height"], 1)
        fit = (beat.get("fit") or "crop").lower()
        focus_x = float(beat.get("focus_x", 0.5))
        focus_y = float(beat.get("focus_y", 0.5))
        fps_filter = f"fps={fps}"

        if abs(aspect_target - aspect_src) < 0.02:
            vf = f"scale={W}:{H}:flags=lanczos,{fps_filter},setsar=1,format=yuv420p"
            cmd_v = [
                E.FFMPEG, "-hide_banner", "-v", "error", "-y",
                "-ss", f"{src_in:.4f}", "-t", f"{src_dur + 0.25:.4f}", "-i", str(clip_path),
                "-vf", vf, "-frames:v", str(n_frames),
                "-r", str(fps), "-fps_mode", "cfr", "-an",
                "-c:v", "libx264", "-preset", args.preset, "-crf", str(args.crf),
                "-g", "1", "-keyint_min", "1", "-bf", "0", "-pix_fmt", "yuv420p",
                str(out_mp4),
            ]
        elif fit == "blurfill":
            # foreground fitted to width, centered over a blurred cover copy
            fg = f"[0:v]scale={W}:-2:flags=lanczos[fg]"
            bg = (f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase:flags=bicubic,"
                  f"crop={W}:{H},gblur=sigma=28,eq=brightness=-0.12[bg]")
            fc = (f"{bg};{fg};[bg][fg]overlay=(W-w)/2:(H-h)/2,{fps_filter},setsar=1,format=yuv420p[v]")
            cmd_v = [
                E.FFMPEG, "-hide_banner", "-v", "error", "-y",
                "-ss", f"{src_in:.4f}", "-t", f"{src_dur + 0.25:.4f}", "-i", str(clip_path),
                "-filter_complex", fc, "-map", "[v]", "-frames:v", str(n_frames),
                "-r", str(fps), "-fps_mode", "cfr", "-an",
                "-c:v", "libx264", "-preset", args.preset, "-crf", str(args.crf),
                "-g", "1", "-keyint_min", "1", "-bf", "0", "-pix_fmt", "yuv420p",
                str(out_mp4),
            ]
        else:
            # crop: scale to cover the target, then crop around the focus point
            sf = max(W / info["width"], H / info["height"])
            sw, sh = even(info["width"] * sf), even(info["height"] * sf)
            cx = int(round(focus_x * (sw - W)))
            cy = int(round(focus_y * (sh - H)))
            cx = min(max(cx, 0), sw - W)
            cy = min(max(cy, 0), sh - H)
            vf = (f"scale={sw}:{sh}:flags=lanczos,crop={W}:{H}:{cx}:{cy},"
                  f"{fps_filter},setsar=1,format=yuv420p")
            cmd_v = [
                E.FFMPEG, "-hide_banner", "-v", "error", "-y",
                "-ss", f"{src_in:.4f}", "-t", f"{src_dur + 0.25:.4f}", "-i", str(clip_path),
                "-vf", vf, "-frames:v", str(n_frames),
                "-r", str(fps), "-fps_mode", "cfr", "-an",
                "-c:v", "libx264", "-preset", args.preset, "-crf", str(args.crf),
                "-g", "1", "-keyint_min", "1", "-bf", "0", "-pix_fmt", "yuv420p",
                str(out_mp4),
            ]
        code, log = E.run(cmd_v)
        if code != 0 or not out_mp4.exists():
            return bid, "error", f"encode failed: {log[-240:]}"

        # per-beat audio: 48 kHz stereo wav from the same source span
        if src.get("audio", True) and info.get("has_audio", False):
            code, log = E.run([
                E.FFMPEG, "-hide_banner", "-v", "error", "-y",
                "-ss", f"{src_in:.4f}", "-t", f"{dur:.4f}", "-i", str(clip_path),
                "-vn", "-ac", "2", "-ar", "48000", "-c:a", "pcm_s16le", str(out_wav),
            ])
            if code != 0:
                return bid, "error", f"audio extract failed: {log[-200:]}"
        else:
            # explicit silence of exact beat length so mix stays in lockstep
            code, log = E.run([
                E.FFMPEG, "-hide_banner", "-v", "error", "-y",
                "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
                "-t", f"{dur:.4f}", "-c:a", "pcm_s16le", str(out_wav),
            ])
        return bid, "ok", str(out_mp4)

    beats = timeline.get("beats", [])
    results = {"ok": 0, "cached": 0, "skip": 0, "error": 0, "details": {}}
    t0 = time.time()
    with cf.ThreadPoolExecutor(max_workers=max(1, args.jobs)) as ex:
        futs = [ex.submit(build_beat, b) for b in beats]
        for fut in cf.as_completed(futs):
            try:
                bid, status, msg = fut.result()
            except Exception as exc:  # noqa: BLE001
                bid, status, msg = "?", "error", str(exc)
            results[status] = results.get(status, 0) + 1
            results["details"][bid] = {"status": status, "msg": msg}
            if status == "error":
                print(f"ERROR {bid}: {msg}", flush=True)
            else:
                print(f"{status:6} {bid}", flush=True)
    results["elapsed_s"] = round(time.time() - t0, 1)
    results["fps"] = fps
    results["size"] = [W, H]
    E.write_json(out_dir / "conform.json", results)
    print(f"\nbeats: ok={results.get('ok', 0)} cached={results.get('cached', 0)} "
          f"skip={results.get('skip', 0)} error={results.get('error', 0)} in {results['elapsed_s']}s")
    if results.get("error"):
        raise SystemExit(1)


def conform_clips(args):
    clips = E.list_clips(args.clips)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    audio_dir = out_dir / "audio48"
    audio_dir.mkdir(exist_ok=True)
    fps = args.fps
    summary = {"clips": [], "elapsed_s": 0.0}

    def build(clip):
        info = E.probe_clip(clip)
        h = args.height
        w = even(h * info["width"] / max(info["height"], 1))
        out_mp4 = out_dir / f"{clip.stem}.mp4"
        out_wav = audio_dir / f"{clip.stem}.wav"
        if not args.force and out_mp4.exists():
            return clip.name, "cached", info
        if not args.force or not out_wav.exists():
            E.run([
                E.FFMPEG, "-hide_banner", "-v", "error", "-y", "-i", str(clip),
                "-vn", "-ac", "2", "-ar", "48000", "-c:a", "pcm_s16le", str(out_wav),
            ])
        vf = f"scale={w}:{h}:flags=lanczos,fps={fps},setsar=1,format=yuv420p"
        code, log = E.run([
            E.FFMPEG, "-hide_banner", "-v", "error", "-y", "-i", str(clip),
            "-vf", vf, "-r", str(fps), "-fps_mode", "cfr", "-an",
            "-c:v", "libx264", "-preset", args.preset, "-crf", str(args.crf),
            "-g", "1", "-keyint_min", "1", "-bf", "0", "-pix_fmt", "yuv420p",
            str(out_mp4),
        ])
        if code != 0:
            return clip.name, "error", log[-240:]
        return clip.name, "ok", info

    t0 = time.time()
    with cf.ThreadPoolExecutor(max_workers=max(1, args.jobs)) as ex:
        for name, status, payload in ex.map(build, clips):
            print(f"{status:6} {name}", flush=True)
            entry = {"clip": name, "status": status}
            if status == "ok":
                entry["source"] = {k: payload[k] for k in ("width", "height", "fps", "duration_s")}
            summary["clips"].append(entry)
    summary["elapsed_s"] = round(time.time() - t0, 1)
    E.write_json(out_dir / "conform.json", summary)
    print(f"clips conformed -> {out_dir} in {summary['elapsed_s']}s")


def main():
    ap = argparse.ArgumentParser(description="edit.it conform: CFR-60 all-intra clips or per-beat clips")
    sub = ap.add_subparsers(dest="mode", required=True)

    for name in ("beats", "clips"):
        p = sub.add_parser(name)
        p.add_argument("--clips", required=True, help="source footage folder")
        p.add_argument("--out", required=True, help="output folder for conforms")
        p.add_argument("--force", action="store_true")
        p.add_argument("--jobs", type=int, default=4)
        p.add_argument("--crf", type=int, default=20)
        p.add_argument("--preset", default="veryfast")
        if name == "beats":
            p.add_argument("--timeline", required=True, help="linted timeline JSON")
            p.add_argument("--audio48", default=None, help="(unused: beat wavs land beside the mp4s)")
        else:
            p.add_argument("--fps", type=int, default=60)
            p.add_argument("--height", type=int, default=1080)

    args = ap.parse_args()
    if args.mode == "beats":
        conform_beats(args)
    else:
        conform_clips(args)


if __name__ == "__main__":
    main()
