#!/bin/bash
# Install Meta's SAM 3 code and what these tests need, on a Linux machine with an NVIDIA GPU and
# Python 3.12+ with PyTorch 2.7+ (CUDA 12.6+). Tested on the AWS PyTorch 2.8 training image
# (pytorch-training:2.8.0-gpu-py312-cu129-ubuntu22.04-sagemaker) on an L40S and an L4.
set -euo pipefail
SAM3_COMMIT=${SAM3_COMMIT:-931158ed160467ef343b345a2e7d6a413d61ac45}  # main on 2026-12-08
DIR=${SAM3_DIR:-$HOME/sam3}
[ -d "$DIR" ] || git clone -q https://github.com/facebookresearch/sam3.git "$DIR"
git -C "$DIR" checkout -q "$SAM3_COMMIT"
pip install -q -e "$DIR"
# - setuptools 81 removed pkg_resources, which sam3/model_builder.py imports
# - pycocotools is imported by sam3 but not declared as a dependency
pip install -q "setuptools<81" pycocotools einops psutil
# for these tests: video decoding and encoding, drawing
pip install -q av opencv-python-headless
python -c "import sam3.model_builder; print('sam3 imports OK')"
