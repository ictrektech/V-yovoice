"""下载并核对固定的公开语料与权重，已缓存的文件只读校验。"""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import NamedTemporaryFile

from asr_quick_set import main as build

HF = os.environ.get("HF_ENDPOINT", "https://huggingface.co").rstrip("/")
LOCK = Path(__file__).with_name("asr_quick.sha256")


def checksum(path):
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(1 << 20):
            sha.update(block)
    return sha.hexdigest()


def fetch(path, url, expected):
    if path.is_file():
        if checksum(path) != expected:
            raise ValueError(f"已缓存文件校验失败，未覆盖 {path}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        temp = Path(tmp.name)
    try:
        subprocess.run(
            ["curl", "-fsSL", "--proto", "=https", "--retry", "3", "-o", str(temp), url], check=True
        )
        if checksum(temp) != expected:
            raise ValueError(f"下载文件校验失败 {path}")
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def prepare(work):
    models = []
    for line in LOCK.read_text().splitlines():
        digest, name = line.split()
        path = work / name
        if name.startswith("hub/"):
            base = f"https://modelscope.cn/models/vivibit/{path.parents[1].name}/resolve/master/"
            fetch(path, base + path.name, digest)
            for record in path.read_text().splitlines():
                sha, rel = record.split(maxsplit=1)
                if (
                    rel.endswith(".onnx")
                    or rel.startswith("tokenizer/")
                    or rel in ("tokens.txt", "vvoice-model.json")
                ):
                    fetch(path.parent / rel, base + rel, sha)
            models.append(json.loads((path.parent / "vvoice-model.json").read_text()))
        elif name.endswith(".parquet"):
            fetch(path, f"{HF}/datasets/AudioLLMs/aishell_1_zh_test/resolve/main/data/{name}", digest)
        else:
            kind = "wav" if name.endswith(".flac") else "TextGrid"
            fetch(path, f"{HF}/datasets/AISHELL/AISHELL-4/resolve/main/test/{kind}/{path.name}", digest)
    # 固定 ONNX 基线，避免同名产品模型切换后端后加载其他权重。
    (work / "hub/quick.json").write_text(json.dumps({"models": models}, ensure_ascii=False))
    build(work, work / "out/set")
    print("清单 SHA256", checksum(work / "out/set/manifest.json"))


if __name__ == "__main__":
    prepare(Path(sys.argv[1]))
