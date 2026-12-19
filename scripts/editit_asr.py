"""P1 transcription: word-timestamp ASR for every clip, cached per clip.

    python editit_asr.py --clips footage --out work/asr --lang gu --task translate --model medium

Writes <out>/<clip>.json:
  {clip, model, language, task, duration, language_probability, text,
   segments: [{start_s, end_s, text, words: [[word, start_s, end_s], ...]}]}

Notes baked in from real runs:
- PyAV audio decode can be broken in some envs -> we decode 16 kHz mono with ffmpeg
  to a temp WAV and feed a float32 numpy array from soundfile, never av.open().
- Pass --lang auto only when you truly don't know; a wrong forced language yields
  translation loops. Gujarati speech: --lang gu --task translate for English meaning.
- Existing <clip>.json is reused unless --force (ASR is the slowest P1 step).
"""
from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _editit as E


def extract_16k_mono(path, tmp_wav):
    code, log = E.run([
        E.FFMPEG, "-hide_banner", "-v", "error", "-y", "-i", str(path),
        "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(tmp_wav),
    ])
    if code != 0:
        raise RuntimeError(f"audio extract failed for {path}: {log[-300:]}")


def transcribe_one(model, clip_path, *, lang, task, beam_size, vad_filter, initial_prompt):
    import numpy as np
    import soundfile as sf

    with tempfile.TemporaryDirectory(prefix="editit_asr_") as td:
        wav = Path(td) / "a.wav"
        extract_16k_mono(clip_path, wav)
        audio, sr = sf.read(str(wav), dtype="float32", always_2d=False)
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        audio = np.ascontiguousarray(audio, dtype=np.float32)

    kwargs = dict(
        beam_size=beam_size,
        word_timestamps=True,
        vad_filter=vad_filter,
        condition_on_previous_text=False,
    )
    if initial_prompt:
        kwargs["initial_prompt"] = initial_prompt
    use_lang = None if (not lang or lang.lower() == "auto") else lang
    segments_iter, info = model.transcribe(
        audio, language=use_lang, task=task, **kwargs
    )
    segments = []
    full_text = []
    for seg in segments_iter:
        words = []
        if seg.words:
            for w in seg.words:
                words.append([w.word.strip(), round(float(w.start), 3), round(float(w.end), 3)])
        segments.append({
            "start_s": round(float(seg.start), 3),
            "end_s": round(float(seg.end), 3),
            "text": (seg.text or "").strip(),
            "words": words,
        })
        full_text.append((seg.text or "").strip())
    return {
        "language": info.language,
        "language_probability": round(float(info.language_probability), 3),
        "duration_s": round(float(info.duration), 3),
        "task": task,
        "segments": segments,
        "text": " ".join(t for t in full_text if t).strip(),
    }


def main():
    ap = argparse.ArgumentParser(description="edit.it P1 ASR with word timestamps (faster-whisper)")
    ap.add_argument("--clips", required=True)
    ap.add_argument("--out", default="work/asr")
    ap.add_argument("--lang", default="auto", help="ISO code (e.g. gu, en, hi) or 'auto'")
    ap.add_argument("--task", default="transcribe", choices=["transcribe", "translate"],
                    help="translate renders any language into English text")
    ap.add_argument("--model", default="small", help="faster-whisper model (tiny|base|small|medium|large-v3)")
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--compute-type", default="int8")
    ap.add_argument("--beam-size", type=int, default=5)
    ap.add_argument("--no-vad", action="store_true")
    ap.add_argument("--initial-prompt", default=None)
    ap.add_argument("--only", nargs="*", default=None, help="restrict to these clip names, e.g. 1.mp4 2.mp4")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    try:
        from faster_whisper import WhisperModel
    except ImportError:
        E.die("faster-whisper is not installed. Run: python -m pip install faster-whisper soundfile")

    clips = E.list_clips(args.clips)
    if args.only:
        wanted = {x.lower() for x in args.only}
        clips = [c for c in clips if c.name.lower() in wanted or c.stem.lower() in wanted]
    if not clips:
        E.die("no clips to transcribe")

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    todo = [c for c in clips if args.force or not (out_dir / f"{c.stem}.json").exists()]
    for c in clips:
        if c not in todo:
            print(f"{c.name}: cached -> {out_dir / (c.stem + '.json')}")

    if not todo:
        return

    print(f"loading faster-whisper '{args.model}' ({args.device}/{args.compute_type}) — cached after first load...")
    try:
        model = WhisperModel(args.model, device=args.device, compute_type=args.compute_type)
    except Exception as exc:
        if args.device != "cpu":
            print(f"device {args.device} failed ({exc}); falling back to cpu/int8")
            model = WhisperModel(args.model, device="cpu", compute_type="int8")
        else:
            raise

    for c in todo:
        print(f"transcribing {c.name} ...", flush=True)
        try:
            res = transcribe_one(
                model, c, lang=args.lang, task=args.task, beam_size=args.beam_size,
                vad_filter=not args.no_vad, initial_prompt=args.initial_prompt,
            )
        except Exception as exc:
            print(f"  FAILED {c.name}: {exc}")
            continue
        payload = {"clip": c.name, "model": args.model, "requested_lang": args.lang, **res}
        E.write_json(out_dir / f"{c.stem}.json", payload)
        preview = (res["text"] or "")[:140].replace("\n", " ")
        print(
            f"  {c.name}: lang={res['language']} p={res['language_probability']} "
            f"segs={len(res['segments'])} words={sum(len(s['words']) for s in res['segments'])} "
            f"~ {preview}"
        )

    print(f"done -> {out_dir}")


if __name__ == "__main__":
    main()
