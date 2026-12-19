"""Generate a small original SFX kit (48 kHz stereo WAV, no licence, deterministic).

    python editit_sfx.py --out work/sfx

Roles written: whoosh, pop, impact, riser, chime, click, swipe.
Real recorded effects can override any role by dropping a file with the same name
into the sfx folder; editit_mix resolves cues by role name.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _editit as E
import numpy as np

SR = 48000


def _env_ad(n, attack_s, decay_s):
    t = np.arange(n) / SR
    a = np.clip(t / max(attack_s, 1e-4), 0, 1)
    d = np.exp(-np.maximum(t - attack_s, 0) / max(decay_s, 1e-4))
    return a * d


def _norm(sig, peak_db=-6.0):
    peak = float(np.max(np.abs(sig))) or 1.0
    return sig / peak * (10 ** (peak_db / 20.0))


def _stereo(x, spread=0.0, seed=0):
    if spread <= 0:
        return np.stack([x, x], axis=1)
    rng = np.random.default_rng(seed)
    n = len(x)
    noise = rng.standard_normal(n).astype(np.float32) * 0.001
    return np.stack([x + noise, x - noise], axis=1)


def whoosh(dur=0.55, seed=1):
    rng = np.random.default_rng(seed)
    n = int(dur * SR)
    x = rng.standard_normal(n).astype(np.float64)
    # time-varying one-pole lowpass: opens then closes (the "whoosh")
    t = np.linspace(0, 1, n)
    cutoff = 0.02 + 0.55 * np.sin(np.pi * t) ** 2
    y = np.empty(n)
    acc = 0.0
    for i in range(n):
        a = cutoff[i]
        acc += a * (x[i] - acc)
        y[i] = acc
    env = np.sin(np.pi * t) ** 1.6
    return _norm(_stereo(y * env * 4.0, spread=0.7, seed=seed))


def pop(dur=0.16):
    n = int(dur * SR)
    t = np.arange(n) / SR
    freq = 180 + 900 * np.exp(-t / 0.025)
    phase = 2 * np.pi * np.cumsum(freq) / SR
    env = _env_ad(n, 0.002, 0.045)
    return _norm(_stereo(np.sin(phase) * env, spread=0.2, seed=3))


def impact(dur=0.5):
    rng = np.random.default_rng(7)
    n = int(dur * SR)
    t = np.arange(n) / SR
    low = np.sin(2 * np.pi * (52 + 30 * np.exp(-t / 0.06)) * t) * np.exp(-t / 0.16)
    noise = rng.standard_normal(n).astype(np.float64)
    # one-pole lp for thud body
    body = np.empty(n)
    acc = 0.0
    for i in range(n):
        acc += 0.06 * (noise[i] - acc)
        body[i] = acc
    sig = low + body * np.exp(-t / 0.09) * 3.0
    sig *= _env_ad(n, 0.002, 0.18)
    return _norm(_stereo(sig, spread=0.3, seed=7))


def riser(dur=0.9, seed=5):
    rng = np.random.default_rng(seed)
    n = int(dur * SR)
    t = np.linspace(0, 1, n)
    noise = rng.standard_normal(n).astype(np.float64)
    # swept highpass-ish by modulating a one-pole
    y = np.empty(n)
    acc = 0.0
    cutoff = 0.02 + 0.5 * t ** 2
    for i in range(n):
        acc += cutoff[i] * (noise[i] - acc)
        y[i] = noise[i] - acc
    tone = np.sin(2 * np.pi * np.cumsum(180 + 1000 * t ** 2) / SR) * 0.35
    env = (t ** 2.2) * (t < 0.96)
    env[-int(0.02 * SR):] *= np.linspace(1, 0, int(0.02 * SR))
    return _norm(_stereo((y * 0.6 + tone) * env, spread=0.5, seed=seed))


def chime(dur=0.9):
    n = int(dur * SR)
    t = np.arange(n) / SR
    partials = [(1318.5, 1.0, 0.30), (1975.5, 0.5, 0.22), (2637.0, 0.3, 0.16), (659.3, 0.25, 0.35)]
    sig = np.zeros(n)
    for f, amp, dec in partials:
        sig += amp * np.sin(2 * np.pi * f * t) * np.exp(-t / dec)
    sig *= np.clip(t / 0.004, 0, 1)
    return _norm(_stereo(sig, spread=0.4, seed=11))


def click(dur=0.045):
    rng = np.random.default_rng(13)
    n = int(dur * SR)
    t = np.arange(n) / SR
    sig = rng.standard_normal(n) * np.exp(-t / 0.004) + 0.7 * np.sin(2 * np.pi * 2100 * t) * np.exp(-t / 0.008)
    return _norm(_stereo(sig, spread=0.1, seed=13), peak_db=-8.0)


def swipe(dur=0.28, seed=17):
    rng = np.random.default_rng(seed)
    n = int(dur * SR)
    t = np.linspace(0, 1, n)
    noise = rng.standard_normal(n).astype(np.float64)
    y = np.empty(n)
    acc = 0.0
    cutoff = 0.08 + 0.4 * t
    for i in range(n):
        acc += cutoff[i] * (noise[i] - acc)
        y[i] = acc
    env = np.sin(np.pi * t) ** 1.3
    return _norm(_stereo(y * env * 3.5, spread=0.8, seed=seed))


ROLES = {
    "whoosh": whoosh, "pop": pop, "impact": impact, "riser": riser,
    "chime": chime, "click": click, "swipe": swipe,
}


def main():
    ap = argparse.ArgumentParser(description="edit.it SFX kit synthesizer")
    ap.add_argument("--out", default="work/sfx")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    try:
        import soundfile as sf
    except ImportError:
        E.die("soundfile is required: python -m pip install soundfile")

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for name, fn in ROLES.items():
        p = out / f"{name}.wav"
        if p.exists() and not args.force:
            print(f"cached {p}")
            continue
        sig = fn()
        sf.write(str(p), sig.astype(np.float32), SR, subtype="PCM_16")
        print(f"wrote  {p}  ({len(sig) / SR:.2f}s, peak {20 * np.log10(np.max(np.abs(sig))):.1f} dBFS)")


if __name__ == "__main__":
    main()
