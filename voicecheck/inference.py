"""Model access is explicit. No external endpoint is contacted in local modes."""

import json
import os
import re
from functools import lru_cache
from pathlib import Path

from .config import MODELS


@lru_cache(maxsize=1)
def local_model():
    import mlx_lm

    return mlx_lm.load(str(MODELS / "qwen"))


def invoke(messages, mode, limit=480, *, endpoint=None, model=None):
    if mode == "qwen":
        from mlx_lm import stream_generate
        from mlx_lm.sample_utils import make_sampler

        net, tok = local_model()
        prompt = tok.apply_chat_template(messages, add_generation_prompt=True, tokenize=False)
        result = ""
        for part in stream_generate(
            net, tok, prompt=prompt, max_tokens=limit, sampler=make_sampler(temp=0)
        ):
            result += part.text
            if result.rstrip().endswith("}"):
                try:
                    json.loads(result.strip().removeprefix("\x60\x60\x60json").strip())
                    break
                except ValueError:
                    pass
        return result, part.prompt_tokens, part.generation_tokens
    if mode != "remote":
        raise ValueError("模型模式无效")
    import httpx

    url = (endpoint or os.environ["VC_API_BASE"]).rstrip("/") + "/chat/completions"
    headers = {}
    if os.environ.get("VC_API_KEY"):
        headers["Authorization"] = "Bearer " + os.environ["VC_API_KEY"]
    r = httpx.post(
        url,
        json={
            "model": model or os.environ["VC_MODEL"],
            "messages": messages,
            "temperature": 0,
            "max_tokens": limit,
            "response_format": {"type": "json_object"},
        },
        headers=headers,
        timeout=90,
    )
    if r.status_code != 200:
        raise RuntimeError("模型接口返回 HTTP " + str(r.status_code))
    data = r.json()
    usage = data.get("usage") or {}
    return (
        data["choices"][0]["message"]["content"],
        usage.get("prompt_tokens", 0),
        usage.get("completion_tokens", 0),
    )


def read_object(raw):
    raw = re.sub(r"<think>[\s\S]*?</think>", "", raw)
    start = raw.find("{")
    if start < 0:
        raise ValueError("没有 JSON 对象")
    try:
        return json.JSONDecoder().raw_decode(raw[start:])[0]
    except RecursionError:
        raise ValueError("JSON 嵌套过深") from None


@lru_cache(maxsize=1)
def speech_model():
    from faster_whisper import WhisperModel

    return WhisperModel(
        str(MODELS / "whisper"),
        device="cpu",
        compute_type="int8",
        cpu_threads=4,
        local_files_only=True,
    )


def transcribe(path: Path, progress=None):
    import tempfile

    from .inputs import cmd

    with tempfile.TemporaryDirectory() as directory:
        wav = str(Path(directory) / "voice.wav")
        cmd(
            [
                "ffmpeg",
                "-v",
                "error",
                "-protocol_whitelist",
                "file,pipe",
                "-i",
                str(path),
                "-vn",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-y",
                wav,
            ],
            150,
        )
        import wave

        import numpy as np

        with wave.open(wav, "rb") as fd:
            samples = (
                np.frombuffer(fd.readframes(fd.getnframes()), dtype="<i2").astype(np.float32)
                / 32768.0
            )
        segments, info = speech_model().transcribe(
            samples,
            word_timestamps=True,
            vad_filter=True,
            beam_size=3,
            condition_on_previous_text=False,
        )
        out = []
        for seg in segments:
            if progress:
                progress(seg.end / max(0.1, info.duration))
            if seg.text.strip() and seg.end > seg.start:
                out.append(
                    dict(
                        start=seg.start,
                        end=min(info.duration, seg.end),
                        text=seg.text.strip(),
                        words=[
                            dict(word=w.word, start=w.start, end=min(info.duration, w.end))
                            for w in (seg.words or [])
                        ],
                    )
                )
        if not out:
            raise ValueError("未识别到语音，可上传字幕辅助定位")
        return out
