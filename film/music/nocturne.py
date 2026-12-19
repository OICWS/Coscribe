"""Night Post | an instrumental in D minor. Downbeats follow the cut at 24 fps."""

import sys

from studio import (
    bow,
    brush,
    chime,
    clock,
    cym,
    mix,
    np,
    strike,
    sweep,
    thump,
    u,
    vinyl,
)

# Most of the print runs at 88 bpm. Stretch the station clock, compress
# the two blinks and take time again on the final type.
marks = np.interp(
    np.arange(34),
    [0, 4, 8, 12, 15, 17, 20, 24, 28, 30, 31, 32, 33],
    np.array([0, 262, 524, 786, 1002, 1134, 1310, 1572, 1833, 1978, 2051, 2086, 2280]) / 24,
)


def at(bar, beat=0):
    return marks[bar] + beat * (marks[bar + 1] - marks[bar]) * 0.25


# Bass / inner parts. The strings are voiced separately from the lead line.
chart = [
    (38, [45, 53, 60, 64]),
    (34, [48, 53, 57, 62]),
    (31, [46, 53, 57, 62]),
    (33, [43, 52, 58, 61]),
    (38, [45, 53, 57, 64]),
    (36, [45, 52, 57, 65]),
    (34, [41, 50, 57, 60]),
    (33, [43, 52, 58, 61]),
    (38, [45, 53, 60, 64]),
    (33, [43, 52, 57, 61]),
    (34, [48, 53, 57, 62]),
    (33, [43, 52, 58, 61]),
    (38, [45, 50, 53, 64]),
    (37, [45, 52, 55, 64]),
    (36, [45, 50, 53, 62]),
    (34, [41, 50, 57, 62]),
    (33, [43, 52, 58, 61]),
    (31, [46, 53, 57, 62]),
    (34, [48, 53, 57, 62]),
    (33, [43, 52, 55, 61]),
    (38, [45, 53, 60, 64]),
    (41, [48, 55, 57, 64]),
    (34, [41, 50, 57, 60]),
    (33, [43, 52, 58, 61]),
    (31, [46, 53, 57, 62]),
    (36, [43, 52, 58, 62]),
    (41, [48, 53, 57, 64]),
    (40, [48, 55, 58, 64]),
    (34, [41, 50, 57, 60]),
    (31, [46, 53, 57, 62]),
    (33, [45, 52, 55, 62]),
    (33, [43, 52, 58, 61]),
    (38, [45, 54, 59, 64]),
]


def veil(b, level, attack=0.38, rise=0.53, kind="strings", hold=1.0):
    s = at(b)
    duration = (marks[b + 1] - s) * hold
    for j, note in enumerate(chart[b][1]):
        bow(
            max(0, s - attack * 0.43 + u(-0.04, 0.04)),
            note,
            duration + attack * 0.29,
            level * [1.09, 0.83, 0.8, 0.94][j],
            [0.31, 0.1, -0.13, -0.36][j],
            attack=attack,
            release=0.54,
            rise=rise,
            kind=kind,
            players=8 if kind == "strings" else 4,
        )


def line(b, events, level, voice="wire", pan=-0.11):
    prev = None
    for beat, key, size, weight in events:
        s, dur = at(b, beat), (marks[b + 1] - marks[b]) * 0.25 * size
        v = level * weight
        if voice in ("brass", "strings"):
            # A short scoop out of the previous pitch keeps phrases connected.
            horn = voice == "brass"
            scoop = -21 if prev is None else np.clip((prev - key) * 8, -56, 39)
            a = min(0.22 if horn else 0.3, dur * 0.53)
            bow(
                s - min(a * 0.56, 0.135),
                key,
                dur + 0.01,
                v,
                pan,
                a,
                min(0.27, dur * 0.72),
                scoop,
                0.48,
                voice,
                2 if horn else 10,
                0.23 if horn else 0.8,
            )
            prev = key
        else:
            strike(s, key, dur, v, pan, voice, 0.42 + 0.39 * weight)


def broken(s, notes, step, level, sustain=1.55, pan=-0.15, voice="keys"):
    for i, note in enumerate(notes):
        strike(
            s + i * step + u(-0.006, 0.006),
            note,
            sustain,
            level * (0.91 + 0.09 * np.cos(i * 2.86)),
            np.clip(pan + 0.052 * i, -0.73, 0.73),
            voice,
            0.64,
        )


def root(b, level=0.46, dur=1.68):
    k = chart[b][0]
    strike(at(b), k, dur, level, 0.01, "bass", 0.47)
    strike(at(b) + 0.014, k + 12, dur, level * 0.33, -0.055, "keys", 0.41)


def drive(b, strength, stride=False):
    p, chord = chart[b]
    # Backbeat sits behind the double bass. The pickup anticipates the next root.
    for k, vol in [(0, 1.0), (1.52, 0.57), (2.48, 0.68 if stride else 0.47)]:
        thump(at(b, k), strength * vol * 0.86, 54 if k else 48)
    for k in [1, 3]:
        brush(at(b, k) + 0.016, strength * (0.218 if stride else 0.134), 0.21, not stride)
        if stride:
            brush(at(b, k - 0.047), strength * 0.078, -0.24, True)
    for j in range(8):
        cym(
            at(b, 0.5 * j) + (0.016 if j % 2 else 0) + u(-0.01, 0.01),
            strength * [0.062, 0.11, 0.05, 0.092, 0.061, 0.122, 0.058, 0.11][j],
            u(-0.5, -0.3),
            0.14 if j == 5 else 0.054,
        )
    for k, interval, size, vol in [
        (0, 0, 0.79, 0.71),
        (1.5, 12, 0.24, 0.38),
        (2.0, 0, 0.42, 0.53),
        (2.75, 7, 0.26, 0.29),
        (3.51, 12, 0.195, 0.36),
    ]:
        strike(at(b, k) + u(-0.007, 0.006), p + interval, size, vol * strength, 0, "bass", 0.52)
    if stride:
        for j, k in enumerate([0, 0.51, 1.51, 2.0, 2.51, 3.52]):
            for m in range(2):
                pitch = chord[[m, m + 1, m, m + 1, m, m][j]]
                bow(
                    at(b, k) - 0.025 + u(-0.01, 0.01),
                    pitch,
                    0.119 if j % 2 else 0.185,
                    0.165 * strength,
                    0.33 - m * 0.49,
                    0.046,
                    0.146,
                    -12.0,
                    0.48,
                    "strings",
                    5,
                )


# I. Light on water
for x in (0, 1, 2, 3):
    veil(x, [0.117, 0.114, 0.112, 0.13][x], 0.88 if x < 2 else 0.49, 0.85, "haze")
    if x >= 2:
        veil(x, 0.059 if x == 2 else 0.075, 0.67, 0.86)
    root(x, 0.27 if x == 0 else 0.32, 2.31)
for k in [1.96, 6.73]:
    sweep(k, 2.48, 4.35, 0.023, 220, 7400, 0.86)
thump(0.048, 0.55, 43, big=True)
line(0, [(0.46, 69, 2.8, 0.76), (1.98, 77, 2.0, 0.85), (3, 76, 2.84, 0.71)], 0.365, "keys")
line(1, [(1, 69, 2.1, 0.82), (2.03, 74, 2.73, 1.0)], 0.34, "keys")
line(2, [(0.52, 65, 2.7, 0.72), (1.51, 69, 1.63, 0.68), (2, 70, 1.7, 1.0), (3, 69, 1.2, 0.74)], 0.27, "keys")
line(3, [(0.29, 64, 2.52, 0.75), (1.55, 61, 1.73, 0.77), (2.43, 57, 1.34, 0.59)], 0.32, "wire")
for s, k in [(4.14, 86), (8.45, 88)]:
    sweep(s, 0.78, 0.86, 0.019, 1000, 9800)
    chime(s, k, 0.089, 0.32, 2.25)
    chime(s + 0.013, k - 12, 0.119, -0.37, 2.05)
bow(0.28, 38, 4.5, 0.144, 0.05, 1.16, 1.29, -23, 0.47, "brass", 4)
bow(5.1, 43, 2.93, 0.15, 0.24, 0.71, 0.45, -14, 0.72, "brass", 3)
bow(7.84, 45, 2.32, 0.182, 0.24, 0.44, 0.61, -25, 0.65, "brass", 3)
sweep(at(4), 1.9, 1.16, 0.097, 170, 8300)
cym(at(4), 0.112, 0.44, 0.86)

# II. Vermilion scarf. The first full statement is passed from the
# muted horn to the earring. A small two-note response trails behind.
for b in range(4, 8):
    veil(b, 0.118, 0.51, 0.39)
    drive(b, 0.69 if b != 7 else 0.57)
    chord = chart[b][1]
    broken(at(b, 0.52), chord[1:], 0.047, 0.107, 1.06, -0.52, "wire")
    broken(at(b, 2.55), chord[1:], 0.039, 0.09, 0.72, -0.1, "wire")
line(4, [(0, 57, 1.43, 0.86), (1.5, 65, 1.13, 1.0), (2.55, 64, 1.28, 0.91)], 0.366, "brass", 0.13)
line(
    5,
    [(0.05, 57, 0.82, 0.81), (1, 62, 1.67, 1.0), (2.79, 60, 0.39, 0.59), (3.22, 57, 0.65, 0.76)],
    0.34,
    "brass",
    0.13,
)
line(
    6,
    [(0, 53, 1.39, 0.81), (1.52, 57, 0.48, 0.8), (2, 62, 1.36, 0.94), (3.52, 60, 0.5, 0.78)],
    0.34,
    "brass",
    0.13,
)
line(7, [(0, 58, 1.08, 0.91), (1.07, 57, 0.6, 0.84), (1.9, 52, 1.63, 0.76)], 0.34, "brass", 0.13)
line(6, [(0.08, 72, 1.97, 0.7), (2, 74, 1.85, 0.9)], 0.136, "strings", -0.33)
line(7, [(0, 73, 1.95, 0.94), (2.0, 69, 1.69, 0.81)], 0.139, "strings", -0.33)
chime(17.80, 86, 0.215, -0.46)
chime(18.59, 81, 0.132, 0.23)
sweep(at(8), 1.36, 0.74, 0.097, 245, 9610)

# III. Stylus, groove, ivory, stairs
thump(at(8), 0.94, 49, big=True)
veil(8, 0.128, 0.42, 0.03, "haze")
veil(9, 0.095, 0.59, 0.64, "haze")
broken(at(8) + 0.046, [38, 45, 53, 60, 64], 0.039, 0.208, 3.24, -0.13)
line(8, [(1.0, 69, 2.1, 0.73), (2.53, 65, 1.43, 0.55), (3.02, 64, 1.57, 0.48)], 0.25)
root(9, 0.27, 1.37)
sweep(25.758, 1.31, 0.38, 0.044, 890, 8400)
vinyl(25.756, 32.73)
clock(25.758)
chime(25.772, 85, 0.185, 0.19, 1.31)
strike(25.772, 61, 1.3, 0.405, 0.18)
# An accelerating pickup follows the line as it unrolls.
for i, key in enumerate([45, 52, 55, 58, 61, 64, 67, 70]):
    strike(
        25.79 + 1.341 * (1 - (1 - i / 8) ** 1.43),
        key,
        1.03,
        0.18 + i * 0.014,
        -0.58 + 0.105 * i,
        "keys",
        0.66,
    )
for b in [10, 11]:
    veil(b, 0.099, 0.51, 0.72)
    root(b, 0.53)
    thump(at(b), 0.51)
    brush(at(b, 2.01), 0.095)
for b, notes in [
    (10, [74, 69, 65, 60, 62, 65, 69, 72, 74, 77, 81, 84]),
    (11, [85, 82, 79, 76, 73, 70, 67, 64, 61, 58, 55, 52]),
]:
    for i, key in enumerate(notes):
        s = at(b, i / 3)
        strike(
            s + u(-0.009, 0.009),
            key,
            1.06 if i < 9 else 0.67,
            (0.33 if not i % 3 else 0.222) * (0.84 if key > 78 else 1.0),
            (key - 68) * 0.025,
            "keys",
            0.69,
        )
chime(29.27, 86, 0.163, 0.33)
sweep(32.73, 1.61, 1.55, 0.114, 128, 7390)

# IV. Platform. Last three bars slow the beat. The small lever that moves
# the hand changes direction at 2.2 Hz, a separate mechanical rhythm.
for j in range(15):
    sec = 32.75 + 0.27 + (j + 0.87) / 2.2
    clock(sec, j % 2 == 0)
for b in (12, 13, 14):
    veil(b, 0.093 + 0.016 * (b - 12), 0.36, 0.85)
    root(b, 0.493, 1.77)
    thump(at(b), 0.75 if b == 12 else 0.61, 48, big=b == 12)
    off = chart[b][0]
    for j in range(8 if b < 14 else 4):
        sec = at(b, j * 0.5)
        strike(sec, off + (12 if j % 2 else 0), 0.19, 0.207 if j % 2 else 0.329, 0.07, "bass", 0.49)
        if j in [0, 3, 6]:
            strike(sec, chart[b][1][2], 0.27, 0.197, -0.39, "wire", 0.77, -21)
            for k in chart[b][1][:2]:
                bow(sec - 0.028, k, 0.201, 0.165, 0.29, 0.048, 0.16, -16, 0.79, players=6)
    if b < 14:
        brush(at(b, 2.05), 0.122, -0.13, True)
        brush(at(b, 3.76), 0.096, 0.29, True)
line(12, [(0, 62, 1.7, 0.85), (2, 64, 1.13, 0.8), (3.01, 65, 1.05, 0.99)], 0.282, "brass", 0.26)
line(13, [(0, 67, 1.45, 1.0), (1.51, 64, 0.89, 0.76), (2.54, 61, 1.47, 0.91)], 0.282, "brass", 0.26)
line(14, [(0, 60, 1.66, 0.78), (1.78, 57, 2.0, 0.94)], 0.246, "brass", 0.26)
line(13, [(0.0, 69, 1.63, 0.75), (1.63, 73, 1.29, 0.98), (3.0, 76, 0.95, 0.86)], 0.158, "strings", -0.31)
line(14, [(0.0, 77, 1.56, 0.98), (1.6, 81, 2.2, 1.01)], 0.191, "strings", -0.33)
sweep(39.94, 1.68, 1.18, 0.061, 340, 7600)
chime(39.94, 74, 0.279, 0.06, 3.74)
chime(39.951, 81, 0.114, -0.43, 2.84)
strike(39.962, 50, 2.09, 0.316, 0.07, "keys", 0.44)
thump(39.94, 0.637, 49, big=True)
for i in range(7):
    brush(40.55 + 0.164 * i, 0.051 + 0.023 * i, (-1) ** i * 0.3, False)
sweep(at(15), 1.1, 1.43, 0.161, 120, 11900, -0.85)

# V. Bridge. Syncopated low strings and an answering high line.
for b in (15, 16):
    drive(b, 1.01, True)
    veil(b, 0.147, 0.304, 0.63)
    a, c = chart[b]
    for beat, strength in [(0, 0.255), (1.53, 0.183), (3.0, 0.148)]:
        for k in [a + 12, c[1], c[2]]:
            bow(at(b, beat) - 0.068, k, 0.307, strength, 0.23, 0.09, 0.208, -31, 0.23, "brass", 3)
    broken(at(b), c, 0.036, 0.172, 1.87)
cym(at(15), 0.172, 0.37, 1.3)
line(
    15,
    [(0, 77, 1.42, 1.0), (1.5, 76, 0.52, 0.92), (2, 74, 0.92, 0.9), (3, 69, 0.94, 0.78)],
    0.282,
    "strings",
    -0.28,
)
line(
    16,
    [
        (0, 70, 0.95, 0.99),
        (1, 69, 0.96, 0.82),
        (2, 67, 0.51, 0.88),
        (2.51, 64, 0.41, 0.8),
        (3, 61, 1.0, 0.91),
    ],
    0.274,
    "strings",
    -0.28,
)
line(
    15,
    [(0, 65, 1.42, 1.0), (1.5, 64, 0.52, 0.92), (2, 62, 1.0, 0.85), (3, 57, 1.0, 0.76)],
    0.187,
    "wire",
    0.18,
)
line(16, [(0, 58, 1.34, 1.0), (1.5, 57, 1.39, 0.72), (3, 55, 0.93, 0.91)], 0.19, "wire", 0.18)
sweep(44.39, 1.41, 0.89, 0.076, 82, 3830, -0.89)
chime(44.39, 81, 0.115, 0.29, 1.34)
sweep(47.13, 1.51, 0.66, 0.115, 97, 9212, 0.93)

# VI. Iris. Two brief accelerations followed by a single intake of breath.
thump(at(17), 0.79, 49, big=True)
for b in [17, 18, 19]:
    veil(b, 0.137 if b != 19 else 0.174, 0.58, 0.73, "haze")
    root(b, 0.389)
    if b != 17:
        veil(b, 0.132, 0.408, 0.99)
broken(at(17) + 0.038, [46, 53, 57, 62, 65], 0.041, 0.161, 2.37)
line(17, [(0.24, 77, 1.09, 0.92), (1.49, 76, 1.09, 0.88), (2.49, 74, 0.67, 0.81)], 0.287, "keys", -0.05)
sweep(49.14, 0.57, 0.37, 0.062, 580, 6900, -0.89)
sweep(50.09, 0.86, 0.89, 0.096, 176, 8700, 0.92)
sweep(50.93, 0.53, 0.36, 0.058, 580, 7550, 0.85)
for s in [49.14, 50.93]:
    thump(s, 0.671, 54)
    thump(s + 0.192, 0.317, 47)
    brush(s, 0.113, 0.11, True)
broken(49.57, [53, 57, 60, 65, 69, 74, 77, 81], 0.073, 0.152, 1.06, -0.61, "harp")
chime(50.09, 86, 0.273, 0.44, 1.84)
line(18, [(1.99, 69, 1.06, 0.8), (3, 70, 1.05, 0.95)], 0.24, "strings", -0.15)
line(19, [(0, 69, 1.1, 0.96), (1.04, 73, 0.98, 0.84), (2, 76, 1.74, 1.0)], 0.266, "strings", -0.15)
for i, k in enumerate([45, 52, 55, 58, 61, 64, 67, 70]):
    strike(at(19, 0.5 * i), k, 0.24, 0.205 + (i % 2 == 0) * 0.089, 0.27, "wire", 0.92)
    thump(at(19, 0.5 * i), 0.27 + 0.037 * i, 68 - i * 2, pan=0.18 * (-1) ** i)
    brush(at(19, 0.5 * i + 0.24), 0.044 + 0.012 * i, -0.12, False)
sweep(at(20) - 0.076, 1.68, 0.93, 0.139, 115, 9700)
# VII. Road. A picked octave figure travels in the opposite direction
# to the strings. The two glints recall the gold earring on the quay.
for b in [20, 21, 22, 23]:
    drive(b, 0.924 if b == 22 else 1.06, True)
    veil(b, 0.133, 0.39, 0.31)
    p, c = chart[b]
    if b != 22:
        for beat in (0, 1.52):
            for note in [p + 12, c[2]]:
                bow(at(b, beat) - 0.09, note, 0.33, 0.226, 0.26, 0.121, 0.23, -19.0, 0.31, "brass", 3)
        for beat in (0.5, 2.52):
            broken(at(b, beat), c[1:], 0.027, 0.178, 0.33, -0.39)
cym(at(20), 0.174, 0.19, 1.09)
thump(at(20), 0.89, 47, big=True)
line(
    20,
    [
        (0, 50, 0.63, 1.0),
        (0.75, 57, 0.47, 0.6),
        (1.52, 62, 0.72, 1.0),
        (2.42, 65, 0.41, 0.8),
        (3.0, 64, 1.02, 0.93),
    ],
    0.414,
    "wire",
)
line(
    21, [(0, 60, 1.31, 0.9), (1.5, 57, 0.68, 0.74), (2.5, 55, 0.36, 0.79), (3, 53, 0.97, 0.96)], 0.402, "wire"
)
line(22, [(0, 50, 1.03, 0.95), (1.0, 53, 1.29, 0.88), (2.5, 57, 0.44, 0.7), (3, 62, 0.9, 1.0)], 0.372, "wire")
line(23, [(0, 61, 1.26, 0.86), (1.46, 58, 0.63, 0.77), (2.5, 57, 1.19, 0.85)], 0.341, "wire")
line(20, [(0, 69, 1.97, 0.8), (2, 74, 1.38, 1.0), (3.5, 76, 0.54, 0.9)], 0.21, "strings", -0.33)
line(21, [(0, 77, 2.37, 1.0), (2.51, 76, 0.48, 0.84), (3.0, 72, 0.95, 0.85)], 0.249, "strings", -0.33)
line(22, [(0, 69, 2.28, 0.86), (2.48, 65, 1.57, 0.73)], 0.207, "strings", -0.33)
line(
    23,
    [
        (0, 64, 0.87, 0.78),
        (0.98, 67, 0.53, 0.8),
        (1.5, 69, 0.47, 0.91),
        (2, 73, 0.49, 0.91),
        (2.5, 76, 0.43, 1.0),
        (3.0, 79, 0.5, 0.89),
        (3.5, 81, 0.48, 1.0),
    ],
    0.239,
    "strings",
    -0.33,
)
sweep(59.35, 0.62, 0.59, 0.116, 290, 7110, 0.82)
chime(60.03, 86, 0.223, -0.26)
chime(60.53, 81, 0.134, 0.23)
for k in range(6):
    thump(at(23, 2.0 + k / 3), 0.37 + 0.061 * k, 81 - k * 6, -0.39 + k * 0.147)
    brush(at(23, 2.01 + k / 3), 0.102 + 0.016 * k, -0.28)
sweep(at(24) - 0.05, 1.61, 1.82, 0.163, 94, 11310)

# VIII. Star to wing. Gm9 and C9 open into the relative major at the
# change of silhouette. Three ranges carry the head of the same phrase.
for b in [24, 25, 26, 27]:
    veil(b, [0.163, 0.158, 0.19, 0.143][b - 24], 0.35, 0.64)
    p, c = chart[b]
    root(b, 0.538, 2.13)
    for k in (0, 2.5):
        thump(at(b, k), 0.79 if not k else 0.531, 49 if not k else 62)
        if k:
            strike(at(b, k), p, 0.78, 0.31, 0.02, "bass", 0.46)
    for i in range(8):
        if not (b == 25 and i > 4):
            cym(at(b, i / 2) + u(0.002, 0.023), 0.056 if i % 2 else 0.041, 0.31, 0.086)
    if b < 27:
        brush(at(b, 2) + 0.016, 0.197, -0.12)
        brush(at(b, 1.96), 0.081, 0.26, True)
    for k in [p + 12, c[2]]:
        bow(at(b) - 0.083, k, 1.93, 0.131, 0.24, 0.267, 0.46, -14, 0.4, "brass", 4)
    pattern = [0, 1, 2, 3, 2, 1, 2, 3]
    for j, ix in enumerate(pattern):
        strike(
            at(b, j / 2) + u(-0.009, 0.009), c[ix] + 12, 0.86, 0.17 if j % 2 else 0.199, 0.31, "keys", 0.75
        )
for b in (24, 26):
    thump(at(b), 0.84, 45, big=True)
    cym(at(b), 0.166, -0.48, 1.69)
# Reprise. A wide leap to the major third, suspended ninth, then a
# second leap when the wings fill the frame.
theme = [
    [(0, 69, 1.32, 0.86), (1.48, 77, 1.53, 1.0), (3, 76, 1.0, 0.92)],
    [(0, 69, 0.98, 0.91), (1, 74, 1.37, 1.0), (2.38, 76, 0.63, 0.81), (3.01, 79, 0.96, 0.98)],
    [(0, 81, 2.41, 1.07), (2.5, 79, 0.49, 0.88), (3, 77, 1.0, 0.87)],
    [(0, 76, 1.26, 0.94), (1.5, 72, 0.78, 0.79), (2.44, 70, 0.56, 0.82), (3, 67, 0.91, 0.74)],
]
for b, part in enumerate(theme, 24):
    line(b, part, 0.346, "strings", -0.205)
    line(b, [(t, n - 12, d, v) for t, n, d, v in part], 0.314, "brass", 0.12)
    for t, n, d, v in part:
        strike(at(b, t) + 0.014, n, min(1.25, d * 0.83), v * 0.20, -0.39, "keys", 0.61)
line(24, [(0, 62, 1.42, 0.72), (1.52, 69, 1.49, 0.93), (3.0, 67, 1.0, 0.82)], 0.166, "strings", 0.32)
line(
    25,
    [(0, 64, 0.98, 0.83), (1, 65, 0.91, 0.92), (2, 67, 1.0, 0.86), (3.0, 70, 1.0, 0.86)],
    0.168,
    "strings",
    0.32,
)
line(26, [(0, 72, 2.42, 1.0), (2.46, 70, 0.56, 0.94), (3, 69, 1.0, 0.79)], 0.19, "strings", 0.32)
line(27, [(0, 67, 1.42, 0.78), (1.5, 64, 1.2, 0.74), (3, 60, 1.0, 0.7)], 0.163, "strings", 0.32)
for i, k in enumerate([48, 55, 58, 62, 64, 67, 70, 74, 76, 79, 82]):
    strike(69.51 + 0.126 * i, k, 0.76, 0.141 + 0.003 * i, -0.52 + i * 0.089, "harp", 0.85)
sweep(70.9, 1.46, 1.63, 0.19, 382, 10830, -0.83)
chime(70.9, 93, 0.117, 0.36, 1.91)
chime(at(26), 81, 0.175, 0.32, 2.26)
sweep(73.47, 0.62, 0.88, 0.065, 412, 7110, 0.79)
sweep(76.33, 1.08, 1.19, 0.11, 150, 9700, -0.88)

# IX. Paper anemone. The brass drops away, leaving a waltzing ripple
# across the strings of the harp and six ascending petal articulations.
for b in (28, 29):
    root(b, 0.46 if b == 28 else 0.408)
    veil(b, 0.151 if b == 28 else 0.127, 0.39, -0.05)
    thump(at(b), 0.545, 49, big=b == 28)
    c = chart[b][1]
    for k in range(12):
        strike(
            at(b, k / 3) + u(-0.004, 0.004),
            c[[0, 1, 2, 1, 2, 3][k % 6]] + 12,
            0.83,
            0.129 if k % 3 else 0.184,
            -0.38 + 0.06 * k,
            "harp",
            0.68,
        )
line(28, [(0, 65, 1.33, 0.86), (1.5, 69, 0.81, 0.81), (2.51, 74, 1.5, 1.0)], 0.246, "strings", -0.23)
line(29, [(0, 77, 1.39, 0.9), (1.45, 76, 0.67, 0.78), (2.18, 74, 1.34, 0.73)], 0.23, "strings", -0.23)
for j, (t, k) in enumerate([(77.6, 60), (77.98, 62), (78.29, 65), (78.72, 69), (79.35, 74), (80.9, 81)]):
    strike(t, k, 1.01, 0.235, 0.41 - 0.13 * j)
    chime(t + 0.012, k + 12, 0.085, -0.36 + 0.11 * j, 1.33)
sweep(82.19, 1.29, 0.33, 0.093, 177, 7010, 0.85)

# X. A two-beat dominant under the letters, resolving to D6/9 on the logo.
root(30, 0.443, 2.41)
thump(at(30), 0.716, 52, big=True)
veil(30, 0.131, 0.62, 0.82, "haze")
broken(at(30) + 0.031, [45, 52, 55, 62, 69], 0.092, 0.235, 2.28, -0.32)
line(30, [(1.0, 69, 1.52, 0.87), (2, 77, 1.06, 1.0), (3, 76, 1.44, 0.89)], 0.315, "keys")
bow(82.23, 57, 2.86, 0.167, 0.14, 0.63, 0.77, -28, 0.57, "brass", 3)
sweep(85.32, 1.24, 0.87, 0.073, 415, 8050)
veil(31, 0.124, 0.28, 0.71)
strike(85.44, 33, 1.39, 0.36, 0.01, "bass", 0.43)
strike(85.47, 69, 1.32, 0.285, 0.06)
for i, k in enumerate([45, 52, 55, 58, 61, 64, 67, 69]):
    strike(85.7 + 0.118 * i, k, 0.56, 0.164, -0.44 + 0.108 * i, "harp", 0.66)
# Allow the soundboard, not a loop, to carry the last eight seconds.
s = at(32)
thump(s, 0.591, 47, big=True)
strike(s, 38, 5.9, 0.472, 0.01, "bass", 0.49)
for i, k in enumerate([38, 45, 50, 54, 59, 64, 69]):
    strike(s - 0.041 + 0.017 * i, k, 6.9, 0.277 if i < 3 else 0.21, -0.21 + 0.053 * i, "keys", 0.49)
strike(s + 0.003, 74, 7.15, 0.418, 0.075, "keys", 0.599)
chime(s + 0.014, 74, 0.191, 0.19, 5.45)
chime(s + 0.026, 86, 0.094, -0.27, 4.15)
for i, k in enumerate([45, 54, 59, 64, 69, 74]):
    bow(
        s - 0.18 + u(-0.061, 0.061),
        k,
        1.85 + 0.13 * i,
        0.115 if i != 5 else 0.148,
        0.39 - i * 0.14,
        0.57,
        2.86,
        -8,
        -0.68,
        "strings",
        8,
    )
    bow(s + 0.045, k, 2.61, 0.081, 0.2 - i * 0.079, 1.0, 3.21, -4, -0.52, "haze", 4)
sweep(s + 0.12, 0.86, 2.68, 0.049, 350, 10120)
if __name__ == "__main__":
    mix(sys.argv[1])
