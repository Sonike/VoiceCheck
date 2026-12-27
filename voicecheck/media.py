"""Time alignment and cross-channel number checks. Never infer timestamps from script length."""

import re
import subprocess
import tempfile
from difflib import SequenceMatcher
from pathlib import Path

from .inputs import cmd, get_frame, ocr
from .quantity import parse, show
from .retrieval import normalize


def align(rows, speech):
    # Match transcript to script once, preserving order. Low-overlap rows stay unaligned.
    def pack(items):
        text = []
        lookup = []
        for i, item in enumerate(items):
            v = re.sub(r"[\W_]+", "", normalize(item["text"]))
            text.append(v)
            lookup.extend([i] * len(v))
        return "".join(text), lookup

    if not speech:
        return
    units = []
    for segment in speech:
        words = [dict(w, text=w.get("word", w.get("text", ""))) for w in segment.get("words") or []]
        words = [w for w in words if w["end"] > w["start"] or re.search(r"\w", w["text"])]
        if words and all(w["end"] > w["start"] for w in words):
            units.extend(words)
        else:
            units.append(segment)
    if all(r["start"] is not None for r in rows):
        for r in rows:
            r["speech"] = "".join(
                x["text"] for x in units if r["start"] <= (x["start"] + x["end"]) / 2 < r["end"]
            ).strip()
        return
    a, ar = pack(rows)
    b, br = pack(units)
    if max(len(a), len(b)) > 40000:
        raise ValueError("自动对齐最多支持 4 万字，请分段或提供时间码")
    matches = [[] for _ in rows]
    for s, t, n in SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        for k in range(n):
            matches[ar[s + k]].append(t + k)
    # Only divide an ASR unit when multiple script rows share it.
    bounds = {}
    for pos, index in enumerate(br):
        bounds.setdefault(index, [pos, pos])[1] = pos + 1

    def at(index, pos):
        lo, hi = bounds[index]
        unit = units[index]
        return unit["start"] + (unit["end"] - unit["start"]) * (pos - lo) / (hi - lo)

    aligned = [
        (r, m) for r, m in zip(rows, matches) if len(m) >= max(2, len(normalize(r["text"])) * 0.32)
    ]
    previous = 0
    for i, (r, m) in enumerate(aligned):
        first, last = br[m[0]], br[m[-1]]
        left, right = bounds[first][0], bounds[last][1]
        if i and br[aligned[i - 1][1][-1]] == first:
            left = m[0]
        if i + 1 < len(aligned) and br[aligned[i + 1][1][0]] == last:
            right = m[-1] + 1
        start = max(previous, at(first, left))
        end = at(last, right)
        if round(end, 3) <= round(start, 3):
            continue
        parts = []
        for j in range(first, last + 1):
            if j not in bounds:
                continue
            lo, hi = bounds[j]
            parts.append(
                units[j]["text"]
                if left <= lo and right >= hi
                else b[max(left, lo) : min(right, hi)]
            )
        r.update(start=start, end=end, speech="".join(parts).strip(), aligned=True)
        previous = end


def _measures(value):
    return [q for q in parse(value) if q.kind != "数值"]


def quantities(value):
    return {show(q.value / q.factor) + {"ms": "毫秒"}.get(q.unit, q.unit) for q in _measures(value)}


def missing(text, observed):
    for q in _measures(text):
        peers = [p for p in observed if p.same_kind(q)]
        if not any(p.value == q.value for p in peers):
            yield q.text, list(dict.fromkeys(p.text for p in peers))


def read_slide(frame):
    """Two tiles recover adjacent numeric columns Tesseract often merges on dark slides."""
    normal = ocr(frame)
    blocks = []
    with tempfile.TemporaryDirectory() as tmp:
        for offset in ("0", "iw/2"):
            piece = Path(tmp) / "tile.png"
            cmd(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-i",
                    str(frame),
                    "-vf",
                    f"crop=iw/2:ih:{offset}:0,format=gray,lut=y='if(gt(val,135),0,255)'",
                    "-y",
                    str(piece),
                ],
                15,
            )
            blocks.extend(ocr(piece).splitlines())

    def usable(line):
        return bool(
            re.search(
                r"[\u4e00-\u9fff]{2,}|[a-zA-Z]{4,}|\d+\s*(%|ms|h|台|秒|个|年|月|日|元|米|千)",
                line,
            )
        )

    tiles = [s for s in blocks if usable(s)]
    out = [
        s
        for s in normal.splitlines()
        if usable(s) and (not quantities(s) or not quantities(" ".join(tiles)))
    ]
    return "\n".join(dict.fromkeys(out + tiles)) or normal


def channel_check(row, video, frame, duration):
    result = {"alerts": []}
    text = row["text"]
    if row["start"] is None:
        result["alerts"].append("没有可靠时间码，跳过画面对照。")
        return result
    if row["start"] >= duration:
        result["alerts"].append("字幕超出视频长度。")
        return result
    at = min((row["start"] + row["end"]) / 2, max(0, duration - 0.08))
    try:
        if not frame.is_file():
            get_frame(video, at, frame)
        value = read_slide(frame)
        result.update(frame=frame.name, at=round(at, 3), ocr=value[:700])
        for q, targets in missing(text, _measures(value)):
            if targets:
                result["alerts"].append(
                    f"口播的 {q} 未在中帧检出，画面有 {' / '.join(targets[:5])}，请核对口径。"
                )
    except (OSError, ValueError, subprocess.SubprocessError):
        result["alerts"].append("中帧或文字识别失败，建议查看原片。")
    if row.get("speech"):
        diff = {q for q, _ in missing(text, _measures(row["speech"]))}
        if diff:
            result["alerts"].append("语音识别未复现 " + "、".join(sorted(diff)) + "，请回听。")
    return result
