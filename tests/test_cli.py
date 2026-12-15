"""Tests of the versioned-md CLI inside a generated docs repository."""

import json
import sys

import pytest

from tests.conftest import git_env, make_source_repo, run
from versioned_md.sync import _github_owner_and_repo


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


def test_doc_create_records_who_ran_it(docs_repo):
    docs_repo.git("config", "user.name", "Carol Carlsson")

    docs_repo.cli("doc", "create", "--title", "Hello World", "--category", "draft", "--description", "x")

    assert docs_repo.read_meta("docs/drafts/hello-world.md")["updatedBy"] == "carol"


def test_doc_create_keeps_the_git_name_of_someone_not_in_people_json(docs_repo):
    docs_repo.git("config", "user.name", "Dave Dahl")

    docs_repo.cli("doc", "create", "--title", "Hello World", "--category", "draft", "--description", "x")

    assert docs_repo.read_meta("docs/drafts/hello-world.md")["updatedBy"] == "Dave Dahl"


def test_doc_promote_records_who_ran_it(docs_repo):
    docs_repo.cli("doc", "create", "--title", "Hello World", "--category", "draft", "--description", "x")
    document_id = docs_repo.read_meta("docs/drafts/hello-world.md")["documentId"]
    docs_repo.git("config", "user.name", "Carol Carlsson")

    docs_repo.cli("doc", "promote", "--path", "docs/drafts/hello-world.md", "--category", "strict")

    assert docs_repo.read_meta(f"docs/strict/{document_id}.md")["updatedBy"] == "carol"


def test_doc_retire_records_who_ran_it(docs_repo):
    docs_repo.cli("doc", "create", "--title", "Hello World", "--category", "draft", "--description", "x")
    docs_repo.git("config", "user.name", "Carol Carlsson")

    docs_repo.cli("doc", "retire", "--path", "docs/drafts/hello-world.md", "--reason", "Obsolete")

    assert docs_repo.read_meta("docs/retired/retired-hello-world.md")["statusChangedBy"] == "carol"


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
        ("1", "alice"),
        ("2", "bob"),
    ]
    assert {entry["action"] for entry in history} == {"imported"}


def test_doc_import_top_level_fields_describe_latest_version(docs_repo, tmp_path):
    source = make_source_repo(tmp_path)

    docs_repo.cli("doc", "import", "--source", str(source), "--category", "reference")

    meta = docs_repo.read_meta("docs/reference/guide.md")
    assert meta["version"] == "2"
    assert meta["updatedBy"] == "bob"
    assert "originalAuthor" not in meta


def test_doc_import_records_who_imported_from_where(docs_repo, tmp_path):
    source = make_source_repo(tmp_path)
    docs_repo.git("config", "user.name", "Carol Carlsson")

    docs_repo.cli("doc", "import", "--source", str(source), "--category", "reference")

    imported = docs_repo.read_meta("docs/reference/guide.md")["imported"]
    assert imported["by"] == "carol"
    assert imported["source"] == str(source.resolve())  # the source repo has no remote
    result = docs_repo.cli("meta", "validate", "--path", "docs/reference/guide.md")
    assert result.returncode == 0, result.stdout


def test_doc_import_keeps_actions_from_source_meta_json(docs_repo, tmp_path):
    source = tmp_path / "notes.md"
    source.write_text("# Notes\n\nSome notes.\n", encoding="utf-8")
    history = [
        {"version": "1", "updated_by": "alice", "last_updated": "2026-01-10", "action": "created"},
        {"version": "2", "updated_by": "bob", "last_updated": "2026-02-20"},
    ]
    source.with_suffix(".meta.json").write_text(json.dumps({"title": "Notes", "version_history": history}))

    docs_repo.cli("doc", "import", "--source", str(source), "--category", "reference")

    meta = docs_repo.read_meta("docs/reference/notes.md")
    assert [entry["action"] for entry in meta["version_history"]] == ["created", "imported"]
    assert meta["updatedBy"] == "bob"
    assert "imported" in meta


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
    (source.parent / ".DS_Store").write_bytes(b"\x00")

    result = docs_repo.cli("doc", "import", "--source", str(source.parent), "--category", "reference", "-S", "ext")

    assert result.returncode == 0, result.stderr
    assert (docs_repo.path / "docs/reference/ext/diagram.png").exists()
    assert not (docs_repo.path / "docs/reference/ext/.git").exists()
    assert not (docs_repo.path / "docs/reference/ext/.DS_Store").exists()
    meta = docs_repo.read_meta("docs/reference/ext/guide.md")
    assert [entry["updated_by"] for entry in meta["version_history"]] == ["alice", "bob"]
    result = docs_repo.cli("meta", "validate", "--path", "docs/reference/ext/guide.md")
    assert result.returncode == 0, result.stdout


def test_doc_import_single_file_into_subdirectory(docs_repo, tmp_path):
    source = make_source_repo(tmp_path)

    result = docs_repo.cli("doc", "import", "-s", str(source), "-c", "reference", "-S", "ngi/servers")

    assert result.returncode == 0, result.stderr
    assert (docs_repo.path / "docs/reference/ngi/servers/guide.md").exists()
    assert (docs_repo.path / "docs/reference/ngi/servers/guide.meta.json").exists()


def test_doc_import_folder_pages_are_named_after_their_folder(docs_repo, tmp_path):
    source = tmp_path / "docs"
    (source / "smrnaseq").mkdir(parents=True)
    (source / "smrnaseq" / "index.md").write_text("# nf-core/smrnaseq\n", encoding="utf-8")
    (source / "index.md").write_text("# Home\n", encoding="utf-8")

    docs_repo.cli("doc", "import", "--source", str(source / "smrnaseq"), "--category", "reference", "-S", "smrnaseq")
    docs_repo.cli("doc", "import", "--source", str(source), "--category", "reference", "-S", "analysis")

    assert docs_repo.read_meta("docs/reference/smrnaseq/index.md")["documentId"] == "smrnaseq"
    assert docs_repo.read_meta("docs/reference/analysis/index.md")["documentId"] == "docs"
    assert docs_repo.read_meta("docs/reference/analysis/smrnaseq/index.md")["documentId"] == "smrnaseq"


def test_doc_import_title_from_first_h1(docs_repo, tmp_path):
    source = tmp_path / "setup_notes.md"
    source.write_text(
        "Intro\n\n```bash\n# not a heading\n```\n\n## Overview\n\n# Zebra barcode printer\n", encoding="utf-8"
    )

    docs_repo.cli("doc", "import", "--source", str(source), "--category", "reference")

    assert docs_repo.read_meta("docs/reference/setup-notes.md")["title"] == "Zebra barcode printer"


def test_doc_import_title_from_first_heading_of_any_level(docs_repo, tmp_path):
    source = tmp_path / "ngi-internal.md"
    source.write_text("## ngi-internal.scilifelab.se\n\n### Access\n", encoding="utf-8")

    docs_repo.cli("doc", "import", "--source", str(source), "--category", "reference")

    assert docs_repo.read_meta("docs/reference/ngi-internal.md")["title"] == "ngi-internal.scilifelab.se"


def test_doc_import_title_from_file_name_without_heading(docs_repo, tmp_path):
    source = tmp_path / "TACA_documentation.md"
    source.write_text("No headings here.\n", encoding="utf-8")

    docs_repo.cli("doc", "import", "--source", str(source), "--category", "reference")

    meta = docs_repo.read_meta("docs/reference/taca-documentation.md")
    assert meta["title"] == "Taca Documentation"


def test_sync_without_push_or_pr_only_commits_locally(docs_repo):
    # Make TEMPLATE differ from the current template, so sync has something to commit
    docs_repo.git("checkout", "TEMPLATE")
    docs_repo.write("README.md", "Outdated template README\n")
    docs_repo.commit_all("Outdated template")
    docs_repo.git("checkout", "main")
    before = docs_repo.git("rev-parse", "TEMPLATE")

    result = docs_repo.cli("sync", "--no-push", "--no-pr")

    assert result.returncode == 0, result.stderr
    assert docs_repo.git("rev-parse", "TEMPLATE") != before
    assert docs_repo.git("ls-remote", "--heads", "origin", "TEMPLATE") == ""
    assert docs_repo.git("branch", "--show-current") == "main"


def test_sync_leaves_untracked_files_out_of_the_template_commit(docs_repo):
    # Make TEMPLATE differ from the current template, so sync has something to commit
    docs_repo.git("checkout", "TEMPLATE")
    docs_repo.write("README.md", "Outdated template README\n")
    docs_repo.commit_all("Outdated template")
    docs_repo.git("checkout", "main")
    # A file that is not part of the template, such as one left by `npm install`
    docs_repo.write("package-lock.json", "{}\n")

    result = docs_repo.cli("sync", "--no-push", "--no-pr")

    assert result.returncode == 0, result.stderr
    template_files = docs_repo.git("ls-tree", "-r", "--name-only", "TEMPLATE").splitlines()
    assert "README.md" in template_files
    assert "package-lock.json" not in template_files
    assert (docs_repo.path / "package-lock.json").exists()


def test_sync_keeps_the_framework_in_the_config(tmp_path):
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
    assert 'framework: "starlight"' in (repo / ".versioned-md.yml").read_text()

    result = run(
        [sys.executable, "-m", "versioned_md", "sync", "--force-pr", "--no-push", "--no-pr"], repo, git_env("alice")
    )

    assert result.returncode == 0, result.stderr
    config = run(["git", "show", "TEMPLATE:.versioned-md.yml"], repo).stdout
    assert 'framework: "starlight"' in config


@pytest.mark.parametrize(
    "remote_url",
    [
        "git@github.com:alneberg/NGI_s_internal_docs_demo2.git",
        "https://github.com/alneberg/NGI_s_internal_docs_demo2.git",
        "https://github.com/alneberg/NGI_s_internal_docs_demo2",
    ],
)
def test_sync_reads_owner_and_repository_from_the_remote(remote_url):
    assert _github_owner_and_repo(remote_url) == ("alneberg", "NGI_s_internal_docs_demo2")


def test_create_into_empty_clone_keeps_the_repository_name(tmp_path):
    clone = tmp_path / "NGI_docs"
    assert run(["git", "init", str(clone)], tmp_path).returncode == 0
    assert run(["git", "remote", "add", "origin", "git@github.com:acme/NGI_docs.git"], clone).returncode == 0

    result = run(
        [
            sys.executable,
            "-m",
            "versioned_md",
            "create",
            "--name",
            "NGI_docs",
            "--description",
            "d",
            "--author",
            "Acme",
            "--org",
            "acme",
            "--framework",
            "starlight",
            "--outdir",
            str(tmp_path),
        ],
        tmp_path,
        git_env("alice"),
    )

    assert result.returncode == 0, result.stderr
    assert run(["git", "branch", "--format=%(refname:short)"], clone).stdout.split() == ["TEMPLATE", "main"]
    assert 'site: "https://acme.github.io/NGI_docs/"' in (clone / "astro.config.mjs").read_text()
    assert json.loads((clone / "package.json").read_text())["name"] == "ngi-docs"


def test_create_refuses_a_non_empty_directory(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "notes.txt").write_text("keep me\n")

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

    assert result.returncode != 0
    assert not (tmp_path / "docs" / "README.md").exists()


def test_doc_import_single_file_copies_its_images(docs_repo, tmp_path):
    source = tmp_path / "printer.md"
    source.write_text(
        '# Printer\n\n![](images/printer/step1.png)\n\n<img src="images/step2.png">\n\n'
        "![logo](https://example.com/logo.png)\n\n![](images/missing.png)\n",
        encoding="utf-8",
    )
    (tmp_path / "images" / "printer").mkdir(parents=True)
    (tmp_path / "images" / "printer" / "step1.png").write_bytes(b"\x89PNG")
    (tmp_path / "images" / "step2.png").write_bytes(b"\x89PNG")

    result = docs_repo.cli("doc", "import", "-s", str(source), "-c", "reference", "-S", "ngi")

    assert result.returncode == 0, result.stderr
    assert (docs_repo.path / "docs/reference/ngi/images/printer/step1.png").exists()
    assert (docs_repo.path / "docs/reference/ngi/images/step2.png").exists()
    assert "Image not found, not copied" in result.stderr


def test_doc_import_matches_authors_by_alias_and_keeps_unknown_names(docs_repo, tmp_path):
    people = json.loads((docs_repo.path / "people.json").read_text())
    people["people"][0]["aliases"] = ["a.andersson"]  # alice, under another git name
    (docs_repo.path / "people.json").write_text(json.dumps(people))
    source = tmp_path / "source"
    source.mkdir()
    run(["git", "init", "-b", "main"], source)
    (source / "notes.md").write_text("# Notes\n", encoding="utf-8")
    run(["git", "add", "notes.md"], source)
    run(["git", "commit", "-m", "Write notes"], source, git_env("a.andersson"))
    (source / "notes.md").write_text("# Notes\n\nMore.\n", encoding="utf-8")
    run(["git", "commit", "-am", "More notes"], source, git_env("dave"))

    docs_repo.cli("doc", "import", "-s", str(source / "notes.md"), "-c", "reference")

    meta = docs_repo.read_meta("docs/reference/notes.md")
    assert [entry["updated_by"] for entry in meta["version_history"]] == ["alice", "dave"]
