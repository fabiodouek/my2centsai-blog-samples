# Meta SAM 3: concept prompts on one GPU

Companion code for [Meta SAM 3: Type a Word, Track Every Match, from the Playground to an L40S](https://my2cents.ai/deep-dive/meta-sam-3).

Video walkthrough: https://youtu.be/e1pUFEJdcno

SAM 3 (Segment Anything Model 3) takes a short noun phrase such as `person` or `yellow school bus` and returns a mask, a box, a score and an ID for every match in an image, then tracks them through a video. These scripts run Meta's open-source code on one NVIDIA GPU and measure what the post reports.

| Script | What it does |
|---|---|
| `01_image_concepts.py IMAGE PROMPT...` | Encodes an image once, runs each prompt on the cached features, and prints the time per prompt, the number of matches and their scores. Writes an overlay PNG per prompt. |
| `02_words_to_effects.py VIDEO RULE...` | Rules like `person=spotlight+outline` or `car=pixelate`: tracks each concept with SAM 3 and draws the effects (`blur`, `pixelate`, `tint`, `outline`, `trail`, `spotlight`) into a new MP4. |
| `03_tracking_bench.py VIDEO` | Frames per second and peak GPU memory for SAM 3 and SAM 3.1 (Object Multiplex), with the tracker capped at 1, 4, 16 and 32 objects. |
| `04_failure_modes.py` | The 20 prompts in `cases.json` (absent concepts, small objects, attributes, negation, relations, long phrases, parts) and what came back. |
| `05_long_video.py VIDEO --mode M` | A long video four ways: `whole` (the default session), `evict` (drop each frame's outputs once read), `offload` (evict, with the decoded frames kept in CPU memory) and `chunks` (20-second pieces, each its own session). |
| `common.py` | Model loading, the tracking loop, timers and the two workarounds below. |
| `sagemaker/run_job.py` | Runs any of the above as a SageMaker training job, for an AWS account with no EC2 GPU quota. |

## Requirements

- An NVIDIA GPU with 16 GB or more, Linux, Python 3.12, PyTorch 2.7 or later with CUDA 12.6 or later. Tested on an L40S (48 GB, `ml.g6e.xlarge`) and an L4 (24 GB, `ml.g6.xlarge`) with the AWS PyTorch 2.8 training image.
- Access to the gated checkpoints: request it on [facebook/sam3](https://huggingface.co/facebook/sam3) (and [facebook/sam3.1](https://huggingface.co/facebook/sam3.1) for the multiplex tracker), then `hf auth login`. Or download `sam3.pt` and `sam3.1_multiplex.pt` once and point `SAM3_CKPT_DIR` at the folder.
- `ffmpeg`, for `get_media.sh`.

## Setup

```bash
bash setup.sh          # clones facebookresearch/sam3 at a fixed commit and installs it, plus what the tests need
bash get_media.sh      # downloads the public-domain and CC-licensed test media from Wikimedia Commons into media/
```

`setup.sh` pins `setuptools<81` (sam3 still imports `pkg_resources`) and installs `pycocotools`, which sam3 imports without declaring it.

## Run

```bash
python 01_image_concepts.py media/street.jpg person car bicycle "traffic light" handbag
python 02_words_to_effects.py media/toronto10.mp4 person=spotlight+outline car=pixelate -o effects.mp4
python 03_tracking_bench.py media/toronto10.mp4
python 04_failure_modes.py
for m in whole evict offload chunks; do python 05_long_video.py media/long136.mp4 --mode $m; done
```

Each script writes a JSON file to `results/` (or `$OUT`).

### On SageMaker

```bash
python sagemaker/run_job.py --bucket <bucket> --role <SageMaker execution role ARN> \
  --instance ml.g6e.xlarge --ckpt-s3 s3://<bucket>/sam3-ckpt \
  python 03_tracking_bench.py media/toronto10.mp4
```

It uploads this folder, starts a training job on the PyTorch 2.8 image, runs `setup.sh` and the command, streams the log and prints where the results are. The job stops when the command ends. Delete the job's S3 prefix when you're done.

## Two workarounds in `common.py`

- **SAM 3.1 and `offload_state_to_cpu`**: on the pinned commit, `build_sam3_predictor(version="sam3.1")` fails with `init_state() got an unexpected keyword argument 'offload_state_to_cpu'` ([issue #544](https://github.com/facebookresearch/sam3/issues/544)). `common.py` wraps `init_state` to drop the argument.
- **SAM 3.1 and `max_frame_num_to_track`**: propagating with a frame limit raises `IndexError` in the multiplex detector, so the benchmark warms up on a 32-frame copy of the clip instead of a limited run.

## Media

| File | Source | License |
|---|---|---|
| `toronto10.mp4`, `street.jpg` | Yonge-Dundas Square, Toronto, by Raysonho @ Open Grid Scheduler / Grid Engine | CC0 |
| `long136.mp4` | the Toronto clip, then Ljubljana by Sounds of Changes (CC BY 3.0) | as each source |
| `hydrant.jpg` | WindBorneListener | CC0 |
| `converse.jpg` | Lesekreis | CC0 |
| `camera.jpg` | James Bold | CC0 |

`get_media.sh` downloads them from Wikimedia Commons; they are not stored in this repository.
