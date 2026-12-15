#!/usr/bin/env python3
"""在构建和正式发布前检查常见的缓存、凭据、主机和版本错误。"""

from __future__ import annotations

import argparse
import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
PROFILE_ARCH = {
    "amd-cpu": "amd64",
    "amd-cuda": "amd64",
    "arm-cpu": "arm64",
    "arm-cuda": "arm64",
    "jetson-orin": "arm64",
    "jetson-thor": "arm64",
    "dgx-spark": "arm64",
}
FEISHU_SHEETS = {
    "VVOICE_AMD_IMAGE": ("AMD_with_mxn100",),
    "VVOICE_AMD_CUDA_IMAGE": ("AMD_with_cuda",),
    "VVOICE_ARM_IMAGE": ("ARM_without_cuda", "SOPHON_bm1688"),
    "VVOICE_ARM_CUDA_IMAGE": ("ARM_with_cuda",),
    "VVOICE_L4T_IMAGE": ("l4t",),
    "VVOICE_THOR_IMAGE": ("thor_spark",),
}


class DoctorError(RuntimeError):
    pass


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise DoctorError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


package = load_module("voice_package", ROOT / "ictrek.app/scripts/package.py")
release_notes = load_module("voice_release_notes", ROOT / "scripts/release-notes.py")


def command(args: list[str], *, timeout: int = 60) -> str:
    try:
        result = subprocess.run(
            args,
            cwd=ROOT,
            check=False,
            capture_output=True,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise DoctorError(f"cannot run {args[0]}: {exc}") from exc
    stdout = result.stdout.decode("utf-8", errors="replace").strip()
    stderr = result.stderr.decode("utf-8", errors="replace").strip()
    if result.returncode:
        raise DoctorError(stderr or stdout or f"{args[0]} exited {result.returncode}")
    return stdout


def git(*args: str, timeout: int = 60) -> str:
    return command(["git", *args], timeout=timeout)


def parse_host_specs(values: list[str]) -> list[tuple[str, tuple[str, ...]]]:
    hosts: list[tuple[str, tuple[str, ...]]] = []
    seen: set[str] = set()
    for value in values:
        host, separator, raw_profiles = value.rpartition("=")
        profiles = tuple(profile.strip() for profile in raw_profiles.split(",") if profile.strip())
        if (
            not separator
            or not re.fullmatch(r"[A-Za-z0-9_.:@-]+", host)
            or not profiles
            or any(profile not in PROFILE_ARCH for profile in profiles)
        ):
            raise ValueError(f"host must be SSH_HOST=PROFILE[,PROFILE]: {value}")
        if len({PROFILE_ARCH[profile] for profile in profiles}) != 1:
            raise ValueError(f"host mixes incompatible profile architectures: {value}")
        if host in seen:
            raise ValueError(f"duplicate host: {host}")
        seen.add(host)
        hosts.append((host, profiles))
    return hosts


def normalize_arch(value: str) -> str:
    return {
        "x86_64": "amd64",
        "amd64": "amd64",
        "aarch64": "arm64",
        "arm64": "arm64",
    }.get(value.strip(), value.strip())


def expected_image(variable: str, version: str) -> str:
    return f"{package.REPOSITORY}:{package.IMAGE_PREFIXES[variable]}_{version}"


def check_version(current: str, candidate: str) -> None:
    if not re.fullmatch(r"\d+\.\d+\.\d+", candidate):
        raise DoctorError(f"invalid candidate version: {candidate}")
    if not re.fullmatch(r"\d+\.\d+\.\d+", current):
        raise DoctorError(f"invalid current VERSION: {current}")
    if tuple(map(int, candidate.split("."))) <= tuple(map(int, current.split("."))):
        raise DoctorError(
            f"candidate {candidate} must be newer than ictrek.app/VERSION {current}"
        )


def check_git_and_tags(version: str) -> None:
    if git("status", "--porcelain=v1"):
        raise DoctorError("working tree is not clean")
    git("diff", "--check")
    upstream = git("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}")
    counts = git("rev-list", "--left-right", "--count", f"HEAD...{upstream}").split()
    if len(counts) != 2:
        raise DoctorError(f"cannot compare HEAD with {upstream}")
    ahead, behind = map(int, counts)
    if ahead or behind:
        raise DoctorError(f"local branch differs from {upstream}: ahead={ahead} behind={behind}")
    for tag in (f"vos-v-voice-v{version}", f"v{version}"):
        local = subprocess.run(
            ["git", "rev-parse", "--verify", f"refs/tags/{tag}"],
            cwd=ROOT,
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if local.returncode == 0:
            raise DoctorError(f"local tag already exists: {tag}")
        remote = git("ls-remote", "--tags", "origin", f"refs/tags/{tag}")
        if remote:
            raise DoctorError(f"remote tag already exists: {tag}")


def check_image_reuse_paths(reuse_file: Path, changed_files: list[str], baseline: str) -> None:
    if not reuse_file.is_file():
        return
    affected = [path for path in changed_files if not path.startswith("ictrek.app/")]
    if affected:
        sample = ", ".join(affected[:5])
        suffix = f" (+{len(affected) - 5} more)" if len(affected) > 5 else ""
        reuse_label = reuse_file.relative_to(ROOT) if reuse_file.is_relative_to(ROOT) else reuse_file.name
        raise DoctorError(
            f"stale image-reuse manifest {reuse_label}: "
            f"non-packaging files changed since {baseline}: {sample}{suffix}"
        )


def check_image_reuse(version: str) -> None:
    reuse_file = ROOT / "ictrek.app/image-reuse" / f"{version}.json"
    if not reuse_file.is_file():
        return
    prev_tag = git("describe", "--tags", "--abbrev=0", "--match", "v*")
    changed = git("diff", "--name-only", f"{prev_tag}..HEAD").splitlines()
    check_image_reuse_paths(reuse_file, [line for line in changed if line], prev_tag)


def check_dependency_lock() -> None:
    lock = package.load_dependency_lock()
    manifest = yaml.safe_load((package.SRC / "manifest.yml").read_text(encoding="utf-8"))
    package.resolve_dependencies(manifest, expected=lock)


def feishu_config() -> Path:
    configured = os.getenv("FEISHU_CONFIG_FILE")
    path = Path(configured) if configured else Path.home() / ".feishu.json"
    if not path.is_file():
        raise DoctorError(
            f"write-capable Feishu credential not found: {path}; "
            "set FEISHU_CONFIG_FILE or provide ~/.feishu.json"
        )
    return path


def check_feishu(version: str, require_images: bool, warnings: list[str]) -> None:
    path = feishu_config()
    previous = os.environ.get("FEISHU_CONFIG_FILE")
    os.environ["FEISHU_CONFIG_FILE"] = str(path)
    try:
        feishu = package.Feishu()
        images: dict[str, str] = {}
        for variable, sheets in FEISHU_SHEETS.items():
            values = {}
            for sheet in sheets:
                values[sheet] = feishu.latest_image(sheet)
            unique = set(values.values())
            if len(unique) != 1:
                raise DoctorError(f"{variable} differs across Feishu sheets: {values}")
            images[variable] = unique.pop()
            expected = expected_image(variable, version)
            if not require_images and images[variable] != expected:
                message = f"{variable} Feishu image is {images[variable]}, candidate is {expected}"
                warnings.append(message)
        if require_images:
            package.verify_release_images(images, version)
    finally:
        if previous is None:
            os.environ.pop("FEISHU_CONFIG_FILE", None)
        else:
            os.environ["FEISHU_CONFIG_FILE"] = previous


HOST_SCRIPT = r"""
set -euo pipefail
printf 'REMOTE_USER\t%s\n' "$(id -un)"
printf 'ARCH\t%s\n' "$(uname -m)"
printf 'DOCKER\t%s\n' "$(docker version --format '{{.Server.Version}}' 2>&1 || true)"
printf 'TMUX\t%s\n' "$(command -v tmux 2>/dev/null || true)"
printf 'FLOCK\t%s\n' "$(command -v flock 2>/dev/null || true)"
printf 'RSYNC\t%s\n' "$(command -v rsync 2>/dev/null || true)"
source_path="$HOME/dev/repos/V-yovoice"
printf 'SOURCE\t%s\n' "$(readlink -f "$source_path" 2>/dev/null || true)"
printf 'SOURCE_OWNER\t%s\n' "$(stat -c %U "$source_path" 2>/dev/null || true)"
printf 'FREE_KB\t%s\n' "$(df -Pk "$HOME" | awk 'NR==2 {print $4}')"
toolchain="$HOME/dev/build/v-yovoice/toolchain.env"
printf 'TOOLCHAIN\t%s\n' "$toolchain"
if [[ -r "$toolchain" ]]; then
  # shellcheck disable=SC1090
  source "$toolchain"
fi
printf 'NODE\t%s\n' "$(node --version 2>/dev/null || true)"
printf 'GO\t%s\n' "$(go version 2>/dev/null || true)"
"""


def parse_host_report(output: str) -> dict[str, str]:
    report = {}
    for line in output.splitlines():
        key, separator, value = line.partition("\t")
        if not separator:
            raise DoctorError(f"invalid host report line: {line[:120]}")
        report[key] = value.strip()
    return report


def inspect_host(host: str) -> dict[str, str]:
    try:
        result = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", host, "bash", "-s"],
            input=HOST_SCRIPT,
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise DoctorError(f"cannot inspect {host}: {exc}") from exc
    if result.returncode:
        raise DoctorError(
            f"cannot inspect {host}: {(result.stderr.strip() or result.stdout.strip())[:300]}"
        )
    return parse_host_report(result.stdout)


def validate_host(
    host: str,
    profiles: tuple[str, ...],
    report: dict[str, str],
    min_free_gb: int,
    warnings: list[str] | None = None,
) -> None:
    arch = normalize_arch(report.get("ARCH", ""))
    expected_arches = {PROFILE_ARCH[profile] for profile in profiles}
    if len(expected_arches) != 1:
        raise DoctorError(f"{host} mixes incompatible profile architectures: {profiles}")
    expected_arch = expected_arches.pop()
    if arch != expected_arch:
        raise DoctorError(f"{host} architecture is {arch}, expected {expected_arch}")
    if not re.fullmatch(r"\d+\.\d+\.\d+.*", report.get("DOCKER", "")):
        raise DoctorError(f"{host} Docker is unavailable: {report.get('DOCKER') or 'no output'}")
    for command_name, field in (("flock", "FLOCK"), ("rsync", "RSYNC")):
        if not report.get(field):
            raise DoctorError(f"{host} is missing {command_name}")
    if not report.get("TMUX") and warnings is not None:
        warnings.append(f"{host} is missing tmux")
    remote_user = report.get("REMOTE_USER", "")
    if not remote_user:
        raise DoctorError(f"{host} cannot determine the remote user")
    source = report.get("SOURCE", "")
    expected_source = f"/home/{remote_user}/dev/repos/V-yovoice"
    # Build hosts use the czy account; keep the check permissive for another explicitly approved user.
    if source and not source.endswith("/dev/repos/V-yovoice"):
        raise DoctorError(f"{host} source resolves to unexpected path: {source}")
    if not source:
        raise DoctorError(f"{host} is missing synced source: {expected_source}")
    if report.get("SOURCE_OWNER") and report["SOURCE_OWNER"] != remote_user:
        raise DoctorError(
            f"{host} source owner is {report['SOURCE_OWNER']}, expected {remote_user}"
        )
    free_kb = int(report.get("FREE_KB") or 0)
    if free_kb < min_free_gb * 1024 * 1024:
        raise DoctorError(f"{host} has only {free_kb // (1024 * 1024)} GiB free")
    if not report.get("TOOLCHAIN"):
        raise DoctorError(f"{host} toolchain file is missing")
    if not report.get("NODE"):
        raise DoctorError(f"{host} has no Node from the build toolchain")
    if not report.get("GO"):
        raise DoctorError(f"{host} has no Go from the build toolchain")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True, help="candidate VOS version, for example 0.0.48")
    parser.add_argument(
        "--host",
        action="append",
        default=[],
        metavar="SSH_HOST=PROFILE[,PROFILE]",
        help="build host and every Profile it builds",
    )
    parser.add_argument("--require-images", action="store_true", help="require all six Feishu images to be candidates")
    parser.add_argument("--min-free-gb", type=int, default=20)
    parser.add_argument("--check-hosts", action="store_true", help="inspect SSH build hosts")
    parser.add_argument("--check-feishu", action="store_true", help="verify Feishu credentials and image tags")
    args = parser.parse_args()
    warnings: list[str] = []
    try:
        host_specs = parse_host_specs(args.host)
    except ValueError as exc:
        parser.error(str(exc))
    try:
        current = (ROOT / "ictrek.app/VERSION").read_text(encoding="utf-8").strip()
        check_version(current, args.version)
        check_git_and_tags(args.version)
        check_image_reuse(args.version)
        release_notes.extract_notes(
            (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"),
            "v" + args.version,
        )
        check_dependency_lock()
        if args.check_feishu:
            check_feishu(args.version, args.require_images, warnings)
        if args.check_hosts:
            if not host_specs:
                raise DoctorError("--check-hosts requires at least one --host")
            covered = {profile for _, profiles in host_specs for profile in profiles}
            missing = sorted(set(PROFILE_ARCH) - covered)
            if missing:
                warnings.append(f"build Profiles not checked: {', '.join(missing)}")
            for host, profiles in host_specs:
                validate_host(host, profiles, inspect_host(host), args.min_free_gb, warnings)
                print(f"PASS host {host}: {', '.join(profiles)}")
                for profile in profiles:
                    profile_warnings = []
                    if profile == "dgx-spark":
                        profile_warnings.append("dgx-spark shares the Thor image and needs a real Spark device")
                    warnings.extend(profile_warnings)
        for warning in warnings:
            print(f"WARN {warning}", file=sys.stderr)
        print(f"PASS: release preflight version={args.version}")
        return 0
    except (DoctorError, OSError, ValueError, RuntimeError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
