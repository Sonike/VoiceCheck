"""Generate an original synthetic video and timed script on macOS, no music or network."""

import math
import random
import subprocess as sp
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
# Keep this offline media maker independent from service dependencies.
OUT = Path(__file__).resolve().parents[1] / "examples/lab"
claims = [
    (
        "室内试验使用 24 台传感器，A、B 两组各 12 台。",
        "室内试验使用二十四台传感器，诶、比两组各十二台。",
        "双组无线传感器试验",
        "12 台",
        "12 台",
    ),
    (
        "室内 B 组的送达率相较 A 组提升了 12%。",
        "室内，比组的送达率相较诶组提升了百分之十二。",
        "室内数据包送达率",
        "80%",
        "92%",
    ),
    (
        "室内 B 组的延迟中位数为 95 毫秒。",
        "室内，比组的延迟中位数为九十五毫秒。",
        "传输延迟中位数",
        "120 ms",
        "95 ms",
    ),
    (
        "室外 B 组的送达率达到了 92%。",
        "室外，比组的送达率达到了百分之九十二。",
        "不同场地的送达率",
        "92%",
        "88%",
    ),
    (
        "室外复测持续了 6 小时。",
        "室外复测持续了六小时。",
        "两次试验的时长",
        "48 h",
        "6 h",
    ),
    ("B 组实际续航时间更长。", "比组实际续航时间更长。", "设备续航时间", "—", "—"),
]


def stamp(frame):
    ms = round(frame * 1000 / 24)
    return f"00:00:{ms // 1000:02},{ms % 1000:03}"


def draw(n, phase, out):
    _, _, title, a, b = claims[n]
    rng = random.Random(3)
    im = Image.new("RGB", (1600, 900), "#0a132b")
    d = ImageDraw.Draw(im, "RGBA")
    for y in range(900):
        r = 1 - abs(y - 500) / 650
        d.line((0, y, 1600, y), fill=(10 + int(8 * r), 20 + int(18 * r), 43 + int(36 * r)))
    for x in range(0, 1600, 44):
        for y in range(0, 900, 44):
            d.ellipse((x, y, x + 2, y + 2), fill=(115, 161, 226, 72))
    for x in range(-2000, 2400, 140):
        d.line((x, 900, x + 1340, 230), fill=(103, 163, 225, 29), width=2)
        d.line((x, 900, x - 1340, 230), fill=(103, 163, 225, 29), width=2)
    for i in range(140):
        x = rng.randint(0, 1600)
        y = rng.randint(200, 820)
        d.ellipse((x, y, x + 3, y + 3), fill=(69, 161, 250, rng.randint(50, 150)))

    def tx(x, y, s, size, fc="#f0f6ff", font="B", anchor="lm"):
        face = ImageFont.truetype(
            "/System/Library/Fonts/STHeiti " + ("Medium" if font == "B" else "Light") + ".ttc",
            size,
            index=1,
        )
        d.text(
            (x, y),
            s,
            font=face,
            fill=fc,
            anchor=anchor,
            stroke_width=1 if size > 45 else 0,
        )

    tx(80, 89, "FIELD LAB     /     0" + str(n + 1), 29, "#91b2ee")
    tx(80, 171, title, 54)
    tx(1520, 86, "模拟试验   •   IOT    01", 29, "#91b2ee", anchor="rm")
    for j, (x, accent, val) in enumerate([(405, (92, 151, 255), a), (1195, (39, 222, 213), b)]):
        y = 573
        for i in range(22, 0, -1):
            r = 180 + i * 9
            d.ellipse((x - r, y - r * 0.52, x + r, y + r * 0.52), fill=(*accent, 4))
        for i in range(3):
            r = 200 + ((phase * 7 + 56 * i) % 168)
            d.ellipse(
                (x - r, y - r * 0.5, x + r, y + r * 0.5),
                outline=(*accent, 125 - i * 27),
                width=2,
            )

        def pos(u, v, h):
            return (x + (u - v) * 1.12, y + (u + v) * 0.53 - h)

        def box(u, v, w, h, z, th, top, side, border):
            p = [
                pos(u - w, v - h, z),
                pos(u + w, v - h, z),
                pos(u + w, v + h, z),
                pos(u - w, v + h, z),
            ]
            q = [(k, py + th) for k, py in p]
            for i in [1, 2]:
                d.polygon([p[i], p[i + 1], q[i + 1], q[i]], fill=side, outline=border, width=2)
            d.polygon(p, fill=top, outline=border, width=3)

        box(0, 0, 111, 111, -15, 18, (*accent, 58), (*accent, 40), (*accent, 108))
        box(0, 0, 102, 102, 15, 15, (*accent, 62), (*accent, 58), (*accent, 167))
        box(0, 0, 93, 93, 52, 15, "#163658", "#061832", accent)
        for k in range(-72, 79, 12):
            for side in [-1, 1]:
                d.line(
                    [
                        pos(k, side * 88, 53),
                        pos(k, side * 68, 53),
                        pos(k * 0.65, side * 48, 53),
                    ],
                    fill=(*accent, 175),
                    width=2,
                )
                d.line(
                    [
                        pos(side * 88, k, 53),
                        pos(side * 68, k, 53),
                        pos(side * 48, k * 0.65, 53),
                    ],
                    fill=(*accent, 175),
                    width=2,
                )
                box(k, side * 89, 3, 8, 60, 7, "#c4dafa", "#587ea2", "#92b3cc")
                box(side * 89, k, 8, 3, 60, 7, "#c4dafa", "#587ea2", "#92b3cc")
        box(0, 0, 52, 52, 80, 22, "#233e6b", "#091630", accent)
        box(0, 0, 40, 40, 84, 4, "#081a35", "#152c47", accent)
        for k in [17, 32, 47]:
            d.arc((x - k, y - 78 - k, x + k, y - 78 + k), 208, 332, fill=accent, width=6)
        d.ellipse((x - 5, y - 83, x + 5, y - 73), fill=accent)
        prefix = (["A 组", "B 组"] if n not in (3, 4) else ["室内", "室外"])[j]
        tx(x, 274, prefix, 38, accent, anchor="mm")
        tx(x, 363, val, 78, anchor="mm")
    for k in range(5):
        pts = []
        for h in range(360):
            dy = (
                math.sin(h / 20 - phase * 0.26 + k * 0.52)
                * math.sin(math.pi * h / 360) ** 2
                * (45 + k * 8)
            )
            pts.append((620 + h, 519 + dy))
        d.line(pts, fill=(100, 198, 253, 220 - k * 31), width=4)
    im.save(out)


def main():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        start = 0
        subs = []
        segments = []
        for i, (claim, speech, *_) in enumerate(claims):
            audio = tmp / "a.aiff"
            sp.run(
                ["say", "-v", "Tingting", "-r", "172", "-o", str(audio), speech],
                check=True,
            )
            dur = float(
                sp.check_output(
                    [
                        "ffprobe",
                        "-v",
                        "error",
                        "-show_entries",
                        "format=duration",
                        "-of",
                        "csv=p=0",
                        str(audio),
                    ]
                )
            )
            count = math.ceil((dur + 0.7) * 24)
            subs.append(f"{i + 1}\n{stamp(start)} --> {stamp(start + count)}\n{claim}")
            start += count
            for p in range(24):
                draw(i, p, tmp / f"{p:02}.png")
            clip = tmp / f"clip{i}.mp4"
            sp.run(
                [
                    "ffmpeg",
                    "-loglevel",
                    "error",
                    "-stream_loop",
                    "-1",
                    "-framerate",
                    "12",
                    "-i",
                    str(tmp / "%02d.png"),
                    "-i",
                    str(audio),
                    "-af",
                    "adelay=280:all=1,apad",
                    "-ar",
                    "24000",
                    "-c:a",
                    "aac",
                    "-r",
                    "24",
                    "-threads",
                    "4",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-crf",
                    "19",
                    "-pix_fmt",
                    "yuv420p",
                    "-t",
                    str(count / 24),
                    str(clip),
                ],
                check=True,
            )
            segments.append(f"file '{clip}'")
        (tmp / "files").write_text("\n".join(segments))
        sp.run(
            [
                "ffmpeg",
                "-loglevel",
                "error",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(tmp / "files"),
                "-c",
                "copy",
                "-movflags",
                "+faststart",
                str(OUT / "sample.mp4"),
            ],
            check=True,
        )
        (OUT / "sample.srt").write_text("\n\n".join(subs) + "\n")


if __name__ == "__main__":
    main()
