"""Build the Starlight site of a newly created repository."""

import shutil
import sys

import pytest

from tests.conftest import git_env, run


@pytest.mark.skipif(shutil.which("npm") is None, reason="needs Node.js and npm; run the tests in Docker (see README)")
def test_starlight_site_builds_with_links_between_documents(tmp_path):
    result = run(
        [
            sys.executable,
            "-m",
            "versioned_md",
            "create",
            "--name",
            "docs",
            "--description",
            "Test docs",
            "--author",
            "Acme",
            "--framework",
            "starlight",
            "--outdir",
            str(tmp_path),
        ],
        tmp_path,
        git_env("alice"),
    )
    assert result.returncode == 0, result.stderr
    repo = tmp_path / "docs"

    source = tmp_path / "source"
    (source / "Servers" / "images").mkdir(parents=True)
    (source / "Servers.md").write_text("# Servers\n\n- [Miarka](Servers/Miarka.md#access)\n", encoding="utf-8")
    (source / "Servers" / "Miarka.md").write_text(
        "# Miarka\n\n## Access\n\n![](images/rack.svg)\n\n[Back](../Servers.md)\n", encoding="utf-8"
    )
    (source / "Servers" / "images" / "rack.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>', encoding="utf-8"
    )
    result = run(
        [sys.executable, "-m", "versioned_md", "doc", "import", "-s", str(source), "-c", "reference", "-S", "ngi"],
        repo,
        git_env("alice"),
    )
    assert result.returncode == 0, result.stderr

    result = run(["npm", "install", "--prefer-offline", "--no-audit", "--no-fund"], repo)
    assert result.returncode == 0, result.stderr
    result = run(["npx", "astro", "build"], repo)
    assert result.returncode == 0, result.stdout + result.stderr

    dist = repo / "dist"
    servers = (dist / "reference/ngi/servers/index.html").read_text()
    assert 'href="/reference/ngi/servers/miarka/#access"' in servers
    miarka = (dist / "reference/ngi/servers/miarka/index.html").read_text()
    assert 'href="/reference/ngi/servers/"' in miarka
    assert (dist / "favicon.svg").exists()
