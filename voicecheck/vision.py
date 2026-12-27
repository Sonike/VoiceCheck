"""Rank local video frames for each spoken line. Similarity is not a correctness score."""

import json
from functools import lru_cache

import numpy as np
from PIL import Image

from .config import MODELS, ready


@lru_cache(maxsize=1)
def clip():
    import onnxruntime as ort
    from tokenizers import Tokenizer

    root = MODELS / "clip"
    tok = Tokenizer.from_file(str(root / "tokenizer.json"))
    tok.enable_truncation(max_length=52)
    tok.enable_padding(pad_id=0, pad_token="[PAD]")
    options = ort.SessionOptions()
    options.intra_op_num_threads = 3
    model = ort.InferenceSession(
        str(root / "model_quantized.onnx"),
        sess_options=options,
        providers=["CPUExecutionProvider"],
    )
    return model, tok, json.loads((root / "preprocessor_config.json").read_text())


def frame_features(samples):
    session, tok, params = clip()
    rows = tok.encode_batch([s for s, _ in samples])
    pixels = []
    for _, path in samples:
        with Image.open(path) as img:
            # Preprocessing matches the model card. No new image is written.
            rgb = img.convert("RGB").resize(
                (params["size"]["width"], params["size"]["height"]),
                Image.Resampling.BICUBIC,
            )
            arr = np.asarray(rgb, dtype=np.float32) * params["rescale_factor"]
            pixels.append(((arr - params["image_mean"]) / params["image_std"]).transpose(2, 0, 1))
    feed = dict(
        input_ids=np.array([r.ids for r in rows], dtype=np.int64),
        attention_mask=np.array([r.attention_mask for r in rows], dtype=np.int64),
        pixel_values=np.asarray(pixels, dtype=np.float32),
    )
    txt, vis = session.run(["text_embeds", "image_embeds"], feed)
    return [x / np.maximum(1e-9, np.linalg.norm(x, axis=1, keepdims=True)) for x in [txt, vis]]


def associate(items, folder, checkpoint=None):
    if not ready("clip"):
        return
    valid = [r for r in items if r.get("visual", {}).get("frame")]
    if not valid:
        return
    texts = []
    frames = []
    for offset in range(0, len(valid), 6):
        if checkpoint:
            checkpoint(f"图文语义检索 {offset + 1} / {len(valid)}")
        t, f = frame_features(
            [(r["text"], folder / r["visual"]["frame"]) for r in valid[offset : offset + 6]]
        )
        texts.append(t)
        frames.append(f)
    sim = np.vstack(texts) @ np.vstack(frames).T
    for i, r in enumerate(valid):
        ranking = np.argsort(-sim[i], kind="stable").tolist()
        j = ranking[0]
        r["visual"]["match"] = {
            "score": round(float(sim[i, i]), 4),
            "rank": ranking.index(i) + 1,
            "total": len(valid),
            "best": valid[j]["id"],
            "at": valid[j]["visual"]["at"],
            "bestScore": round(float(sim[i, j]), 4),
            "frame": valid[j]["visual"]["frame"],
        }
