# V-Voice VOS package

## 断网冷启动 / Offline startup

常规安装包使用 `pull_policy: missing` 复用本地版本镜像。冷启动时 Docker 可自动重建 `/var/run/vos/apps/com.ictrek.v-voice`。断网前请备齐所选 Profile 的镜像，并确保本地依赖可用。

The standard package reuses cached versioned images. Docker can recreate the temporary runtime directory on cold boot. Offline startup requires all images for the selected profile and available local dependencies.

中文逐步操作手册：[VOS V-Voice 正式发布流程](../.agents/runbooks/vos-v-voice-release.md)。

The release contains one pull-mode package for seven mutually exclusive Profiles:

| Profile | Feishu sheet | Runtime |
|---|---|---|
| `amd-cpu` | `AMD_with_mxn100` | AMD64 CPU |
| `amd-cuda` | `AMD_with_cuda` | AMD64 CUDA |
| `arm-cpu` | `ARM_without_cuda` / `SOPHON_bm1688` | ARM64 CPU |
| `arm-cuda` | `ARM_with_cuda` | ARM64 CUDA |
| `jetson-orin` | `l4t` | Jetson CUDA |
| `jetson-thor` | `thor_spark` | Jetson Thor CUDA |
| `dgx-spark` | `thor_spark` | NVIDIA GB10 CUDA using the verified Thor image |

When upgrading an existing installation, select the new Profile and retain the storage path. Map `amd` to `amd-cpu`, `arm` to `arm-cpu` and `l4t` to `jetson-orin`. Map `thor` to `jetson-thor` on Jetson Thor or `dgx-spark` on Spark with matching device metadata. A device reporting only legacy `thor-spark` metadata can select `jetson-thor`. CUDA selections `amd-cuda` and `arm-cuda` keep their IDs. API upgrades must submit the mapped `profiles` explicitly. To roll back, select the matching Profile advertised by the older package.

Run `docker/build_image.sh --sheet <sheet>` on a matching build host. After every
required image and Feishu cell is published, run `ictrek.app/scripts/update_version.sh patch`
locally to trigger packaging and App Store publication.

Image tags use the platform prefix and the next patch version from `ictrek.app/VERSION`,
for example `amd_cu128_0.0.31`. Use `--version X.Y.Z` to select a version explicitly;
pass the same version to both `--build-only` and `--publish-only`. Published tags must
not be overwritten with different images. Existing date tags remain valid, and profiles
that have not changed can retain their previously published images. The package lists all approved
remote GPU image references in `x-v-scheduler-backend-images`, including images
reused by the release. The deployment request contract stays the same.

The AMD CUDA image uses CPU-only Python ONNX Runtime for SeACo and sherpa-onnx
for CUDA inference. Both share the provider bridge shipped with sherpa-onnx,
preventing different bridge versions or a second CUDA provider from hanging or
crashing session creation. Verify alternating Python ORT CPU and sherpa CUDA
inference on the target GPU before publishing.

Preview the selected build and publication plan with
`bash docker/build_image.sh --sheet l4t --dry-run`. This prints the target image,
build steps and Feishu sheets without downloading, building, pushing or writing
Feishu. It also works with `--build-only`, `--publish-only` and the other build
modes; local artifacts and wheel availability are not checked during preview.

ARM CUDA and Thor share the compiler-cache reference when their validated base
image is identical. Their runtime images and Feishu records remain separate;
the source archive and CUDA build arguments still participate in cache checks.

For frontend-only changes, set `VVOICE_STUDIO_BASE_IMAGE` to a verified local base image
and use `docker/build_image.sh --sheet <sheet> --version X.Y.Z --assets-only` with freshly built
`artifacts/web`. This preserves the validated inference runtime and refreshes only
the creation UI. It builds without publishing; verify the resulting image before
the usual `--publish-only --version X.Y.Z` step. Use the normal full build for backend changes.

Packaging resolves the current published V-Scheduler version, never a guessed
version. Its built-in shared model repository needs no separate Model Hub app.
Local packaging uses `GH_TOKEN`, then `GITHUB_TOKEN`, then the existing GitHub CLI
login (`gh auth login`) to query releases without anonymous API rate limits.
CI reads the public V-Scheduler GitHub Release using the runner token and
checks the dependency lock. Store credentials are only used for publication.

A manual dispatch without a retry version checks dependency access without
publishing. The release tag or an explicit retry selects the release path.
A retry reuses the existing GitHub package when available.

VOS 0.0.22 is a packaging-only endpoint migration: new installations prefer
`http://v-scheduler:6005` for the model repository and trusted bindings use
`http://v-scheduler:8080/scheduler/api/v1`. Existing model paths and explicit
repository settings are retained. All six profiles reuse the exact 0.0.21
native service images; inference code, dependencies and resource settings do not change.

If CI fails before the public version tag exists, commit the correction and use
`vos-release.yml`'s `workflow_dispatch` with `retry_version` equal to the current
`ictrek.app/VERSION`. This retries that unpublished version from the selected
commit without moving its original trigger tag. The guard refuses an existing
public version; leaving the input blank keeps the dependency-only preflight.

## Store publication via Console

After the GitHub release, the separate `appstore` job uses V-Scheduler's pinned publisher. Restrict the `vos-appstore` environment to the trusted release branch and this app's trigger tags. Set the direct asset manager origin `VOS_APPSTORE_URL` (scheme, host and port only) and the Console login `VOS_CONSOLE_USERNAME` and `VOS_CONSOLE_PASSWORD` in that environment.

The job verifies the GitHub digest and manifest ID `com.ictrek.v-voice`, publishes to `apps-prod` on `stable` via OIDC, then checks the version and downloaded bytes. If publication fails, check the store before retrying only the failed job. Existing versions are never overwritten.

## Immediate VOS publication

The release workflow submits the release digest to the central publisher and waits for the stable download to match the packaged bytes. Check the appstore job for the delivery link. If it fails, retry the failed job for the same release. Developers need no local dispatch credentials or central repository access.
