#!/bin/bash
# The full matrix: 10 sequential builds per workload and config.
# CodeBuild ran only 1 to 3 MicroVM builds at once in my account (it refused more start-build calls
# for a while and kept others in QUEUED about 60 s), so the MicroVM configs run in two streams; EC2 and Lambda run in parallel.
set -u
PY=${PY:-python}
RUNS=${RUNS:-10}
$PY bench.py run quick   --runs $RUNS --configs ec2-arm-s ec2-arm-m ec2-x86-s lambda-4gb &
$PY bench.py run docker  --runs $RUNS --configs ec2-arm-s ec2-arm-m ec2-x86-s &
$PY bench.py run compile --runs $RUNS --configs ec2-arm-s ec2-arm-m &
( $PY bench.py run quick --runs $RUNS --configs mvm-1 && $PY bench.py run docker --runs $RUNS --configs mvm-1 &&
  $PY bench.py run compile --runs $RUNS --configs mvm-1 && $PY bench.py run compile --runs $RUNS --configs mvm-4 ) &
( $PY bench.py run quick --runs $RUNS --configs mvm-2 && $PY bench.py run docker --runs $RUNS --configs mvm-2 &&
  $PY bench.py run compile --runs $RUNS --configs mvm-2 && $PY bench.py run quick --runs $RUNS --configs mvm-4 &&
  $PY bench.py run docker --runs $RUNS --configs mvm-4 ) &
wait
