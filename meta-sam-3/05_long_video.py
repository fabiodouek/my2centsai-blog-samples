"""Test 5: a long clip. Track one concept through the whole video in one session, then the same with
Meta's memory options, then in chunks, and record how far each gets and the peak GPU memory.

usage: python 05_long_video.py VIDEO --mode whole|evict|offload|chunks [--prompt person] [--max-objects 16]
           [--version sam3] [--chunk-seconds 20]

whole    one session, default settings
evict    one session, evict_cached_frame_outputs=True (drop each frame's outputs after it is yielded)
offload  evict, plus the decoded frames kept in CPU memory (offload_video_to_cpu=True)
chunks   evict, on chunks of --chunk-seconds cut with PyAV; object IDs restart in every chunk
"""

import argparse
import gc
import os
import resource
import tempfile
import time
from pathlib import Path

import av
import torch

from common import bf16, gpu, load_video_predictor, peak_gib, save, track


def cut(video, seconds):
    """Split VIDEO into chunks of SECONDS (re-encoded, so every chunk starts on a keyframe)."""
    src = av.open(video)
    vs = src.streams.video[0]
    fps = vs.average_rate
    per = int(round(float(fps) * seconds))
    tmp = Path(tempfile.mkdtemp())
    paths, dst, st = [], None, None
    for i, frame in enumerate(src.decode(vs)):
        if i % per == 0:
            if dst:
                for p in st.encode():
                    dst.mux(p)
                dst.close()
            paths.append(tmp / f"chunk{len(paths):03d}.mp4")
            dst = av.open(str(paths[-1]), "w")
            st = dst.add_stream("libx264", rate=fps)
            st.width, st.height, st.pix_fmt = frame.width, frame.height, "yuv420p"
        for p in st.encode(frame.reformat(format="yuv420p")):
            dst.mux(p)
    for p in st.encode():
        dst.mux(p)
    dst.close()
    src.close()
    return paths


def host_gib():
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 2**20, 1)  # Linux: KiB


def run_session(pred, video, prompt, evict, offload, state):
    for f, ids, _ in track(pred, video, prompt, evict=evict, offload_video=offload):
        state["frames"] += 1
        state["objects"].update((state["chunk"], i) for i in ids)
        if state["frames"] % 240 == 0:
            print(f"  frame {state['frames']:5d}  {time.perf_counter() - state['t0']:6.1f} s  "
                  f"peak GPU {peak_gib()} GiB  host {host_gib()} GiB", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--mode", required=True, choices=["whole", "evict", "offload", "chunks"])
    ap.add_argument("--prompt", default="person")
    ap.add_argument("--max-objects", type=int, default=16)
    ap.add_argument("--version", default="sam3")
    ap.add_argument("--chunk-seconds", type=float, default=20)
    args = ap.parse_args()

    pred = load_video_predictor(args.version, max_objects=args.max_objects)
    torch.cuda.reset_peak_memory_stats()
    state = {"frames": 0, "objects": set(), "chunk": 0, "t0": time.perf_counter()}
    res = {**gpu(), "video": Path(args.video).name, "mode": args.mode, "version": args.version,
           "prompt": args.prompt, "cap": args.max_objects}
    try:
        with bf16():
            if args.mode == "chunks":
                chunks = cut(args.video, args.chunk_seconds)
                res["chunks"] = len(chunks)
                for k, c in enumerate(chunks):
                    state["chunk"] = k
                    run_session(pred, str(c), args.prompt, True, False, state)
                    os.remove(c)
            else:
                run_session(pred, args.video, args.prompt, args.mode != "whole", args.mode == "offload", state)
        res["result"] = "completed"
    except torch.OutOfMemoryError as e:
        res["result"] = "CUDA out of memory"
        res["error"] = str(e).splitlines()[0][:200]
    res.update(frames=state["frames"], seconds=round(time.perf_counter() - state["t0"], 1),
               objects=len(state["objects"]), peak_gib=peak_gib(), host_peak_gib=host_gib())
    res["fps"] = round(res["frames"] / res["seconds"], 2) if res["seconds"] else 0
    print(f"{args.mode}: {res['result']} after {res['frames']} frames, {res['seconds']} s "
          f"({res['fps']} fps), peak GPU {res['peak_gib']} GiB, host {res['host_peak_gib']} GiB", flush=True)
    save(f"05_{args.mode}_{res['gpu'].split()[-1]}.json", res)
    del pred
    gc.collect()


if __name__ == "__main__":
    main()
