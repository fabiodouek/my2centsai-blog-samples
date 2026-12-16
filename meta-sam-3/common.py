"""Shared helpers for the Meta SAM 3 tests: model loading, video tracking, timing and GPU memory.

Checkpoints are read from $SAM3_CKPT_DIR (sam3.pt and sam3.1_multiplex.pt) when they are there,
otherwise downloaded from the gated Hugging Face repos facebook/sam3 and facebook/sam3.1
(needs an approved request and a token that can read gated repos).
"""

import inspect
import json
import logging
import os
import time
from pathlib import Path

import torch

logging.getLogger().setLevel(logging.ERROR)

CKPT_DIR = Path(os.environ.get("SAM3_CKPT_DIR", "checkpoints"))
CKPT = {"sam3": "sam3.pt", "sam3.1": "sam3.1_multiplex.pt"}
OUT = Path(os.environ.get("OUT", "results"))
OUT.mkdir(parents=True, exist_ok=True)

torch.backends.cuda.matmul.allow_tf32 = True
torch.backends.cudnn.allow_tf32 = True


def ckpt(version: str):
    p = CKPT_DIR / CKPT[version]
    return str(p) if p.exists() else None


def gpu() -> dict:
    p = torch.cuda.get_device_properties(0)
    return {"gpu": p.name, "gpu_gib": round(p.total_memory / 2**30, 1), "torch": torch.__version__,
            "cuda": torch.version.cuda}


def peak_gib() -> float:
    return round(torch.cuda.max_memory_allocated() / 2**30, 2)


def bf16():
    # Meta's notebooks run everything under bf16 autocast; without it the fused kernels fail (sam3 issue #507)
    return torch.autocast("cuda", dtype=torch.bfloat16)


def load_image_model():
    from sam3.model_builder import build_sam3_image_model
    from sam3.model.sam3_image_processor import Sam3Processor

    path = ckpt("sam3")
    model = build_sam3_image_model(checkpoint_path=path, load_from_HF=path is None)
    return Sam3Processor(model)


def load_video_predictor(version: str, max_objects: int | None = None):
    """SAM 3 or SAM 3.1 video predictor, capped at max_objects tracked objects (None: the version's default)."""
    from sam3.model_builder import build_sam3_predictor

    kw = {"checkpoint_path": ckpt(version), "version": version}
    if version == "sam3.1":
        # FlashAttention 3 is a Hopper (H100) path; the L40S and L4 are Ada GPUs
        kw["use_fa3"] = False
        if max_objects:
            kw["max_num_objects"] = max_objects
    pred = build_sam3_predictor(**kw)
    model = pred.model
    if version == "sam3" and max_objects:
        model.max_num_objects = max_objects  # SAM 3's builder has no argument for it; the default is 10000
    # sam3 issue #544, still on main in Dec 2026: start_session passes offload_state_to_cpu, which the
    # SAM 3.1 (multiplex) init_state doesn't accept. Drop it, as the open fix PRs #543 and #627 do.
    init = model.init_state
    if "offload_state_to_cpu" not in inspect.signature(init).parameters:
        def init_state(*a, offload_state_to_cpu=None, **k):
            return init(*a, **k)
        model.init_state = init_state
    return pred


def track(pred, video: str, prompt: str, evict: bool = False, offload_video: bool = False,
          max_frames: int | None = None):
    """Start a session on `video`, prompt frame 0 with `prompt`, and yield (frame_index, obj_ids, masks)
    for every frame. masks is a bool array [n_objects, H, W] on the CPU."""
    r = pred.handle_request({"type": "start_session", "resource_path": video,
                             "offload_video_to_cpu": offload_video})
    sid = r["session_id"]
    try:
        pred.handle_request({"type": "add_prompt", "session_id": sid, "frame_index": 0, "text": prompt})
        req = {"type": "propagate_in_video", "session_id": sid}
        if evict:
            req["evict_cached_frame_outputs"] = True  # drop each frame's outputs once yielded (Sep 2026)
        if max_frames:
            req["max_frame_num_to_track"] = max_frames
        for resp in pred.handle_stream_request(req):
            o = resp.get("outputs", resp)
            ids = [int(i) for i in o.get("out_obj_ids", [])]
            masks = o.get("out_binary_masks")
            if masks is not None and hasattr(masks, "cpu"):
                masks = masks.cpu().numpy()
            yield int(resp.get("frame_index", -1)), ids, masks
    finally:
        pred.handle_request({"type": "close_session", "session_id": sid})


class Timer:
    def __enter__(self):
        torch.cuda.synchronize()
        self.t = time.perf_counter()
        return self

    def __exit__(self, *exc):
        torch.cuda.synchronize()
        self.s = time.perf_counter() - self.t


def head_clip(video: str, frames: int) -> str:
    """The first FRAMES frames of VIDEO as a new MP4 (for warm-up runs)."""
    import tempfile

    import av

    out = Path(tempfile.mkdtemp()) / "head.mp4"
    src = av.open(video)
    vs = src.streams.video[0]
    dst = av.open(str(out), "w")
    st = dst.add_stream("libx264", rate=vs.average_rate)
    st.width, st.height, st.pix_fmt = vs.codec_context.width, vs.codec_context.height, "yuv420p"
    for i, frame in enumerate(src.decode(vs)):
        if i >= frames:
            break
        for p in st.encode(frame.reformat(format="yuv420p")):
            dst.mux(p)
    for p in st.encode():
        dst.mux(p)
    dst.close()
    src.close()
    return str(out)


def save(name: str, data) -> Path:
    p = OUT / name
    p.write_text(json.dumps(data, indent=2))
    print(f"wrote {p}")
    return p
