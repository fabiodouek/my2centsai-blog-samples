# CodeBuild on Lambda MicroVM compute vs EC2

Benchmark for the my2cents.ai deep dive [AWS CodeBuild on Lambda MicroVMs: Hands-On with Build Time and Cost vs EC2](https://my2cents.ai/deep-dive/codebuild-lambda-microvms).

It runs the same real builds on CodeBuild's three kinds of compute (on-demand EC2, Lambda Event Function and the new Lambda MicroVM, launched on 14 December 2026), reads each build's phases, and prices each build with the list price and the billing rule of its mode.

Video walkthrough: https://youtu.be/CiTQe3w_ocE

## What's here

| File | What it does |
|---|---|
| `bench.py` | `setup` (role + one project per workload and compute type), `run` (N sequential builds per type, types in parallel), `burst` (N builds at once), `report` (medians) |
| `pricing.py` | us-east-1 list prices and each mode's billing rule (EC2 per minute from submit; Lambda per second from submit; MicroVM per second from provisioning, 60 s minimum, base plus use above it) |
| `buildspecs/` | the four workloads (`quick.yml` unit tests of Click 8.5.1, `docker.yml` a Flask image build, `compile.yml` CPython 3.13.11 with `make -j$(nproc)`, `app.yml` Spring PetClinic at a pinned commit with `./mvnw -B package`, its two container-based database tests left out), plus `sampler.py`, which logs busy vCPUs and used memory every second inside the build, and `summary.py`, which prints the use above the base |
| `charts.py` | the post's charts (dark and light) from `results/runs.jsonl` |
| `cleanup.py` | deletes every `m2c-bench-*` project, its log group and the role |
| `demo/` | the Level 200 demo: the buildspec, the role's trust and logs policies |
| `results/runs.jsonl` | every build I ran, one JSON record each (`seq-*` is the 10-run matrix) |

## Run it

Needs Python 3.12+, AWS credentials allowed to manage CodeBuild projects, CloudWatch Logs and one IAM role, and an account whose MicroVM build quota isn't 0 (mine was 0 in one account: "Cannot have more than 0 builds in queue for the account").

```bash
uv venv .venv && uv pip install --python .venv/bin/python -r requirements.txt
export AWS_REGION=us-east-1             # MicroVM is in 21 Regions; prices in pricing.py are us-east-1
.venv/bin/python bench.py setup
.venv/bin/python bench.py run quick --runs 10
.venv/bin/python bench.py run compile --runs 10 --configs ec2-arm-s mvm-1 mvm-2
.venv/bin/python bench.py run app --runs 10 --configs ec2-arm-s mvm-1
.venv/bin/python bench.py burst quick --config mvm-2 --builds 10
.venv/bin/python bench.py report --test seq-
.venv/bin/python charts.py results/charts
.venv/bin/python cleanup.py
```

`run_all.sh` runs the first three workloads' matrix (about 45 minutes) and `run_app.sh` the real app's (about 35 minutes). It keeps the MicroVM types in two streams, because in my account CodeBuild ran only a few MicroVM builds at once (3 at the 1 vCPU base, 2 at the 2 vCPU base, 1 at the 4 vCPU base): it refused further `start-build` calls for a while (`bench.py` retries them) and kept others about 60 seconds in QUEUED. Ten builds asked for at once took about 5 minutes on MicroVM and 30 seconds on EC2.

The MicroVM values (`ARM_LAMBDA_MICROVM`, `BUILD_MICROVM_BASE_512MB|1GB|2GB|4GB|8GB`, image `aws/codebuild/amazonlinux-aarch64-lambda-microvm-standard:<runtime>`) weren't in the SDK models at launch; the API accepted them, and botocore passes them through.

## Results (us-east-1, 10 runs per cell, medians)

| Workload | Compute | Start | BUILD | Billed | Cost |
|---|---|---|---|---|---|
| Unit tests | EC2 arm1.small | 3 s | 18.5 s | 60 s | $0.0034 |
| | MicroVM base 1 vCPU | 7 s | 16.5 s | 60 s | $0.0025 |
| | MicroVM base 2 vCPU | 5 s | 9 s | 60 s | $0.0050 |
| | Lambda Event Function 4 GB | 2 s | 15 s | 21 s | $0.00084 |
| Docker build | EC2 arm1.small | 6 s | 8 s | 60 s | $0.0034 |
| | MicroVM base 1 vCPU | 7.5 s | 6 s | 60 s | $0.0025 |
| Compile CPython | EC2 arm1.small | 3 s | 136.5 s | 180 s | $0.0102 |
| | EC2 arm1.medium | 3 s | 78 s | 120 s | $0.0140 |
| | MicroVM base 1 vCPU | 5 s | 90 s | 96 s | $0.0092 |
| | MicroVM base 2 vCPU | 5 s | 58 s | 67 s | $0.0100 |
| Real app (PetClinic) | EC2 arm1.small | 3.5 s | 50 s | 60 s | $0.0034 |
| | EC2 arm1.medium | 3 s | 41 s | 60 s | $0.0070 |
| | MicroVM base 1 vCPU | 7.5 s | 49.5 s | 61 s | $0.0041 |
| | MicroVM base 2 vCPU | 7.5 s | 51.5 s | 61.5 s | $0.0059 |

The full table, with x86 and the 4 vCPU base, is `bench.py report --test seq-`. A MicroVM build sees its peak (`nproc` 4 at a 1 vCPU base), so `make -j$(nproc)` uses the burst. The burst part of a MicroVM cost is an estimate from the in-build sampler (vCPU-seconds above the base times the rate): AWS doesn't document how it meters it. The 230 matrix builds cost $1.57 at list price.
