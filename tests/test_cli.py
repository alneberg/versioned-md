"""Tests of the versioned-md CLI inside a generated docs repository."""

import sys

from tests.conftest import git_env, make_source_repo, run


def test_new_repository_passes_meta_validate_for_docs(docs_repo):
    for md_path in sorted((docs_repo.path / "docs").rglob("*.md")):
        if md_path.name == "README.md":
            continue
        result = docs_repo.cli("meta", "validate", "--path", str(md_path))
        assert result.returncode == 0, result.stdout


def test_new_repository_passes_meta_validate(docs_repo):
    result = docs_repo.cli("meta", "validate")

    assert result.returncode == 0, result.stdout


def test_meta_validate_reports_invalid_document(docs_repo):
    meta = docs_repo.read_meta("docs/strict/1001.md")
    meta["unknownField"] = "x"
    docs_repo.write_meta("docs/strict/1001.md", meta)

    result = docs_repo.cli("meta", "validate")

    assert result.returncode != 0
    assert "docs/strict/1001.md: FAILED" in result.stdout


def test_people_add_in_new_repository(tmp_path):
    result = run(
        [
            sys.executable,
            "-m",
            "versioned_md",
            "create",
            "--name",
            "docs",
            "--description",
            "d",
            "--author",
            "Acme",
            "--outdir",
            str(tmp_path),
        ],
        tmp_path,
        git_env("alice"),
    )
    assert result.returncode == 0, result.stderr

    result = run(
        [
            sys.executable,
            "-m",
            "versioned_md",
            "people",
            "add",
            "--name",
            "Alice Andersson",
            "--handle",
            "alice",
            "--initials",
            "AA",
        ],
        tmp_path / "docs",
    )

    assert result.returncode == 0, result.stderr


def test_doc_create_draft_is_valid(docs_repo):
    result = docs_repo.cli("doc", "create", "--title", "Hello World", "--category", "draft", "--description", "x")
    assert result.returncode == 0, result.stderr

    result = docs_repo.cli("meta", "validate", "--path", "docs/drafts/hello-world.md")
    assert result.returncode == 0, result.stdout


def test_doc_promote_draft_to_strict(docs_repo):
    docs_repo.cli("doc", "create", "--title", "Hello World", "--category", "draft", "--description", "x")
    document_id = docs_repo.read_meta("docs/drafts/hello-world.md")["documentId"]

    result = docs_repo.cli("doc", "promote", "--path", "docs/drafts/hello-world.md", "--category", "strict")

    assert result.returncode == 0, result.stderr
    strict_path = f"docs/strict/{document_id}.md"
    assert docs_repo.read_meta(strict_path)["category"] == "strict"
    assert not (docs_repo.path / "docs/drafts/hello-world.md").exists()
    assert not (docs_repo.path / "docs/drafts/hello-world.meta.json").exists()
    result = docs_repo.cli("meta", "validate", "--path", strict_path)
    assert result.returncode == 0, result.stdout


def test_doc_retire_is_valid(docs_repo):
    docs_repo.cli("doc", "create", "--title", "Hello World", "--category", "draft", "--description", "x")

    result = docs_repo.cli("doc", "retire", "--path", "docs/drafts/hello-world.md", "--reason", "Obsolete")
    assert result.returncode == 0, result.stderr

    result = docs_repo.cli("meta", "validate", "--path", "docs/retired/retired-hello-world.md")
    assert result.returncode == 0, result.stdout
    assert docs_repo.read_meta("docs/retired/retired-hello-world.md")["status"] == "retired"
    assert not (docs_repo.path / "docs/drafts/hello-world.meta.json").exists()


def test_doc_promote_refuses_existing_target_without_touching_it(docs_repo):
    docs_repo.cli("doc", "create", "--title", "Hello World", "--category", "draft", "--description", "x")
    document_id = docs_repo.read_meta("docs/drafts/hello-world.md")["documentId"]
    docs_repo.write(f"docs/strict/{document_id}.md", "# In the way\n")

    result = docs_repo.cli("doc", "promote", "--path", "docs/drafts/hello-world.md", "--category", "strict")

    assert result.returncode != 0
    assert not (docs_repo.path / f"docs/strict/{document_id}.meta.json").exists()
    assert (docs_repo.path / "docs/drafts/hello-world.meta.json").exists()


def test_doc_import_with_git_history_is_valid(docs_repo, tmp_path):
    source = make_source_repo(tmp_path)

    result = docs_repo.cli("doc", "import", "--source", str(source), "--category", "reference")
    assert result.returncode == 0, result.stderr

    result = docs_repo.cli("meta", "validate", "--path", "docs/reference/guide.md")
    assert result.returncode == 0, result.stdout


def test_doc_import_keeps_each_commit_author(docs_repo, tmp_path):
    source = make_source_repo(tmp_path)

    docs_repo.cli("doc", "import", "--source", str(source), "--category", "reference")

    history = docs_repo.read_meta("docs/reference/guide.md")["version_history"]
    assert [(entry["version"], entry["updated_by"]) for entry in history] == [
        ("1", "Alice Andersson"),
        ("2", "Bob Berg"),
    ]
    assert {entry["action"] for entry in history} == {"imported"}


def test_doc_import_top_level_fields_describe_latest_version(docs_repo, tmp_path):
    source = make_source_repo(tmp_path)

    docs_repo.cli("doc", "import", "--source", str(source), "--category", "reference")

    meta = docs_repo.read_meta("docs/reference/guide.md")
    assert meta["version"] == "2"
    assert meta["updatedBy"] == "Bob Berg"
    assert meta["originalAuthor"] == "Alice Andersson"
    assert meta["originalDate"] == meta["version_history"][0]["last_updated"]


def test_doc_import_records_source_repository(docs_repo, tmp_path):
    source = make_source_repo(tmp_path)
    run(["git", "remote", "add", "origin", "git@github.com:acme/digit.git"], source.parent)

    docs_repo.cli("doc", "import", "--source", str(source), "--category", "reference")

    entry = docs_repo.read_meta("docs/reference/guide.md")["version_history"][0]
    assert entry["source_repo"] == f"https://github.com/acme/digit#{entry['commit_hash']}"
    assert entry["message"] == "Write guide"


def test_doc_import_short_flag_for_document_id(docs_repo, tmp_path):
    source = make_source_repo(tmp_path)

    result = docs_repo.cli("doc", "import", "-s", str(source), "-c", "strict", "-i", "1500")

    assert result.returncode == 0, result.stderr
    assert docs_repo.read_meta("docs/strict/1500.md")["documentId"] == "1500"


def test_doc_import_directory(docs_repo, tmp_path):
    source = make_source_repo(tmp_path)
    (source.parent / "diagram.png").write_bytes(b"\x89PNG")

    result = docs_repo.cli("doc", "import", "--source", str(source.parent), "--category", "reference", "-S", "ext")

    assert result.returncode == 0, result.stderr
    assert (docs_repo.path / "docs/reference/ext/diagram.png").exists()
    assert not (docs_repo.path / "docs/reference/ext/.git").exists()
    meta = docs_repo.read_meta("docs/reference/ext/guide.md")
    assert [entry["updated_by"] for entry in meta["version_history"]] == ["Alice Andersson", "Bob Berg"]
    result = docs_repo.cli("meta", "validate", "--path", "docs/reference/ext/guide.md")
    assert result.returncode == 0, result.stdout
