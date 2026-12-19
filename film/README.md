# Coscribe · 午夜来信 / Midnight Letter

[观看全片](Midnight-Letter.mp4) · [收听《夜邮》无损原声](Night-Post.flac)

灯塔的两道光引出五个音。红丝巾掠过海岸，旋律从钢琴交给铜管。唱针落下，琴键一路铺成车站的台阶。纸飞机展开双翼时，弦乐再奏开头的旋律。最后一个字母落稳，音乐停在 D 大调。

- **Midnight Letter** is a complete 95-second film at 1280 × 640, 24 fps, with one stereo AAC track. The animation source also renders a 1920 × 960 master.
- **Night Post** is the original score in 24-bit, 48 kHz stereo. The instruments, room responses, percussion, vinyl noise and glints are synthesized by code. The renderer reads no input audio, samples or soundfonts.
- This directory holds a standalone film archive. Nothing here is connected to the website.

## Cue sheet

| Time | Picture | Score |
| --- | --- | --- |
| 00:04.14 | Lighthouse | First high reflection, answered at 00:08.45 |
| 00:10.92 | Scarf | Horn takes the five-note theme |
| 00:25.77 | Stylus | Needle contact and piano pickup |
| 00:32.75 | Station | Clock escapement against the bass |
| 00:41.75 | Bridge | Syncopated strings |
| 00:50.09 | Iris | A harp run between two blinks |
| 01:00.03 | Mirror | Two glints recall the earring |
| 01:10.90 | Wing | Strings open into F major |
| 01:16.38 | Flower | The melody passes back to the keys |
| 01:26.92 | Wordmark | D major with sixth and ninth, then room decay |

## Render and check

Run from this directory on Linux with Python 3, NumPy, SciPy, FFmpeg, ffprobe, Bash and a C++17 compiler named g++. The music was rendered using Python 3.12, NumPy 2.3.5 and SciPy 1.17.0. The animation also uses Cairo, Liberation Sans Bold and FFmpeg with libx264 and AAC.

```bash
python3 verify.py
bash music/render.sh Night-Post.wav
```

The verifier checks the archived audio samples and video stream against the master hashes, decodes the film, and compares the AAC with the lossless score. The renderer replaces the named output. The score lives in `music/nocturne.py`, with instruments in `music/voices.cpp`, mixing in `music/studio.py` and final levels in `music/master.py`.

For a fresh high-resolution encode, allow at least 14 GiB for the frames and outputs. The renderer uses four workers by default. Set `JOBS` to change that. These commands replace the rendered frames and files in `animation/out`.

```bash
cd animation
bash qa/run.sh
bash render.sh
bash encode.sh frames ../Night-Post.flac out
```

The picture schedule is in `animation/film.h`. The full render uses six samples per frame. The city check measures window placement and star clearances across all 132 frames of the bridge shot. A fresh encode may differ at the byte level across toolchains.
