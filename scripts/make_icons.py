"""Draws the app icon (navy tile, white delta wing, blue gauge arc) as PNGs. Stdlib only."""
import math, struct, zlib, sys, os

def png(path, w, h, px):
    raw = b"".join(b"\x00" + bytes(px[y * w * 4:(y + 1) * w * 4]) for y in range(h))
    def chunk(t, d): return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    open(path, "wb").write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
                           + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))

def inside_tri(x, y, a, b, c):
    def s(p, q, r): return (p[0] - r[0]) * (q[1] - r[1]) - (q[0] - r[0]) * (p[1] - r[1])
    d1, d2, d3 = s((x, y), a, b), s((x, y), b, c), s((x, y), c, a)
    return not ((d1 < 0 or d2 < 0 or d3 < 0) and (d1 > 0 or d2 > 0 or d3 > 0))

def shade(u, v, maskable):
    # u,v in 0..1. returns rgba
    pad = 0.0 if maskable else 0.04
    r = 0.0 if maskable else 0.2
    if not maskable:
        cx = min(max(u, pad + r), 1 - pad - r); cy = min(max(v, pad + r), 1 - pad - r)
        if (u - cx) ** 2 + (v - cy) ** 2 > r * r: return (0, 0, 0, 0)
    col = (15, 27, 45, 255)
    s = 0.8 if maskable else 1.0  # keep art inside maskable safe zone
    x, y = (u - 0.5) / s + 0.5, (v - 0.5) / s + 0.5
    d = math.hypot(x - 0.5, y - 0.6)
    ang = math.atan2(0.6 - y, x - 0.5)
    if 0.33 < d < 0.39 and 0.15 < ang < math.pi - 0.15: col = (51, 140, 237, 255)
    if 0.33 < d < 0.39 and 0.15 < ang < 1.2: col = (242, 166, 0, 255)
    # delta wing
    if inside_tri(x, y, (0.5, 0.22), (0.24, 0.66), (0.76, 0.66)) and not inside_tri(x, y, (0.5, 0.56), (0.38, 0.66), (0.62, 0.66)):
        col = (255, 255, 255, 255)
    if abs(x - 0.5) < 0.025 and 0.5 < y < 0.74: col = (255, 255, 255, 255)
    return col

def render(size, maskable=False, ss=3):
    px = []
    for j in range(size):
        for i in range(size):
            acc = [0, 0, 0, 0]
            for a in range(ss):
                for b in range(ss):
                    c = shade((i + (a + .5) / ss) / size, (j + (b + .5) / ss) / size, maskable)
                    acc = [acc[k] + c[k] * (c[3] / 255 if k < 3 else 1) for k in range(4)]
            n = ss * ss
            al = acc[3] / n
            px += [int(acc[k] / n * 255 / al) if al else 0 for k in range(3)] + [int(al)]
    return px

out = sys.argv[1] if len(sys.argv) > 1 else "public/icons"
for name, size, m in [("icon-192.png", 192, False), ("icon-512.png", 512, False), ("maskable-512.png", 512, True), ("apple-touch-icon.png", 180, True)]:
    png(os.path.join(out, name), size, size, render(size, m))
print("icons written")
