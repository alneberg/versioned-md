"""The installed package must contain the templates, or `versioned-md create` has nothing to copy."""

import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

PROJECT_DIR = Path(__file__).parent.parent
TEMPLATES_DIR = PROJECT_DIR / "versioned_md" / "templates"


def is_cache(path: str) -> bool:
    return "__pycache__" in path or path.endswith(".pyc") or path.startswith(".ruff_cache/")


@pytest.mark.skipif(shutil.which("uv") is None, reason="needs uv to build the wheel")
def test_wheel_contains_all_templates(tmp_path):
    # Build from a copy: setuptools reuses a stale build/ directory, which hides missing files
    source = tmp_path / "source"
    ignore = shutil.ignore_patterns("build", "dist", "*.egg-info", ".venv", ".git", "playground")
    shutil.copytree(PROJECT_DIR, source, ignore=ignore)
    result = subprocess.run(
        ["uv", "build", "--wheel", "--out-dir", str(tmp_path), str(source)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    wheel = next(tmp_path.glob("*.whl"))

    names = zipfile.ZipFile(wheel).namelist()
    in_wheel = {name.removeprefix("versioned_md/templates/") for name in names if "/templates/" in name}
    in_source = {str(path.relative_to(TEMPLATES_DIR)) for path in TEMPLATES_DIR.rglob("*") if path.is_file()}

    assert {path for path in in_source if not is_cache(path)} <= in_wheel
