"""汇总中文快测。首轮计质量，三轮取速度中位数，任一轮无语音误报都标记。"""

import json
import hashlib
import re
import sys
import unicodedata
from collections import defaultdict
from html import escape
from pathlib import Path

import cn2an
from opencc import OpenCC

CONVERT = OpenCC("t2s")
NUM = "零〇一二三四五六七八九十百千两"
GROUPS = {
    "clean": "普通话",
    "speech": "自然口语",
    "meeting": "会议换人",
    "mixed": "中英缩写",
    "key": "关键信息",
    "noise": "加噪",
    "silence": "静音",
    "music": "合成旋律",
}


def normalize(text):
    text = CONVERT.convert(unicodedata.normalize("NFKC", text).lower())

    def number(match):
        raw = match[0]
        try:
            if all(c in "零〇一二三四五六七八九" for c in raw):
                return raw.replace("〇", "零").translate(str.maketrans("零一二三四五六七八九", "0123456789"))
            return str(cn2an.cn2an(raw, "smart"))
        except ValueError:
            return raw

    text = text.replace("百分之", "％")
    text = re.sub(rf"[{NUM}]+点[零一二三四五六七八九]+|[{NUM}]+", number, text)
    text = re.sub(r"％(\d+(?:\.\d+)?)", r"\1%", text)
    return re.sub(r"(?<!\d)\.|\.(?!\d)|[^\w%.]|_", "", text)


def matched(key, text):
    token = normalize(key)
    pattern = re.escape(token)
    if token[0].isdigit():
        pattern = r"(?<![\d.])" + pattern
    if token[-1].isdigit():
        pattern += r"(?![\d.])"
    return bool(re.search(pattern, text))


def edits(ref, hyp):
    """取最小编辑距离，同距离优先替换，避免将错字重复计成漏字和增字。"""
    prev = [(i, i) for i in range(len(hyp) + 1)]
    for i, a in enumerate(ref, 1):
        row = [(i, i)]
        for j, b in enumerate(hyp, 1):
            distance, gaps = prev[j - 1]
            d, g = min(row[-1], prev[j])
            row.append(min((distance + (a != b), gaps), (d + 1, g + 1)))
        prev = row
    distance, gaps = prev[-1]
    deleted = (gaps + len(ref) - len(hyp)) // 2
    return distance, deleted, gaps - deleted


def assess(data):
    rows = data["rows"]
    groups = defaultdict(lambda: [0, 0])
    hits = keys = silent = false = empty = failures = changed = deleted = inserted = 0
    for row in rows:
        runs = row["runs"]
        if len(runs) != 3:
            raise ValueError("每条样本需要三轮结果")
        ref = normalize(row["ref"])
        hyp = normalize(runs[0]["hyp"])
        row["flags"] = []
        if len({run["hyp"] for run in runs}) > 1:
            changed += 1
            row["flags"].append("输出不稳定")
        if any("error" in run or (ref and not normalize(run["hyp"])) for run in runs):
            failures += 1
            row["flags"].append("空白或失败")
        if not ref:
            silent += 1
            if any(normalize(run["hyp"]) for run in runs):
                false += 1
                row["flags"].append("无语音误报")
            continue
        errors, missed, extra = edits(ref, hyp)
        deleted += missed
        inserted += extra
        row.update(distance=errors, deleted=missed, inserted=extra, normalized=[ref, hyp])
        for g in ("all", row["group"]):
            groups[g][0] += errors
            groups[g][1] += len(ref)
        if not hyp:
            empty += 1
        if errors > len(ref) * 0.4 or re.search(r"(.{3,})\1{2,}", hyp):
            row["flags"].append("复核漏字或重复")
        for key in row["keys"]:
            keys += 1
            if matched(key, hyp):
                hits += 1
            else:
                row["flags"].append("未命中 " + key)

    cer = {k: a / b for k, (a, b) in groups.items()}
    if len(rows) != 100 or not silent or not keys or not set(GROUPS).issubset({r["group"] for r in rows}):
        raise ValueError("需要完整的 100 条分层快测清单")
    coverage = max(0, 1 - (deleted + inserted) / groups["all"][1])
    quality = 40 * max(0, 1 - cer["all"]) + 25 * hits / keys + 15 * coverage + 10 * max(0, 1 - cer["noise"])
    speed = 10 * min(1, 0.1 / max(data["rtf"], 1e-9))
    reasons = []
    if false:
        reasons.append("无人声时输出文字")
    if failures > 1:
        reasons.append("成功率低于 99%")
    if data["rtf"] > 0.5:
        reasons.append("RTF 超过 0.5")
    for group, limit in (("clean", 0.05), ("speech", 0.10), ("meeting", 0.15)):
        if cer[group] > limit:
            reasons.append(f"{GROUPS[group]}字错率超过 {limit:.0%}")
    return dict(
        status="否决" if false else ("未达标" if reasons else "待复核"),
        reasons=reasons,
        cer=cer,
        counts=dict(groups),
        hits=hits,
        keys=keys,
        false=false,
        silent=silent,
        failed_samples=failures,
        empty=empty,
        unstable=changed,
        quality=quality / 0.9,
        coverage=coverage,
        deleted=deleted,
        inserted=inserted,
        score=quality + speed,
        duration=sum(r["duration"] for r in rows),
    )


def apply_review(data, review):
    """复核只对相同音频和识别原文生效，避免把历史判定沿用到新输出。"""
    for item in review:
        if item["model"] != data["model"] or item["weights"] != data["weights"]:
            continue
        for row in data["rows"]:
            if (row["id"] == item["id"] and row["sha256"] == item["sha256"]
                    and any(run["hyp"] == item["hyp"] for run in row["runs"])):
                row["flags"].append("已回听确认整句幻觉")
                data["summary"]["status"] = "否决"
                data["summary"]["reasons"].append(row["id"] + " 回听确认整句幻觉")


def report(folder, results):
    page = [
        """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>V-Voice · 中文转写快测</title>
<style>body{font:16px/1.65 system-ui;color:#193449;margin:4% auto;max-width:1180px;padding:0 18px}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}td,th{text-align:left;
padding:9px;border-bottom:1px solid #dae5eb}th{background:#e9f2f6}section{overflow:auto}
small{color:#45677d}summary{cursor:pointer}h2{margin-top:2em}b{color:#aa4329}</style>
<h1>V-Voice · 中文转写快测</h1>"""
    ]
    gpus = " / ".join(dict.fromkeys(d.get("gpu", "").strip() for d in results if d.get("gpu")))
    page.append(
        f"<p>{escape(gpus)} · 100 条 · {results[0]['summary']['duration']:.1f} 秒 · 3 轮 · 单并发</p>"
    )
    page.append(
        "<section><table><tr><th>模型<th>字错率<th>关键命中<th>无声误报<th>热 RTF<th>冷首条秒<th>显存 MiB<th>质量分<th>综合分<th>初筛"
    )
    for d in results:
        s = d["summary"]
        status = s["status"]
        runtime = d.get("engine", "sherpa-onnx " + str(d.get("sherpa", "")))
        page.append(f"""<tr><td>{escape(d["model"])}<br><small>{escape(runtime)}</small><td>{s["cer"]["all"]:.2%}<td>{s["hits"]}/{s["keys"]}
<td>{s["false"]}/{s["silent"]}<td>{d["rtf"]:.3f}<td>{d["cold_seconds"]:.2f}<td>{d["vram"] or "未采到"}
<td>{s["quality"]:.1f}<td>{s["score"]:.1f}<td><b>{status}</b>""")
    page.append(
        "</table></section><p>按综合分排序。静音或合成旋律出现文字直接否决。质量取首轮，误报取三轮并集。"
        "质量分按九十分折算，综合分按文字 40、关键项 25、完整性 15、加噪 10、速度 10。"
        "速度在 RTF ≤ 0.1 时满分。完整性用漏字与增字比例估算，分数仅作筛选。</p>"
    )
    for d in results:
        reasons = "，".join(d["summary"]["reasons"]) or "自动检查通过，待复核"
        if d.get("repetition_warnings") or d.get("truncation_warnings"):
            reasons += f'。推理日志记录重复循环 {d["repetition_warnings"]} 次，长度截断 {d["truncation_warnings"]} 次'
        page.append(f'<p><strong>{escape(d["model"])}</strong>　{escape(reasons)}</p>')
    page.append(
        "<h2>各场景字错率</h2><section><table><tr><th>场景"
        + "".join("<th>" + escape(d["model"]) for d in results)
    )
    for group, label in GROUPS.items():
        if group in results[0]["summary"]["cer"]:
            page.append(
                "<tr><td>" + label + "".join(f"<td>{d['summary']['cer'][group]:.2%}" for d in results)
            )
    page.append(
        "</table></section><p>取自 AISHELL-1 与 AISHELL-4 测试子集。会议为连续换人，无重叠，"
        "口语和中英缩写来自会议。十条加噪样本复用干净语音，加入 10 dB 白噪声。合成旋律不代表真实音乐。"
        "未覆盖 WenetSpeech、多人抢话或长音频。不可直接比对公开榜单。</p>"
    )
    page.append(
        '<h2>逐条对照与回听</h2><label><input type="checkbox" id="filter">仅看标记项</label>'
        '<section><table id="cases"><thead><tr><th>样本<th>参考文本'
        + "".join("<th>" + escape(d["model"]) for d in results)
        + "</thead><tbody>"
    )
    for group in zip(*(d["rows"] for d in results)):
        row = group[0]
        if any(r["id"] != row["id"] or r["sha256"] != row["sha256"] for r in group):
            raise ValueError("样本顺序或音频不一致")
        flagged = int(any(r["flags"] for r in group))
        page.append(
            f'<tr data-flag="{flagged}"><td>{escape(row["id"])}<br>'
            f'<audio controls preload="none" style="width:185px" src="set/{escape(row["wav"])}"></audio>'
            f"<td>{escape(row['ref']) or '无人声'}"
        )
        for r in group:
            texts = " / ".join(dict.fromkeys(run["hyp"] or "∅" for run in r["runs"]))
            page.append("<td>" + escape(texts) + "<br><b>" + escape("、".join(r["flags"])) + "</b>")
    page.append("""</tbody></table></section>
<script>document.querySelector('#filter').onchange=function(){
document.querySelectorAll('tr[data-flag="0"]').forEach(r=>r.hidden=this.checked)
}</script>""")
    for d in results:
        s = d["summary"]
        page.append(
            f"<h2>{escape(d['model'])}</h2><p>失败或有声空白 {s['failed_samples']} 条，"
            f"三轮文字不一致 {s['unstable']} 条。首轮漏字 {s['deleted']}，增字 {s['inserted']}。"
            f"进程峰值 RSS {d['peak_rss_mib']:.0f} MiB。</p>"
        )
    page.append(
        "<p><small>清单 SHA256 "
        + escape(results[0]["manifest"])
        + " · AISHELL-4 © Beijing Shell Shell Technology Co., Ltd. "
        '<a href="https://www.openslr.org/111/">CC BY-SA 4.0</a>，摘取首声道并按标注切片。</small></p>'
    )
    (folder / "report.html").write_text("\n".join(page))


def main(folder, names):
    results = []
    review_path = folder / "confirmed-hallucinations.json"
    review = json.loads(review_path.read_text()) if review_path.exists() else []
    manifest = hashlib.sha256((folder / "set/manifest.json").read_bytes()).hexdigest()
    if not names or len(set(names)) != len(names):
        raise ValueError("请提供不重复的模型键")
    for name in names:
        data = json.loads((folder / (name + ".json")).read_text())
        if data["model"] != name or data["manifest"] != manifest:
            raise ValueError("模型或评测清单不一致")
        # 每个结果保留自己真实的运行环境，只有旧结果没有记录时才回退到当前目录。
        if not data.get("gpu") and (folder / "gpu.txt").is_file():
            data["gpu"] = (folder / "gpu.txt").read_text().strip()
        if not data.get("image") and (folder / "image.txt").is_file():
            data["image"] = (folder / "image.txt").read_text().strip()
        log = folder / (name + ".log")
        if log.is_file():
            content = log.read_text(errors="replace")
            data.setdefault("repetition_warnings", content.count("repetition loop"))
            data.setdefault("truncation_warnings", content.count("Result is truncated"))
        data["summary"] = assess(data)
        apply_review(data, review)
        vram = folder / (name + ".vram")
        if vram.exists():
            data["vram"] = max(map(int, vram.read_text().split()), default=None)
        data.setdefault("vram", None)
        results.append(data)
        print(name, data["summary"], data["vram"])
    results.sort(key=lambda d: -d["summary"]["score"])
    (folder / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2))
    report(folder, results)


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2:])
