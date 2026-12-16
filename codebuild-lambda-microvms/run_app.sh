#!/bin/bash
# The real-app matrix: 10 sequential PetClinic builds per type. EC2 types run in parallel; the 1 and 2 vCPU
# MicroVM bases run together, then the 4 vCPU base alone (in my account a second 4 vCPU build waited in QUEUED).
set -u
PY=${PY:-python}
RUNS=${RUNS:-10}
$PY bench.py run app --runs $RUNS --configs ec2-arm-s ec2-arm-m &
( $PY bench.py run app --runs $RUNS --configs mvm-1 mvm-2 && $PY bench.py run app --runs $RUNS --configs mvm-4 ) &
wait
