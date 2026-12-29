from __future__ import annotations

import hashlib
import json
import os
import re
from functools import lru_cache
from pathlib import Path
from threading import Lock
from weakref import WeakValueDictionary

from .worker_weights import CHUNK_BYTES, write_json


_locks = WeakValueDictionary()
_locks_guard = Lock()
_SHA256 = re.compile(r"[0-9a-f]{64}")


def fingerprint(stat: os.stat_result) -> tuple[int, ...]:
    # 与 Model Hub 快照校验记录的字段格式一致。
    return (stat.st_dev, stat.st_ino, stat.st_size,
            *divmod(stat.st_mtime_ns, 10**9), *divmod(stat.st_ctime_ns, 10**9))


def _read_record(path: Path) -> dict:
    try:
        if not path.is_symlink() and path.is_file():
            record = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(record, dict):
                return record
    except (OSError, ValueError):
        pass
    return {}


def _snapshot_checksum(snapshot: Path, path: Path, identity: tuple[int, ...]) -> str | None:
    # 只信任 Model Hub 通过只读挂载发布的下载快照。导入包可能自带同名文件。
    if snapshot.parent.name != "snapshots" or snapshot.name.startswith("imported-"):
        return None
    try:
        if not os.statvfs(snapshot).f_flag & os.ST_RDONLY:
            return None
    except (AttributeError, OSError):
        return None
    records = _read_record(snapshot / ".vos-weight-checksums.lock")
    record = records.get(path.relative_to(snapshot).as_posix())
    if isinstance(record, dict) and record.get("fingerprint") == list(identity):
        checksum = record.get("sha256")
        if isinstance(checksum, str) and _SHA256.fullmatch(checksum):
            return checksum
    return None


@lru_cache(maxsize=1024)
def _file_checksum(path: Path, identity: tuple[int, ...]) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        # Windows CRT 的 fstat ctime 与 os.stat 不同；路径 stat 前后一致，同时用句柄核对 dev/ino/size 防替换。
        opened = os.fstat(source.fileno())
        before = fingerprint(path.stat())
        if before != identity or (opened.st_dev, opened.st_ino, opened.st_size) != before[:3]:
            raise ValueError("shared model file changed during verification")
        for chunk in iter(lambda: source.read(CHUNK_BYTES), b""):
            digest.update(chunk)
        opened_after = os.fstat(source.fileno())
        after = fingerprint(path.stat())
        if after != before or (opened_after.st_dev, opened_after.st_ino, opened_after.st_size) != after[:3]:
            raise ValueError("shared model file changed during verification")
    return digest.hexdigest()


def verify_checksum(snapshot: Path, path: Path, logical_path: Path, expected: str, data_dir: Path) -> bool:
    with _locks_guard:
        lock = _locks.get(path)
        if lock is None:
            lock = _locks[path] = Lock()

    with lock:
        identity = fingerprint(path.stat())
        published = _snapshot_checksum(snapshot, path, identity)
        if published is not None:
            return published == expected and fingerprint(path.stat()) == identity

        cache_name = hashlib.sha256(os.fsencode(logical_path)).hexdigest() + ".json"
        cache_path = data_dir / "model-checksums" / cache_name
        record = {"path": str(path), "fingerprint": list(identity), "sha256": expected}
        if _read_record(cache_path) == record:
            return fingerprint(path.stat()) == identity

        if _file_checksum(path, identity) != expected or fingerprint(path.stat()) != identity:
            return False
        try:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            write_json(cache_path, record)
        except OSError:
            # 持久存储不可写时仍可使用已通过完整校验的模型。
            pass
        return True
