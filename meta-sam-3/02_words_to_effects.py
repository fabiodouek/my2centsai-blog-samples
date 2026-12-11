"""Test 2: a words-to-effects renderer. Each rule names a concept and the effects to apply to it; SAM 3
tracks every match through the clip and the effects are drawn on the original frames.

usage: python 02_words_to_effects.py VIDEO "person=spotlight+outline" "car=pixelate" -o out.mp4
           [--version sam3] [--max-objects 50]

Effects: blur, pixelate, tint, outline, trail (the object's recent masks, fading), spotlight (darkens
everything that matches no rule with a spotlight). Rules are applied in order.
"""

import argparse
import time
from collections import defaultdict, deque

import av
import cv2
import numpy as np

from common import bf16, gpu, load_video_predictor, peak_gib, save, track

COLORS = [(56, 168, 232), (229, 135, 57), (90, 80, 220), (120, 190, 80), (220, 110, 170), (80, 220, 240)]  # BGR
EFFECTS = {"blur", "pixelate", "tint", "outline", "trail", "spotlight"}


def parse(rule: str):
    concept, _, fx = rule.partition("=")
    fx = [f.strip() for f in fx.split("+") if f.strip()]
    bad = set(fx) - EFFECTS
    if not concept or not fx or bad:
        raise SystemExit(f"bad rule {rule!r}: use concept=effect[+effect], effects {sorted(EFFECTS)}")
    return concept.strip(), fx


def collect(pred, video, concept, size):
    """{frame: {obj_id: mask}} for one concept, masks resized to the video's size."""
    out = defaultdict(dict)
    for f, ids, masks in track(pred, video, concept, evict=True):
        if masks is None:
            continue
        for oid, m in zip(ids, masks):
            m = m.squeeze()
            if m.shape[::-1] != size:
                m = cv2.resize(m.astype(np.uint8), size, interpolation=cv2.INTER_NEAREST)
            out[f][oid] = m.astype(bool)
    return out


def pixelate(img, k=18):
    h, w = img.shape[:2]
    return cv2.resize(cv2.resize(img, (max(1, w // k), max(1, h // k)), interpolation=cv2.INTER_LINEAR),
                      (w, h), interpolation=cv2.INTER_NEAREST)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("rules", nargs="+")
    ap.add_argument("-o", "--out", default="effects.mp4")
    ap.add_argument("--version", default="sam3")
    ap.add_argument("--max-objects", type=int, default=50)
    args = ap.parse_args()
    rules = [parse(r) for r in args.rules]

    src = av.open(args.video)
    vs = src.streams.video[0]
    size = (vs.codec_context.width, vs.codec_context.height)
    fps = vs.average_rate

    t0 = time.perf_counter()
    pred = load_video_predictor(args.version, max_objects=args.max_objects)
    tracks, counts = [], {}
    with bf16():
        for concept, _ in rules:
            t = time.perf_counter()
            tr = collect(pred, args.video, concept, size)
            n = len({o for f in tr.values() for o in f})
            counts[concept] = n
            print(f"{concept!r}: {n} objects tracked over {len(tr)} frames in {time.perf_counter() - t:.1f} s", flush=True)
            tracks.append(tr)
    t_track = time.perf_counter() - t0

    dst = av.open(args.out, "w")
    st = dst.add_stream("libx264", rate=fps)
    st.width, st.height, st.pix_fmt = size[0], size[1], "yuv420p"
    st.options = {"crf": "20"}
    history = defaultdict(lambda: deque(maxlen=12))  # (rule, obj) -> recent masks, for trails
    t = time.perf_counter()
    for i, frame in enumerate(src.decode(vs)):
        img = frame.to_ndarray(format="bgr24")
        base = img.copy()
        lit = np.zeros(img.shape[:2], bool)
        for r, ((concept, fx), tr) in enumerate(zip(rules, tracks)):
            objs = tr.get(i, {})
            union = np.zeros(img.shape[:2], bool)
            for m in objs.values():
                union |= m
            if "spotlight" in fx:
                lit |= union
            if "blur" in fx:
                img[union] = cv2.GaussianBlur(base, (0, 0), 14)[union]
            if "pixelate" in fx:
                img[union] = pixelate(base)[union]
            if "tint" in fx:
                img[union] = (img[union] * 0.5 + np.array(COLORS[r % len(COLORS)]) * 0.5).astype(np.uint8)
            if "trail" in fx:
                for oid, m in objs.items():
                    history[(r, oid)].append(m)
                    for k, old in enumerate(list(history[(r, oid)])[:-1]):
                        a = 0.08 + 0.3 * k / 12
                        sel = old & ~m
                        img[sel] = (img[sel] * (1 - a) + np.array(COLORS[oid % len(COLORS)]) * a).astype(np.uint8)
            if "outline" in fx:
                for oid, m in objs.items():
                    cs, _ = cv2.findContours(m.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                    cv2.drawContours(img, cs, -1, COLORS[oid % len(COLORS)], 3)
        if any("spotlight" in fx for _, fx in rules):
            img[~lit] = (img[~lit] * 0.28).astype(np.uint8)
        out = av.VideoFrame.from_ndarray(img, format="bgr24")
        for p in st.encode(out):
            dst.mux(p)
    for p in st.encode():
        dst.mux(p)
    dst.close()
    src.close()
    res = {**gpu(), "video": args.video, "rules": args.rules, "objects": counts, "frames": i + 1,
           "track_s": round(t_track, 1), "render_s": round(time.perf_counter() - t, 1), "peak_gib": peak_gib(),
           "out": args.out}
    print(f"rendered {i + 1} frames to {args.out}: tracking {res['track_s']} s (incl. model load), "
          f"drawing {res['render_s']} s, peak GPU {res['peak_gib']} GiB")
    save("02_effects.json", res)


if __name__ == "__main__":
    main()
