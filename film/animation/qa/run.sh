#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
python3 measure.py
g++ -I.. -O2 -std=c++17 metrics.cpp -l:libcairo.so.2 -o metrics
./metrics 2> trajectories.log | tee result.txt
grep -q 'crossing=0 changingRelativeCoords=0' result.txt
