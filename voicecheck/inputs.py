"""Pure input readers. All offsets refer to the immutable original script."""

import json
import re
import subprocess
import tempfile
from pathlib import Path

from pypdf import PdfReader


def cmd(argv, timeout=90):
    p = subprocess.run(argv, capture_output=True, timeout=timeout)
    if p.returncode:
        raise ValueError(f"{Path(argv[0]).name} 无法处理此文件，请确认格式及工具依赖。")
    return p.stdout.decode("utf-8", "replace")


def ocr(image):
    return cmd(["tesseract", str(image), "stdout", "-l", "chi_sim+eng", "--psm", "11"], 25).strip()


def read_text(path):
    if path.stat().st_size > 8_000_000:
        raise ValueError("文本文件不能超过 8 MB")
    try:
        return path.read_text("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("请将文稿另存为 UTF-8 编码") from None


def sentences(t):
    for x in re.split(r"(?<=[。！？!?；])|(?<=\.)(?=\s+[A-Z])|\n+", t):
        x = x.strip()
        for k in range(0, len(x), 420):
            if x[k : k + 420].strip():
                yield x[k : k + 420].strip()


def pdf_text(path):
    pdf = PdfReader(path)
    if pdf.is_encrypted:
        raise ValueError("请使用未加密的 PDF")
    if len(pdf.pages) > 200:
        raise ValueError("单份 PDF 最多 200 页")
    for i, p in enumerate(pdf.pages, 1):
        text = p.extract_text() or ""
        if len(text.strip()) < 8:
            with tempfile.TemporaryDirectory() as d:
                try:
                    cmd(
                        [
                            "pdftoppm",
                            "-f",
                            str(i),
                            "-l",
                            str(i),
                            "-scale-to",
                            "1600",
                            "-singlefile",
                            "-png",
                            str(path),
                            str(Path(d) / "p"),
                        ]
                    )
                    text = ocr(Path(d) / "p.png") or text
                except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
                    raise ValueError(
                        f"第 {i} 页需要 OCR，请检查 Poppler 与 Tesseract 中文包"
                    ) from exc
        yield i, text


def extract(path: Path, name, doc=0):
    ext = path.suffix.lower()
    if ext == ".json":
        obj = json.loads(read_text(path))
        if not isinstance(obj, dict) or not isinstance(obj.get("elements"), list):
            raise ValueError("需要包含 elements 的 CaroCut data.json")
        lines = (
            (int(el.get("page", 1)), str(el["content"]))
            for el in obj["elements"]
            if isinstance(el, dict) and el.get("type") in ("text", "title") and el.get("content")
        )
    elif ext == ".pdf":
        lines = pdf_text(path)
    else:
        lines = enumerate(read_text(path).split("\f"), 1)
    result = []
    for page, txt in lines:
        for quote in sentences(txt):
            result.append({"source": name, "doc": doc, "page": page, "quote": quote})
            if len(result) > 6000:
                raise ValueError("每份资料最多 6000 个文本片段")
    if not result:
        raise ValueError(f"未能从 {name} 提取可核查的段落")
    return result


def seconds(s):
    t = s.replace(",", ".").split(":")
    return sum(float(v) * 60**k for k, v in enumerate(t[::-1]))


TS = r"(?:\d{1,3}:)?[0-5]\d:[0-5]\d[.,]\d{3}"


TAG = re.compile(
    rf"</?(?:i|b|u|c|v|font|ruby|rt|lang|em|strong)(?:\.[\w-]+)*(?:[ \t]+[^<>\n]*)?>|<{TS}>",
    re.I,
)
TIMING = re.compile(rf"[ \t]*({TS})[ \t]*-->[ \t]*({TS})(?:[ \t]+.*)?")
VO = re.compile(r'^[ \t>*-]*\[(VO_\d+)\](?:\*\*)?[ \t:：]*["“]?(.+?)["”]?[ \t]*$')


def parse_script(text):
    return parse_with_warnings(text)[:2]


def parse_with_warnings(text, fmt=""):
    warnings = []
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    rows = []

    def add(raw, start, end, begin=None, finish=None, vid=None):
        clean = TAG.sub("", raw).strip().replace("\n", " ")
        if not clean:
            return
        if len(clean) > 640:
            raise ValueError("单段口播最长 640 字，请拆分后重试")
        if begin is not None and (begin < 0 or finish <= begin):
            raise ValueError("字幕时间区间无效")
        rows.append(
            dict(
                id=vid or f"VO_{len(rows) + 1:03d}",
                text=clean,
                start=begin,
                end=finish,
                span=[start, end],
            )
        )

    if "-->" in text or fmt in ("srt", "vtt") or text.startswith("WEBVTT"):
        for block in re.finditer(r"(?m)^[ \t]*\S[^\n]*(?:\n(?![ \t]*$).+)*", text):
            parts = block[0].split("\n")
            first = parts[0].strip()
            line = text.count("\n", 0, block.start()) + 1
            if re.match(r"^(NOTE|STYLE|REGION)(?:\s|$)", first):
                continue
            if line == 1 and re.match(r"^WEBVTT(?:\s|$)", first):
                if not any("-->" in part for part in parts):
                    continue
                raise ValueError("第 1 行 WEBVTT 头后须空一行")
            offset = int(
                len(parts) > 1
                and "-->" not in first
                and not re.match(r"\d+:.*->", first)
                and (
                    first.isdigit() or "-->" in parts[1] or re.match(r"\d+:", parts[1]) is not None
                )
            )
            line += offset
            timing = TIMING.fullmatch(parts[offset])
            if not timing or seconds(timing[1]) >= seconds(timing[2]):
                raise ValueError(f"第 {line} 行字幕时间码无效")
            for n, part in enumerate(parts[offset + 1 :], line + 1):
                if "-->" in part or re.match(r"\s*\d+:\d+.*->", part):
                    raise ValueError(f"第 {n} 行字幕时间码异常，请检查分隔空行")
            raw = "\n".join(parts[offset + 1 :]).rstrip()
            if not TAG.sub("", raw).strip():
                warnings.append(f"第 {line} 行时间码后没有字幕正文，已跳过")
                continue
            start = block.start() + sum(len(v) + 1 for v in parts[: offset + 1])
            add(raw, start, start + len(raw), seconds(timing[1]), seconds(timing[2]))
        if not rows:
            raise ValueError("第 1 行起未找到有效的 SRT / VTT 字幕")
    elif re.search(r"\[VO_\d+\]", text):
        for n, line in enumerate(re.finditer(r"(?m)^.*$", text), 1):
            m = VO.fullmatch(line[0])
            if m and TAG.sub("", m[2]).strip():
                add(m[2], line.start() + m.start(2), line.start() + m.end(2), vid=m[1])
            elif line[0].strip() and not line[0].lstrip().startswith(("#", ">")):
                warnings.append(f"第 {n} 行缺少 VO 编号或正文，未纳入审校")
        if len(set(x["id"] for x in rows)) != len(rows):
            raise ValueError("口播编号重复")
    else:
        for m in re.finditer(r"(?m)^(?![ \t]*[#>])(.+)$", text):
            n = m.start()
            for value in sentences(m[1]):
                i = text.index(value, n)
                n = i + len(value)
                add(value, i, n)
    if not rows:
        raise ValueError("未识别出口播，请上传有效稿件或有声视频。")
    if len(rows) > 500:
        raise ValueError("单个任务最多 500 段口播")
    return text, rows, warnings


def stamp(time):
    ms = round(time * 1000)
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"


def srt(rows):
    return (
        "\n\n".join(
            f"{i}\n{stamp(row['start'])} --> {stamp(row['end'])}\n{row['text']}"
            for i, row in enumerate(rows, 1)
        )
        + "\n"
    )


def revised(original, items):
    for row in sorted(items, key=lambda r: r["span"][0], reverse=True):
        if row.get("decision") == "accepted":
            a, b = row["span"]
            original = original[:a] + row["revision"] + original[b:]
    return original


def check_video(path):
    meta = json.loads(
        cmd(
            [
                "ffprobe",
                "-v",
                "error",
                "-protocol_whitelist",
                "file,pipe",
                "-show_entries",
                "format=duration:stream=codec_type,width,height",
                "-of",
                "json",
                str(path),
            ],
            20,
        )
    )
    v = next((s for s in meta["streams"] if s["codec_type"] == "video"), None)
    duration = float(meta["format"].get("duration", 0))
    if not v or not 0 < duration <= 1800 or v.get("width", 0) * v.get("height", 0) > 9000000:
        raise ValueError("请使用不超过 30 分钟、4K 以内的视频")
    return duration, any(s["codec_type"] == "audio" for s in meta["streams"])


def get_frame(video, at, out):
    cmd(
        [
            "ffmpeg",
            "-v",
            "error",
            "-threads",
            "2",
            "-protocol_whitelist",
            "file,pipe",
            "-ss",
            str(max(0, at)),
            "-i",
            str(video),
            "-frames:v",
            "1",
            "-vf",
            "scale=1280:-2",
            "-y",
            str(out),
        ],
        25,
    )
