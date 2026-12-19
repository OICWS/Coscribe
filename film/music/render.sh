#!/usr/bin/env bash
set -euo pipefail
base=$(cd "$(dirname "$0")" && pwd)
tmp=$(mktemp -d)
trap 'rm -f "$tmp/mix.wav" "$tmp/print.wav"; rmdir "$tmp"' EXIT
python3 -B "$base/nocturne.py" "$tmp/mix.wav"
python3 -B "$base/master.py" "$tmp/mix.wav" "$tmp/print.wav"
ffmpeg -v error -y -i "$tmp/print.wav" -c:a pcm_s24le "${1:-Night-Post.wav}"
