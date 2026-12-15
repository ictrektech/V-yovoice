"""发布预检脚本的离线约束。"""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("release_doctor", ROOT / "scripts/release_doctor.py")
doctor = importlib.util.module_from_spec(spec)
spec.loader.exec_module(doctor)


def host_report(**changes):
    report = {
        "REMOTE_USER": "czy",
        "ARCH": "x86_64",
        "DOCKER": "27.0.3",
        "TMUX": "/usr/bin/tmux",
        "FLOCK": "/usr/bin/flock",
        "RSYNC": "/usr/bin/rsync",
        "SOURCE": "/home/czy/dev/repos/V-yovoice",
        "SOURCE_OWNER": "czy",
        "FREE_KB": str(64 * 1024 * 1024),
        "TOOLCHAIN": "/home/czy/dev/build/v-yovoice/toolchain.env",
        "NODE": "v22.23.5",
        "GO": "go version go1.26.0 linux/amd64",
    }
    report.update(changes)
    return report


def test_parse_host_specs_accepts_multiple_canonical_profiles():
    assert doctor.parse_host_specs(["czy@a=amd-cpu,amd-cuda"]) == [
        ("czy@a", ("amd-cpu", "amd-cuda")),
    ]
    for value in ("broken", "czy@a=unknown", "czy@a=amd-cuda,arm-cpu"):
        with pytest.raises(ValueError):
            doctor.parse_host_specs([value])


def test_validate_host_accepts_ready_build_hosts():
    doctor.validate_host("czy@a", ("amd-cpu", "amd-cuda"), host_report(), 20)
    doctor.validate_host(
        "czy@b",
        ("arm-cuda", "jetson-thor"),
        host_report(
            ARCH="aarch64",
            SOURCE="/home/czy/dev/repos/V-yovoice",
            GO="go version go1.26.0 linux/arm64",
        ),
        20,
    )


def test_validate_host_reports_actionable_capability_failures():
    warnings = []
    doctor.validate_host("czy@a", ("amd-cuda",), host_report(TMUX=""), 20, warnings)
    assert warnings == ["czy@a is missing tmux"]
    with pytest.raises(doctor.DoctorError, match="Docker"):
        doctor.validate_host("czy@a", ("amd-cuda",), host_report(DOCKER="permission denied"), 20)
    with pytest.raises(doctor.DoctorError, match="flock"):
        doctor.validate_host("czy@a", ("amd-cuda",), host_report(FLOCK=""), 20)
    with pytest.raises(doctor.DoctorError, match="architecture"):
        doctor.validate_host("czy@a", ("arm-cuda",), host_report(), 20)
    with pytest.raises(doctor.DoctorError, match="missing synced source"):
        doctor.validate_host("czy@a", ("amd-cuda",), host_report(SOURCE=""), 20)
    with pytest.raises(doctor.DoctorError, match="source owner"):
        doctor.validate_host("czy@a", ("amd-cuda",), host_report(SOURCE_OWNER="other"), 20)
    with pytest.raises(doctor.DoctorError, match="remote user"):
        doctor.validate_host("czy@a", ("amd-cuda",), host_report(REMOTE_USER=""), 20)
    with pytest.raises(doctor.DoctorError, match="GiB free"):
        doctor.validate_host("czy@a", ("amd-cuda",), host_report(FREE_KB=str(1024)), 20)


def test_expected_images_match_release_prefixes():
    assert doctor.expected_image("VVOICE_AMD_CUDA_IMAGE", "0.0.48") == (
        "swr.cn-southwest-2.myhuaweicloud.com/ictrek/v-voice:amd_cu128_0.0.48"
    )
    assert doctor.expected_image("VVOICE_ARM_IMAGE", "0.0.48") == (
        "swr.cn-southwest-2.myhuaweicloud.com/ictrek/v-voice:arm_0.0.48"
    )


def test_candidate_version_must_be_newer():
    doctor.check_version("0.0.47", "0.0.48")
    with pytest.raises(doctor.DoctorError, match="newer"):
        doctor.check_version("0.0.48", "0.0.48")


def test_stale_image_reuse_manifest_is_rejected(tmp_path):
    reuse_dir = tmp_path / "ictrek.app" / "image-reuse"
    reuse_dir.mkdir(parents=True)
    reuse_file = reuse_dir / "0.0.54.json"
    reuse_file.write_text("{}", encoding="utf-8")

    doctor.check_image_reuse_paths(reuse_file, ["ictrek.app/src/docker-compose.yml"], "v0.0.53")
    with pytest.raises(doctor.DoctorError, match="stale image-reuse manifest"):
        doctor.check_image_reuse_paths(reuse_file, ["vvoice/admission.py"], "v0.0.53")
