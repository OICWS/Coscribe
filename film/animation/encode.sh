#!/usr/bin/env bash
set -euo pipefail
frames=$1
audio=$2
out=$3
mkdir -p "$out"
export LC_ALL=C
quality=17
# One generation from the uncompressed plates for both encodes.
h264=(-c:v libx264 -profile:v high -preset medium -tune film -pix_fmt yuv420p -colorspace bt709 -color_trc bt709 -color_primaries bt709 -color_range tv -c:a aac -ar 48000 -movflags +faststart -metadata title="Coscribe | Midnight Letter")
ffmpeg -y -hide_banner -loglevel warning -stats -framerate 24 -start_number 0 -i "$frames/f%04d.ppm" -i "$audio" \
 -filter_complex_threads 2 \
 -filter_complex "[0:v]split=2[h][l];[h]scale=w=1920:h=960:out_color_matrix=bt709:out_range=tv:flags=lanczos+accurate_rnd+full_chroma_int,format=yuv420p,setsar=1[hi];[l]scale=w=1280:h=640:out_color_matrix=bt709:out_range=tv:flags=lanczos+accurate_rnd+full_chroma_int,format=yuv420p,setsar=1[lo]" \
 -map "[hi]" -map 1:a:0 "${h264[@]}" -threads 4 -crf "$quality" -b:a 320k "$out/Coscribe-Midnight-Letter.mp4" \
 -map "[lo]" -map 1:a:0 "${h264[@]}" -threads 2 -crf 20 -b:a 224k "$out/Preview.mp4"
