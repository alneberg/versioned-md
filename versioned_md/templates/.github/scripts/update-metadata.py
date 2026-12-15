#!/usr/bin/env python3
"""Update document metadata after a merge commit.

Steps for each changed ``*.md`` file:
1. Load the companion .meta.json (the single source of truth).
2. Determine current state (new promotion, routine update, etc.).
3. Fetch approved reviewers from the GitHub API (using the PR number
   embedded in the merge commit message).
4. Bump version (or initialise it on promotion).
5. Write updated .meta.json (frontmatter is removed — .meta.json is the only metadata storage).
6. Commit and push back to ``main``.

Requires: ``GITHUB_TOKEN`` in env, ``--repo`` as ``owner/name``.
"""

import argparse
import json
import os
import sys
from pathlib import Path

# Allow importing from parent directory (scripts/ → lib/)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from lib.metadata import (
    bump_version,
    category_dir,
    generate_document_id,
    read_commit_author,
    get_commit_date,
    get_latest_commit_message,
    get_latest_commit_sha,
    load_meta,
    save_meta,
)
from lib.reviewers import fetch_pull, fetch_reviewers


def changed_md_files(base_ref: str, head_ref: str) -> list[str]:
    """Return changed documents between two refs.

    Only ``*.md`` files inside a category directory under ``docs/`` count as
    documents. Files that no longer exist (deleted, or moved by promote or
    retire) are left out, so no ``.meta.json`` is written for them.
    """
    import subprocess

    cmd = [
        "git",
        "diff-tree",
        "--root",
        "--no-commit-id",
        "--name-only",
        "-r",
        base_ref,
        head_ref,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        return []
    lines = result.stdout.strip().splitlines()
    return [l for l in lines if l.endswith(".md") and category_dir(l) is not None and Path(l).exists()]


def validate_strict_filename(md_path: Path) -> bool:
    """Return True if the filename matches its documentId for strict docs."""
    path = Path(md_path)
    if category_dir(path) != "strict":
        return True
    meta_path = path.with_suffix(".meta.json")
    if not meta_path.exists():
        return True  # no meta.json yet will be created by CI
    try:
        meta = load_meta(path)
    except (json.JSONDecodeError, FileNotFoundError):
        return True
    doc_id = meta.get("documentId")
    if not doc_id:
        return True  # no documentId yet will be assigned by CI
    if path.stem == doc_id:
        return True
    print(f"  VALIDATION ERROR: strict filename '{path}' must be '{doc_id}.md'")
    return False


def validate_strict_filenames(all_md_files: list[str]) -> bool:
    """Validate that all strict docs have filenames matching their documentId."""
    ok = True
    for f in all_md_files:
        path = Path(f)
        if category_dir(path) != "strict":
            continue
        if not validate_strict_filename(path):
            ok = False
    return ok


def update_single_file(
    md_path: str, pr_number: int | None, reviewers: list[str], author: str, message: str, repo_url: str
) -> None:
    """Update .meta.json for a single document file.

    Args:
        md_path: Relative path to the .md file (from repo root).
        pr_number: PR number, or None (for non-PR merges).
        reviewers: List of approved reviewer logins.
        author: Handle of the person who made the change.
        message: PR title, or the merge commit's subject without a PR.
        repo_url: Web URL of this repository, for the entry's source_repo.
    """
    path = Path(md_path)
    meta_path = path.with_suffix(".meta.json")

    # Load current metadata from .meta.json
    if meta_path.exists():
        try:
            meta_json = load_meta(path)
        except (json.JSONDecodeError, ValueError):
            print(f"  SKIP {md_path}: invalid .meta.json")
            return
    else:
        meta_json = {"version_history": []}

    version_history = meta_json.get("version_history", []) or []

    # Auto-assign documentId for strict/draft if missing
    category = meta_json.get("category", "")
    existing_doc_id = meta_json.get("documentId", "")
    is_strict_or_draft = category in ("strict", "draft")

    if is_strict_or_draft and not existing_doc_id:
        new_id = generate_document_id()
        meta_json["documentId"] = new_id

    # Check if it's a promotion (old file in drafts → new file in strict)
    is_promotion = meta_json.get("category") == "strict" and not version_history

    # An imported document has never been through CI. If it brings its own history, merging
    # the import is not a new version. Without history it becomes version 1 as usual.
    is_import = bool(meta_json.get("imported")) and not meta_json.get("commitHash") and bool(version_history)

    if is_promotion:
        print(f"  PROMOTE {md_path}")
    elif is_import:
        print(f"  IMPORT {md_path} (keeps the imported version and author)")
    elif is_strict_or_draft and not existing_doc_id:
        print(f"  NEW-DRAFT {md_path} (auto-assigned documentId)")
    else:
        print(f"  UPDATE {md_path}")

    # Derive fields from git
    commit_sha = get_latest_commit_sha()
    commit_date = get_commit_date()

    # The reviewers are the ones who approved this change, not those of earlier versions
    reviewer_list = reviewers

    meta_json["version_history"] = version_history

    if not is_import:
        # Bump version
        new_version = bump_version(meta_json)
        meta_json["version"] = new_version
        meta_json["lastUpdated"] = commit_date
        meta_json["updatedBy"] = author

        if new_version == "1":
            action = "created"
        elif is_promotion:
            action = "promoted"
        else:
            action = "updated"

        # Build version_history entry, with the same fields as imported entries
        entry = {
            "version": new_version,
            "updated_by": author,
            "last_updated": commit_date,
            "reviewer": reviewer_list,
            "commit_hash": commit_sha,
            "pr_number": pr_number,
            "source_repo": f"{repo_url}#{commit_sha}",
            "action": action,
            "message": message,
        }

        # Only append if not already present
        existing_versions = {h.get("version") for h in version_history if h.get("version")}
        if new_version not in existing_versions:
            version_history.append(entry)
        else:
            print(f"    Skipping history append — version {new_version} already present")

    # Update .meta.json with auto-derived fields
    meta_json["reviewer"] = reviewer_list
    meta_json["commitHash"] = commit_sha
    if pr_number:
        meta_json["prNumber"] = str(pr_number)

    save_meta(path, meta_json)

    print(f"    version → {meta_json['version']}")
    print(f"    updatedBy → {meta_json['updatedBy']}")
    print(f"    lastUpdated → {meta_json['lastUpdated']}")
    print(f"    documentId → {meta_json.get('documentId', 'N/A')}")
    print(f"    commitHash → {commit_sha}")
    if reviewer_list:
        print(f"    reviewer → {', '.join(reviewer_list)}")


def validate_all_document_ids(all_md_files: list[str]) -> bool:
    """Validate that all strict & draft documents have unique documentIds."""
    ids: dict[str, str] = {}
    ok = True
    for f in all_md_files:
        path = Path(f)
        if category_dir(path) not in ("strict", "drafts"):
            continue
        meta_path = path.with_suffix(".meta.json")
        if not meta_path.exists():
            continue
        try:
            meta = load_meta(path)
        except (json.JSONDecodeError, FileNotFoundError):
            continue
        doc_id = meta.get("documentId")
        if not doc_id:
            # Will be assigned by CI (e.g., first merge after creation)
            continue
        if doc_id in ids:
            print(f"  VALIDATION ERROR: duplicate documentId '{doc_id}' in {path} and {ids[doc_id]}")
            ok = False
        else:
            ids[doc_id] = str(path)
    return ok


def main() -> int:
    parser = argparse.ArgumentParser(description="Update document metadata after merge")
    parser.add_argument("--repo", required=True, help="Repository in owner/name format")
    args = parser.parse_args()

    repo = args.repo
    token = os.environ.get("GITHUB_TOKEN", "")
    pr_number = None

    # Step 1: Extract PR number from merge commit message
    commit_msg = get_latest_commit_message()
    from lib.metadata import extract_pr_number_from_commit as epn

    pr_number = epn(commit_msg)

    if pr_number is not None:
        reviewers = fetch_reviewers(pr_number, repo, token)
        print(f"Fetched {len(reviewers)} reviewers for PR #{pr_number}: {reviewers}")

        # The merge commit is authored by whoever pressed merge, so ask GitHub who opened the PR
        pull = fetch_pull(pr_number, repo, token)
        author = (pull.get("user") or {}).get("login", "")
        message = pull.get("title", "")
        if not author:
            print(f"ERROR: could not fetch the author of PR #{pr_number}", file=sys.stderr)
            return 1
        print(f"PR #{pr_number} was opened by {author}")

        # Warn about approved reviewers missing from people.json. The PR is already
        # merged, so record them anyway; adding them to people.json later is enough.
        import subprocess

        people_result = subprocess.run(
            ["git", "show", "HEAD:people.json"],
            capture_output=True,
            text=True,
            check=False,
        )
        if people_result.returncode == 0:
            people_data = json.loads(people_result.stdout)
            people_handles = {p.get("handle", "") for p in people_data.get("people", [])}

            for reviewer in reviewers:
                if reviewer not in people_handles:
                    print(
                        f"::warning::Approved reviewer '{reviewer}' is not listed in people.json. "
                        f"Add them with 'versioned-md people add'."
                    )
        else:
            print("WARNING: people.json not found. Skipping reviewer validation.", file=sys.stderr)
    else:
        reviewers = []
        author = read_commit_author()
        message = commit_msg.splitlines()[0] if commit_msg else ""
        print(f"No PR number found in commit message: '{commit_msg}'")

    # Step 2: Determine base ref (parent of merge commit)
    import subprocess

    parent_result = subprocess.run(
        ["git", "log", "--format=%P", "-1"],
        capture_output=True,
        text=True,
        check=False,
    )
    parents = parent_result.stdout.strip().split()
    base_ref = parents[0] if len(parents) > 1 else ""
    current_sha = get_latest_commit_sha()

    if not base_ref:
        print("No parent commit found (likely the initial commit). Skipping update.")
        return 0

    # Step 3: Get list of changed .md files in this merge commit
    md_files = changed_md_files(base_ref, current_sha)

    if not md_files:
        print("No .md files changed in this commit. Skipping update.")
        return 0

    print(f"Found {len(md_files)} changed .md file(s): {md_files}")

    # Step 4: Update each file
    repo_url = f"{os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/{repo}"
    for md_file in md_files:
        update_single_file(md_file, pr_number, reviewers, author, message, repo_url)

    # Step 5: Validate documentId uniqueness across all strict docs
    all_md_files = (
        subprocess.run(
            ["git", "ls-tree", "-r", "--name-only", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        )
        .stdout.strip()
        .splitlines()
    )
    if not validate_all_document_ids(all_md_files):
        print("\nValidation failed — duplicate documentIds found.")
        return 1

    # Step 5b: Validate strict filenames match documentId exactly
    if not validate_strict_filenames(all_md_files):
        print("\nValidation failed — some strict docs have incorrect filenames.")
        print("  Rule: strict docs must be named <documentId>.md (e.g., '1001.md').")
        return 1

    # Step 6: Commit and push
    from lib.metadata import git_add_commit_push as gacp

    print("\nCommitting updates...")
    gacp(
        message=f"docs: update {len(md_files)} document metadata after PR merge",
    )
    print("Done — metadata updated and pushed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
