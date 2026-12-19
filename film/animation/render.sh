#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
jobs="${JOBS:-4}"
mkdir -p frames
bash build
bash run 0 2280 frames "$jobs" 1920 6
