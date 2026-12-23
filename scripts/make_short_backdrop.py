"""Draws brand_assets/short_backdrop.mp4: chart paper with a stock-like line and its moving average, 32 seconds that repeat.

The line is made up. It carries no prices, and over the loop it rises as much as it falls.
Run it again only to change the look:  ~/.clipcutter/venv/bin/python scripts/make_short_backdrop.py
Add --still FILE.png to look at one frame first.
"""
import math
import random
import subprocess
import sys
from pathlib import Path

import torch

W, H, FPS, LOOP = 1080, 1920, 30, 32
STEP, POINTS = 9, 160          # one new price every 9 pixels; the whole history passes once per loop
SPAN, MID, LAST_X, WINDOW = STEP * POINTS, 1375, 930, 21
D = "mps" if torch.backends.mps.is_available() else "cpu"
OUT = Path(__file__).resolve().parent.parent / "brand_assets" / "short_backdrop.mp4"

yy, xx = torch.meshgrid(torch.arange(H, device=D, dtype=torch.float32), torch.arange(W, device=D, dtype=torch.float32), indexing="ij")


def color(h):
    return torch.tensor([int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)], device=D)[:, None, None]


NAVY, GOLD, BLUE, AMBER = color("050B2F"), color("F5C86B"), color("2F5BFF"), color("FFA41C")


def ramp(a, b, x):
    t = ((x - a) / (b - a)).clamp(0, 1)
    return t * t * (3 - 2 * t)


def glow(cx, cy, rx, ry):
    return torch.exp(-(((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2))


def paper():
    """Darker navy at the top, the normal navy from the captions down, with faint chart paper beside him."""
    beside = ramp(900, 1180, yy)
    captions = 1 - .62 * torch.exp(-(((yy - 1094) / 95) ** 4 + ((xx - 540) / 500) ** 8))
    grid = torch.maximum(ramp(1.6, .4, (torch.remainder(xx - 540 + 45, 90) - 45).abs()), ramp(1.6, .4, (torch.remainder(yy - 30 + 45, 90) - 45).abs()))
    return NAVY * (.60 + .42 * ramp(0, 1250, yy)) + BLUE * (.05 * glow(540, 1400, 760, 520) + grid * (.03 + .12 * beside) * captions)


def prices(seed=23, reach=165):
    r, swing, s = random.Random(seed), 1.0, [0.0]
    for _ in range(POINTS):
        swing = .8 * swing + .2 * (.35 + 1.9 * r.random() ** 2)
        s.append(s[-1] + r.gauss(0, 1) * swing * (2.6 if r.random() < .06 else 1))
    s = [a - s[-1] * i / POINTS for i, a in enumerate(s)][:POINTS]  # ends where it began, so it can repeat
    mid, half = (max(s) + min(s)) / 2, (max(s) - min(s)) / 2
    return torch.tensor([(a - mid) * reach / half for a in s], device=D)


PAPER, PRICE = paper(), prices()
AVERAGE = torch.stack([torch.stack([PRICE[(i - k) % POINTS] for k in range(WINDOW)]).mean() for i in range(POINTS)])
SHOWN = ramp(LAST_X + 1, LAST_X - 1, xx)
GRAIN = [(torch.rand(1, H, W, device=D) - .5) * (2.2 / 255) for _ in range(8)]


def line(s, off):
    """How far each pixel is from the jagged line, and how high the line is above it."""
    u = (xx + off) / STEP
    first, far = torch.floor(u), torch.full((H, W), 1e4, device=D)
    at = lambda i: MID - s[torch.remainder(i, POINTS).long()]
    for k in range(-2, 3):
        i = first + k
        x0, a, b = i * STEP - off, at(i), at(i + 1)
        t = (((xx - x0) * STEP + (yy - a) * (b - a)) / (STEP * STEP + (b - a) ** 2)).clamp(0, 1)
        far = torch.minimum(far, torch.sqrt((xx - x0 - t * STEP) ** 2 + (yy - a - t * (b - a)) ** 2))
    f = u - first
    return far, at(first) * (1 - f) + at(first + 1) * f


def frame(n):
    t = n / FPS
    off = SPAN * t / LOOP
    u = (LAST_X + off) / STEP
    i, f = math.floor(u), u - math.floor(u)
    y = MID - (float(PRICE[i % POINTS]) * (1 - f) + float(PRICE[(i + 1) % POINTS]) * f)
    im = PAPER + BLUE * (.62 * ramp(2.8, .9, line(AVERAGE, off)[0]) * SHOWN * (.4 + .6 * ramp(-900, 0, xx - LAST_X)))
    far, top = line(PRICE, off)
    age = SHOWN * (.58 + .42 * ramp(-900, 0, xx - LAST_X))
    im = im + AMBER * (.085 * age * ramp(LAST_X + 1, LAST_X - 170, xx) * ramp(0, 2, yy - top) * torch.exp(-(yy - top).clamp(min=0) / 210))
    im = im + (GOLD * .65 + AMBER * .35) * (age * (.60 * ramp(2.5, .9, far) + .05 * torch.exp(-far / 13)))
    r, q = torch.sqrt((xx - LAST_X) ** 2 + (yy - y) ** 2), (t / 2) % 1
    im = im + GOLD * (.80 * ramp(7.5, 5.5, r) + .20 * torch.exp(-(r / 24) ** 2) + .22 * (1 - q) ** 2 * ramp(2.2, .6, (r - 7 - 26 * q).abs()))
    return ((im + GRAIN[n % 8]).clamp(0, 1) * 255 + .5).byte().permute(1, 2, 0).contiguous().cpu().numpy()


if __name__ == "__main__":
    if "--still" in sys.argv:
        from PIL import Image
        Image.fromarray(frame(380)).save(sys.argv[sys.argv.index("--still") + 1])
        sys.exit()
    part = OUT.with_suffix(".part.mp4")
    ff = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
         "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-g", "60",
         "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-movflags", "+faststart", str(part)], stdin=subprocess.PIPE)
    for n in range(FPS * LOOP):
        ff.stdin.write(frame(n).tobytes())
    ff.stdin.close()
    if ff.wait():
        sys.exit("The backdrop could not be saved")
    part.replace(OUT)
    print(f"{OUT.name}: {OUT.stat().st_size / 1e6:.1f} MB")
