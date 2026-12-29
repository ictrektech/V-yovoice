"""本地隔离测试环境兼容层；仅在 Windows 本机测试时补齐 POSIX 语义，Linux/VOS 不做任何改动。"""
from __future__ import annotations

import os
import subprocess
import sys
import types


if sys.platform == "win32":
    if not hasattr(os, "ST_RDONLY"):
        os.ST_RDONLY = 1024
    if not hasattr(os, "statvfs"):
        def _statvfs(_path):
            return types.SimpleNamespace(f_flag=0)

        os.statvfs = _statvfs  # type: ignore[attr-defined]

    _real_symlink = os.symlink

    def _symlink_with_junction(src, dst, target_is_directory=False, *, dir_fd=None):
        try:
            return _real_symlink(src, dst, target_is_directory=target_is_directory, dir_fd=dir_fd)
        except OSError as exc:
            # 普通 Windows 用户没有 SeCreateSymbolicLinkPrivilege；目录快照切换用等价目录联接代替。
            if getattr(exc, "winerror", None) != 1314 or not os.path.isdir(src):
                raise
            result = subprocess.run(
                ["cmd", "/c", "mklink", "/J", os.fspath(dst), os.path.abspath(src)],
                capture_output=True,
                text=True,
            )
            if result.returncode != 0:
                raise exc
            return None

    os.symlink = _symlink_with_junction  # type: ignore[assignment]
