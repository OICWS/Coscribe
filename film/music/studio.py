"""A small offline scoring stage. Times are seconds, pitches are MIDI numbers."""

import ctypes as ct
import subprocess as sp
import tempfile
from pathlib import Path

import numpy as np
from scipy import signal as sig
from scipy.io import wavfile

SR = 48000
length = 95 * SR
rng = np.random.default_rng(72920)
u = rng.uniform
pi = np.pi
ir = np.random.default_rng(2219)
libdir = tempfile.TemporaryDirectory()
so = Path(libdir.name) / "voices.so"
sp.run(
    [
        "g++",
        "-O3",
        "-std=c++17",
        "-fPIC",
        "-shared",
        str(Path(__file__).with_name("voices.cpp")),
        "-o",
        str(so),
    ],
    check=True,
)
lib = ct.CDLL(str(so))
fp = np.ctypeslib.ndpointer(dtype=np.float32, flags="C_CONTIGUOUS")
lib.sustain.argtypes = [fp, ct.c_int, ct.c_int] + [ct.c_double] * 6 + [ct.c_int, ct.c_double, ct.c_uint]
lib.resonant.argtypes = [fp, ct.c_int, ct.c_int] + [ct.c_double] * 3 + [ct.c_uint]
lib.sustain.restype = lib.resonant.restype = None
channels = {}
names = ["strings", "brass", "keys", "wire", "chime", "bass", "drums", "metal", "air", "haze"]
for bus in names:
    channels[bus] = np.zeros((length, 2), dtype="f4")


def seconds(d):
    return np.arange(round(d * SR), dtype="f8") / SR


def smooth(x):
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3.0 - 2.0 * x)


def band(x, lo=0, hi=0, order=2):
    if lo:
        x = sig.sosfilt(sig.butter(order, lo, "highpass", fs=SR, output="sos"), x, axis=0)
    if hi:
        x = sig.sosfilt(sig.butter(order, hi, fs=SR, output="sos"), x, axis=0)
    return x


def rms(x):
    return np.sqrt(np.mean(x * x) + 1.0e-16)


def put(b, start, x, amp, pan=0):
    i = round(start * SR)
    a, z = max(i, 0), min(length, i + len(x))
    if a >= z:
        return
    y = x[a - i : z - i]
    if y.ndim == 1:
        y = y[:, None]
    channels[b][a:z] += y * (amp * np.sqrt([1.0 - pan, 1.0 + pan]))


def noise(n, lo, hi):
    x = band(rng.normal(size=n), lo, hi)
    return x / rms(x)


def bow(
    s,
    key,
    dur,
    level,
    pan=0.0,
    attack=0.28,
    release=0.32,
    scoop=-9.0,
    rise=0.55,
    kind="strings",
    players=7,
    width=0.68,
):
    n = round((dur + release + 0.12) * SR)
    x = np.zeros((n, 2), dtype="f4")
    lib.sustain(
        x,
        n,
        ["strings", "brass", "haze"].index(kind),
        key,
        dur,
        attack,
        release,
        scoop,
        rise,
        players,
        width,
        int(u(1, 2**31)),
    )
    if kind != "haze":
        # Rosin noise is strongest just after a change in bow direction.
        t = np.arange(n) / SR
        air = noise(n, 850 if kind == "brass" else 1430, 6020)
        env = smooth(t / (attack * 0.52)) * (1 - smooth((t - dur) / release))
        breath = (0.029 if kind == "strings" else 0.014) * air * env * (0.5 + 0.94 * np.exp(-t / 0.27))
        x += breath[:, None]
    put(kind, s, x, level, pan)


def strike(s, key, dur=2.0, level=0.6, pan=0.0, voice="keys", bright=0.7, bend=None):
    i = ["keys", "wire", "bass", "chime", "harp"].index(voice)
    bend = [3.0, 15.0, 11.0, 0.1, 5.0][i] if bend is None else bend
    rel = [0.173, 0.146, 0.105, 0.274, 0.18][i]
    t = seconds(dur + rel + 0.006)
    x = np.empty(len(t), dtype="f4")
    lib.resonant(x, len(t), i, key, bright, bend, int(u(1, 2**31)))
    x /= rms(x[300:4000])
    if i == 1:
        # The shallow tremolo and the amp knee come before the tape return.
        x = np.tanh(x * 0.68) * 1.7 * (0.9 + 0.13 * np.cos(2 * pi * (4.4 * t + 0.12 * s)))
    if i == 2:
        x = np.tanh(x * 0.81) * 1.55
    atk = [0.0044, 0.003, 0.009, 0.002, 0.0024][i]
    contact = noise(len(t), [330, 1600, 280, 1100, 900][i], [1850, 5100, 1420, 4200, 3300][i])
    x += contact * [0.20, 0.19, 0.117, 0.047, 0.138][i] * np.exp(-t / [0.023, 0.016, 0.036, 0.011, 0.019][i])
    x *= smooth(t / atk) * (1 - smooth((t - dur) / rel))
    put("keys" if i == 4 else voice, s, x, level, pan)


def chime(s, key, level=0.32, pan=0.0, dur=2.15):
    strike(s, key, dur, level, pan, "chime", 0.82)


def thump(s, level, f=51, pan=0.0, big=False):
    t = seconds(2.7 if big else 0.89)
    # Integrated falling pitch, so the low tail stays in key.
    p = 2 * pi * (f * t + 1.14 * (1 - np.exp(-92 * t)) + 1.55 * (1 - np.exp(-10 * t)))
    x = np.sin(p) + 0.26 * np.sin(1.99 * p) + 0.15 * np.sin(3.04 * p)
    x = np.tanh(1.63 * x) * np.exp(-t / (0.615 if big else 0.163))
    hit = noise(len(t), 85, 1700) * np.exp(-t / 0.028)
    x += hit * (0.24 if big else 0.28)
    if big:
        x += 0.34 * noise(len(t), 51, 252) * np.exp(-t / 0.38)
    x *= smooth(t / 0.0028) * (1 - smooth(t / t[-1]))
    put("drums", s, x, level, pan)


def brush(s, level, pan=0.16, rim=False):
    t = seconds(0.62)
    p = 2 * pi * ((366 if rim else 184) * t + 0.99 * (1 - np.exp(-51 * t)))
    head = np.sin(p) + 0.43 * np.sin(1.63 * p + 0.51) + 0.24 * np.sin(2.22 * p)
    x = noise(len(t), 386, 6550) * np.exp(-t / 0.101)
    x += 0.34 * noise(len(t), 1070, 4500) * np.exp(-t / 0.18)
    x += (0.97 if rim else 1.23) * head * np.exp(-t / 0.072)
    x += 0.38 * noise(len(t), 1750, 8500) * np.exp(-t / 0.014)
    x *= smooth(t / 0.0018) * (1 - smooth(t / 0.55))
    if rim:
        x *= np.exp(-t / 0.030)
    put("drums", s, x, level, pan)


def cym(s, level, pan=-0.37, decay=0.065):
    t = seconds(6 * decay)
    n = len(t)
    x = noise(n, 5610, 12500) * 0.79 + noise(n, 3840, 7512) * 0.42
    phi = u(0, 6.2)
    x += 0.22 * np.sin(2 * pi * (u(3210, 3290) * t) + 2 * np.sin(8920 * t + phi))
    x += 0.19 * np.sin(2 * pi * 5872 * t + 1.4 * np.sin(1291 * t + phi))
    x *= smooth(t / 0.0023) * np.exp(-t / decay) * (1 - smooth(t / t[-1]))
    put("metal", s, x, level, pan)


def sweep(at, before, after, level, lo=120, hi=5200, pan=0.52):
    t = seconds(before + after)
    a = smooth(t / before)
    b = smooth((t - before) / after)
    envelope = (a * (1 - b)) ** 2
    for direction in [-1, 1]:
        pos = 0.5 * (a + b)
        x = noise(len(t), lo, hi * 0.38) * 0.69 + noise(len(t), hi * 0.35, hi) * (0.34 * envelope)
        put("air", at - before, x * envelope * (0.69 + direction * (pos - 0.5)), level, pan * direction)


def clock(sec, beat=1):
    t = seconds(0.105)
    fr = 1240 if beat else 960
    x = 0.63 * noise(len(t), 2700, 8700) * np.exp(-t / 0.007)
    x += np.exp(-t / 0.013) * (0.66 * np.sin(fr * t * 2 * pi) + 0.49 * np.sin(2 * pi * fr * t * 1.81))
    put("metal", sec, x * smooth(t / 0.0014), 0.143 if beat else 0.103, -0.39 if beat else 0.39)


def vinyl(at, stop):
    t = seconds(stop - at)
    x = noise(len(t), 270, 6200) * 0.0056
    for q in np.r_[0.001, 0.013, u(0.08, stop - at - 0.1, 76)]:
        y = seconds(0.028)
        v = 0.12 if q < 0.01 else 0.053 if q < 0.02 else u(0.002, 0.038)
        pos = round(q * SR)
        x[pos : pos + len(y)] += v * noise(len(y), 670, 5900) * np.exp(-y / 0.0026)
    put("air", at, x * smooth(t / 0.0007) * (1 - smooth((t - t[-1] + 1.1) / 1.1)), 1.0)


def space(x, rt, predelay, low, high):
    # Time-dependent diffusion, with a dark and slightly longer low tail.
    t = seconds(rt * 1.28)
    out = np.zeros_like(x)
    for c in range(2):
        impulse = ir.normal(size=len(t))
        impulse = band(impulse, low, high)
        impulse *= np.exp(-t * (6.91 / rt)) * smooth(t / 0.049)
        impulse = 0.87 * impulse / np.linalg.norm(impulse)
        for d, k in [
            (0.004, 0.24),
            (0.013, 0.19),
            (0.018, 0.16),
            (0.029, -0.13),
            (0.044, 0.12),
            (0.068, -0.09),
        ]:
            impulse[round((d + ir.uniform(0.001, 0.005)) * SR)] += k
        impulse = np.pad(impulse, (round(predelay * SR), 0))
        y = 0.69 * x[:, c] + 0.31 * x[:, 1 - c]
        out[:, c] = sig.oaconvolve(y, impulse.astype("f4"))[:length]
    return band(out, low, high).astype("f4")


def mix(filename):
    main = np.zeros_like(channels["keys"])
    hall, chamber = main.copy(), main.copy()
    # Direct level, big hall send, studio send, rolloff frequencies.
    settings = {
        "strings": (1.0, 0.245, 0.072, 92, 10250),
        "haze": (1.0, 0.52, 0.0, 102, 4110),
        "brass": (1.0, 0.32, 0.153, 116, 5800),
        "keys": (1.0, 0.30, 0.15, 69, 8200),
        "wire": (1.0, 0.25, 0.23, 132, 5080),
        "chime": (1.0, 0.465, 0.09, 241, 8810),
        "bass": (1.0, 0.016, 0.067, 32, 3290),
        "drums": (1.0, 0.096, 0.20, 30, 9700),
        "metal": (1.0, 0.21, 0.106, 410, 13500),
        "air": (1.0, 0.28, 0.0, 49, 15200),
    }
    for name, (level, h, c, lo, hi) in settings.items():
        x = band(channels[name], lo, hi).astype("f4") * level
        if name == "strings":
            x -= 0.22 * band(x, 1600, 3880)
        if name in ("wire", "chime", "keys"):
            tape = band(x, 365, 3510).astype("f4")
            for i in range(1, 4):
                shift = round((0.511 if name == "wire" else 0.341) * i * SR)
                amount = {"wire": 0.30, "chime": 0.236, "keys": 0.112}[name] * 0.47 ** (i - 1)
                x[shift:] += tape[:-shift, ::-1] * amount * [1.3 if i % 2 else 0.65, 0.65 if i % 2 else 1.3]
        main += x
        hall += h * x
        chamber += c * x
        print(name, "rms", round(rms(x), 4), "peak", round(float(np.max(abs(x))), 3), flush=True)
    main += space(hall, 3.85, 0.032, 191, 6500)
    main += space(chamber, 1.17, 0.011, 190, 8400)
    main = band(main, 26, 16300).astype("f4")
    # Butterworth shelves in parallel. Keep bass in the centre on small speakers.
    bottom = band(main, 0, 124)
    main -= (0.48 * (bottom - bottom.mean(axis=1, keepdims=True))).astype("f4")
    t = seconds(95)
    main *= (smooth(t / 0.024) * (1 - smooth((t - 92.35) / 2.64)))[:, None]
    wavfile.write(filename, SR, main)
