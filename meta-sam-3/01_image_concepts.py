"""Test 1: concept prompts on still images. How long does encoding an image take, how long each extra
prompt on the same image takes, and what comes back (count and scores) for each phrase.

usage: python 01_image_concepts.py IMAGE "prompt one" "prompt two" ... [--repeat 5]
"""

import argparse
import statistics
from pathlib import Path

import numpy as np
from PIL import Image

from common import OUT, Timer, bf16, gpu, load_image_model, peak_gib, save

PALETTE = [(232, 168, 56), (57, 135, 229), (220, 80, 90), (80, 190, 120), (170, 110, 220), (240, 220, 80)]


def overlay(img: Image.Image, masks, path: Path):
    """Tint each instance in its own colour and save a PNG."""
    a = np.asarray(img).astype(np.float32)
    for i, m in enumerate(masks):
        m = m.squeeze().astype(bool)
        a[m] = a[m] * 0.45 + np.array(PALETTE[i % len(PALETTE)]) * 0.55
    Image.fromarray(a.clip(0, 255).astype(np.uint8)).save(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("prompts", nargs="+")
    ap.add_argument("--repeat", type=int, default=5)
    args = ap.parse_args()

    with Timer() as t:
        proc = load_image_model()
    img = Image.open(args.image).convert("RGB")
    res = {**gpu(), "image": Path(args.image).name, "size": img.size, "load_s": round(t.s, 1), "prompts": []}

    with bf16():
        for _ in range(2):  # warm-up: first calls compile kernels
            proc.set_text_prompt(state=proc.set_image(img), prompt=args.prompts[0])
        enc = []
        for _ in range(args.repeat):
            with Timer() as t:
                state = proc.set_image(img)
            enc.append(t.s)
        res["encode_ms"] = round(statistics.median(enc) * 1000, 1)
        print(f"{res['image']} {img.size}: image encoding {res['encode_ms']} ms (median of {args.repeat})")
        for p in args.prompts:
            times = []
            for _ in range(args.repeat):
                with Timer() as t:
                    out = proc.set_text_prompt(state=state, prompt=p)
                times.append(t.s)
            scores = [round(float(s), 3) for s in out["scores"]]
            row = {"prompt": p, "prompt_ms": round(statistics.median(times) * 1000, 1), "count": len(scores),
                   "scores": scores[:12]}
            res["prompts"].append(row)
            print(f"  {p!r:42} {row['prompt_ms']:7.1f} ms  {row['count']:3d} found  {scores[:6]}")
            if len(scores):
                overlay(img, out["masks"].cpu().numpy(), OUT / f"img_{Path(args.image).stem}_{p.replace(' ', '_')}.png")
    res["peak_gib"] = peak_gib()
    print(f"peak GPU memory {res['peak_gib']} GiB")
    save(f"01_{Path(args.image).stem}.json", res)


if __name__ == "__main__":
    main()
