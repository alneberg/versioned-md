"""Build the Starlight site of a newly created repository."""

import hashlib
import json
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

    # Two versions made through PRs, so the history has PR, commit and "changes since" links
    assert run(["git", "remote", "add", "origin", "git@github.com:acme/docs.git"], repo).returncode == 0
    meta_path = repo / "docs/reference/ngi/Servers.meta.json"
    meta = json.loads(meta_path.read_text())
    meta["version_history"] = [
        {
            "version": "1",
            "updated_by": "alice",
            "last_updated": "2026-01-01",
            "commit_hash": "aaa111",
            "pr_number": 1,
            "action": "created",
            "message": "Add servers",
        },
        {
            "version": "2",
            "updated_by": "bob",
            "last_updated": "2026-02-01",
            "commit_hash": "bbb222",
            "pr_number": 2,
            "action": "updated",
            "message": "Add Miarka",
        },
    ]
    meta.update(version="2", commitHash="bbb222", prNumber="2", reviewer=["carol"])
    meta_path.write_text(json.dumps(meta))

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

    # Metadata table with the collapsed version history
    assert "Version</th><td>2 · " in servers
    assert '<a href="https://github.com/acme/docs/pull/2">PR #2</a>' in servers
    assert '<details class="doc-history"><summary>2 versions</summary>' in servers
    anchor = hashlib.sha256(b"docs/reference/ngi/Servers.md").hexdigest()
    assert f'href="https://github.com/acme/docs/compare/aaa111%5E...bbb222#diff-{anchor}"' in servers
    # The current version too: from just before it, i.e. what it changed
    assert f'href="https://github.com/acme/docs/compare/bbb222%5E...bbb222#diff-{anchor}"' in servers

    # Documents overview: a row per document with its folder (with the category,
    # as the new repository has strict documents too), and every grouping built
    # as headed <tbody> groups
    overview = (dist / "documents/index.html").read_text()
    assert '<tr data-folder="reference/ngi"><td data-sort="Servers">' in overview
    assert '<tr data-folder="reference/ngi/Servers"><td data-sort="Miarka">' in overview
    assert '<td data-sort="carol">carol</td>' in overview
    assert '<a href="https://github.com/acme/docs/pull/2">#2</a>' in overview
    for grouping in ("pr", "updated-by", "reviewed-by"):
        assert f'<tbody data-grouping="{grouping}"' in overview
    assert 'data-label="PR #2"' in overview
    assert 'data-label="carol"' in overview
    assert 'data-label="Not reviewed"' in overview

    # Forgejo and Gitea: PRs under /pulls/, files anchored by the SHA-1 of their path. A
    # local http:// remote, as in demo/forgejo/, keeps http:// in the links
    assert run(["git", "remote", "set-url", "origin", "http://localhost:3000/acme/docs.git"], repo).returncode == 0
    result = run(["npx", "astro", "build"], repo)
    assert result.returncode == 0, result.stdout + result.stderr
    servers = (dist / "reference/ngi/servers/index.html").read_text()
    assert '<a href="http://localhost:3000/acme/docs/pulls/2">PR #2</a>' in servers
    anchor = hashlib.sha1(b"docs/reference/ngi/Servers.md").hexdigest()
    assert f'href="http://localhost:3000/acme/docs/compare/aaa111%5E...bbb222#diff-{anchor}"' in servers
