#!/usr/bin/env python3
"""汇总 sherpa-onnx INT8 与 audio.cpp GGUF Q8_0 的固定清单评测。"""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

from asr_quick_score import GROUPS, apply_review, assess, normalize

MARKER = re.compile(r"</?[A-Za-z_][^>]*>")
REPEAT = re.compile(r"(.{3,})\1{2,}")
ANOMALY_IDS = [
    "clean-000",
    "meeting-042",
    "speech-048",
    "speech-057",
    "speech-065",
    "mixed-083",
]


def unique_outputs(row):
    return list(dict.fromkeys(run.get("hyp", "") or "∅" for run in row["runs"]))


def has_marker(row):
    return any(MARKER.search(run.get("hyp", "")) for run in row["runs"])


def assess_with_extras(data, review=()):
    data["summary"] = assess(data)
    apply_review(data, review)
    blank_rows = []
    marker_rows = []
    repeat_rows = []
    error_runs = 0
    for row in data["rows"]:
        ref = normalize(row["ref"])
        runs = row["runs"]
        error_runs += sum("error" in run for run in runs)
        if has_marker(row):
            marker_rows.append(row["id"])
            row["flags"].append("内部标记泄漏")
        if ref and any(not normalize(run.get("hyp", "")) for run in runs):
            blank_rows.append(row["id"])
        if ref and any(REPEAT.search(normalize(run.get("hyp", ""))) for run in runs):
            repeat_rows.append(row["id"])
            if "复核漏字或重复" not in row["flags"]:
                row["flags"].append("疑似重复")
    return {
        "summary": data["summary"],
        "voiced_blank": len(blank_rows),
        "voiced_blank_ids": blank_rows,
        "marker_leaks": len(marker_rows),
        "marker_ids": marker_rows,
        "suspected_repetition": len(repeat_rows),
        "repetition_ids": repeat_rows,
        "error_runs": error_runs,
    }


def display_models(items):
    out = []
    for label, data, extras in items:
        s = data["summary"]
        out.append(
            {
                "label": label,
                "model": data["model"],
                "engine": data.get("engine")
                or ("sherpa-onnx " + str(data.get("sherpa", ""))),
                "engineVersion": data.get("engineVersion") or data.get("sherpa", ""),
                "provider": data.get("provider", ""),
                "backend": data.get("backend", data.get("provider", "")),
                "backendVerified": data.get("backend_verified"),
                "image": data.get("image", ""),
                "imageId": data.get("imageId", ""),
                "gpu": data.get("gpu", ""),
                "weights": data.get("weights", ""),
                "coldSeconds": data.get("cold_seconds"),
                "coldRequestSeconds": data.get("cold_request_seconds"),
                "rtf": data.get("rtf"),
                "rtfs": data.get("rtfs", []),
                "vram": data.get("vram"),
                "peakRssMib": data.get("peak_rss_mib"),
                "repetitionWarnings": data.get("repetition_warnings"),
                "truncationWarnings": data.get("truncation_warnings"),
                "status": s["status"],
                "reasons": s["reasons"],
                "cer": s["cer"],
                "hits": s["hits"],
                "keys": s["keys"],
                "false": s["false"],
                "silent": s["silent"],
                "failedSamples": s["failed_samples"],
                "unstable": s["unstable"],
                "deleted": s["deleted"],
                "inserted": s["inserted"],
                "score": s["score"],
                "quality": s["quality"],
                **{k: v for k, v in extras.items() if k != "summary"},
            }
        )
    return out


def pct(value):
    return f"{value:.2%}"


def seconds(value):
    return "—" if value is None else f"{value:.2f}"


def mib(value):
    return "未采到" if value is None else f"{value:.0f}"


def make_table(headers, rows):
    head = "".join(f"<th>{h}</th>" for h in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows
    )
    return f"<section><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></section>"


def make_report(folder, items, probes, manifest_digest, generated_at):
    models = display_models(items)
    by_label = {m["label"]: m for m in models}
    labels = ["ONNX 0.6B", "GGUF 0.6B", "ONNX 1.7B", "GGUF 1.7B"]
    page = [
        """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Qwen3-ASR：sherpa-onnx INT8 vs audio.cpp GGUF Q8_0</title>
<style>
:root{--ink:#173247;--muted:#557085;--line:#d7e3ea;--bg:#f4f8fa;--head:#e6f0f5;--bad:#ae3d2f;--good:#1d6b52}
*{box-sizing:border-box}body{font:15px/1.6 system-ui,-apple-system,"Segoe UI",sans-serif;color:var(--ink);margin:0 auto;padding:28px 22px 64px;max-width:1500px}
h1{font-size:26px;margin:0 0 8px}h2{font-size:20px;margin:36px 0 12px}h3{font-size:16px;margin:22px 0 8px}
p{margin:8px 0}.meta{color:var(--muted)}table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
td,th{text-align:left;vertical-align:top;padding:8px 10px;border-bottom:1px solid var(--line)}th{background:var(--head);font-weight:600}
section{overflow:auto;margin:8px 0 16px}code{font-size:12px;overflow-wrap:anywhere}small{color:var(--muted)}
.note{background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:12px 14px}.bad{color:var(--bad)}
.good{color:var(--good)}.nowrap{white-space:nowrap}.case td{min-width:170px}.case audio{width:170px;height:30px}
label{user-select:none}input[type=checkbox]{transform:scale(1.1);margin-right:4px}
</style>
<h1>Qwen3-ASR：sherpa-onnx INT8 vs audio.cpp GGUF Q8_0</h1>"""
    ]
    page.append(
        f'<p class="meta">固定 100 条测试集 · 16 kHz 单声道 PCM16 · 单并发 · 语言自动 · 关闭热词 · '
        f'三轮热推理 · 清单 SHA256 <code>{manifest_digest}</code> · 生成于 {generated_at}</p>'
    )
    gguf_meta = by_label["GGUF 1.7B"]
    page.append(
        f'<p class="meta">测试主机：tc201 · {gguf_meta["gpu"]} · audio.cpp {gguf_meta["engineVersion"]} · '
        f'后端 {gguf_meta["backend"]}（nvidia-smi 实测进程显存） · ONNX 基线：sherpa-onnx 1.13.8 CUDA</p>'
    )

    rows = []
    rows.append(["综合 CER"] + [pct(by_label[k]["cer"]["all"]) for k in labels])
    rows.append(["标准普通话 CER"] + [pct(by_label[k]["cer"]["clean"]) for k in labels])
    rows.append(["自然口语 CER"] + [pct(by_label[k]["cer"]["speech"]) for k in labels])
    rows.append(["多人会议 CER"] + [pct(by_label[k]["cer"]["meeting"]) for k in labels])
    rows.append(["中英缩写 CER"] + [pct(by_label[k]["cer"]["mixed"]) for k in labels])
    rows.append(["加噪 CER"] + [pct(by_label[k]["cer"]["noise"]) for k in labels])
    rows.append(
        ["关键信息命中"]
        + [f'{by_label[k]["hits"]}/{by_label[k]["keys"]}' for k in labels]
    )
    rows.append(
        ["无人声误报"]
        + [f'{by_label[k]["false"]}/{by_label[k]["silent"]}' for k in labels]
    )
    rows.append(["有声空白（规范化后）"] + [str(by_label[k]["voiced_blank"]) for k in labels])
    rows.append(["内部标记泄漏"] + [str(by_label[k]["marker_leaks"]) for k in labels])
    rows.append(["三轮输出不稳定"] + [str(by_label[k]["unstable"]) for k in labels])
    rows.append(
        ["首轮漏字 / 增字"]
        + [f'{by_label[k]["deleted"]} / {by_label[k]["inserted"]}' for k in labels]
    )
    rows.append(
        ["疑似文本重复（结构检测）"]
        + [str(by_label[k]["suspected_repetition"]) for k in labels]
    )
    rows.append(
        ["日志重复循环 / 长度截断警告"]
        + [
            (
                "未提供 / 未提供"
                if by_label[k]["engine"].startswith("audio.cpp")
                else f'{by_label[k]["repetitionWarnings"] or 0} / {by_label[k]["truncationWarnings"] or 0}'
            )
            for k in labels
        ]
    )
    rows.append(["热推理 RTF"] + [f'{by_label[k]["rtf"]:.3f}' for k in labels])
    rows.append(
        ["冷启动（模型加载+首条）秒"]
        + [
            seconds(
                by_label[k]["coldRequestSeconds"]
                if by_label[k]["coldRequestSeconds"] is not None
                else by_label[k]["coldSeconds"]
            )
            for k in labels
        ]
    )
    rows.append(["峰值显存 MiB"] + [mib(by_label[k]["vram"]) for k in labels])
    rows.append(["峰值进程 RSS MiB"] + [mib(by_label[k]["peakRssMib"]) for k in labels])
    rows.append(
        ["质量分 / 综合分"]
        + [f'{by_label[k]["quality"]:.1f} / {by_label[k]["score"]:.1f}' for k in labels]
    )
    rows.append(["初筛"] + [escape(by_label[k]["status"]) for k in labels])
    page.append("<h2>最终对照表</h2>")
    page.append(make_table(["指标"] + labels, rows))

    onnx06, gguf06, onnx17, gguf17 = [by_label[k] for k in labels]
    findings = []
    d17 = gguf17["cer"]["all"] - onnx17["cer"]["all"]
    d06 = gguf06["cer"]["all"] - onnx06["cer"]["all"]
    findings.append(
        f'1.7B 综合 CER：ONNX {pct(onnx17["cer"]["all"])} → GGUF {pct(gguf17["cer"]["all"])}'
        f'（变化 {d17 * 100:+.2f} 个百分点）；0.6B：{pct(onnx06["cer"]["all"])} → {pct(gguf06["cer"]["all"])}'
        f'（{d06 * 100:+.2f}）。'
    )
    findings.append(
        f'1.7B 有声空白 {onnx17["voiced_blank"]} → {gguf17["voiced_blank"]}，'
        f'内部标记泄漏 {onnx17["marker_leaks"]} → {gguf17["marker_leaks"]}，'
        f'三轮不稳定 {onnx17["unstable"]} → {gguf17["unstable"]}。'
    )
    findings.append(
        f'1.7B 峰值显存 {mib(onnx17["vram"])} → {mib(gguf17["vram"])} MiB，'
        f'峰值 RSS {mib(onnx17["peakRssMib"])} → {mib(gguf17["peakRssMib"])} MiB，'
        f'热 RTF {onnx17["rtf"]:.3f} → {gguf17["rtf"]:.3f}。'
    )
    speech048 = {}
    ref048 = ""
    for label, data, extras in items:
        row = next(r for r in data["rows"] if r["id"] == "speech-048")
        speech048[label] = " / ".join(unique_outputs(row))
        ref048 = row["ref"]
    speech048_gguf = speech048.get("GGUF 1.7B", "")
    if "点击上一曲" in speech048_gguf or "点击下一曲" in speech048_gguf:
        findings.append("speech-048 的 1.7B 整句幻觉在 GGUF 下仍然存在。")
    else:
        findings.append(
            f"speech-048 在 ONNX 1.7B 为已知整句幻觉，GGUF 1.7B 输出为「{speech048_gguf}」。"
        )
    page.append('<div class="note"><strong>自动汇总：</strong><br>' + "<br>".join(findings) + "</div>")

    by_id = {label: {r["id"]: r for r in data["rows"]} for label, data, _ in items}
    anomaly_rows = []
    for sample_id in ANOMALY_IDS:
        ref = by_id[labels[0]][sample_id]["ref"]
        cells = [f"<code>{sample_id}</code>", escape(ref) or "无人声"]
        for label in labels:
            row = by_id[label][sample_id]
            text = " / ".join(escape(v) for v in unique_outputs(row))
            flags = "、".join(row["flags"])
            if flags:
                text += f'<br><small class="bad">{escape(flags)}</small>'
            cells.append(text or "∅")
        anomaly_rows.append(cells)
    page.append("<h2>已知异常样本对照</h2>")
    page.append(make_table(["样本", "参考文本"] + labels, anomaly_rows))

    group_rows = []
    for group, label in GROUPS.items():
        if group not in items[0][1]["summary"]["cer"]:
            continue
        group_rows.append([label] + [pct(by_label[k]["cer"][group]) for k in labels])
    page.append("<h2>各场景 CER</h2>")
    page.append(make_table(["场景"] + labels, group_rows))

    probe_rows = []
    for probe in probes:
        pure = by_label[probe["pureLabel"]]
        probe_data = probe["probe"]
        probe_rows.append(
            [
                probe["size"],
                "纯 ASR（未配置 aligner）",
                seconds(pure["coldRequestSeconds"]),
                f'{pure["rtf"]:.3f}',
                mib(pure["vram"]),
                mib(pure["peakRssMib"]),
            ]
        )
        probe_rows.append(
            [
                probe["size"],
                "配置 aligner，return_timestamps=false",
                seconds(probe_data["cold_request_seconds"]),
                f'{probe["probeRtf"]:.3f}（1 轮）',
                mib(probe_data.get("vram")),
                mib(probe_data.get("peak_rss_mib")),
            ]
        )
    page.append("<h2>对齐模型加载探针</h2>")
    page.append(
        "<p>V-yovoice 的 <code>Engine.Recognize</code> 在关闭时间戳时仍会配置 <code>qwen3_asr.forced_aligner_path</code>。"
        "上表对比不配置 aligner 的纯 ASR 与配置 aligner 但 <code>return_timestamps=false</code> 的冷启动和资源占用。</p>"
    )
    page.append(
        make_table(
            ["模型", "配置", "冷启动请求秒", "热 RTF", "峰值显存 MiB", "峰值 RSS MiB"],
            probe_rows,
        )
    )
    for probe in probes:
        loaded = probe["vramDelta"] >= 500
        page.append(
            f'<p><small>{escape(probe["size"])}：配置 aligner 后与纯 ASR 首轮输出逐条一致 = '
            f'<strong>{probe["sameFirstRound"]}/{probe["rows"]}</strong>；'
            f'aligner 配置差异：显存 {probe["vramDelta"]:+d} MiB，RSS {probe["rssDelta"]:+.0f} MiB，'
            f'冷启动 {probe["coldDelta"]:+.2f} 秒。'
            + (
                "关闭时间戳时仍加载了对齐模型（v0.9.3 会话初始化即创建 aligner 会话）。"
                if loaded
                else "未观察到对齐模型进入显存的显著增量。"
            )
            + "</small></p>"
        )

    page.append(
        "<h2>逐条回听与横向比较</h2>"
        '<label><input type="checkbox" id="filter">仅看标记项</label>'
        '<section><table id="cases"><thead><tr><th>样本 / 音频</th><th>参考文本</th>'
        + "".join(f"<th>{label}</th>" for label in labels)
        + "</tr></thead><tbody>"
    )
    for sample_id in [row["id"] for row in items[0][1]["rows"]]:
        base_row = by_id[labels[0]][sample_id]
        cells = [
            f'<code>{sample_id}</code><br><audio controls preload="none" src="set/{escape(base_row["wav"])}"></audio>',
            escape(base_row["ref"]) or "无人声",
        ]
        flagged = False
        for label in labels:
            row = by_id[label][sample_id]
            flagged = flagged or bool(row["flags"])
            texts = " / ".join(escape(v) for v in unique_outputs(row))
            flags = "、".join(row["flags"])
            cells.append(
                (texts or "∅") + (f'<br><small class="bad">{escape(flags)}</small>' if flags else "")
            )
        page.append(
            f'<tr class="case" data-flag="{int(flagged)}">'
            + "".join(f"<td>{cell}</td>" for cell in cells)
            + "</tr>"
        )
    page.append(
        """</tbody></table></section>
<script>document.querySelector('#filter').onchange=function(){
document.querySelectorAll('tr[data-flag="0"]').forEach(function(row){row.hidden=this.checked},this)
}</script>"""
    )

    meta_rows = []
    for label, data, _ in items:
        meta = by_label[label]
        meta_rows.append(
            [
                label,
                escape(meta["engineVersion"] or meta["engine"] or ""),
                escape(meta["provider"]),
                f'<code>{escape(meta["image"] or "—")}</code>',
                escape(meta["gpu"] or "—"),
                f'<code>{escape(meta["weights"] or "—")}</code>',
                escape(meta["status"]),
            ]
        )
    page.append("<h2>评测元数据</h2>")
    page.append(
        make_table(
            ["模型", "引擎/版本", "后端", "镜像", "GPU/驱动", "权重摘要", "初筛"],
            meta_rows,
        )
    )
    page.append(
        '<p class="meta">数据与日志：'
        + " · ".join(
            f'<a href="{escape(name)}">{escape(name)}</a>'
            for name in sorted(p.name for p in folder.iterdir() if p.is_file())
            if name.endswith(".json") or name.endswith(".log")
        )
        + "</p>"
    )
    page.append(
        '<h2>口径与限制</h2><div class="note">'
        "同一 100 条 16 kHz 单声道 PCM16 音频，单并发、语言自动、关闭热词、关闭文本润色与额外降噪；"
        "GGUF 使用 audio.cpp 的四线程、<code>audio_chunk_mode=none</code>、<code>return_timestamps=false</code>、"
        "<code>max_tokens</code> 采用权重/生成配置默认值（缺失时 512），ONNX 基线保持原快测四线程默认参数并使用 sherpa-onnx 1.13.8 CUDA。"
        "两者都是 8 位量化但算法、转换与推理实现不同，本轮比较的是两套完整推理方案，不能据此单独断言根因。"
        "audio.cpp v0.9.3 不输出类似 sherpa-onnx 的重复循环/长度截断日志告警，相关项显示为“未提供”，"
        "另用三轮文本结构检测补充观察。"
        "显存按实际 audio.cpp 进程 PID 用 nvidia-smi 采样，RSS 取进程峰值；速度受共享 GPU 影响，仅用于初筛。"
        "所有 CER 与否决规则严格沿用 <code>docs/asr-quick.md</code>，未过滤或人工修正输出。"
        "</div>"
    )
    return "\n".join(page)


def escape(text):
    from html import escape as html_escape

    return html_escape(str(text), quote=True)


def load_items(folder, baseline_path, gguf_paths):
    manifest = hashlib.sha256((folder / "set/manifest.json").read_bytes()).hexdigest()
    review_path = folder / "confirmed-hallucinations.json"
    review = json.loads(review_path.read_text()) if review_path.exists() else []
    baseline = json.loads(baseline_path.read_text())
    if isinstance(baseline, dict):
        baseline = [baseline]
    base_by_id = {d["model"]: d for d in baseline}
    items = []
    ext = []
    for label, key in [("ONNX 0.6B", "qwen3-asr-0.6b"), ("ONNX 1.7B", "qwen3-asr-1.7b")]:
        data = base_by_id[key]
        if data["manifest"] != manifest:
            raise ValueError(f"{key} 清单摘要不一致")
        extras = assess_with_extras(data, review)
        items.append((label, data, extras))
    mapping = {"qwen3-asr-0.6b-q8": "GGUF 0.6B", "qwen3-asr-1.7b-q8": "GGUF 1.7B"}
    for path in gguf_paths:
        data = json.loads(path.read_text())
        label = mapping.get(data["model"], data["model"])
        if data["manifest"] != manifest:
            raise ValueError(f"{path.name} 清单摘要不一致")
        if data.get("health", {}).get("backend") != "cuda" or not data.get("backend_verified"):
            raise ValueError(f"{path.name} 未验证 CUDA 后端")
        extras = assess_with_extras(data, review)
        items.append((label, data, extras))
    order = ["ONNX 0.6B", "GGUF 0.6B", "ONNX 1.7B", "GGUF 1.7B"]
    items.sort(key=lambda item: order.index(item[0]))
    return manifest, items


def make_probes(items, probe_paths):
    by_label = {label: data for label, data, _ in items}
    out = []
    for path in probe_paths:
        data = json.loads(path.read_text())
        size = "0.6B" if "0.6b" in data["model"].lower() else "1.7B"
        pure_label = f"GGUF {size}"
        pure = by_label[pure_label]
        pure_rows = {r["id"]: r["runs"][0]["hyp"] for r in pure["rows"]}
        probe_rows = {r["id"]: r["runs"][0]["hyp"] for r in data["rows"]}
        same = sum(pure_rows.get(k) == v for k, v in probe_rows.items())
        pure_log = path.parent / (pure["model"] + ".log")
        probe_log = path.parent / (data["model"] + ".log")
        aligner_pattern = re.compile(r"aligner|qwen3_forced_aligner", re.IGNORECASE)
        out.append(
            {
                "size": size,
                "probeLabel": data["model"],
                "pureLabel": pure_label,
                "probe": data,
                "probeRtf": data["rtf"],
                "sameFirstRound": same,
                "rows": len(probe_rows),
                "vramDelta": (data.get("vram") or 0) - (pure.get("vram") or 0),
                "rssDelta": (data.get("peak_rss_mib") or 0)
                - (pure.get("peak_rss_mib") or 0),
                "coldDelta": (data.get("cold_request_seconds") or 0)
                - (pure.get("cold_request_seconds") or 0),
                "pureAlignerLogLines": len(
                    aligner_pattern.findall(
                        pure_log.read_text(errors="replace") if pure_log.exists() else ""
                    )
                ),
                "probeAlignerLogLines": len(
                    aligner_pattern.findall(
                        probe_log.read_text(errors="replace") if probe_log.exists() else ""
                    )
                ),
            }
        )
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--gguf", type=Path, nargs=2, required=True)
    parser.add_argument("--probes", type=Path, nargs="*", default=[])
    parser.add_argument("--html", type=Path)
    parser.add_argument("--summary", type=Path)
    args = parser.parse_args()
    folder = args.out.resolve()
    manifest, items = load_items(folder, args.baseline, args.gguf)
    probes = make_probes(items, args.probes)
    import datetime

    generated_at = datetime.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %Z")
    page = make_report(folder, items, probes, manifest, generated_at)
    html_path = args.html or folder / "report.html"
    summary_path = args.summary or folder / "summary.json"
    html_path.write_text(page)
    models = display_models(items)
    summary = {
        "generatedAt": generated_at,
        "manifest": manifest,
        "models": models,
        "probes": probes,
    }
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2))
    print(html_path)


if __name__ == "__main__":
    main()
