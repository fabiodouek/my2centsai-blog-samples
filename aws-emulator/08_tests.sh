#!/usr/bin/env bash
# Run the order service's tests. The session fixture starts its own emulator on a free port and
# stops it at the end, so this needs no running emulator and no AWS account.
set -euo pipefail
cd "$(dirname "$0")"
python -m pytest tests -v --no-header --durations=3 -p no:cacheprovider "$@"
