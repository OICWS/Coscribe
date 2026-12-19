"""A stereo-linked master. Float headroom is preserved until the final quantizer."""

import sys

import numpy as np
from scipy import signal
from scipy.io import wavfile
from scipy.ndimage import maximum_filter1d, uniform_filter1d

rate, x = wavfile.read(sys.argv[1])
assert rate == 48000 and x.shape == (4560000, 2) and np.isfinite(x).all()
x = x.astype("f8")
t = np.arange(len(x)) / rate


def eq(low, high, gain):
    span = [low, high] if low and high else low or high
    band = "bandpass" if low and high else ("highpass" if low else "lowpass")
    sig = signal.butter(2, span, btype=band, fs=rate, output="sos")
    return signal.sosfiltfilt(sig, x, axis=0) * (10 ** (gain / 20) - 1)


x += eq(0, 117, 2.12) + eq(211, 864, -1.52) + eq(1320, 5650, 1.53) + eq(7040, 0, 1.32)
mid = x.mean(axis=1, keepdims=True)
x += 0.17 * (x - mid)
# Keep the keyboard in perspective and give the lift of the wings a little more air.
fader = np.interp(
    t,
    [
        0,
        9,
        11,
        20,
        23,
        25.7,
        27.9,
        30.8,
        32.75,
        40,
        41.75,
        44.3,
        47.25,
        49.5,
        53.6,
        54.58,
        60.04,
        64.8,
        65.5,
        69.1,
        70.90,
        72.10,
        76.37,
        81,
        82.42,
        84,
        86.8,
        88.4,
        91.5,
        95,
    ],
    [
        0.35,
        0.55,
        0.2,
        0.1,
        0.64,
        0.4,
        -0.55,
        -0.52,
        0.36,
        0.18,
        0.1,
        0.55,
        -0.4,
        -0.8,
        0.3,
        -0.82,
        -0.18,
        0.23,
        -0.78,
        -0.8,
        0.45,
        0.61,
        0.6,
        0.2,
        0.3,
        0.2,
        0.21,
        0.55,
        1.8,
        1.8,
    ],
)
x *= 10 ** (fader[:, None] / 20)
# A few dB of gentle glue and a separate, short peak catcher.
power = np.mean(x * x, axis=1)
energy = 10 * np.log10(np.maximum(1e-10, uniform_filter1d(power, 7200)))
reduction = np.logaddexp(0.0, (energy + 5.3) * 0.76) * 0.39
reduction = uniform_filter1d(reduction, 11430)
x *= 10 ** ((-9.45 - reduction[:, None]) / 20)
level = np.max(np.abs(x), axis=1)
limit = 10 ** (-1.82 / 20)
over = maximum_filter1d(level, 1311) / limit
gain = (1 + over**8) ** (-1 / 8)
gain = uniform_filter1d(uniform_filter1d(gain, 751), 447)
x *= gain[:, None]
assert np.max(np.abs(x)) < 0.86
# TPDF dither at 24 bits. FFmpeg reads the left-aligned integer samples.
rng = np.random.default_rng(4700001)
q = np.rint(x * (2**23) + rng.random(x.shape) - rng.random(x.shape)).astype("i4")
wavfile.write(sys.argv[2], rate, q * 256)
