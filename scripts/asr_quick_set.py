"""从 AISHELL-1 测试集首个分片和 AISHELL-4 五场测试会议生成固定中文快测集。"""

import hashlib
import io
import json
import random
import re
import sys
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import soundfile as sf


RATE = 16000
SESSIONS = ["L_R003S01C02", "L_R004S01C01", "M_R003S05C01", "S_R003S03C01", "S_R004S03C01"]
KEYS = {
    92: ["二零一二年"],
    181: ["二十一点零八亿"],
    188: ["二千人"],
    267: ["二零一五年", "慕尼黑"],
    509: ["陈昊芝", "二零一四年"],
    531: ["二零一五年七月八日"],
    540: ["百分之二十五"],
    545: ["十三点六五元"],
    562: ["阿拉木图", "十四个"],
    590: ["二零零二年", "盐湖城"],
}


def intervals(path):
    rows = []
    for tier in path.read_text().split('class = "IntervalTier"')[1:]:
        speaker = re.search(r'name = "([^"]+)"', tier)[1]
        for x, y, text in re.findall(r'xmin = ([\d.]+)\s+xmax = ([\d.]+)\s+text = "([^"]+)"', tier):
            rows.append((float(x), float(y), speaker, text.replace("<sil>", "").strip()))
    return sorted(rows)


def main(raw, out):
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(1216)
    noise = np.random.default_rng(1216)
    rows = []

    def add(group, samples, ref, source, keys=()):
        name = f"{group}-{len(rows):03d}"
        path = out / (name + ".wav")
        assert 0 < len(samples) <= 20 * RATE and all(k in ref for k in keys)
        sf.write(path, samples, RATE, subtype="PCM_16")
        rows.append(
            dict(
                id=name,
                group=group,
                wav=path.name,
                ref=ref,
                source=source,
                keys=keys,
                sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
            )
        )

    shard = raw / "test-00000-of-00003.parquet"
    speech = []
    selected = rng.sample(sorted(set(range(2307)) - KEYS.keys()), 20)
    for batch in pq.ParquetFile(shard).iter_batches(64):
        speech.extend(batch.to_pylist())
    for i in selected + list(KEYS):
        data, rate = sf.read(io.BytesIO(speech[i]["context"]["bytes"]))
        assert rate == RATE and data.ndim == 1
        add("key" if i in KEYS else "clean", data, speech[i]["answer"], f"AISHELL-1/0/{i}", KEYS.get(i, []))
    # 保留十对相同内容的干净与加噪语音，以直接衡量噪声导致的退化。
    for row in rows[:10]:
        data, _ = sf.read(out / row["wav"])
        data += noise.normal(0, np.sqrt(np.mean(data**2) / 10), len(data))
        add("noise", data / max(1, np.abs(data).max()), row["ref"], row["source"] + "/10dB")

    mixed = []
    for session in SESSIONS:
        entries = intervals(raw / "grids" / (session + ".TextGrid"))
        singles, pairs = [], []
        with sf.SoundFile(raw / (session + ".flac")) as f:
            assert f.samplerate == RATE
            for i, (x, y, who, text) in enumerate(entries):
                if not text or re.search(r"[<>&*]", text):
                    continue
                if i and max(e[1] for e in entries[:i]) > x:
                    continue
                if i + 1 < len(entries) and entries[i + 1][0] < y:
                    continue
                if 2 <= y - x <= 15:
                    if re.search("[a-zA-Z]", text):
                        if int(x) in [600, 113, 1919, 861, 1289, 438, 472, 478, 481, 202]:
                            f.seek(round(x * RATE))
                            mixed.append((f.read(round((y - x) * RATE))[:, 0], text, f"{session}/{x}-{y}"))
                    elif 3 <= y - x <= 8:
                        singles.append((x, y, text))
                if i + 1 < len(entries):
                    u, v, other, extra = entries[i + 1]
                    if (
                        other != who
                        and u - y < 2
                        and 3 <= v - x <= 16
                        and min(y - x, v - u) >= 0.45
                        and extra
                        and not re.search(r"[<>&*a-zA-Z]", text + extra)
                        and (i + 2 == len(entries) or entries[i + 2][0] >= v)
                    ):
                        pairs.append((x, v, text + " " + extra))
            used = []
            for group, pool in [("meeting", pairs), ("speech", singles)]:
                if group == "meeting" and session == "S_R004S03C01":
                    continue
                target = 5 if group == "meeting" else 4
                rng.shuffle(pool)
                count = 0
                for x, y, text in pool:
                    if any(a < y and b > x for a, b in used):
                        continue
                    f.seek(round(x * RATE))
                    data = f.read(round((y - x) * RATE))[:, 0]
                    assert len(data) == round((y - x) * RATE)
                    add(group, data, text, f"{session}/{x}-{y}")
                    used.append((x, y))
                    count += 1
                    if count == target:
                        break
                if count != target:
                    raise ValueError((session, group, count))
    assert len(mixed) == 10, len(mixed)
    for data, text, source in mixed:
        add("mixed", data, text, source)
    for n in [2, 4, 6, 8, 10]:
        add("silence", np.zeros(n * RATE), "", f"silence/{n}")
        t = np.arange(RATE // 2) / RATE
        notes = [
            0.2 * np.sin(2 * np.pi * 220 * 2 ** ((k + n) / 12) * t) * np.hanning(len(t))
            for k in [0, 4, 7, 12, 7, 4, 2, 0]
        ]
        add("music", np.concatenate(notes), "", f"synth/{n}")
    (out / "manifest.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
