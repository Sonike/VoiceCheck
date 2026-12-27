"""Download only the model assets selected by the user into the local cache."""

import argparse
import concurrent.futures
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODELS = {
    "clip": (
        "Xenova/chinese-clip-vit-base-patch16",
        ["onnx/model_quantized.onnx", "tokenizer.json", "preprocessor_config.json"],
    ),
    "bge": (
        "Xenova/bge-small-zh-v1.5",
        ["onnx/model_quantized.onnx", "tokenizer.json"],
    ),
    "whisper": (
        "Systran/faster-whisper-small",
        ["config.json", "model.bin", "tokenizer.json", "vocabulary.txt"],
    ),
    "qwen": (
        "mlx-community/Qwen3-4B-Instruct-2507-4bit",
        [
            "config.json",
            "tokenizer.json",
            "tokenizer_config.json",
            "chat_template.jinja",
            "special_tokens_map.json",
            "model.safetensors",
            "model.safetensors.index.json",
            "generation_config.json",
            "merges.txt",
            "vocab.json",
            "added_tokens.json",
        ],
    ),
}


def run(args):
    return subprocess.check_output(
        [
            "curl",
            "--fail",
            "--silent",
            "--show-error",
            "--location",
            "--connect-timeout",
            "25",
            "--retry",
            "2",
            *args,
        ]
    )


def download(name, dest, manifest):
    repo, files = MODELS[name]
    folder = dest / name
    folder.mkdir(parents=True, exist_ok=True)

    def one(f):
        info = manifest[name]["files"][f]
        out = folder / Path(f).name

        def valid(path):
            if not path.is_file() or path.stat().st_size != info["size"]:
                return False
            if info.get("sha256"):
                with path.open("rb") as fd:
                    return hashlib.file_digest(fd, "sha256").hexdigest() == info["sha256"]
            return True

        if valid(out):
            return
        tmp = out.with_suffix(out.suffix + ".part")
        run(
            [
                "https://huggingface.co/" + repo + "/resolve/" + manifest[name]["rev"] + "/" + f,
                "-o",
                str(tmp),
            ]
        )
        if not valid(tmp):
            raise ValueError("尺寸或校验和不匹配 " + str(out))
        tmp.replace(out)
        print(name, f, info["size"], flush=True)

    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(one, files))
    (folder / "READY").write_text(manifest[name]["rev"])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "names",
        nargs="*",
        default=["bge", "whisper", "clip"] + (["qwen"] if sys.platform == "darwin" else []),
    )
    ap.add_argument(
        "--dest", type=Path, default=Path(os.environ.get("VC_MODELS", ROOT / ".models"))
    )
    ap.add_argument("--lock", action="store_true")
    args = ap.parse_args()
    lock = Path(__file__).with_name("models.lock.json")
    if args.lock:
        manifest = {}
        for name, (repo, files) in MODELS.items():
            meta = json.loads(run(["https://huggingface.co/api/models/" + repo + "?blobs=true"]))
            entries = {row["rfilename"]: row for row in meta["siblings"]}
            print(name, meta["sha"], list(entries)[:30], flush=True)
            manifest[name] = dict(
                repo=repo,
                rev=meta["sha"],
                files={
                    f: dict(
                        size=entries[f]["size"],
                        sha256=entries[f].get("lfs", {}).get("sha256"),
                    )
                    for f in files
                },
            )
        lock.write_text(json.dumps(manifest, indent=2) + "\n")
    else:
        for name in args.names:
            download(name, args.dest, json.loads(lock.read_text()))
