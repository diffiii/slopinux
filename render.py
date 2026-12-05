#!/usr/bin/env python3
"""Turn the demo screendumps into PNG screenshots and an animated GIF (throwaway).

Each output frame puts the three VM screens side by side. Pure standard library:
PPM in, PNG (zlib) and GIF (own LZW encoder) out.
"""

import os
import struct
import sys
import zlib

DEMO = sys.argv[1] if len(sys.argv) > 1 else "build/demo"
FRAMES = os.path.join(DEMO, "frames")
OUT = os.path.join(DEMO, "out")
NAMES = ["alpha", "beta", "gamma"]
GAP = 12
GAP_RGB = (60, 60, 60)
DELAY_CS = 50  # 0.5 s per captured frame


def read_ppm(path):
    with open(path, "rb") as f:
        data = f.read()
    parts = []
    pos = 0
    while len(parts) < 4:
        while data[pos:pos + 1].isspace():
            pos += 1
        if data[pos:pos + 1] == b"#":
            while data[pos:pos + 1] != b"\n":
                pos += 1
            continue
        start = pos
        while not data[pos:pos + 1].isspace():
            pos += 1
        parts.append(data[start:pos])
    pos += 1
    assert parts[0] == b"P6" and parts[3] == b"255", path
    w, h = int(parts[1]), int(parts[2])
    return w, h, data[pos:pos + w * h * 3]


def compose(index):
    screens = []
    for name in NAMES:
        path = os.path.join(FRAMES, "%s-%04d.ppm" % (name, index))
        if not os.path.exists(path) or os.path.getsize(path) == 0:
            return None
        screens.append(read_ppm(path))
    h = max(s[1] for s in screens)
    total_w = sum(s[0] for s in screens) + GAP * (len(screens) - 1)
    gap_row = bytes(GAP_RGB) * GAP
    rows = []
    for y in range(h):
        row = []
        for i, (w, sh, px) in enumerate(screens):
            if i:
                row.append(gap_row)
            row.append(px[y * w * 3:(y + 1) * w * 3] if y < sh else bytes(w * 3))
        rows.append(b"".join(row))
    return total_w, h, rows


def write_png(path, w, h, rows):
    raw = b"".join(b"\x00" + r for r in rows)

    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data +
                struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff))

    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
        f.write(chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)))
        f.write(chunk(b"IDAT", zlib.compress(raw, 9)))
        f.write(chunk(b"IEND", b""))


def lzw(indices, min_size):
    clear = 1 << min_size
    end = clear + 1
    out = bytearray()
    acc = 0
    nbits = 0

    def emit(code, size):
        nonlocal acc, nbits
        acc |= code << nbits
        nbits += size
        while nbits >= 8:
            out.append(acc & 0xff)
            acc >>= 8
            nbits -= 8

    size = min_size + 1
    table = {bytes([i]): i for i in range(clear)}
    next_code = end + 1
    emit(clear, size)
    cur = b""
    for b in indices:
        nxt = cur + bytes([b])
        if nxt in table:
            cur = nxt
            continue
        emit(table[cur], size)
        if next_code < 4096:
            table[nxt] = next_code
            next_code += 1
            if next_code > (1 << size) and size < 12:
                size += 1
        else:
            emit(clear, size)
            table = {bytes([i]): i for i in range(clear)}
            next_code = end + 1
            size = min_size + 1
        cur = bytes([b])
    if cur:
        emit(table[cur], size)
    emit(end, size)
    if nbits:
        out.append(acc & 0xff)
    blocks = bytearray()
    for i in range(0, len(out), 255):
        part = out[i:i + 255]
        blocks.append(len(part))
        blocks += part
    blocks.append(0)
    return bytes(blocks)


def write_gif(path, frames):
    colours = {}
    for _, _, rows, _ in frames:
        for r in rows:
            for i in range(0, len(r), 3):
                c = r[i:i + 3]
                if c not in colours:
                    colours[c] = len(colours)
                    if len(colours) > 256:
                        raise SystemExit("more than 256 colours")
    palette = list(colours)
    bits = max(2, (len(palette) - 1).bit_length())
    palette += [b"\x00\x00\x00"] * ((1 << bits) - len(palette))
    w, h = frames[0][0], frames[0][1]
    with open(path, "wb") as f:
        f.write(b"GIF89a" + struct.pack("<HHBBB", w, h, 0x80 | (bits - 1), 0, 0))
        f.write(b"".join(palette))
        f.write(b"\x21\xff\x0bNETSCAPE2.0\x03\x01\x00\x00\x00")
        for _, _, rows, delay in frames:
            indices = bytes(colours[r[i:i + 3]] for r in rows for i in range(0, len(r), 3))
            f.write(b"\x21\xf9\x04\x00" + struct.pack("<H", delay) + b"\x00\x00")
            f.write(b"\x2c" + struct.pack("<HHHHB", 0, 0, w, h, 0))
            f.write(bytes([bits]) + lzw(indices, bits))
        f.write(b"\x3b")


def main():
    os.makedirs(OUT, exist_ok=True)
    count = 0
    while os.path.exists(os.path.join(FRAMES, "alpha-%04d.ppm" % count)):
        count += 1
    frames = []
    last = None
    for i in range(count):
        c = compose(i)
        if c is None:
            continue
        w, h, rows = c
        if last is not None and rows == last[2]:
            frames[-1][3] += DELAY_CS
            continue
        frames.append([w, h, rows, DELAY_CS])
        last = c
    frames[-1][3] += 400
    print("render: %d captured, %d distinct frames, %dx%d" % (count, len(frames), frames[0][0], frames[0][1]))
    write_png(os.path.join(OUT, "demo-final.png"), *frames[-1][:3])
    # A screenshot from the middle of the exchange: the first frame where every
    # screen shows a reply line would need OCR; pick evenly spaced ones instead.
    for k, idx in enumerate([len(frames) // 3, 2 * len(frames) // 3]):
        write_png(os.path.join(OUT, "demo-step%d.png" % (k + 1)), *frames[idx][:3])
    write_gif(os.path.join(OUT, "demo.gif"), [tuple(f) for f in frames])
    for name in sorted(os.listdir(OUT)):
        print("render: %s %d bytes" % (name, os.path.getsize(os.path.join(OUT, name))))


if __name__ == "__main__":
    main()
