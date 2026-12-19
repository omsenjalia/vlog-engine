"""P3 lint: validate a timeline JSON before anything is built.

    python editit_lint.py --timeline work/timeline_long.json --clips footage [--intake work/intake.json]

Exit 1 on errors (build blocked); warnings do not block. Schema: references/timeline-schema.md.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _editit as E

ALLOWED_COMPARATORS = {"<=", ">=", "==", "range"}


def lint(timeline, *, clips_dir=None, intake=None, fps_expected=None):
    errors, warnings = [], []
    beats = timeline.get("beats")
    meta = timeline.get("meta") or {}
    fps = meta.get("fps")
    if not isinstance(fps, (int, float)) or fps <= 0:
        errors.append("meta.fps missing or invalid")
        fps = 60
    fps = float(fps)
    if fps_expected and abs(fps - fps_expected) > 0.01:
        errors.append(f"meta.fps={fps} but brief requires {fps_expected}")
    aspect = meta.get("aspect", "16:9")
    width, height = meta.get("width"), meta.get("height")
    if aspect == "16:9" and (width, height) != (1920, 1080):
        errors.append(f"16:9 requires 1920x1080, got {width}x{height}")
    if aspect == "9:16" and (width, height) != (1080, 1920):
        errors.append(f"9:16 requires 1080x1920, got {width}x{height}")
    if not beats or not isinstance(beats, list):
        errors.append("beats missing or empty")
        return {"errors": errors, "warnings": warnings}

    dur_by_clip = {}
    if intake:
        for c in intake.get("clips", []):
            dur_by_clip[c["file"]] = c["duration_s"]

    seen_ids = set()
    prev_end = 0.0
    cap_count = 0
    sfx_count = 0
    total_dur = 0.0

    def quant(x):
        return abs(x * fps - round(x * fps))

    for i, b in enumerate(beats):
        wid = b.get("id") or f"#{i}"
        if wid in seen_ids:
            errors.append(f"{wid}: duplicate beat id")
        seen_ids.add(wid)
        start, end = b.get("start_s"), b.get("end_s")
        if not isinstance(start, (int, float)) or not isinstance(end, (int, float)):
            errors.append(f"{wid}: start_s/end_s missing or non-numeric")
            continue
        if end <= start:
            errors.append(f"{wid}: end_s <= start_s")
            continue
        dur = end - start
        if quant(start) > 0.25:
            errors.append(f"{wid}: start_s={start} not on a {fps:g} fps frame boundary")
        if quant(end) > 0.25:
            errors.append(f"{wid}: end_s={end} not on a {fps:g} fps frame boundary")
        if i == 0 and abs(start) > 1.0 / fps + 1e-6:
            errors.append(f"{wid}: first beat must start at 0 (got {start})")
        if i > 0:
            gap = start - prev_end
            ovl = -gap
            if ovl > 1e-4:
                errors.append(f"{wid}: overlaps previous beat by {ovl:.3f}s")
            elif gap > 1.0 / fps + 1e-6:
                errors.append(f"{wid}: gap of {gap:.3f}s after previous beat")
        prev_end = end
        if dur < 0.2:
            errors.append(f"{wid}: beat duration {dur:.2f}s < 0.2s")
        elif dur < 0.45:
            warnings.append(f"{wid}: short beat {dur:.2f}s")
        kind = b.get("kind")
        if not kind:
            errors.append(f"{wid}: kind missing (speech|broll|photo|card|...)")

        src = b.get("source")
        if kind != "card" and kind != "text":
            if not isinstance(src, dict) or not src.get("clip"):
                errors.append(f"{wid}: source.clip missing for kind={kind}")
            else:
                clip = src["clip"]
                in_s, out_s = src.get("in_s"), src.get("out_s")
                if not isinstance(in_s, (int, float)) or not isinstance(out_s, (int, float)):
                    errors.append(f"{wid}: source.in_s/out_s missing")
                elif out_s <= in_s:
                    errors.append(f"{wid}: source.out_s <= in_s")
                else:
                    span = out_s - in_s
                    if span + 0.08 < dur:
                        errors.append(f"{wid}: source span {span:.2f}s shorter than beat {dur:.2f}s")
                    if out_s - in_s > dur * 2.5 and dur > 1.0:
                        warnings.append(f"{wid}: source span {span:.2f}s is >2.5x beat {dur:.2f}s (wasteful)")
                    if in_s < -0.01:
                        errors.append(f"{wid}: source.in_s < 0")
                    if clip in dur_by_clip and out_s > dur_by_clip[clip] + 0.1:
                        errors.append(
                            f"{wid}: source.out_s={out_s:.2f}s exceeds {clip} duration {dur_by_clip[clip]:.2f}s"
                        )
                    if clips_dir is not None and not (Path(clips_dir) / clip).exists():
                        errors.append(f"{wid}: clip {clip} not found in {clips_dir}")
        if isinstance(src, dict) and "focus_x" in src and not (0 <= float(src["focus_x"]) <= 1):
            errors.append(f"{wid}: source.focus_x out of 0..1")

        # captions
        caps = b.get("captions") or []
        prev_cap_end = None
        for j, c in enumerate(caps):
            cap_count += 1
            cid = f"{wid}.cap{j + 1}"
            text = (c.get("text") or "").strip()
            cs, ce = c.get("start_s"), c.get("end_s")
            if not text:
                errors.append(f"{cid}: empty text")
                continue
            if not isinstance(cs, (int, float)) or not isinstance(ce, (int, float)):
                errors.append(f"{cid}: start_s/end_s missing")
                continue
            if ce <= cs:
                errors.append(f"{cid}: end_s <= start_s")
            if cs < start - 0.06 or ce > end + 0.06:
                errors.append(f"{cid}: caption [{cs},{ce}] outside beat [{start},{end}]")
            if ce - cs < 0.3:
                warnings.append(f"{cid}: caption {ce - cs:.2f}s may be too short to read")
            if ce - cs > 4.0:
                warnings.append(f"{cid}: caption {ce - cs:.2f}s is long for one card")
            if prev_cap_end is not None and cs < prev_cap_end - 1e-3:
                errors.append(f"{cid}: overlaps previous caption")
            prev_cap_end = ce
            lines = [ln for ln in text.split("\n") if ln.strip()]
            if aspect == "9:16":
                words = len(text.split())
                if words > 3:
                    errors.append(f"{cid}: {words} words in a 9:16 card (max 3): '{text}'")
            else:
                if len(lines) > 2:
                    errors.append(f"{cid}: {len(lines)} lines in a 16:9 caption (max 2)")
                for ln in lines:
                    if len(ln) > 46:
                        warnings.append(f"{cid}: line of {len(ln)} chars may overflow: '{ln[:40]}...'")

        # graphics
        for g in b.get("graphics") or []:
            gs, ge = g.get("start_s"), g.get("end_s")
            if not isinstance(gs, (int, float)) or not isinstance(ge, (int, float)) or ge <= gs:
                errors.append(f"{wid}: graphic needs numeric start_s < end_s")
            if not g.get("type"):
                errors.append(f"{wid}: graphic.type missing")

        # sfx
        for s in b.get("sfx") or []:
            sfx_count += 1
            if not s.get("name"):
                errors.append(f"{wid}: sfx.name missing")
            at = s.get("at_s")
            if not isinstance(at, (int, float)):
                errors.append(f"{wid}: sfx.at_s missing")
            elif at < start - 0.3 or at > end + 0.3:
                warnings.append(f"{wid}: sfx at {at:.2f}s sits outside its beat [{start},{end}]")

        total_dur = end

    # style DNA structural check
    dna = (timeline.get("style_dna") or {}).get("constraints")
    if dna is not None:
        if not isinstance(dna, dict) or not dna:
            errors.append("style_dna.constraints must be a non-empty object")
        else:
            for key, rule in dna.items():
                if not isinstance(rule, dict):
                    errors.append(f"style_dna.{key}: rule must be an object")
                    continue
                for req in ("field", "comparator", "threshold"):
                    if req not in rule:
                        errors.append(f"style_dna.{key}: missing '{req}'")
                comp = rule.get("comparator")
                if comp not in ALLOWED_COMPARATORS:
                    errors.append(f"style_dna.{key}: comparator '{comp}' not in {sorted(ALLOWED_COMPARATORS)}")

    return {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "summary": {
            "beats": len(beats), "duration_s": round(total_dur, 3),
            "fps": fps, "aspect": aspect, "captions": cap_count, "sfx": sfx_count,
            "avg_beat_s": round(total_dur / max(len(beats), 1), 3),
            "max_beat_s": round(max((b["end_s"] - b["start_s"] for b in beats), default=0), 3),
        },
    }


def main():
    ap = argparse.ArgumentParser(description="edit.it timeline linter")
    ap.add_argument("--timeline", required=True)
    ap.add_argument("--clips", default=None, help="footage folder (verifies clip names)")
    ap.add_argument("--intake", default=None, help="work/intake.json (verifies source ranges)")
    ap.add_argument("--out", default=None, help="write JSON report here")
    ap.add_argument("--fps-expected", type=float, default=None)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    timeline = E.read_json(args.timeline)
    intake = E.read_json(args.intake) if args.intake else None
    res = lint(timeline, clips_dir=args.clips, intake=intake, fps_expected=args.fps_expected)
    if args.out:
        E.write_json(args.out, res)
    if not args.quiet:
        s = res.get("summary", {})
        print(f"timeline: {args.timeline}")
        print(f"beats={s.get('beats')} duration={s.get('duration_s')}s fps={s.get('fps')} "
              f"aspect={s.get('aspect')} captions={s.get('captions')} sfx={s.get('sfx')} "
              f"avg_beat={s.get('avg_beat_s')}s max_beat={s.get('max_beat_s')}s")
        for w in res["warnings"]:
            print("WARN:", w)
        for e in res["errors"]:
            print("ERROR:", e)
        print("LINT", "PASS" if res["ok"] else f"FAIL ({len(res['errors'])} errors, {len(res['warnings'])} warnings)")
    raise SystemExit(0 if res["ok"] else 1)


if __name__ == "__main__":
    main()
