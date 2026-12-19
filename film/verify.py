"""Verify the archive from the film directory. Takes an optional master MP4."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import numpy as np


def read(*args):
    return subprocess.check_output(args)


def pcm(path, signed24=False):
    fmt = "s24le" if signed24 else "f32le"
    data = read("ffmpeg", "-v", "error", "-xerror", "-i", str(path), "-map", "0:a:0", "-f", fmt, "-")
    if signed24:
        return data
    return np.frombuffer(data, dtype="<f4").reshape(-1, 2)


music = Path("Night-Post.flac")
source = pcm(music, True)
assert len(source) == 95 * 48000 * 6
assert (
    hashlib.sha256(source).hexdigest() == "7b6ae40289cac50295805c3bd066f9c23537470251f2240a01c8d638a50d3d72"
)
audio = pcm(music)
assert not np.any(np.abs(audio) >= 1)
print(f"Score: {len(audio)} frames, 24-bit stereo")

pictures = {
    1280: "933da195652c2afa1ef228a21bffd8bba52cc0bb3c33edd8387a1a2949b5df21",
    1920: "3ac03922413afdc59f118da445c938c242b98822e601b6f285af771034a40983",
}
for path in ["Midnight-Letter.mp4", *sys.argv[1:]]:
    streams = json.loads(read("ffprobe", "-v", "error", "-show_streams", "-of", "json", path))["streams"]
    assert len(streams) == 2
    video, soundtrack = streams
    assert video["codec_name"] == "h264" and soundtrack["codec_name"] == "aac"
    assert int(video["nb_frames"]) == 2280 and video["r_frame_rate"] == "24/1"
    assert all(float(st["duration"]) == 95 and float(st["start_time"]) == 0 for st in streams)
    assert int(soundtrack["sample_rate"]) == 48000 and soundtrack["channels"] == 2
    width = video["width"]
    assert video["height"] * 2 == width
    digest = read("ffmpeg", "-v", "error", "-i", path, "-map", "0:v:0", "-c", "copy", "-f", "hash", "-")
    assert digest.decode().strip().split("=")[-1] == pictures[width]
    decoded = pcm(path)
    # The AAC encoder can pad its final 1024-sample packet.
    assert 0 <= len(decoded) - len(audio) < 1024
    similarity = np.corrcoef(audio.ravel(), decoded[: len(audio)].ravel())[0, 1]
    assert similarity > 0.995
    read("ffmpeg", "-v", "error", "-xerror", "-i", path, "-map", "0:v", "-f", "null", "-")
    print(
        f"{path}: {width} x {width // 2}, 2280 frames, picture hash verified, audio correlation {similarity:.6f}"
    )
