# Timeline JSON schema (v1)

One timeline file = one deliverable aspect. Write two from one edit plan:
`work/timeline_long.json` (16:9, 1920×1080 @ 60) and `work/timeline_short.json`
(9:16, 1080×1920 @ 60). Lint with `editit_lint.py` — 0 errors blocks build.

All times are **seconds on the output timeline**, absolute, frame-quantised
(multiples of 1/60). Beats are contiguous: beat N+1 `start_s` == beat N `end_s`.

```json
{
  "version": 1,
  "meta": {"fps": 60, "width": 1920, "height": 1080, "aspect": "16:9", "title": "ONE DAY, ONE EDIT"},
  "style_dna": {"constraints": { ...see style_dna.schema.json... }},
  "acts": [{"name": "hook", "start_s": 0, "end_s": 9, "min_lufs": -18, "max_lufs": -11}],
  "beats": [
    {
      "id": "b01",
      "start_s": 0.0, "end_s": 3.2,
      "kind": "speech",
      "source": {"clip": "2.mp4", "in_s": 37.36, "out_s": 40.56, "audio": true},
      "focus_x": 0.45, "focus_y": 0.5,
      "fit": "crop",
      "grade": {"exposure": 0.15, "contrast": 1.05, "gamma": 1.0, "saturation": 1.05},
      "captions": [
        {"start_s": 0.15, "end_s": 1.6, "text": "You all are welcome"},
        {"start_s": 1.7, "end_s": 3.05, "text": "to another vlog."}
      ],
      "graphics": [
        {"type": "chip", "start_s": 0.0, "end_s": 3.2, "text": "10:30 AM · MORNING"}
      ],
      "sfx": [
        {"name": "whoosh", "at_s": 0.0, "gain_db": -6}
      ],
      "notes": "cold open — pooja"
    }
  ]
}
```

## Fields

### meta (required)
| field | meaning |
|---|---|
| `fps` | timeline fps; 60 for FHD60 deliverables |
| `width`, `height` | output pixels; 16:9 → 1920×1080, 9:16 → 1080×1920 |
| `aspect` | `"16:9"` or `"9:16"` |
| `title` | project name (optional) |

### beats[] (required, non-empty)
| field | required | meaning |
|---|---|---|
| `id` | yes | unique, short (e.g. `b01`); names the conform files (`<id>.mp4`, `<id>.wav`) |
| `start_s`, `end_s` | yes | timeline seconds; `end_s` exclusive; frame-boundary multiples of 1/fps; contiguous from 0 |
| `kind` | yes | `speech` / `broll` / `photo` / `card` (only `speech` beats get per-beat RMS normalisation in the mixer) |
| `source.clip` | yes* | file name in `footage/` (*not needed for generated `card`/`text` beats) |
| `source.in_s`, `source.out_s` | yes* | source seconds; `out_s - in_s >= end_s - start_s` |
| `source.audio` | no (default true) | `false` → mixer gets silence for that beat even if the clip has audio |
| `focus_x`, `focus_y` | no (0.5) | where the subject sits (0..1) for 9:16 reframing; `crop` centers the crop on this point |
| `fit` | no (`crop`) | 9:16 fit: `crop` (scale to cover + crop) or `blurfill` (foreground fit width over blurred cover — screen recordings) |
| `grade` | no | per-beat grade intent (consumed by your burn script: exposure/contrast/gamma/saturation/temp) |
| `captions[]` | no | `{start_s, end_s, text}`; must sit inside the beat; no overlaps; 16:9 ≤ 2 lines (≤46 chars/line); 9:16 ≤ 3 words; duration ≥ 0.3 s |
| `graphics[]` | no | `{type, start_s, end_s, text}`; `type` e.g. chip / title / card / endcard / stat |
| `sfx[]` | no | `{name, at_s, gain_db}`; `name` resolves in `work/sfx/<name>.wav` (prefix match ok); place ~80 ms before the picture event |
| `notes` | no | intent, for your own rebuild |

### acts[] (optional)
Loudness-arc acts for the QA gate: `{name, start_s, end_s, min_lufs?, max_lufs?}`.
`editit_qc.py deliver` measures mean short-term LUFS inside each window.

### style_dna.constraints (optional but recommended)
`{ "<rule name>": {"field": "<metric>", "comparator": "<=|>=|==|range", "threshold": <value|[lo,hi]>} }`
See `style_dna.schema.json` for the metric fields measured by `editit_qc.py deliver`.

## Aspect notes (Flow A)
- `focus_x`: for a talking head find the face position in the source (0 = left edge,
  1 = right edge) and set per beat; verify on stills from `editit_conform.py beats`
  before continuing.
- Shortform beats are usually shorter than their longform source spans — same
  `in_s`/`out_s` source range is fine, copy per beat.
