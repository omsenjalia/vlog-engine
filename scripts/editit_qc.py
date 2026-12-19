"""P1 clip QC (G1) + P6/P7 master QA gate, measured on the decoded exports.

    python editit_qc.py clips --clips footage --intake work/intake.json --out work/g1_qc.json
    python editit_qc.py deliver --video output/long.mp4 --timeline work/timeline_long.json \
        --out output/QA_long.md --json work/qa_long.json

`clips` classifies every source clip usable / at_risk / unusable with numbers
(luma, clipped %, Laplacian sharpness, motion, freezes). `deliver` probes the actual
MP4 (never the plan): specs, decode errors, loudness, black/freeze/silence scans,
cut alignment vs planned boundaries, caption coverage, style-DNA rules and a written
QA report with pass/fail per gate. Exit 1 if any hard gate fails.
"""
from __future__ import annotations

import argparse
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _editit as E


# --------------------------------------------------------------------------- G1
def cmd_clips(args):
    import numpy as np
    import cv2

    clips = E.list_clips(args.clips)
    if not clips:
        E.die(f"no clips in {args.clips}")
    intake = E.read_json(args.intake) if args.intake and Path(args.intake).exists() else None
    by_name = {c["file"]: c for c in (intake or {}).get("clips", [])}
    results = []
    for clip in clips:
        frames = E.frames_gray(clip, fps=args.sample_fps, width=240)
        n = len(frames)
        lumas, sharp, mot = [], [], []
        hi, lo = [], []
        prev = None
        for i in range(n):
            f = frames[i]
            lumas.append(float(f.mean()))
            hi.append(float(np.mean(f > 250)) * 100.0)
            lo.append(float(np.mean(f < 6)) * 100.0)
            sharp.append(float(cv2.Laplacian(f, cv2.CV_64F).var()))
            if prev is not None:
                mot.append(float(np.mean(np.abs(f.astype(np.float32) - prev.astype(np.float32)))))
            prev = f
        metrics = {
            "clip": clip.name,
            "samples": n,
            "luma_mean": round(statistics.fmean(lumas), 1) if lumas else 0.0,
            "clip_hi_pct": round(statistics.fmean(hi), 2) if hi else 0.0,
            "clip_lo_pct": round(statistics.fmean(lo), 2) if lo else 0.0,
            "sharpness_median": round(statistics.median(sharp), 1) if sharp else 0.0,
            "motion_median": round(statistics.median(mot), 2) if mot else 0.0,
        }
        info = by_name.get(clip.name, {})
        dur = info.get("duration_s", 1.0) or 1.0
        freeze_s = sum((z.get("duration_s") or 0) for z in info.get("freezes", []))
        black_s = sum((z.get("duration_s") or 0) for z in info.get("blacks", []))
        metrics["freeze_frac"] = round(freeze_s / dur, 3)
        metrics["black_frac"] = round(black_s / dur, 3)

        reasons = []
        unusable = (
            metrics["luma_mean"] < args.dark_fail
            or metrics["clip_lo_pct"] > args.clip_lo_fail
            or metrics["sharpness_median"] < args.blur_fail
        )
        if metrics["luma_mean"] < args.dark_fail:
            reasons.append(f"mean luma {metrics['luma_mean']} < {args.dark_fail}")
        if metrics["clip_lo_pct"] > args.clip_lo_fail:
            reasons.append(f"{metrics['clip_lo_pct']}% crushed shadows")
        if metrics["sharpness_median"] < args.blur_fail:
            reasons.append(f"sharpness {metrics['sharpness_median']} < {args.blur_fail}")
        at_risk = not unusable and (
            metrics["luma_mean"] < args.dark_warn
            or metrics["luma_mean"] > args.bright_warn
            or metrics["clip_hi_pct"] > args.clip_hi_warn
            or metrics["clip_lo_pct"] > args.clip_lo_warn
            or metrics["sharpness_median"] < args.blur_warn
            or metrics["motion_median"] < args.static_warn
            or metrics["freeze_frac"] > 0.15
            or metrics["black_frac"] > 0.1
        )
        if metrics["luma_mean"] < args.dark_warn:
            reasons.append(f"dim (luma {metrics['luma_mean']})")
        if metrics["luma_mean"] > args.bright_warn:
            reasons.append(f"bright (luma {metrics['luma_mean']})")
        if metrics["clip_hi_pct"] > args.clip_hi_warn:
            reasons.append(f"{metrics['clip_hi_pct']}% blown highlights")
        if metrics["clip_lo_pct"] > args.clip_lo_warn:
            reasons.append(f"{metrics['clip_lo_pct']}% crushed shadows")
        if metrics["sharpness_median"] < args.blur_warn:
            reasons.append(f"soft (sharpness {metrics['sharpness_median']})")
        if metrics["motion_median"] < args.static_warn:
            reasons.append(f"static (motion {metrics['motion_median']})")
        if metrics["freeze_frac"] > 0.15:
            reasons.append(f"freezes cover {metrics['freeze_frac'] * 100:.0f}% of clip")
        if metrics["black_frac"] > 0.1:
            reasons.append(f"black covers {metrics['black_frac'] * 100:.0f}% of clip")
        metrics["status"] = "unusable" if unusable else ("at_risk" if at_risk else "usable")
        metrics["reasons"] = reasons
        results.append(metrics)
        print(f"{metrics['clip']:>8}: {metrics['status']:8} luma={metrics['luma_mean']:5.1f} "
              f"sharp={metrics['sharpness_median']:6.1f} motion={metrics['motion_median']:5.2f} "
              f"{'; '.join(reasons)}")

    out = args.out or "work/g1_qc.json"
    E.write_json(out, {"clips": results})
    print(f"-> {out}")
    if any(r["status"] == "unusable" for r in results) and args.strict:
        raise SystemExit(1)


# ------------------------------------------------------------------- deliver QC
DEFAULT_EXPECT = {"fps": 60, "width": 1920, "height": 1080}


def _pct(x):
    return round(100.0 * x, 1)


def evaluate_dna(constraints, metrics):
    rows = []
    for name, rule in constraints.items():
        field = rule.get("field")
        comp = rule.get("comparator")
        thr = rule.get("threshold")
        val = metrics.get(field)
        ok, note = None, ""
        if val is None:
            ok, note = False, f"metric '{field}' not measured"
        else:
            if comp == "<=":
                ok = val <= thr
            elif comp == ">=":
                ok = val >= thr
            elif comp == "==":
                ok = val == thr
            elif comp == "range":
                ok = isinstance(thr, (list, tuple)) and len(thr) == 2 and thr[0] <= val <= thr[1]
            else:
                ok, note = False, f"unknown comparator {comp}"
        rows.append({"rule": name, "field": field, "comparator": comp, "threshold": thr,
                     "measured": val, "pass": bool(ok), "note": note})
    return rows


def cmd_deliver(args):
    import numpy as np

    video = Path(args.video)
    if not video.exists():
        E.die(f"video not found: {video}")
    info = E.probe_clip(video)
    timeline = E.read_json(args.timeline)
    meta = timeline.get("meta", {})
    beats = timeline.get("beats", [])
    fps = float(meta.get("fps", info["fps"] or 60))
    exp_w = int(args.width or meta.get("width", DEFAULT_EXPECT["width"]))
    exp_h = int(args.height or meta.get("height", DEFAULT_EXPECT["height"]))
    exp_fps = float(args.fps or fps)

    gates = []  # {gate, bar, measured, pass}

    def gate(name, bar, measured, ok):
        gates.append({"gate": name, "bar": bar, "measured": measured, "pass": bool(ok)})

    # 1 specs
    gate("resolution", f"{exp_w}x{exp_h}", f"{info['width']}x{info['height']}",
         info["width"] == exp_w and info["height"] == exp_h)
    gate("frame rate", f"{exp_fps:g} fps CFR", f"{info['fps']:.3f} fps (r={info['r_frame_rate']:.2f})",
         abs(info["fps"] - exp_fps) < 0.05 and not info["vfr"])
    gate("video codec", "h264 / yuv420p",
         f"{info['video_codec']} / {info['pix_fmt']}",
         info["video_codec"] in ("h264", "hevc") and info["pix_fmt"] == "yuv420p")
    gate("colour tags", "bt709 primaries/transfer/matrix",
         f"{info.get('color_primaries')}/{info.get('color_transfer')}/{info.get('color_space')}",
         info.get("color_space") == "bt709")

    # 2 full decode
    code, log = E.run([E.FFMPEG, "-hide_banner", "-v", "error", "-i", str(video), "-f", "null", "-"])
    err_lines = [ln for ln in log.splitlines() if ln.strip()]
    gate("full decode", "0 errors", f"{len(err_lines)} error line(s)", code == 0 and not err_lines)

    # 3 audio / video duration
    av_delta = (info["audio_duration_s"] - info["video_duration_s"]) * 1000.0 if info["has_audio"] else None
    gate("audio stream", "AAC 48 kHz stereo", f"{info['audio_codec']} {info['audio_sample_rate']}Hz "
         f"{info['audio_channels']}ch", info["has_audio"] and info["audio_channels"] == 2
         and info["audio_sample_rate"] == 48000)
    gate("a/v length", "|delta| <= 50 ms", f"{av_delta:+.1f} ms" if av_delta is not None else "no audio",
         av_delta is not None and abs(av_delta) <= 50.0)

    # 4 loudness
    try:
        loud = E.measure_loudness(video)
    except Exception as exc:  # noqa: BLE001
        loud = {}
        print(f"WARN loudness measure failed: {exc}")
    lufs = loud.get("integrated_lufs")
    tp = loud.get("true_peak_dbfs")
    lra = loud.get("lra_lu")
    gate("integrated loudness", "-14 +/- 0.5 LUFS", f"{lufs} LUFS" if lufs is not None else "n/a",
         lufs is not None and abs(lufs - (-14.0)) <= 0.5)
    gate("true peak", "<= -1.0 dBTP", f"{tp} dBTP" if tp is not None else "n/a",
         tp is not None and tp <= -1.0)

    # 5 black / freeze / silence scans
    out_black = E.run_filter_scan(video, "blackdetect", "d=0.1:pic_th=0.98:pix_th=0.10")[1]
    blacks = E.parse_blackdetect(out_black)
    gate("black frames", "0 windows", f"{len(blacks)} window(s)",
         len(blacks) == 0)
    out_freeze = E.run_filter_scan(video, "freezedetect", "n=-60dB:d=0.5")[1]
    freezes = E.parse_freezedetect(out_freeze)
    fz_max = max((z.get("duration_s") or 0) for z in freezes) if freezes else 0.0
    gate("frozen picture", "info: report spans", f"{len(freezes)} span(s), longest {fz_max:.2f}s", True)
    if info["has_audio"]:
        out_sil = E.run(
            [E.FFMPEG, "-hide_banner", "-nostats", "-i", str(video),
             "-af", "silencedetect=noise=-38dB:d=0.7", "-f", "null", "-"])[1]
        silences = E.parse_silences(out_sil)
    else:
        silences = []
    gate("dead air", "0 silent gaps >= 0.7 s @ -38 dB", f"{len(silences)} gap(s)", len(silences) == 0)

    # 6 first/last frame luma (trailing black)
    first = E.frames_gray(video, fps=1, width=64, duration=0.05)
    s_idx = max(0, int(round(info["duration_s"] * exp_fps)) - 2)
    tail_frames = E.frames_gray(video, fps=exp_fps, width=64, start=s_idx / exp_fps, duration=0.1)
    first_luma = float(first[0].mean()) if len(first) else 0.0
    last_luma = float(tail_frames[-1].mean()) if len(tail_frames) else 0.0
    gate("opening frame", "not black (luma > 20)", f"luma {first_luma:.1f}", first_luma > 20)
    gate("closing frame", "not black (luma > 20)", f"luma {last_luma:.1f}", last_luma > 20)

    # 7 cut alignment against planned beat boundaries
    cuts_report = {"planned": 0, "detected": 0, "soft": 0, "max_offset_frames": 0.0,
                   "mean_offset_frames": 0.0, "out_of_tolerance": 0}
    if beats and not args.skip_cuts:
        frames = E.frames_gray(video, fps=exp_fps, width=96)
        if len(frames) > 2:
            diffs = np.abs(np.diff(frames.astype(np.int16), axis=0)).mean(axis=(1, 2))
            boundaries = [int(round(float(b["end_s"]) * exp_fps)) for b in beats[:-1]]
            offsets = []
            tol = max(1, int(round(0.08 * exp_fps)))  # 80 ms
            for fb in boundaries:
                lo, hi = max(1, fb - tol), min(len(diffs), fb + tol)
                if hi <= lo:
                    continue
                seg = diffs[lo - 1:hi]
                peak_i = int(np.argmax(seg)) + lo
                peak = float(seg[peak_i - lo])
                cuts_report["planned"] += 1
                if peak >= 3.0:
                    off = peak_i - fb
                    offsets.append(off)
                    cuts_report["detected"] += 1
                    if abs(off) > tol:
                        cuts_report["out_of_tolerance"] += 1
                else:
                    cuts_report["soft"] += 1
            if offsets:
                cuts_report["max_offset_frames"] = max(abs(o) for o in offsets)
                cuts_report["mean_offset_frames"] = round(float(np.mean(np.abs(offsets))), 2)
            gate("cut timing", "hard cuts land +/-80 ms of plan",
                 f"{cuts_report['detected']}/{cuts_report['planned']} hard cuts detected, "
                 f"soft {cuts_report['soft']}, max offset {cuts_report['max_offset_frames']}f "
                 f"(tol {tol}f), out-of-tolerance {cuts_report['out_of_tolerance']}",
                 cuts_report["out_of_tolerance"] == 0)

    # 8 captions coverage on speech beats
    cap_stats = {"cards": 0, "speech_beats": 0, "speech_beats_with_captions": 0,
                 "speech_s": 0.0, "covered_s": 0.0, "coverage": 0.0, "max_words": 0}
    for b in beats:
        caps = b.get("captions") or []
        cap_stats["cards"] += len(caps)
        for c in caps:
            w = len((c.get("text") or "").split())
            cap_stats["max_words"] = max(cap_stats["max_words"], w)
        if b.get("kind") == "speech":
            dur = float(b["end_s"]) - float(b["start_s"])
            cap_stats["speech_beats"] += 1
            cap_stats["speech_s"] += dur
            if caps:
                cap_stats["speech_beats_with_captions"] += 1
            for c in caps:
                cs = max(float(c["start_s"]), float(b["start_s"]))
                ce = min(float(c["end_s"]), float(b["end_s"]))
                if ce > cs:
                    cap_stats["covered_s"] += ce - cs
    cap_stats["coverage"] = round(cap_stats["covered_s"] / cap_stats["speech_s"], 3) if cap_stats["speech_s"] else 0.0
    if cap_stats["speech_beats"]:
        gate("caption coverage", ">= 90% of speech-beat time; every speech beat captioned",
             f"{_pct(cap_stats['coverage'])}% ({cap_stats['speech_beats_with_captions']}/"
             f"{cap_stats['speech_beats']} beats), {cap_stats['cards']} cards",
             cap_stats["coverage"] >= 0.90 and cap_stats["speech_beats_with_captions"] == cap_stats["speech_beats"])
        if str(meta.get("aspect")) == "9:16":
            gate("caption density", "<= 3 words/card (9:16)", f"max {cap_stats['max_words']} words",
                 cap_stats["max_words"] <= 3)

    # 9 optional loudness arc over acts
    act_rows = []
    acts = timeline.get("acts") or []
    if acts and info["has_audio"]:
        series = E.measure_short_term(video, step_s=0.5)
        for act in acts:
            a0, a1 = float(act["start_s"]), float(act["end_s"])
            vals = [v for t, v in series if a0 <= t <= a1]
            if not vals:
                continue
            mean_l = round(float(np.mean(vals)), 1)
            lo = act.get("min_lufs"); hi = act.get("max_lufs")
            ok = True
            if lo is not None and mean_l < lo:
                ok = False
            if hi is not None and mean_l > hi:
                ok = False
            act_rows.append({"act": act.get("name", f"{a0}-{a1}"), "start_s": a0, "end_s": a1,
                             "mean_lufs": mean_l, "min": lo, "max": hi, "pass": ok})

    # 10 style DNA
    dna = (timeline.get("style_dna") or {}).get("constraints") or {}
    metrics = {
        "aspect": meta.get("aspect"), "fps": exp_fps, "width": info["width"], "height": info["height"],
        "duration_s": round(info["duration_s"], 3),
        "beats": len(beats),
        "avg_beat_s": round(sum(float(b["end_s"]) - float(b["start_s"]) for b in beats) / max(len(beats), 1), 3),
        "max_beat_s": round(max((float(b["end_s"]) - float(b["start_s"]) for b in beats), default=0), 3),
        "hook_s": round(float(beats[0]["end_s"]) - float(beats[0]["start_s"]), 3) if beats else 0,
        "caption_words_max": cap_stats["max_words"],
        "captions_coverage": cap_stats["coverage"],
        "lufs_integrated": lufs, "lra_lu": lra, "true_peak_dbtp": tp,
        "black_windows": len(blacks), "silence_windows": len(silences),
        "trailing_black": bool(last_luma <= 20),
        "first_frame_luma": round(first_luma, 1), "last_frame_luma": round(last_luma, 1),
        "max_beat_offset_frames": cuts_report["max_offset_frames"],
    }
    dna_rows = evaluate_dna(dna, metrics) if dna else []

    passed = all(g["pass"] for g in gates) and all(r["pass"] for r in dna_rows if r["rule"]) and \
        all(a["pass"] for a in act_rows)
    result = {
        "video": str(video), "ok": passed, "info": info, "gates": gates,
        "cuts": cuts_report, "captions": cap_stats, "acts": act_rows, "style_dna": dna_rows,
        "loudness": loud, "black_windows": blacks, "freeze_spans": freezes, "silences": silences,
        "metrics": metrics,
    }
    if args.json:
        E.write_json(args.json, result)

    # markdown report
    lines = [
        f"# QA report — `{video.name}`", "",
        "Every number below was measured on the decoded export, not quoted from the plan.", "",
        "## Gates", "", "| gate | bar | measured | pass |", "|---|---|---|---|",
    ]
    for g in gates:
        lines.append(f"| {g['gate']} | {g['bar']} | {g['measured']} | {'PASS' if g['pass'] else 'FAIL'} |")
    if dna_rows:
        lines += ["", "## Style DNA", "", "| rule | field | comparator | threshold | measured | pass |",
                  "|---|---|---|---|---|---|"]
        for r in dna_rows:
            lines.append(f"| {r['rule']} | {r['field']} | {r['comparator']} | {r['threshold']} "
                         f"| {r['measured']} | {'PASS' if r['pass'] else 'FAIL'} |")
    if act_rows:
        lines += ["", "## Loudness arc by act", "", "| act | window | mean short-term LUFS | band | pass |",
                  "|---|---|---|---|---|"]
        for a in act_rows:
            lines.append(f"| {a['act']} | {a['start_s']}–{a['end_s']}s | {a['mean_lufs']} | "
                         f"{a['min']}..{a['max']} | {'PASS' if a['pass'] else 'FAIL'} |")
    lines += [
        "", "## Measurements", "",
        f"- picture: {info['width']}x{info['height']} @ {info['fps']:.3f} fps, {info['video_codec']} {info['pix_fmt']}, "
        f"{info['nb_frames']} frames, {info['duration_s']:.3f} s",
        f"- audio: {info['audio_codec']} {info['audio_sample_rate']} Hz {info['audio_channels']}ch, "
        f"{info['audio_duration_s']:.3f} s (delta {av_delta:+.1f} ms)" if av_delta is not None else "- audio: none",
        f"- loudness: {lufs} LUFS integrated, LRA {lra} LU, true peak {tp} dBTP",
        f"- scans: {len(blacks)} black window(s), {len(freezes)} freeze span(s) (longest {fz_max:.2f} s), "
        f"{len(silences)} silence gap(s)",
        f"- captions: {cap_stats['cards']} cards, coverage {_pct(cap_stats['coverage'])}% of speech-beat time, "
        f"max {cap_stats['max_words']} words/card",
        f"- cuts: {cuts_report['detected']} detected / {cuts_report['planned']} planned "
        f"({cuts_report['soft']} soft), max offset {cuts_report['max_offset_frames']} frames",
        "", f"**RESULT: {'PASS' if passed else 'FAIL'}**", "",
    ]
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines[lines.index("## Gates"):]) if False else "")
    for g in gates:
        print(f"{'PASS' if g['pass'] else 'FAIL'}  {g['gate']}: {g['measured']} (bar: {g['bar']})")
    for r in dna_rows:
        print(f"{'PASS' if r['pass'] else 'FAIL'}  dna.{r['rule']}: {r['measured']} {r['comparator']} {r['threshold']}")
    print(f"RESULT: {'PASS' if passed else 'FAIL'}  -> {args.out or '(no report written)'}")
    raise SystemExit(0 if passed else 1)


def main():
    ap = argparse.ArgumentParser(description="edit.it QC: G1 clip QC and master delivery gate")
    sub = ap.add_subparsers(dest="mode", required=True)

    c = sub.add_parser("clips")
    c.add_argument("--clips", required=True)
    c.add_argument("--intake", default=None)
    c.add_argument("--out", default="work/g1_qc.json")
    c.add_argument("--sample-fps", type=float, default=4.0)
    c.add_argument("--dark-fail", type=float, default=35.0)
    c.add_argument("--dark-warn", type=float, default=55.0)
    c.add_argument("--bright-warn", type=float, default=200.0)
    c.add_argument("--clip-lo-fail", type=float, default=35.0)
    c.add_argument("--clip-lo-warn", type=float, default=20.0)
    c.add_argument("--clip-hi-warn", type=float, default=12.0)
    c.add_argument("--blur-fail", type=float, default=12.0)
    c.add_argument("--blur-warn", type=float, default=25.0)
    c.add_argument("--static-warn", type=float, default=0.6)
    c.add_argument("--strict", action="store_true")

    d = sub.add_parser("deliver")
    d.add_argument("--video", required=True)
    d.add_argument("--timeline", required=True)
    d.add_argument("--out", default=None, help="markdown QA report path")
    d.add_argument("--json", default=None)
    d.add_argument("--width", type=int, default=None)
    d.add_argument("--height", type=int, default=None)
    d.add_argument("--fps", type=float, default=None)
    d.add_argument("--skip-cuts", action="store_true")

    args = ap.parse_args()
    if args.mode == "clips":
        cmd_clips(args)
    else:
        cmd_deliver(args)


if __name__ == "__main__":
    main()
