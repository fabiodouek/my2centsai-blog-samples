"""Test 4: where concept prompts break. Each case is an image, a phrase, and what a person would expect;
the script prints what SAM 3 returned and saves an overlay for every case that found something.

usage: python 04_failure_modes.py cases.json
cases.json: [{"image": "street.jpg", "prompt": "bicycle", "kind": "baseline", "expect": "the bikes on the left"}, ...]
"""

import json
import sys
from pathlib import Path

from PIL import Image

from common import OUT, bf16, gpu, load_image_model, peak_gib, save

sys.path.insert(0, str(Path(__file__).parent))
overlay = __import__("01_image_concepts").overlay


def main():
    cases = json.loads(Path(sys.argv[1]).read_text())
    base = Path(sys.argv[1]).parent
    proc = load_image_model()
    states, rows = {}, []
    with bf16():
        for i, c in enumerate(cases):
            img_path = base / c["image"]
            if c["image"] not in states:
                img = Image.open(img_path).convert("RGB")
                states[c["image"]] = (img, proc.set_image(img))
            img, state = states[c["image"]]
            out = proc.set_text_prompt(state=state, prompt=c["prompt"])
            scores = [round(float(s), 3) for s in out["scores"]]
            row = {**c, "count": len(scores), "scores": scores[:10]}
            if scores:
                png = OUT / f"fail_{i:02d}_{c['prompt'].replace(' ', '_')[:40]}.png"
                overlay(img, out["masks"].cpu().numpy(), png)
                row["overlay"] = png.name
            rows.append(row)
            print(f"[{c['kind']:12}] {c['image']:14} {c['prompt']!r:46} -> {len(scores):3d}  {scores[:5]}   expect: {c['expect']}")
    save("04_failure_modes.json", {**gpu(), "cases": rows, "peak_gib": peak_gib()})


if __name__ == "__main__":
    main()
