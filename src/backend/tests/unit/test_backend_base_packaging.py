from __future__ import annotations

import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
import tomllib

REPO_ROOT = Path(__file__).resolve().parents[4]
BACKEND_BASE_ROOT = REPO_ROOT / "src" / "backend" / "base"
BACKEND_BASE_PYPROJECT = BACKEND_BASE_ROOT / "pyproject.toml"


def test_langflow_base_wheel_configuration_includes_rbac_backend_package() -> None:
    pyproject = tomllib.loads(BACKEND_BASE_PYPROJECT.read_text())

    wheel_config = pyproject["tool"]["hatch"]["build"]["targets"]["wheel"]

    assert wheel_config["packages"] == ["langflow"]
    assert wheel_config["force-include"]["../../rbac/__init__.py"] == "rbac/__init__.py"
    assert wheel_config["force-include"]["../../rbac/backend"] == "rbac/backend"


def test_installed_langflow_base_wheel_imports_api_router_with_rbac(tmp_path: Path) -> None:
    pytest.importorskip("hatchling")

    dist_dir = tmp_path / "dist"
    subprocess.run(  # noqa: S603
        [sys.executable, "-m", "hatchling", "build", "--target", "wheel", "--directory", str(dist_dir)],
        cwd=BACKEND_BASE_ROOT,
        check=True,
    )
    (wheel_path,) = dist_dir.glob("langflow_base-*.whl")

    with zipfile.ZipFile(wheel_path) as wheel:
        wheel_files = set(wheel.namelist())

    assert "rbac/__init__.py" in wheel_files
    assert "rbac/backend/api/groups.py" in wheel_files

    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    subprocess.run(  # noqa: S603
        [
            sys.executable,
            "-c",
            "from rbac.backend.api.groups import router as rbac_router; "
            "from langflow.api.router import router as api_router; "
            "assert rbac_router.routes; assert api_router.routes",
        ],
        cwd=tmp_path,
        env={**env, "PYTHONPATH": str(wheel_path)},
        check=True,
        timeout=60,
    )
