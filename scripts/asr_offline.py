"""单进程单模型离线评测。只读取固定清单中的音频，不调用线上服务。"""

import argparse
import hashlib
import json
from pathlib import Path
import resource
import statistics
import time

import sherpa_onnx
import soundfile as sf

from vvoice.catalog import find_model, model_root
from vvoice.runtime import _model_provider, transcribe


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model")
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    rows = json.loads(args.manifest.read_text())
    if not rows or len({r["id"] for r in rows}) != len(rows):
        parser.error("清单为空或 ID 重复")
    audio = []
    for row in rows:
        path = args.manifest.parent / row["wav"]
        if digest(path) != row["sha256"]:
            raise ValueError(f"音频校验失败 {path}")
        samples, rate = sf.read(path, dtype="float32")
        if rate != 16000 or samples.ndim != 1 or not 0 < len(samples) <= 20 * rate:
            raise ValueError(f"需要 16 kHz 单声道、最长 20 秒的音频 {path}")
        row["duration"] = len(samples) / rate
        row["runs"] = []
        audio.append(samples)

    model = args.model
    checksums = model_root(find_model(model, "asr")) / "SHA256SUMS"
    result = dict(
        model=model,
        provider=_model_provider(model),
        sherpa=sherpa_onnx.__version__,
        manifest=digest(args.manifest),
        weights=digest(checksums),
        rows=rows,
    )
    # 首个有语音样本只用于冷启动，随后整套顺序重复三轮。
    start = time.perf_counter()
    transcribe(model, audio[next(i for i, r in enumerate(rows) if r["ref"])], 16000)
    result["cold_seconds"] = time.perf_counter() - start
    rtfs = []
    for _ in range(3):
        for row, samples in zip(rows, audio):
            start = time.perf_counter()
            try:
                text = transcribe(model, samples, 16000)["text"]
                record = {"hyp": text}
            except Exception as e:
                record = {"hyp": "", "error": str(e)}
            record["seconds"] = time.perf_counter() - start
            row["runs"].append(record)
        rtfs.append(sum(r["runs"][-1]["seconds"] for r in rows) / sum(r["duration"] for r in rows))
        print(model, len(rtfs), rtfs[-1], flush=True)
    result.update(
        rtf=statistics.median(rtfs),
        rtfs=rtfs,
        peak_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
    )
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
