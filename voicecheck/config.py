import os
import sys
from importlib.util import find_spec
from pathlib import Path
from shutil import which

ROOT = Path(__file__).resolve().parents[1]
MODELS = Path(os.getenv("VC_MODELS", ROOT / ".models"))
DATA = Path(os.getenv("VC_DATA", ROOT / ".data"))
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"
os.environ["LANGCHAIN_TRACING"] = "false"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"


def ready(name):
    if name == "qwen" and sys.platform != "darwin":
        return False
    return (MODELS / name / "READY").exists() and bool(
        find_spec(
            {
                "clip": "onnxruntime",
                "qwen": "mlx_lm",
                "bge": "onnxruntime",
                "whisper": "faster_whisper",
            }[name]
        )
    )


def capabilities():
    return {
        **{k: ready(k) for k in ("bge", "qwen", "whisper", "clip")},
        "ffmpeg": bool(which("ffmpeg") and which("ffprobe")),
        "ocr": bool(which("tesseract")),
        "remote": bool(os.getenv("VC_API_BASE")),
        "model": os.getenv("VC_MODEL", ""),
        "url": os.getenv("VC_API_BASE", "").split("/")[2].split("@")[-1]
        if "://" in os.getenv("VC_API_BASE", "")
        else "",
    }
