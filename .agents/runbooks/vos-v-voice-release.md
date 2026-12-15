# VOS V-Voice 打包与发布

```text
检查并提交代码 -> 确定候选版本 -> 构建、冒烟并推送候选镜像 -> 打包预检与测试
  -> 决定正式发版 -> 更新飞书镜像标签 -> 整理 CHANGELOG -> update_version.sh
  -> GitHub Actions 检查并打包 -> GitHub Release -> VOS App Store
```

使用现有构建机和凭据。先完成镜像与 VOS 安装包的构建和测试，测试正常后再决定是否正式发版。

## 0. 前置条件

各构建机使用同一份已提交源码，镜像仓库已登录，飞书写表凭据可用（默认 `~/.feishu.json`，可用 `FEISHU_CONFIG_FILE` 指定）。

本机同步和工具链自举使用固定脚本。同步默认只做 dry-run，确认后再加 `--apply`；`--bootstrap` 会安装或复用 `~/dev/toolchains` 下的 Node 22+ 和 Go 1.26+：

```bash
python3 scripts/sync_build_source.py --host czy@192.168.1.201
python3 scripts/sync_build_source.py --host czy@192.168.1.201 --apply --bootstrap
```

按构建机重复：AMD CUDA 用 `czy@192.168.1.201`，Thor/ARM CUDA 用 `czy@192.168.1.35`，L4T/ARM CPU 用 `czy@192.168.1.207`。脚本只接受 `~/dev/repos/V-yovoice`，校验目录所有权和符号链接，保护 `.git`、`.env`、缓存、模型目录和构建产物，不使用 `--delete-excluded`。`docker/build_image.sh` 会自动读取 `~/dev/build/v-yovoice/toolchain.env`。

## 1. 检查代码并提交

从仓库根目录操作：

```bash
cd /home/czy/p/vai/apps/V-yovoice
git status --short --branch
git diff --check
```

确认本次改动及已有测试结果，提交待构建的应用代码，各构建机同步到该提交。正式 CI 会再次执行项目检查。

每次同步前先看 dry-run 的变更和删除数。`build/`、`dist/`、`__pycache__/`、`.pytest_cache/`、`.ruff_cache/`、`.mypy_cache/`、`node_modules/`、`/.git/` 和 `.env` 固定排除；不要再手工加 `--delete-excluded`。

## 2. 确定候选版本

已有候选包或预检设备上已安装仍在验收的候选版时，直接沿用该 `RELEASE_VERSION`。根据用户指令、上一轮安装包和设备当前版本核对。以下计算仅在开始新一轮预检且尚无候选版本时执行，默认递增 `patch`，需要时改为 `minor` 或 `major`。本节只计算包版本，保持 CHANGELOG 的 `Unreleased` 和现有 VERSION，不检查发布说明。

```bash
RELEASE_PART=patch
CURRENT_VOS_VERSION="$(tr -d '[:space:]' < ictrek.app/VERSION)"
IFS=. read -r VOS_MAJOR VOS_MINOR VOS_PATCH <<< "$CURRENT_VOS_VERSION"
case "$RELEASE_PART" in
  patch) VOS_PATCH=$((VOS_PATCH + 1)) ;;
  minor) VOS_MINOR=$((VOS_MINOR + 1)); VOS_PATCH=0 ;;
  major) VOS_MAJOR=$((VOS_MAJOR + 1)); VOS_MINOR=0; VOS_PATCH=0 ;;
  *) echo 'invalid RELEASE_PART' >&2; exit 1 ;;
esac
RELEASE_VERSION="${VOS_MAJOR}.${VOS_MINOR}.${VOS_PATCH}"
printf '%s\n' "$RELEASE_VERSION"
```

同一轮预检只确定一次候选版本，跨消息、聊天和多次验收均沿用。每次构建和打包显式传入原 `RELEASE_VERSION`，复用镜像标签和安装包路径。目标已装该版本时，按第 4 节执行同版本升级。只有最终验证通过并由用户决定正式发布后，才由 `update_version.sh` 将该版本写入 `ictrek.app/VERSION`。

## 3. 构建、冒烟并推送候选镜像

可先预览计划，例如本机 L4T：

```bash
bash docker/build_image.sh --sheet l4t --dry-run
```

预览显示镜像、构建步骤和飞书登记目标，不下载、不编译、不推送、不写飞书，也不检查本地 wheel 和构建产物。可与 `--build-only`、`--publish-only` 等模式组合。

在对应构建机执行，按表选择 `--sheet`：

| Profile | `--sheet` | 镜像标签 | 构建机 |
| --- | --- | --- | --- |
| `amd-cpu` | `AMD_with_mxn100` | `amd_X.Y.Z` | x86_64 |
| `amd-cuda` | `AMD_with_cuda` | `amd_cu128_X.Y.Z` | x86_64 CUDA |
| `arm-cpu` | `ARM_without_cuda` | `arm_X.Y.Z` | ARM64 |
| `arm-cuda` | `ARM_with_cuda` | `arm_cu130_X.Y.Z` | ARM64 CUDA |
| `jetson-orin` | `l4t` | `l4t_X.Y.Z` | Jetson L4T |
| `jetson-thor` | `thor_spark` | `thor_X.Y.Z` | Jetson Thor |
| `dgx-spark` | `thor_spark` | `thor_X.Y.Z` | 在 Spark 上验证该 CUDA 镜像 |

`arm-cuda` 使用 CUDA 13 的 Sherpa/ONNX Runtime 运行库，默认目录为
`~/dev/build/v-voice/arm-cuda-runtime`，可用 `VVOICE_ARM_CUDA_RUNTIME_DIR`
覆盖；目录内轮子必须与 `docker/arm-cuda-runtime.sha256` 一致。

正式发布必须验证表中全部七个 Profile。受影响的镜像用 `--sheet` 重建，通过镜像冒烟后推送并登记飞书。构建输入未受影响的 Profile 可以复用已有镜像，先确认该镜像可拉取且通过本次镜像冒烟，再在 `ictrek.app/image-reuse/<版本>.json` 记录。文件以镜像变量为键，每项包含 `image`（飞书表中该 Profile 的完整镜像引用）和 `reason`（构建输入未受影响的依据）。例如 `{"VVOICE_ARM_IMAGE":{"image":"swr.cn-southwest-2.myhuaweicloud.com/ictrek/v-voice:arm_0.0.42","reason":"ARM CPU 构建输入未变，冒烟验证通过"}}`。版本脚本先从飞书核对六组引用，打包时再校验最终安装包。

Thor 构建使用独立的 Thor 运行库目录，默认 `~/dev/build/v-voice/thor-runtime`，可用 `VVOICE_THOR_RUNTIME_DIR` 覆盖；目录内轮子和 `docker/thor-runtime.sha256` 必须一致。DGX Spark 继续使用 `VVOICE_SPARK_RUNTIME_DIR` 指向的独立运行库（未显式设置时自动探测 `~/dev/build/v-yovoice/spark-runtime` 或 `~/dev/build/v-voice/spark-runtime`），镜像内按部署 Profile 选择，不能用 Spark 轮子替代 Thor 验证。

候选流程必须先构建，再冒烟，最后推送。不要使用默认的“构建并发布”组合命令，否则镜像会在冒烟前进入仓库和飞书。

例如 AMD CUDA：

```bash
bash docker/build_image.sh --sheet AMD_with_cuda --version "$RELEASE_VERSION" --build-only

EXPECTED_CATALOG_SHA256="$(
  python3 -c 'import hashlib, pathlib; print(hashlib.sha256(pathlib.Path("internal/catalog/catalog.json").read_bytes()).hexdigest())'
)"
python3 .agents/skills/vos-preflight-package/scripts/vos_image_smoke.py \
  --ssh czy@10.144.144.232 \
  --profile amd-cuda \
  --image "swr.cn-southwest-2.myhuaweicloud.com/ictrek/v-voice:amd_cu128_${RELEASE_VERSION}" \
  --expected-catalog-sha256 "$EXPECTED_CATALOG_SHA256"
```

完成镜像冒烟后推送候选镜像。

```bash
docker push "swr.cn-southwest-2.myhuaweicloud.com/ictrek/v-voice:amd_cu128_${RELEASE_VERSION}"
```

L4T 和 Thor 使用相同顺序，参数映射见 `$vos-preflight-package/references/v-voice.md`。全部七个 Profile 的镜像引用核验通过后开始打包。

构建和推送都显式传入第 2 节确定的候选版本。预检发现问题时，修复后使用原候选版本重新构建、冒烟和推送。尚未写入飞书的候选标签不视为正式发布。

本阶段按上表核对七个 Profile。共用代码有改动时，重建受影响的各 Profile。可复用的镜像须按上文登记和验证；打包器只解析并校验镜像引用。

本阶段只推送候选镜像，不更新飞书。候选包通过 `package.sh --image` 显式引用这些标签；用户确认正式发布后，才在各自构建机运行 `--publish-only`，将同一标签推送到仓库并登记到飞书。

### Haru 实机对话手动验证

Haru 实机对话冒烟仅作为手动专项验证和排障工具。需要验证 Haru、CUDA 运行时或 worker 生命周期的改动，或复现对话故障时，选择受影响的 AMD CUDA、L4T 或 Thor 设备运行。例如 AMD CUDA 使用以下命令。

```bash
python3 scripts/haru_dialogue_smoke.py \
  --profile amd-cuda \
  --image "swr.cn-southwest-2.myhuaweicloud.com/ictrek/v-voice:amd_cu128_${RELEASE_VERSION}"
```

`haru_dialogue_smoke.py` 从已安装的 V-Voice 容器查找只读模型目录。没有已安装实例时传 `--model-root`。脚本使用 `docker run --rm`、无网络和临时 `/data`，验证 worker `ready`、首个 6400 字节 PCM 帧、正常 `end`、worker 退出码 0 和驻留状态清理，并检查孤儿进程。

## 4. 本地打包预检与测试

先核对已验收的 V-Scheduler 依赖锁。命令读取实时发布包；如果与 `ictrek.app/dependency-lock.json` 不一致，会明确报 drift：

```bash
python3 ictrek.app/scripts/package.py --update-dependency-lock
git diff -- ictrek.app/dependency-lock.json
```

锁发生变化时，必须重新执行候选包的安装和功能测试，并把锁文件与本次改动一起提交。不要直接手工改锁或绕过 drift 错误。打包和 CI 都会再次读取实时发布包并要求版本完全一致。

在仓库根目录执行，使用第 2 节计算的候选版本。`--version` 只设置包内版本，不修改 VERSION、不读取 CHANGELOG，也不创建标签或发布 Release。打包结束后会自动校验包结构、镜像引用、版本和依赖：

```bash
(
  set -eo pipefail
  : "${RELEASE_VERSION:?请先执行第 2 节计算候选版本}"
  CANDIDATE_REGISTRY=swr.cn-southwest-2.myhuaweicloud.com/ictrek
  bash ictrek.app/scripts/package.sh \
    --version "$RELEASE_VERSION" \
    --image "VVOICE_AMD_IMAGE=${CANDIDATE_REGISTRY}/v-voice:amd_${RELEASE_VERSION}" \
    --image "VVOICE_AMD_CUDA_IMAGE=${CANDIDATE_REGISTRY}/v-voice:amd_cu128_${RELEASE_VERSION}" \
    --image "VVOICE_ARM_IMAGE=${CANDIDATE_REGISTRY}/v-voice:arm_${RELEASE_VERSION}" \
    --image "VVOICE_ARM_CUDA_IMAGE=${CANDIDATE_REGISTRY}/v-voice:arm_cu130_${RELEASE_VERSION}" \
    --image "VVOICE_L4T_IMAGE=${CANDIDATE_REGISTRY}/v-voice:l4t_${RELEASE_VERSION}" \
    --image "VVOICE_THOR_IMAGE=${CANDIDATE_REGISTRY}/v-voice:thor_${RELEASE_VERSION}"
  test -f "ictrek.app/dist/v_voice_${RELEASE_VERSION}_pull.tar"
  tar tf "ictrek.app/dist/v_voice_${RELEASE_VERSION}_pull.tar"
  tar xOf "ictrek.app/dist/v_voice_${RELEASE_VERSION}_pull.tar" app.tar.gz | tar tzf -
)
```

所有重新构建的 Profile 都通过 `--image` 使用各自的候选标签。复用已发布镜像的 Profile 使用飞书读凭据（优先 `~/.feishu.components.json`，其次 `~/.feishu.json`，或由 `FEISHU_CONFIG_FILE` 指定）。本步骤只读取飞书，不写入。V-Scheduler 依赖从已发布的 GitHub 包查询，依次使用 `GH_TOKEN`、`GITHUB_TOKEN` 或本机 `gh auth login` 已保存的登录，避免匿名 API 限流；无需手动导出 CLI 令牌。私有仓库无法读取时，可通过已授权的本机隧道设置 `VVOICE_APPSTORE_API_URL` 查询商店记录。依赖查询失败时先解决凭据或通道问题，不提前触发正式发布。

外层包应只有 `app.tar.gz`。核对 `ictrek.app/dist/staging/` 中的版本、镜像引用和依赖，并核验七个 Profile 的镜像引用。产物为 `ictrek.app/dist/v_voice_X.Y.Z_pull.tar`。如果看到 `Dependency drift`，停止打包，重新验证并提交锁文件。

### 候选包安装预检

使用 `$vos-preflight-package` 验证 VOS 安装。`--target` 只填写用户指定的设备及其 VOS Profile。下例以 tc207 为例，`jetson-orin` 是安装 Profile，构建用的 sheet 和镜像前缀为 `l4t`。

```bash
: "${VOS_ADMIN_PASSWORD:?load this from the approved credential source}"
python3 .agents/skills/vos-preflight-package/scripts/vos_preflight.py plan \
  --package ictrek.app/dist/v_voice_X.Y.Z_pull.tar \
  --target czy@192.168.1.207=jetson-orin
```

向用户展示设备、当前版本、候选版本、当前 profile 和依赖检查结果，取得明确确认后才能执行：

plan 还会检查 V-Voice 的容器和发布端口 `22700`。端口被当前应用容器占用属于正常；被其他进程或其他应用占用时阻止安装；停止的历史容器只显示警告，不自动删除。apply 会在上传前再次检查，宿主状态变化时停止升级。已安装版本等于候选版本时，两条命令均加 `--reinstall`，通过正常升级沿用原配置和存储。

```bash
python3 .agents/skills/vos-preflight-package/scripts/vos_preflight.py apply \
  --package ictrek.app/dist/v_voice_X.Y.Z_pull.tar \
  --target czy@192.168.1.207=jetson-orin \
  --confirmed
```

安装按设备顺序执行；任一设备失败即停止，并报告成功、失败和未执行设备。成功标准是 VOS 任务 `Completed`、版本和 profile 匹配、状态 `installed`、`runtime_ready=true`。流程不更新飞书，也不执行 UI、API 或推理功能测试；正式发布仍由用户另行决定。

将测试包用于现有 VOS 测试流程，测试发现问题则修复代码、重建受影响的 Profile 镜像并重新打包。这里先停下，由测试结果决定是否进入第 5 节；本手册不自动执行应用安装或升级。

## 5. 整理 CHANGELOG 并触发正式发布

仅在测试正常且已决定正式发版后执行本节。先再次确认 `ictrek.app/dependency-lock.json` 与最新已发布的 V-Scheduler 一致（如有漂移需先同步锁文件），再将根目录 CHANGELOG 的待发布内容归档到目标版本 `## [X.Y.Z] - YYYY-MM-DD`，保留 `Unreleased`，并包含内容对应的 `### English` 和 `### 简体中文`。

先在各自构建机将所有已通过预检的候选镜像登记到对应飞书表：

```bash
# AMD CUDA 构建机
bash docker/build_image.sh --sheet AMD_with_cuda --version "$RELEASE_VERSION" --publish-only

# L4T 构建机
bash docker/build_image.sh --sheet l4t --version "$RELEASE_VERSION" --publish-only

# Thor 构建机
bash docker/build_image.sh --sheet thor_spark --version "$RELEASE_VERSION" --publish-only
```

`--publish-only` 会重新确认本地候选标签存在、推送一次并写入对应飞书 sheet。任一步失败都停在正式发版前；七个 Profile 的引用回读一致后继续。

沿用第 2 节确定的同一候选版本，先检查发布说明：

```bash
python3 scripts/release-notes.py "v${RELEASE_VERSION}"
git diff --check
```

这两条命令仅在本地检查发布说明和改动格式。确认后提交代码和 CHANGELOG，保持工作区干净。确认发布分支、`origin` 正确，GitHub Actions 已配置 `FEISHU_APP_ID`、`FEISHU_APP_SECRET`、`APPSTORE_IP`、`APPSTORE_TOKEN`，再显式传入已验收的候选版本：

提交并完成飞书镜像回读后，在触发正式发布前运行发布医生。它检查工作区与上游同步、版本递增、公开标签未占用、双语发布说明、依赖锁、飞书六个镜像引用，以及实际构建主机的 Docker、源码所有权、工具链和磁盘余量。同一主机负责的 Profile 必须合并到一个 `--host`，命令示例中的 ARM 主机按实际构建机替换：

```bash
python3 scripts/release_doctor.py --version "$RELEASE_VERSION" \
  --host czy@192.168.1.201=amd-cpu,amd-cuda \
  --host czy@192.168.1.207=arm-cpu,jetson-orin \
  --host czy@192.168.1.35=arm-cuda,jetson-thor \
  --check-hosts --check-feishu --require-images
```

必须修正所有 `FAIL` 后才能继续。`WARN` 中未覆盖的 Profile 仅表示本机没有纳入该轮 SSH 检查，需确认已有对应构建结果；`dgx-spark` 还必须在真实 Spark 设备上验证，不能只用 Jetson Thor 代替。

```bash
bash ictrek.app/scripts/update_version.sh "$RELEASE_VERSION"
```

不要再次传入 `patch`、`minor` 或 `major` 让脚本重新计算版本；当前 VERSION 应仍为第 2 节记录的基线，脚本会把已验收的 `RELEASE_VERSION` 原样写入并发布。

脚本更新并提交 `ictrek.app/VERSION`，创建 `vos-v-voice-vX.Y.Z`，原子推送当前分支和触发标签。GitHub Actions 随后执行检查、读取飞书镜像和已发布的 V-Scheduler 依赖、重新生成正式安装包，创建公开 `vX.Y.Z` Release，并发布到 VOS App Store。正式打包前保持测试通过的镜像引用和 `dependency-lock.json` 不变。CI 发现依赖或锁不一致时直接失败。镜像或依赖变化后，重新验证受影响的路径。

不要提前修改 VERSION 或手工创建公开标签。CHANGELOG 必须提前提交，本项目没有 `--with-changelog` 参数。

## 6. 观察 GitHub Actions

```bash
gh run list --repo ictrektech/V-yovoice --workflow vos-release.yml --limit 5
RUN_ID=123456789 # 替换为本次正式发布的实际运行编号
gh run watch "$RUN_ID" --repo ictrektech/V-yovoice --exit-status
```

## 7. 发布后核对

完成后核对 Release 和商店发布日志：

```bash
RELEASE_VERSION="$(tr -d '[:space:]' < ictrek.app/VERSION)"
gh release view "v${RELEASE_VERSION}" --repo ictrektech/V-yovoice \
  --json tagName,url,assets,body
gh run view "$RUN_ID" --repo ictrektech/V-yovoice --log \
  | rg 'v_voice_|PASS: App Store'
```

确认 Release 包含 `v_voice_X.Y.Z_pull.tar`、双语说明正确，日志同时包含商店上传成功和版本回读成功。最终报告版本、Release 链接、包名、CI run ID 和商店发布结果。

## 失败处理

- 镜像构建、推送或飞书写入失败：修复后补齐，不继续创建发布标签。构建失败可能留下中间镜像，不能直接用 `--publish-only` 发布。
- 工作区不干净或标签已存在：先处理改动或检查已有发布，不强制覆盖标签。
- CI 检查、依赖解析或依赖锁失败：查看对应步骤；如已发布依赖确需升级，先重新测试，再运行 `--update-dependency-lock` 并提交锁文件，不绕过 drift。
- 公开标签尚未创建：修复并推送代码；如影响镜像，先重新构建发布。保持失败版本的 VERSION 不变，然后使用下方命令重试。
- GitHub Release 已成功、商店失败：修复连接后重跑原 CI；流程会复用已有 Release 包。不要重新递增版本或移动标签。

公开标签创建前的修复重试：

```bash
RELEASE_VERSION="$(tr -d '[:space:]' < ictrek.app/VERSION)"
VVOICE_RELEASE_BRANCH=main # 替换为已推送修复的实际分支
gh workflow run vos-release.yml --repo ictrektech/V-yovoice \
  --ref "$VVOICE_RELEASE_BRANCH" -f retry_version="$RELEASE_VERSION"
```

重跑原 CI 使用 `gh run rerun "$RUN_ID" --repo ictrektech/V-yovoice`。不传 `retry_version` 的手动触发只运行依赖访问预检，不会打包发布。

## 已发布版本只替换 GitHub 安装包

仅在明确保留版本号、补发 GitHub 附件时使用。先完成镜像验证、推送和飞书回读，再备份旧附件并用原打包器生成同版本安装包：

```bash
VVOICE_RELEASE_BACKUP="$HOME/dev/build/v-yovoice/release-backups/0.0.30-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$VVOICE_RELEASE_BACKUP"
gh release download v0.0.30 --repo ictrektech/V-yovoice \
  --pattern v_voice_0.0.30_pull.tar --dir "$VVOICE_RELEASE_BACKUP"
bash ictrek.app/scripts/package.sh --version 0.0.30
```

按第 4 节检查安装包结构，并确认只更新了预期平台的镜像引用。随后替换同名附件：

```bash
gh release upload v0.0.30 ictrek.app/dist/v_voice_0.0.30_pull.tar \
  --repo ictrektech/V-yovoice --clobber
```

重新下载附件，比对 SHA256、包内版本和镜像引用，并在 Release 正文注明补发日期、镜像与源码提交。此操作不移动 Git 标签、不递增版本，也不更新 VOS App Store 或已安装实例。现有 CI 重跑会复用 GitHub 上的附件，不能代替上述替换步骤。

`--clobber` 会先删除同名旧附件再上传；上传失败时，从备份目录用同一条上传命令恢复旧包。

脚本依据：[镜像构建](../../docker/build_image.sh)、[版本发布](../../ictrek.app/scripts/update_version.sh)、[CI 流程](../../.github/workflows/vos-release.yml)、[VOS 打包说明](../../ictrek.app/README.md)。
