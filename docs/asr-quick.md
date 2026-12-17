# 中文 ASR 离线快测

用于在同一台 Linux NVIDIA 主机比较模型。固定测 SenseVoice Small、Qwen3-ASR 0.6B 和 1.7B 的 V-Voice INT8 权重。使用项目的 `vvoice.runtime.transcribe`，关闭热词，语言自动，单并发，四线程。每个模型占用一个临时容器，不挂载线上数据，不访问生产调度器，不需要在目标机安装 VOS 应用。

## 复跑

在专用构建机同步后的 V-yovoice 源码根目录执行。需要 Python 3.10、curl、可使用 GPU 0 的 Docker、本地已有的 CUDA 镜像和约 7 GiB 剩余磁盘。以下命令将依赖、权重、测试集和结果放在同一个独立工作目录。重跑同目录会更新该目录的结果。

```bash
work="$HOME/dev/build/V-yovoice/asr-quick"
mkdir -p "$work"
export PYTHONPATH="$work/deps" PYTHONDONTWRITEBYTECODE=1
python3 -m pip install --target "$work/deps" --cache-dir "$work/cache" \
  numpy==2.2.6 pyarrow==21.0.0 soundfile==0.12.1 \
  cn2an==0.5.23 opencc-python-reimplemented==0.1.7
python3 scripts/check_asr_quick_score.py
python3 scripts/asr_quick_prepare.py "$work"
export IMAGE=v-voice:amd_cu128_0.0.54
bash scripts/asr_quick_run.sh "$work"
python3 scripts/asr_quick_score.py "$work/out" sensevoice-int8 qwen3-asr-0.6b qwen3-asr-1.7b
```

准备脚本从 Hugging Face 和 ModelScope 下载文件。可设 `HF_ENDPOINT` 指定 HTTPS 镜像。先校验 `scripts/asr_quick.sha256` 中的语料和权重清单摘要，再按各清单校验模型文件。缓存不一致时停止，检查来源后换新目录。固定版本的清单摘要应为 `ddfbfbf95c9b2f8cdc4e75a736acb8bd9de758acb1f6df2d5c379fe5cc1a3f74`。

打开 `out/report.html` 查看结果，保留相邻的 `set/` 以便回听。`results.json` 包含原文、规范化文本、三轮识别输出、逐条耗时和异常标记。模型运行日志、显存采样、镜像 ID 和驱动信息也在 `out/` 下。准备脚本从校验过的 ONNX 模型描述生成独立的 `hub/quick.json`。即使产品同名模型已切换到 audio.cpp，此处仍复跑 sherpa-onnx INT8 基线。旧工作目录须先重跑准备脚本。只测部分模型时，在运行脚本的工作目录参数后追加模型键。

## 样本与边界

- [AISHELL-1 测试集首个分片](https://huggingface.co/datasets/AudioLLMs/aishell_1_zh_test)抽取 20 条普通话朗读、10 条含 14 项数字或专名的语音。另对其中 10 条朗读加 10 dB 信噪比的白噪声，形成配对样本。
- [AISHELL-4](https://huggingface.co/datasets/AISHELL/AISHELL-4) 五场测试会议取第一声道，按 TextGrid 标注切出 20 条单人自然口语、20 条两人先后发言和 10 条以英文缩写或字母为主的混说。排除重叠发言。语料由北京希尔贝壳科技有限公司提供，见 [OpenSLR 授权与署名](https://www.openslr.org/111/)。
- 5 条纯静音，5 条程序合成的无歌词旋律。所有输入均为 16 kHz 单声道 PCM16。采样和噪声使用固定种子。没有全量榜单、真实歌曲、长音频、多人抢话或独立口音测试。各场景样本少，不能用零次错误证明真实错误率为零。

## 判读

- 同一模型先用首条有声样本测加载和首次识别，再按同一顺序跑三轮。RTF 取每轮推理总秒数除以音频总秒数的中位数，不含读盘、容器启动、网络和评分。显存按进程 PID 采样，短峰值可能漏采，RSS 包含预读音频。共享 GPU 上的速度只用于初筛。
- 首轮计算质量。统一全半角、繁简、大小写和常见数字写法，去除空白与普通标点，保留小数点和百分号。保留语气词。中文及英文缩写都按字符算。CER 为有声样本编辑距离总和除以参考字符总数，失败和空白按整条删除。三轮中任一次失败或有声空白均标记该样本失败。
- 综合分按文字准确性 40、关键项命中 25、完整性 15、加噪准确性 10、速度 10 计。准确性取 max(0, 1 − CER)。完整性取 max(0, 1 − (删除数 + 插入数) / 参考字数)，同距离优先替换。速度取 min(1, 0.1 / RTF)。质量分剔除速度后折算为百分制。关键项按规范化后的文本匹配，完整性是字级估计，均无法完全替代语义判断。
- 任一轮在无语音样本产生文字即否决。普通话、口语、会议 CER 上限分别为 5%、10%、15%，任务成功率至少 99%，RTF 不大于 0.5。对语音中的疑似幻觉、异常重复、关键项和高错误片段回听复核。最终验收另测产品的时间戳、断句、上传、长音频与调度。

如回听确认了有声样本中的整句幻觉，可将证据存入 `out/confirmed-hallucinations.json` 数组并重新评分。每项复制结果里的 `model`、`weights`、样本 `id`、音频 `sha256` 和该轮 `hyp`。仅当这五项一致时才应用否决。该文件随报告保留，不写入模型或测试集。
