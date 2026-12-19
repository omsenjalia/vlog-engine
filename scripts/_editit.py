"""Shared helpers for the edit.it tool scripts (ffmpeg / ffprobe based).

No project knowledge here: paths, durations and measurements only.
"""
from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"

VIDEO_EXT = {".mp4", ".mov", ".mkv", ".m4v", ".webm", ".avi"}


def run(cmd, *, cwd=None, timeout=None, check=False, text=True):
    """Run a command, capture stdout+stderr together as text."""
    proc = subprocess.run(
        cmd, cwd=cwd, timeout=timeout, check=False,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=text,
        errors="replace" if text else None,
    )
    if check and proc.returncode != 0:
        raise RuntimeError(
            "command failed (%s): %s\n%s"
            % (proc.returncode, " ".join(map(str, cmd)), proc.stdout[-2000:])
        )
    return proc.returncode, proc.stdout


def natural_key(name: str):
    """Sort '2.mp4' before '10.mp4'."""
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]


def list_clips(folder) -> list[Path]:
    p = Path(folder)
    files = [f for f in p.iterdir() if f.is_file() and f.suffix.lower() in VIDEO_EXT]
    return sorted(files, key=lambda f: natural_key(f.name))


def ffprobe_json(path) -> dict:
    code, out = run([
        FFPROBE, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path),
    ])
    if code != 0:
        raise RuntimeError(f"ffprobe failed on {path}: {out[:300]}")
    return json.loads(out)


def _frac(value) -> float:
    if not value or value in ("0/0", "N/A"):
        return 0.0
    try:
        if "/" in str(value):
            a, b = str(value).split("/", 1)
            return float(a) / float(b) if float(b) else 0.0
        return float(value)
    except Exception:
        return 0.0


def probe_clip(path) -> dict:
    """Single-file technical summary used by intake/conform/lint."""
    info = ffprobe_json(path)
    streams = info.get("streams", [])
    fmt = info.get("format", {})
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if v is None:
        raise RuntimeError(f"no video stream in {path}")
    r_fps = _frac(v.get("r_frame_rate"))
    avg_fps = _frac(v.get("avg_frame_rate"))
    duration = _frac(fmt.get("duration")) or _frac(v.get("duration"))
    nb = v.get("nb_frames")
    try:
        nb_frames = int(nb) if nb not in (None, "N/A") else None
    except Exception:
        nb_frames = None
    if nb_frames is None and avg_fps and duration:
        nb_frames = int(round(duration * avg_fps))
    vfr = bool(r_fps and avg_fps and abs(r_fps - avg_fps) / max(r_fps, 1e-6) > 0.02)
    return {
        "file": Path(path).name,
        "path": str(Path(path).resolve()),
        "width": int(v.get("width", 0)),
        "height": int(v.get("height", 0)),
        "r_frame_rate": r_fps,
        "avg_frame_rate": avg_fps,
        "fps": avg_fps or r_fps,
        "vfr": vfr,
        "video_codec": v.get("codec_name"),
        "pix_fmt": v.get("pix_fmt"),
        "duration_s": round(duration, 3),
        "nb_frames": nb_frames,
        "size_mb": round(_frac(fmt.get("size")) / 1e6, 2),
        "has_audio": a is not None,
        "audio_codec": a.get("codec_name") if a else None,
        "audio_sample_rate": int(a.get("sample_rate", 0)) if a else 0,
        "audio_channels": int(a.get("channels", 0)) if a else 0,
        "video_duration_s": round(_frac(v.get("duration")) or duration, 3),
        "audio_duration_s": round(_frac(a.get("duration")) or 0.0, 3) if a else 0.0,
        "color_space": v.get("color_space"),
        "color_transfer": v.get("color_transfer"),
        "color_primaries": v.get("color_primaries"),
    }


_NUM = r"[-+]?\d+(?:\.\d+)?"


def parse_silences(ffmpeg_log: str) -> list[dict]:
    starts = [float(m) for m in re.findall(r"silence_start:\s*(" + _NUM + ")", ffmpeg_log)]
    ends = [float(m) for m in re.findall(r"silence_end:\s*(" + _NUM + ")", ffmpeg_log)]
    out = []
    for i, s in enumerate(starts):
        e = ends[i] if i < len(ends) else None
        out.append({"start_s": round(s, 3), "end_s": round(e, 3) if e is not None else None})
    return out


def parse_blackdetect(ffmpeg_log: str) -> list[dict]:
    pat = re.compile(r"black_start:(" + _NUM + r")[^\n]*?black_end:(" + _NUM + r")[^\n]*?black_duration:(" + _NUM + ")")
    return [
        {"start_s": round(float(a), 3), "end_s": round(float(b), 3), "duration_s": round(float(c), 3)}
        for a, b, c in pat.findall(ffmpeg_log)
    ]


def parse_freezedetect(ffmpeg_log: str) -> list[dict]:
    starts = [float(m) for m in re.findall(r"freeze_start:\s*(" + _NUM + ")", ffmpeg_log)]
    # freeze_end can carry "duration" as well; only take the numeric value
    ends = [float(m) for m in re.findall(r"freeze_end:\s*(" + _NUM + ")", ffmpeg_log)]
    durs = [float(m) for m in re.findall(r"freeze_duration:\s*(" + _NUM + ")", ffmpeg_log)]
    out = []
    for i, s in enumerate(starts):
        e = ends[i] if i < len(ends) else None
        d = durs[i] if i < len(durs) else (e - s if e is not None else None)
        out.append({
            "start_s": round(s, 3),
            "end_s": round(e, 3) if e is not None else None,
            "duration_s": round(d, 3) if d is not None else None,
        })
    return out


def parse_ebur128(ffmpeg_log: str) -> dict:
    """Parse the ebur128 summary block (integrated, LRA, true peak)."""
    res = {}
    m = re.search(r"Integrated loudness:\s*\n?\s*I:\s*(" + _NUM + r")\s*LUFS\s*\n\s*Threshold:\s*(" + _NUM + r")\s*LUFS", ffmpeg_log)
    if m:
        res["integrated_lufs"] = float(m.group(1))
        res["threshold_lufs"] = float(m.group(2))
    m = re.search(r"Loudness range:\s*\n?\s*LRA:\s*(" + _NUM + r")\s*LU\s*\n\s*Threshold:\s*(" + _NUM + r")\s*LU", ffmpeg_log)
    if m:
        res["lra_lu"] = float(m.group(1))
    m = re.search(r"True peak:\s*\n?\s*Peak:\s*(" + _NUM + r")\s*dBFS", ffmpeg_log)
    if m:
        res["true_peak_dbfs"] = float(m.group(1))
    m = re.search(r"Sample peak:\s*\n?\s*Peak:\s*(" + _NUM + r")\s*dBFS", ffmpeg_log)
    if m:
        res["sample_peak_dbfs"] = float(m.group(1))
    return res


def measure_loudness(media_path, *, target_stream: str | None = None) -> dict:
    """Integrated LUFS / LRA / true peak of a wav or mp4 via ffmpeg ebur128."""
    cmd = [FFMPEG, "-hide_banner", "-nostats", "-i", str(media_path)]
    if target_stream:
        cmd += ["-map", target_stream]
    cmd += ["-filter_complex", "ebur128=peak=true", "-f", "null", "-"]
    code, out = run(cmd)
    res = parse_ebur128(out)
    if not res:
        raise RuntimeError(f"could not parse ebur128 output for {media_path}: {out[-400:]}")
    return res


def measure_short_term(media_path, *, target_stream: str | None = None, step_s: float = 1.0):
    """Short-term LUFS series from ebur128 metadata-ish log lines (M/S values)."""
    cmd = [FFMPEG, "-hide_banner", "-nostats", "-i", str(media_path)]
    if target_stream:
        cmd += ["-map", target_stream]
    cmd += ["-filter_complex", "ebur128=peak=true", "-f", "null", "-"]
    code, out = run(cmd)
    pts = []
    t = None
    for line in out.splitlines():
        mt = re.search(r"t:\s*(" + _NUM + r")", line)
        if mt:
            cand = float(mt.group(1))
            if cand != t:
                t = cand
        ms = re.search(r"\bS:\s*(" + _NUM + r")\s*LUFS", line)
        if ms and t is not None:
            pts.append((round(t, 2), float(ms.group(1))))
    return pts


def run_filter_scan(path, filter_name: str, filter_args: str, extra_input=None, limit_s=None):
    """Run an ffmpeg audio/video analysis filter and return its raw log."""
    cmd = [FFMPEG, "-hide_banner", "-nostats"]
    if limit_s:
        cmd += ["-t", str(limit_s)]
    cmd += ["-i", str(path)]
    if extra_input:
        cmd += extra_input
    cmd += ["-af" if filter_name.startswith("silence") or filter_name.startswith("volume") else "-vf",
            f"{filter_name}={filter_args}", "-f", "null", "-"]
    code, out = run(cmd)
    return out


def frames_gray(path, *, fps=60, width=96, height=None, start=None, duration=None, scale_filter=None):
    """Decode a video (or image) to a uint8 numpy array of grayscale frames.

    Returns array shape (n, h, w). Uses ffmpeg rawvideo pipe. Requires numpy.
    """
    import numpy as np
    probe = probe_clip(path) if not Path(path).suffix.lower() in {".png", ".jpg", ".jpeg"} else None
    if height is None and probe is not None:
        height = max(2, int(round(width * probe["height"] / max(probe["width"], 1) / 2)) * 2)
    if height is None:
        height = width
    vf = scale_filter or f"fps={fps},scale={width}:{height}:flags=area"
    cmd = [FFMPEG, "-hide_banner", "-v", "error"]
    if start is not None:
        cmd += ["-ss", str(start)]
    if duration is not None:
        cmd += ["-t", str(duration)]
    cmd += ["-i", str(path), "-an", "-vf", vf, "-pix_fmt", "gray", "-f", "rawvideo", "-"]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode != 0:
        raise RuntimeError(f"frame decode failed for {path}: {proc.stderr.decode('utf-8','replace')[-400:]}")
    buf = np.frombuffer(proc.stdout, dtype=np.uint8)
    frame_size = width * height
    n = len(buf) // frame_size
    return buf[: n * frame_size].reshape(n, height, width)


def write_json(path, data):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return p


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def die(msg, code=2):
    print(f"error: {msg}", file=sys.stderr)
    raise SystemExit(code)
