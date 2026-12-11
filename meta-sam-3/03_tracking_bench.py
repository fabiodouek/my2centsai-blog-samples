"""Test 3: SAM 3 against SAM 3.1 on one clip: frames per second and peak GPU memory when tracking
1, 4, 16 and 32 objects. The prompt is one concept ("person" on a busy crossing finds about 50), and the
object cap decides how many are tracked.

usage: python 03_tracking_bench.py VIDEO [--prompt person] [--objects 1 4 16 32] [--versions sam3 sam3.1]
"""

import argparse
import gc
from pathlib import Path

import torch

from common import Timer, bf16, gpu, head_clip, load_video_predictor, peak_gib, save, track


def run(version, video, prompt, n, warm):
    pred = load_video_predictor(version, max_objects=n)
    with bf16():
        # warm-up on a short clip, so kernel compilation isn't counted. (Not max_frame_num_to_track: with
        # SAM 3.1 it fails with an IndexError in the multiplex detector's frame batching.)
        for _ in track(pred, warm, prompt, evict=True):
            pass
        torch.cuda.reset_peak_memory_stats()
        frames, ids = 0, set()
        with Timer() as t:
            for _, obj_ids, _ in track(pred, video, prompt, evict=True):
                frames += 1
                ids.update(obj_ids)
    row = {"version": version, "cap": n, "frames": frames, "seconds": round(t.s, 1),
           "fps": round(frames / t.s, 2), "objects": len(ids), "peak_gib": peak_gib()}
    print(f"{version:7} cap {n:3d}: {frames} frames in {row['seconds']:6.1f} s = {row['fps']:6.2f} fps, "
          f"{row['objects']:3d} objects, peak {row['peak_gib']} GiB", flush=True)
    del pred
    gc.collect()
    torch.cuda.empty_cache()
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--prompt", default="person")
    ap.add_argument("--objects", type=int, nargs="+", default=[1, 4, 16, 32])
    ap.add_argument("--versions", nargs="+", default=["sam3", "sam3.1"])
    args = ap.parse_args()
    res = {**gpu(), "video": Path(args.video).name, "prompt": args.prompt, "runs": []}
    warm = head_clip(args.video, 32)
    for v in args.versions:
        for n in args.objects:
            try:
                res["runs"].append(run(v, args.video, args.prompt, n, warm))
            except torch.OutOfMemoryError as e:
                print(f"{v:7} cap {n:3d}: CUDA out of memory ({str(e).splitlines()[0][:120]})", flush=True)
                res["runs"].append({"version": v, "cap": n, "error": "OOM"})
                gc.collect()
                torch.cuda.empty_cache()
            except Exception as e:  # record it and go on with the next configuration
                print(f"{v:7} cap {n:3d}: {type(e).__name__}: {str(e)[:160]}", flush=True)
                res["runs"].append({"version": v, "cap": n, "error": f"{type(e).__name__}: {str(e)[:160]}"})
                gc.collect()
                torch.cuda.empty_cache()
    save(f"03_bench_{res['gpu'].split()[-1]}.json", res)


if __name__ == "__main__":
    main()
