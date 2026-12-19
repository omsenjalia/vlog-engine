"""P8 audio: mix speech + music bed (ducked) + SFX, master to -14 LUFS / <= -1 dBTP, mux.

    # build mastered audio from the timeline and per-beat wavs written by editit_conform beats
    python editit_mix.py build --timeline work/timeline_long.json --beats work/beats_long \
        --music work/music.mp3 --sfx-dir work/sfx --out work/audio_long.wav --report work/audio_long.json

    # mux the mastered audio onto the rendered picture (video stream copied)
    python editit_mix.py mux --video work/render/long_pic.mp4 --audio work/audio_long.wav \
        --out output/vlog_longform_16x9_604.mp4

Rules baked in: speech is normalised per beat, music bed sits <music-gain> dB under
the speech RMS and is ducked <duck-db> dB while speech is active (25 ms attack /
400 ms release), SFX cues are placed at their exact timeline seconds, the master is
two-pass loudnorm'd and then re-measured with ebur128 (evidence, not assumption).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _editit as E

SR = 48000


def db(x):
    import numpy as np
    return float(20 * np.log10(max(float(x), 1e-9)))


def rms(sig):
    import numpy as np
    return float(np.sqrt(np.mean(np.square(sig, dtype=np.float64))))


def load_stereo(path):
    """Load any audio/video file as 48 kHz stereo float32 numpy array via ffmpeg pipe."""
    import numpy as np
    with tempfile.TemporaryDirectory(prefix="editit_mix_") as td:
        wav = Path(td) / "a.wav"
        code, log = E.run([
            E.FFMPEG, "-hide_banner", "-v", "error", "-y", "-i", str(path),
            "-vn", "-ac", "2", "-ar", str(SR), "-c:a", "pcm_f32le", str(wav),
        ])
        if code != 0:
            raise RuntimeError(f"decode failed {path}: {log[-200:]}")
        import soundfile as sf
        data, sr = sf.read(str(wav), dtype="float32", always_2d=True)
    if data.shape[1] == 1:
        data = np.repeat(data, 2, axis=1)
    return np.ascontiguousarray(data[:, :2], dtype=np.float32)


def fit_len(x, n):
    import numpy as np
    if len(x) >= n:
        return x[:n]
    pad = np.zeros((n - len(x), x.shape[1]), dtype=x.dtype)
    return np.concatenate([x, pad], axis=0)


def fade_edges(x, ms=10):
    import numpy as np
    k = min(int(SR * ms / 1000), len(x) // 2)
    if k <= 0:
        return x
    w = np.linspace(0, 1, k, dtype=np.float32)[:, None]
    x = x.copy()
    x[:k] *= w
    x[-k:] *= w[::-1]
    return x


def loop_with_crossfade(x, n, xfade_s):
    import numpy as np
    if len(x) >= n:
        return x[:n]
    xf = min(int(xfade_s * SR), len(x) // 3)
    out = x.copy()
    while len(out) < n:
        if xf > 0:
            t = np.linspace(0, 1, xf, dtype=np.float32)[:, None]
            blend = out[-xf:] * np.cos(t * np.pi / 2) + x[:xf] * np.sin(t * np.pi / 2)
            out = np.concatenate([out[:-xf], blend, x[xf:]], axis=0)
        else:
            out = np.concatenate([out, x], axis=0)
    return out[:n]


def duck_envelope(speech, n, duck_db, attack_s=0.025, release_s=0.4, rel_floor_db=-16.0):
    """Return per-sample linear gain (<=1) for the music bed, loudness-triggered."""
    import numpy as np
    block = int(SR * 0.001)  # 1 ms grid
    nb = (n + block - 1) // block
    mono = np.max(np.abs(speech), axis=1)
    pad = np.zeros(nb * block, dtype=np.float32)
    pad[:len(mono)] = mono
    blocks = pad.reshape(nb, block)
    b_rms = np.sqrt(np.mean(blocks.astype(np.float64) ** 2, axis=1))
    b_db = 20 * np.log10(np.maximum(b_rms, 1e-9))
    sp_rms_db = db(rms(speech))
    thresh_db = sp_rms_db + rel_floor_db
    active = b_db > thresh_db

    a_coef = float(np.exp(-block / (SR * attack_s)))
    r_coef = float(np.exp(-block / (SR * release_s)))
    g_db = np.empty(nb)
    cur = 0.0
    for i in range(nb):
        target = duck_db if active[i] else 0.0
        if target < cur:
            cur = a_coef * cur + (1 - a_coef) * target
        else:
            cur = r_coef * cur + (1 - r_coef) * target
        g_db[i] = cur
    centers = (np.arange(nb) + 0.5) * block
    gain_db = np.interp(np.arange(n), centers, g_db)
    return (10 ** (gain_db / 20.0)).astype(np.float32)


def master(premix_path, out_path, target_lufs, tp_target):
    """Gain-to-target + true-peak limiter loop, verified with ebur128 each pass.

    loudnorm's linear mode gives up (and lands quiet) whenever the premix peaks
    above 0 dBFS, so instead: scale to the loudness target, run a look-ahead
    limiter at a conservative sample ceiling (true peak <= -1 dBTP), re-measure,
    and nudge the gain until integrated loudness is within +/-0.25 LU.
    """
    import numpy as np
    import soundfile as sf

    audio, sr = sf.read(str(premix_path), dtype="float32", always_2d=True)
    assert sr == SR, f"premix must be {SR} Hz"
    first = E.measure_loudness(premix_path)
    gain_db = target_lufs - first["integrated_lufs"]
    last = None
    attempts = 0
    limit = min(0.89, 10 ** (tp_target / 20.0))
    for attempts in range(1, 6):
        scaled = np.clip(audio * (10 ** (gain_db / 20.0)), -4.0, 4.0).astype(np.float32)
        with tempfile.TemporaryDirectory(prefix="editit_master_") as td:
            tmp_in = Path(td) / "scaled.wav"
            sf.write(str(tmp_in), scaled, SR, subtype="FLOAT")
            code, log = E.run([
                E.FFMPEG, "-hide_banner", "-v", "error", "-y", "-i", str(tmp_in),
                "-af", f"alimiter=limit={limit:.4f}:attack=5:release=60:level=disabled",
                "-ar", str(SR), "-ac", "2", "-c:a", "pcm_s24le", str(out_path),
            ])
            if code != 0:
                raise RuntimeError(f"limiter pass failed: {log[-300:]}")
        last = E.measure_loudness(out_path)
        i_ok = abs(last["integrated_lufs"] - target_lufs) <= 0.25
        tp_ok = last.get("true_peak_dbfs", -99) <= -1.0
        if i_ok and tp_ok:
            break
        gain_db += target_lufs - last["integrated_lufs"]
        if not tp_ok:
            limit *= 10 ** (-0.3 / 20.0)
    return last, attempts


def cmd_build(args):
    import numpy as np
    import soundfile as sf
    from scipy.signal import butter, sosfiltfilt

    timeline = E.read_json(args.timeline)
    beats = timeline["beats"]
    total_s = max(float(b["end_s"]) for b in beats)
    n = int(round(total_s * SR))
    beats_dir = Path(args.beats)

    speech = np.zeros((n, 2), dtype=np.float32)
    beats_used = 0
    speech_fit = 0
    for b in beats:
        wav = beats_dir / f"{b['id']}.wav"
        if not wav.exists():
            continue
        x = load_stereo(wav)
        start = int(round(float(b["start_s"]) * SR))
        beat_n = int(round((float(b["end_s"]) - float(b["start_s"])) * SR))
        x = fit_len(x, beat_n)
        x = fade_edges(x.astype(np.float32), 8)
        if b.get("kind") == "speech":
            r = rms(x)
            if r > 10 ** (-45 / 20):
                gain_db = max(-6.0, min(12.0, args.speech_rms_target - db(r)))
                x = (x * (10 ** (gain_db / 20.0))).astype(np.float32)
                speech_fit += 1
        else:
            x = (x * 0.8).astype(np.float32)
        end = min(start + beat_n, n)
        if end > start:
            speech[start:end] += x[: end - start]
            beats_used += 1

    if beats_used:
        sos = butter(2, 75 / (SR / 2), btype="highpass", output="sos")
        speech = sosfiltfilt(sos, speech, axis=0).astype(np.float32)
        sp_rms_db = db(rms(speech))
    else:
        sp_rms_db = -90.0

    report = {
        "timeline": args.timeline, "duration_s": round(total_s, 3),
        "beats_with_audio": beats_used, "speech_beats_normalised": speech_fit,
        "speech_rms_dbfs": round(sp_rms_db, 2),
    }

    # ---- music bed -----------------------------------------------------
    music = np.zeros((n, 2), dtype=np.float32)
    if args.music:
        m = load_stereo(args.music)
        m = loop_with_crossfade(m, n, args.music_loop_crossfade)
        m_rms_db = db(rms(m))
        target_music_rms = sp_rms_db + args.music_gain_db
        m = m * (10 ** ((target_music_rms - m_rms_db) / 20.0))
        fi = int(0.15 * SR)
        m[:fi] *= np.linspace(0, 1, fi, dtype=np.float32)[:, None]
        if args.tail_fade > 0:
            fo = min(int(args.tail_fade * SR), n)
            m[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
        if args.duck_db < 0:
            gain = duck_envelope(speech, n, args.duck_db)
            report["music_ducked"] = True
            report["duck_db"] = args.duck_db
            report["duck_attenuation_seconds"] = round(float(np.mean(gain < 0.9)) * total_s, 2)
            m = m * gain[:, None]
        music = m.astype(np.float32)
        report["music_source"] = str(args.music)
        report["music_rms_dbfs_after_duck"] = round(db(rms(music)), 2)

    # ---- sfx cues ------------------------------------------------------
    sfx = np.zeros((n, 2), dtype=np.float32)
    sfx_dir = Path(args.sfx_dir) if args.sfx_dir else None
    sfx_placed = []
    if sfx_dir and sfx_dir.exists():
        avail = {p.stem.lower(): p for p in sfx_dir.glob("*.wav")}
        for b in beats:
            for cue in b.get("sfx") or []:
                name = str(cue.get("name", "")).lower()
                f = avail.get(name)
                if f is None:
                    cands = [p for k, p in avail.items() if k.startswith(name)]
                    f = cands[0] if cands else None
                if f is None:
                    print(f"WARN: sfx '{name}' not found in {sfx_dir}")
                    continue
                x = load_stereo(f)
                g = float(cue.get("gain_db", 0.0))
                x = (x * (10 ** (g / 20.0))).astype(np.float32)
                at = int(round(float(cue["at_s"]) * SR))
                if at < 0 or at >= n:
                    print(f"WARN: sfx '{name}' at {cue['at_s']}s outside timeline")
                    continue
                end = min(at + len(x), n)
                sfx[at:end] += x[: end - at]
                sfx_placed.append({"name": name, "at_s": cue["at_s"], "gain_db": g})
    report["sfx_placed"] = sfx_placed

    premix = speech + music + sfx
    peak = float(np.max(np.abs(premix)))
    if peak > 3.0:
        premix = premix / peak * 3.0  # keep loudnorm in a sane range
    report["premix_peak_dbfs"] = round(db(max(peak, 1e-9)), 2)

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="editit_master_") as td:
        premix_path = Path(td) / "premix.wav"
        sf.write(str(premix_path), premix, SR, subtype="FLOAT")
        measured, attempts = master(premix_path, out_path, args.target_lufs, args.tp)
    report["master"] = {
        "attempts": attempts, "target_lufs": args.target_lufs, "tp_target": args.tp,
        **{k: round(v, 2) for k, v in measured.items() if isinstance(v, (int, float))},
    }
    report["out"] = str(out_path)
    if args.report:
        E.write_json(args.report, report)

    print(f"speech rms {report['speech_rms_dbfs']} dBFS over {beats_used} beats")
    if args.music:
        print(f"music {report.get('music_rms_dbfs_after_duck')} dBFS after duck ({args.music_gain_db} dB bed, {args.duck_db} dB duck)")
    print(f"sfx cues placed: {len(sfx_placed)}")
    print(f"master: {measured['integrated_lufs']} LUFS, LRA {measured.get('lra_lu')}, TP {measured.get('true_peak_dbfs')} dBTP "
          f"(target {args.target_lufs}, <= -1.0 dBTP) after {attempts} attempt(s)")
    ok = abs(measured["integrated_lufs"] - args.target_lufs) <= 0.5 and measured.get("true_peak_dbfs", -99) <= -1.0
    print("MASTER", "PASS" if ok else "FAIL")
    if not ok:
        raise SystemExit(1)


def cmd_mux(args):
    video = E.probe_clip(args.video)
    audio = E.measure_loudness(args.audio)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    vdur = video["video_duration_s"] or video["duration_s"]
    code, log = E.run([
        E.FFMPEG, "-hide_banner", "-v", "error", "-y",
        "-i", str(args.video), "-i", str(args.audio),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "copy", "-c:a", "aac", "-b:a", args.bitrate, "-ar", "48000", "-ac", "2",
        "-af", "apad", "-t", f"{vdur:.4f}", "-movflags", "+faststart", str(out),
    ])
    if code != 0:
        E.die(f"mux failed: {log[-300:]}")
    info = E.probe_clip(out)
    delta_ms = (info["audio_duration_s"] - info["video_duration_s"]) * 1000.0
    final_l = E.measure_loudness(out)
    print(f"muxed {out}: {info['width']}x{info['height']} {info['fps']:.2f}fps {info['duration_s']:.3f}s "
          f"audio {info['audio_codec']} {info['audio_sample_rate']}Hz {info['audio_channels']}ch")
    print(f"a/v duration delta {delta_ms:+.1f} ms")
    print(f"decoded master: {final_l.get('integrated_lufs')} LUFS, TP {final_l.get('true_peak_dbfs')} dBTP")
    if args.report:
        E.write_json(args.report, {"out": str(out), "probe": info, "loudness": final_l, "av_delta_ms": delta_ms})


def main():
    ap = argparse.ArgumentParser(description="edit.it audio mix / master / mux")
    sub = ap.add_subparsers(dest="mode", required=True)
    b = sub.add_parser("build")
    b.add_argument("--timeline", required=True)
    b.add_argument("--beats", required=True, help="folder with <beat_id>.wav from editit_conform beats")
    b.add_argument("--music", default=None)
    b.add_argument("--sfx-dir", default=None)
    b.add_argument("--out", required=True, help="mastered wav path")
    b.add_argument("--report", default=None)
    b.add_argument("--speech-rms-target", type=float, default=-20.0, help="dBFS RMS per speech beat")
    b.add_argument("--music-gain-db", type=float, default=-8.0, help="bed RMS relative to speech RMS")
    b.add_argument("--duck-db", type=float, default=-14.0, help="duck depth under active speech")
    b.add_argument("--music-loop-crossfade", type=float, default=1.5)
    b.add_argument("--tail-fade", type=float, default=2.0)
    b.add_argument("--target-lufs", type=float, default=-14.0)
    b.add_argument("--tp", type=float, default=-1.8, help="loudnorm TP ceiling (decoded TP <= -1.0 required)")
    m = sub.add_parser("mux")
    m.add_argument("--video", required=True)
    m.add_argument("--audio", required=True)
    m.add_argument("--out", required=True)
    m.add_argument("--bitrate", default="320k")
    m.add_argument("--report", default=None)
    args = ap.parse_args()
    if args.mode == "build":
        cmd_build(args)
    else:
        cmd_mux(args)


if __name__ == "__main__":
    main()
