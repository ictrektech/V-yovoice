#!/usr/bin/env python3
"""构建机上的 GGUF / 音色库镜像工具；只上传 ModelScope，保留原始校验值与许可。"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import hashlib
import json
import platform
from pathlib import Path
import shutil
import tempfile
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
REVISION = json.loads((ROOT / "internal/catalog/catalog.json").read_text())["revision"]
DEFAULT_SOURCE_REPO = "audio-cpp/audio.cpp-gguf"
MS_MIRROR_REPO = "HereIsMark/audio.cpp-gguf"

# 上游已核验的许可证原文；本地许可证索引缺失对应家族时按固定摘要补齐，不放宽已有索引校验。
KNOWN_LICENSES = {
    "moss_transcribe_diarize": {
        "path": "moss-transcribe-diarize-LICENSE",
        "sha256": "c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4",
        "source_urls": [
            "https://raw.githubusercontent.com/OpenMOSS/MOSS-Transcribe-Diarize/main/LICENSE",
            "https://huggingface.co/audio-cpp/audio.cpp-gguf/resolve/6cfb9fb92f11caa4c99665eff95f9ed44daad818/MOSS-Transcribe-Diarize-GGUF/LICENSE",
        ],
    },
    "qwen3_forced_aligner": {
        "path": "qwen3-LICENSE",
        "sha256": "a44a6081c73ad75f0255bb2bb5cab74ef1829565a895a24e53a4f11290ab7655",
        "source_urls": [
            "https://raw.githubusercontent.com/QwenLM/Qwen3-TTS/main/LICENSE",
            "https://huggingface.co/Qwen/Qwen3-ForcedAligner-0.6B",
        ],
    },
    "qwen3_asr": {
        "path": "qwen3-LICENSE",
        "sha256": "a44a6081c73ad75f0255bb2bb5cab74ef1829565a895a24e53a4f11290ab7655",
        "source_urls": [
            "https://raw.githubusercontent.com/QwenLM/Qwen3-TTS/main/LICENSE",
            "https://huggingface.co/Qwen/Qwen3-ASR-0.6B",
        ],
    },
    "confucius4_r2t2": {
        "path": "confucius4-LICENSE",
        "sha256": "4d9321cdad58182faa878b015de7d60069881614ddd7571de70f751a9b8e3811",
        "source_urls": [
            "https://huggingface.co/davidxifeng/Confucius4-R2T2-gguf/resolve/a8e6b385d7df7eae9519363e07034a209004797a/LICENSE",
        ],
    },
}


def model_file_path(row: dict, file: dict) -> str:
    # 与 Go sharedModel 一致：仅按模型顶层 repo 加命名空间，文件级 repo 只表示下载来源。
    relative = file["path"] or f"imports/{row['id']}.gguf"
    return _shared_path(row.get("repo") or "", relative)


def _shared_path(repo: str, relative: str) -> str:
    return f"mirrors/{repo}/{relative}" if repo else relative


def file_specs():
    rows = json.loads((ROOT / "internal/catalog/catalog.json").read_text())["models"]
    files = {}
    for model in rows:
        for f in model.get("files") or [{"path": model["remotePath"], "size": model["size"], "sha256": model["sha256"]}]:
            source_repo = f.get("repo") or model.get("repo") or DEFAULT_SOURCE_REPO
            relative = f["path"] or f"imports/{model['id']}.gguf"
            target = model_file_path(model, f)
            spec = {**f, "path": target, "source_path": relative, "repo": source_repo,
                    "family": model["family"],
                    "revision": f.get("revision") or model.get("revision") or REVISION, "import_only": not bool(f["path"])}
            existing = files.get(target)
            if existing is not None:
                # 共享权重去重：目标路径、内容摘要与下载来源一致时只发布一次（family 可不同）。
                if any(existing.get(key) != spec.get(key)
                       for key in ("size", "sha256", "source_path", "repo", "revision", "import_only")):
                    raise ValueError(f"conflicting file: {target}")
                continue
            files[target] = spec
    return list(files.values())


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(8 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verified(path, spec):
    return path.is_file() and path.stat().st_size == spec["size"] and digest(path) == spec["sha256"]


@lru_cache(maxsize=1)
def mirror_files():
    from modelscope_hub import HubApi
    api = HubApi()
    result = {}
    for repo in (MS_MIRROR_REPO,):
        for f in api.list_repo_files(repo, "model"):
            if f.sha256:
                result.setdefault((f.sha256, f.size), (repo, f.path))
    return result


def _verified_copy(source, target, spec):
    part = target.with_name(target.name + ".ms-partial")
    try:
        shutil.copyfile(source, part)
        if verified(part, spec):
            part.replace(target)
            return True
    except OSError:
        pass
    finally:
        part.unlink(missing_ok=True)
    return False


def download(spec, target, cache, hf_token):
    from modelscope_hub import HubApi
    api = HubApi()
    target.parent.mkdir(parents=True, exist_ok=True)
    if verified(target, spec):
        return
    if spec["import_only"]:
        raise RuntimeError(f"import-only file required: {spec['path']} (SHA256 {spec['sha256']})")
    # 三级回退：1) ModelScope 镜像按 (sha256, size) 索引；2) ModelScope 同名/指定仓库同路径；3) Hugging Face 固定 revision。
    candidates = []
    indexed = mirror_files().get((spec["sha256"], spec["size"]))
    if indexed:
        candidates.append(indexed)
    source_repo = spec["repo"]
    mirror_repo = source_repo if source_repo.startswith(("audio-cpp/", "HereIsMark/")) else ""
    if source_repo == DEFAULT_SOURCE_REPO:
        mirror_repo = MS_MIRROR_REPO
    elif source_repo.endswith("/audio.cpp-gguf") or "/" in source_repo and not source_repo.startswith("datasets/"):
        # 同 owner 的 ModelScope 同名仓库若存在则尝试，失败不影响后续回退。
        mirror_repo = source_repo
    if mirror_repo:
        candidates.append((mirror_repo, spec["source_path"]))
    seen = set()
    for ms_repo, ms_path in candidates:
        if (ms_repo, ms_path) in seen:
            continue
        seen.add((ms_repo, ms_path))
        try:
            path = api.download_file(ms_repo, "model", ms_path,
                                     cache_dir=cache, expected_sha256=spec["sha256"])
            if _verified_copy(path, target, spec):
                return
        except Exception as exc:
            print(f"ModelScope source unavailable ({ms_repo}): {spec['path']} ({type(exc).__name__})", flush=True)
    # 仅在构建机使用 Hugging Face 原地址与 hf-mirror；令牌不写日志或源码。
    repo = source_repo
    kind = "datasets/" if repo.startswith("datasets/") else ""
    repo = repo.removeprefix("datasets/")
    part = target.with_name(target.name + ".partial")
    for domain in ("huggingface.co", "hf-mirror.com"):
        url = f"https://{domain}/{kind}{repo}/resolve/{spec['revision']}/{urllib.parse.quote(spec['source_path'], safe='/')}"
        headers = {"User-Agent": "V-Voice model publisher"}
        if hf_token:
            headers["Authorization"] = "Bearer " + hf_token
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=180) as response, part.open("wb") as output:
                shutil.copyfileobj(response, output, 8 << 20)
            if verified(part, spec):
                part.replace(target)
                return
        except Exception:
            print(f"Source download failed: {domain} {spec['path']}", flush=True)
    raise RuntimeError(f"No verified source for {spec['path']}; check upstream access/license agreement")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-root", type=Path, required=True)
    parser.add_argument("--credentials", type=Path)
    parser.add_argument("--plan", action="store_true")
    parser.add_argument("--publish", action="store_true")
    parser.add_argument("--audit-only", action="store_true", help="verify anonymous remote hashes; with --publish, finalize only the complete source/license index after staged uploads")
    parser.add_argument("--downloadable-only", action="store_true", help="stage published upstream files; import-only variants remain supported but require an administrator-supplied verified file")
    parser.add_argument("--model", action="append", default=[], help="stage a named model's files; does not change supported catalog")
    args = parser.parse_args()
    specs = file_specs()
    if args.downloadable_only:
        specs = [f for f in specs if not f["import_only"]]
    if args.model:
        rows = json.loads((ROOT / "internal/catalog/catalog.json").read_text())["models"]
        by_id = {row["id"]: row for row in rows}
        if not set(args.model) <= set(by_id):
            raise SystemExit("Unknown model ID")
        hashes = set()

        def add_model(model_id):
            row = by_id[model_id]
            hashes.update(file["sha256"] for file in row.get("files") or [row])
            for dependency in row.get("dependencies", []):
                add_model(dependency)

        for model_id in args.model:
            add_model(model_id)
        specs = [f for f in specs if f["sha256"] in hashes]
    if args.plan:
        print(json.dumps({"files": specs, "total_bytes": sum(f["size"] for f in specs)}, indent=2))
        return
    build_root = args.build_root.resolve()
    if not build_root.is_relative_to((Path.home() / "dev/build").resolve()):
        raise SystemExit("Model artifacts must stay under ~/dev/build on a build host")
    if platform.system() != "Linux" and not (args.audit_only and not args.publish):
        raise SystemExit("Model downloads/uploads run on a Linux build host, not a local workstation")
    credentials = {}
    if args.credentials:
        if args.credentials.stat().st_mode & 0o077:
            raise SystemExit("Credential file must be private (0600)")
        credentials = json.loads(args.credentials.read_text())
    weights = build_root / "weights"
    weights.mkdir(parents=True, exist_ok=True)
    repo = json.loads((ROOT / "internal/catalog/vos.json").read_text())["modelscope_repo"]
    if args.audit_only:
        from modelscope_hub import HubApi
        remote = {f.path: f for f in HubApi().list_repo_files(repo, "model")}
        for spec in specs:
            f = remote.get(spec["path"])
            if f is None or f.size != spec["size"] or f.sha256 != spec["sha256"]:
                raise RuntimeError(f"Anonymous ModelScope verification failed: {spec['path']}")
        print(f"Anonymous catalog audit passed: {len(specs)} files", flush=True)
        if not args.publish:
            return
    def stage(spec):
        print(f"Verify/download {spec['path']}", flush=True)
        download(spec, weights / spec["path"], build_root / "cache", credentials.get("hf", ""))
    if not args.audit_only:
        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(stage, specs))
    shutil.copyfile(ROOT / "THIRD_PARTY_NOTICES.md", weights / "THIRD_PARTY_NOTICES.md")
    shutil.copyfile(ROOT / "docs/modelscope-creative-models.md", weights / "README.md")
    shutil.copyfile(ROOT / "web/public/model-license.txt", weights / "INDEXTTS-MODEL-LICENSE.txt")
    # 局部 --model 发布或断点续传重跑只替换本次涉及的目标路径，保留远端已存在的其他模型索引与摘要记录。
    merged_specs = {item["path"]: item for item in specs}
    if args.publish:
        from modelscope_hub import HubApi
        reader = HubApi()
        remote_files = {f.path: f for f in reader.list_repo_files(repo, "model")}
        try:
            old_index = json.loads(_download_repo_text(reader, repo, "source-index.json") or "[]")
            if isinstance(old_index, list):
                for entry in old_index:
                    path = entry.get("path") if isinstance(entry, dict) else None
                    if path and path in remote_files and path not in merged_specs:
                        size = remote_files[path].size or entry.get("size")
                        sha256 = remote_files[path].sha256 or entry.get("sha256")
                        merged_specs[path] = {**entry, "size": size, "sha256": sha256}
        except Exception:
            pass
    merged_specs.update({item["path"]: item for item in specs})
    ordered_specs = [merged_specs[key] for key in sorted(merged_specs) if merged_specs[key].get("sha256")]
    (weights / "source-index.json").write_text(json.dumps(ordered_specs, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (weights / "SHA256SUMS").write_text("".join(f"{spec['sha256']}  {spec['path']}\n" for spec in ordered_specs), encoding="utf-8")
    if not args.publish:
        return
    if not credentials.get("modelscope"):
        raise SystemExit("Private ModelScope credential required")
    # 发布前要求运营方已经随镜像材料准备原始许可证全文；不把混合许可标为 Apache。
    license_index_path = weights / "licenses/source-index.json"
    license_index = json.loads(license_index_path.read_text()) if license_index_path.is_file() else {}
    if not license_index_path.is_file() and not any(s["family"] in KNOWN_LICENSES for s in specs):
        raise SystemExit("Original model licenses and their source-index.json are required before publication")
    verified_notices = {}
    for spec in specs:
        family = spec["family"]
        notice = license_index.get(spec["path"]) or license_index.get(family) or KNOWN_LICENSES.get(family)
        relative = Path(notice.get("path", "")) if notice else Path("")
        if not notice or not notice.get("source_urls") or relative.is_absolute() or ".." in relative.parts:
            raise SystemExit(f"Unverified original license: {family}")
        text = weights / "licenses" / relative
        key = str(relative)
        if key not in verified_notices:
            if (not text.is_file() or digest(text) != notice.get("sha256")) and not license_index.get(spec["path"]) and not license_index.get(family):
                text.parent.mkdir(parents=True, exist_ok=True)
                for url in notice["source_urls"]:
                    try:
                        with urllib.request.urlopen(url, timeout=30) as response:
                            payload = response.read()
                    except Exception:
                        continue
                    if hashlib.sha256(payload).hexdigest() == notice.get("sha256"):
                        text.write_bytes(payload)
                        break
            if not text.is_file() or text.stat().st_size < 100 or digest(text) != notice.get("sha256"):
                raise SystemExit(f"Missing or changed original license: {family}")
            verified_notices[key] = notice
    # 仅补齐本次发布依赖的已知许可证索引，方便后续复用，不改动运营方已有的其他条目。
    merged_index = dict(license_index)
    for family in {spec["family"] for spec in specs}:
        if family not in merged_index and family in KNOWN_LICENSES and not any(spec["path"] in merged_index for spec in specs if spec["family"] == family):
            merged_index[family] = KNOWN_LICENSES[family]
    if merged_index != license_index:
        (weights / "licenses/source-index.json").parent.mkdir(parents=True, exist_ok=True)
        (weights / "licenses/source-index.json").write_text(json.dumps(merged_index, indent=2, ensure_ascii=False) + "\n")
    # 只发布本次完整校验的文件，不把其他线程的半成品或未选择的权重一并上传。
    publication = Path(tempfile.mkdtemp(prefix="publish-", dir=build_root))
    for spec in ([] if args.audit_only else specs):
        target = publication / spec["path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.hardlink_to(weights / spec["path"])
    for name in ("README.md", "THIRD_PARTY_NOTICES.md", "INDEXTTS-MODEL-LICENSE.txt", "source-index.json", "SHA256SUMS"):
        shutil.copyfile(weights / name, publication / name)
    shutil.copytree(weights / "licenses", publication / "licenses")
    from modelscope_hub import HubApi
    api = HubApi(token=credentials["modelscope"])
    try:
        api.get_repo(repo, "model")
    except Exception:
        api.create_repo(repo, "model", visibility="public", license="other", description="V-Voice audio.cpp models; original model licenses apply")
    api.upload_folder(repo, "model", publication, sync_remote_repo=False, disable_tqdm=True, max_workers=2,
                      commit_message="Mirror verified audio.cpp model files and original notices")
    remote = {f.path: f for f in HubApi().list_repo_files(repo, "model")}
    for spec in specs:
        f = remote.get(spec["path"])
        if f is None or f.size != spec["size"] or f.sha256 != spec["sha256"]:
            raise RuntimeError(f"Anonymous ModelScope verification failed: {spec['path']}")
    print(f"Verified ModelScope publication: {repo}, {len(specs)} files", flush=True)


def _download_repo_text(api, repo: str, path: str) -> str:
    from tempfile import TemporaryDirectory
    with TemporaryDirectory(prefix="ms-index-") as cache:
        local = api.download_file(repo, "model", path, cache_dir=cache)
        return Path(local).read_text(encoding="utf-8")


if __name__ == "__main__":
    main()
