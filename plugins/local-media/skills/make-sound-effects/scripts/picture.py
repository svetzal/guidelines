"""Draw a sound: how loud it is over time, and which pitches it holds."""

from itertools import pairwise

import numpy as np
from PIL import Image, ImageDraw

WIDTH, LEVEL, PITCH, EDGE = 1200, 160, 420, 56  # pixels: the drawing, its two parts, and room for the numbers
LOWEST, HIGHEST = 40, 16_000  # Hz
FAINTEST = -20  # dB; the strongest pitch of a sound is not taken as bright below this, so that silence is black
SPAN = 80  # dB from black to the brightest colour
COLOURS = ((0, (8, 8, 20)), (0.35, (70, 20, 110)), (0.65, (215, 60, 70)), (0.85, (250, 170, 50)), (1, (255, 250, 200)))


def pitches(mono, rate: int, columns: int, rows: int):
    """The strength of each pitch at each moment, in dB below the strongest; high pitches at the top."""
    size = 2048
    padded = np.pad(mono, size // 2)
    starts = np.linspace(0, max(0, len(mono) - 1), columns).astype(int)
    window = np.hanning(size)
    strength = np.stack([np.abs(np.fft.rfft(padded[at : at + size] * window)) for at in starts], axis=1)
    edges = np.geomspace(LOWEST, min(HIGHEST, rate / 2), rows + 1) * size / rate
    bands = [strength[int(low) : max(int(low) + 1, int(high))].max(axis=0) for low, high in pairwise(edges)]
    table = 20 * np.log10(np.maximum(np.stack(bands[::-1]), 1e-9))
    return table - max(table.max(), FAINTEST)


def coloured(table):
    share = np.clip(1 + table / SPAN, 0, 1)
    places, colours = [place for place, _ in COLOURS], np.array([colour for _, colour in COLOURS])
    return np.stack([np.interp(share, places, colours[:, part]) for part in range(3)], axis=-1).astype(np.uint8)


def tick(seconds: float) -> float:
    """A round number of seconds between marks, for about ten marks."""
    return next((step for step in (0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 30) if seconds / step <= 12), 60)


def draw(audio, rate: int) -> Image.Image:
    """Loudness above, from -60 dB to the peak, left and right in two colours. Pitch below, from 40 Hz to 16 kHz."""
    sheet = Image.new("RGB", (WIDTH + EDGE, LEVEL + PITCH + 40), (24, 24, 28))
    pen = ImageDraw.Draw(sheet)
    edges = np.linspace(0, len(audio), WIDTH + 1).astype(int)
    for side, colour in ((0, (90, 170, 255)), (1, (255, 150, 90))):
        loud = [np.abs(audio[a : max(b, a + 1), side]).max() for a, b in pairwise(edges)]
        heights = np.clip(1 + 20 * np.log10(np.maximum(loud, 1e-6)) / 60, 0, 1) * (LEVEL - 10)
        pen.line([(EDGE + x, LEVEL - height) for x, height in enumerate(heights)], fill=colour)
    sheet.paste(Image.fromarray(coloured(pitches(audio.mean(axis=1), rate, WIDTH, PITCH))), (EDGE, LEVEL + 10))
    for level in (0, -20, -40):
        pen.text((4, LEVEL - (1 + level / 60) * (LEVEL - 10) - 5), f"{level} dB", fill="white")
    top = min(HIGHEST, rate / 2)
    for hertz in (100, 1000, 10_000):
        y = LEVEL + 10 + PITCH * (1 - np.log(hertz / LOWEST) / np.log(top / LOWEST))
        pen.text((4, y - 5), f"{hertz} Hz", fill="white")
        pen.line([(EDGE - 4, y), (EDGE, y)], fill="white")
    seconds, step = len(audio) / rate, tick(len(audio) / rate)
    for mark in range(int(seconds / step) + 1):
        x = EDGE + mark * step / seconds * WIDTH
        pen.line([(x, 0), (x, LEVEL)], fill=(70, 70, 78))
        pen.text((min(x, WIDTH + EDGE - 30), LEVEL + PITCH + 16), f"{mark * step:g} s", fill="white")
    return sheet
