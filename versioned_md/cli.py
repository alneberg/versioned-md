#!/usr/bin/env python3
"""CLI entry point for versioned-md."""

import logging
import os
import sys
from pathlib import Path

import typer

from versioned_md.create import CreateApplication
from versioned_md.doc import CAT_DIR_MAP, DocCreate, DocImport, DocPromote, DocRetire
from versioned_md.doc import log as doc_log
from versioned_md.people import PEOPLE_FILE, add_person, deactivate_person, import_people, validate_people_path
from versioned_md.sync import SyncApplication
from versioned_md.templates.lib.metadata import validate_meta_json

app = typer.Typer(
    name="versioned-md",
    help="Automated metadata management for markdown documentation repositories.",
    add_completion=False,
)

doc_app = typer.Typer()
people_app = typer.Typer()
meta_app = typer.Typer()

app.add_typer(doc_app, name="doc", help="Manage documents locally.")
app.add_typer(people_app, name="people", help="Manage team members in people.json.")
app.add_typer(meta_app, name="meta", help="Manage meta.json companion files.")


@doc_app.command("create")
def doc_create(
    title: str = typer.Option("", "--title", "-t", help="Document title."),
    description: str = typer.Option("", "--description", "-d", help="Document description."),
    category: str = typer.Option("", "--category", "-c", help="Document category (draft, strict, or reference)."),
    directory: str = typer.Option(".", "--dir", help="Repository directory (default: current)."),
):
    """Create a new document with top-level metadata in .meta.json."""
    repo_dir = Path(directory)
    if not repo_dir.exists():
        typer.echo(f"Error: Directory '{directory}' not found.", err=True)
        sys.exit(1)
    has_args = bool(title or category)
    is_tty = os.isatty(sys.stdin.fileno()) and os.isatty(sys.stdout.fileno())
    interactive = not has_args and is_tty
    doc_create = DocCreate(title=title, category=category, description=description, interactive=interactive)
    result = doc_create.run(repo_dir)
    sys.exit(result or 0)


@doc_app.command("promote")
def doc_promote(
    path: str = typer.Option("", "--path", "-p", help="Document path to promote (e.g. docs/drafts/my-doc.md)."),
    category: str = typer.Option("", "--category", "-c", help="Target category (default: strict)."),
    force: bool = typer.Option(False, "--force", "-f", help="Overwrite target if it exists."),
    directory: str = typer.Option(".", "--dir", help="Repository directory (default: current)."),
):
    """Promote a document from draft to strict."""
    repo_dir = Path(directory)
    if not repo_dir.exists():
        typer.echo(f"Error: Directory '{directory}' not found.", err=True)
        sys.exit(1)
    has_args = bool(path or category)
    is_tty = os.isatty(sys.stdin.fileno()) and os.isatty(sys.stdout.fileno())
    interactive = not has_args and is_tty
    result = DocPromote(path=path, category=category, interactive=interactive).run(repo_dir)
    sys.exit(result or 0)


@doc_app.command("retire")
def doc_retire(
    path: str = typer.Option("", "--path", "-p", help="Document path to retire (e.g. docs/strict/1001.md)."),
    reason: str = typer.Option("", "--reason", "-r", help="Reason for retirement."),
    directory: str = typer.Option(".", "--dir", help="Repository directory (default: current)."),
):
    """Retire a document."""
    repo_dir = Path(directory)
    if not repo_dir.exists():
        typer.echo(f"Error: Directory '{directory}' not found.", err=True)
        sys.exit(1)
    has_args = bool(path or reason)
    is_tty = os.isatty(sys.stdin.fileno()) and os.isatty(sys.stdout.fileno())
    interactive = not has_args and is_tty
    result = DocRetire(path=path, reason=reason, interactive=interactive).run(repo_dir)
    sys.exit(result or 0)


@doc_app.command("import")
def doc_import(
    source: str = typer.Option(..., "--source", "-s", help="Source markdown file or directory to import."),
    category: str = typer.Option("", "--category", "-c", help="Target category (strict, draft, or reference)."),
    document_id: str = typer.Option(
        "", "--document-id", "-i", help="4-digit document ID for strict documents (ignored for directories)."
    ),
    directory: str = typer.Option(".", "--dir", "-d", help="Repository directory (default: current)."),
    subdirectory: str = typer.Option(
        "",
        "--subdirectory",
        "--subdir",
        "-S",
        help="Subdirectory within the category for the imported content (e.g. 'analysis' for docs/reference/analysis).",
    ),
    dry_run: bool = typer.Option(False, "--dry-run", help="Preview the import without writing files."),
    force: bool = typer.Option(False, "--force", "-f", help="Overwrite existing document at destination."),
    skip_existing: bool = typer.Option(False, "--skip-existing", "-k", help="Skip if destination already exists."),
    skip_history: bool = typer.Option(
        False, "--skip-history", help="Don't copy version_history from source .meta.json."
    ),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Enable verbose output."),
):
    """Import an existing markdown file into the versioned-md structure.

    Enriches metadata from git history, writes top-level fields to .meta.json.
    The .meta.json file is the single source of truth for all document metadata.

    If a source .meta.json file exists alongside the source markdown, its
    version_history is automatically merged into the destination's history.
    Use --skip-history to disable this behavior.
    """
    logging.basicConfig(level="DEBUG" if verbose else "INFO", format="%(levelname)s: %(message)s")

    repo_dir = Path(directory)
    if not repo_dir.exists():
        typer.echo(f"Error: Directory '{directory}' not found.", err=True)
        sys.exit(1)
    is_tty = os.isatty(sys.stdin.fileno()) and os.isatty(sys.stdout.fileno())
    try:
        result = DocImport(
            source=source,
            category=category,
            document_id=document_id,
            subdirectory=subdirectory,
            interactive=is_tty,
            dry_run=dry_run,
            force=force,
            skip_existing=skip_existing,
            skip_history=skip_history,
        ).run(repo_dir)
    except ValueError as exc:
        doc_log.error(f"Validation error: {exc}")
        sys.exit(1)
    sys.exit(result or 0)


@app.command()
def doc(
    directory: str = typer.Option(".", "--dir", "-d", help="Repository directory (default: current)."),
    invisible: bool = typer.Option(False, "--info", help="Show document summary info."),
):
    """Manage documents locally.

    Use subcommands to create, promote (drafts->strict), or retire documents.
    Operations are applied to the working tree. Push and open a PR to have
    the CI verify and commit the changes.
    """
    repo_dir = Path(directory)
    if not repo_dir.exists():
        typer.echo(f"Error: Directory '{directory}' not found.", err=True)
        sys.exit(1)

    if invisible:
        from versioned_md.templates.lib.metadata import load_meta

        categories = ("strict", "draft", "reference")
        doc_lists: dict[str, list[dict]] = {cat: [] for cat in categories}
        for cat in categories:
            cat_dir = repo_dir / CAT_DIR_MAP[cat]
            if not cat_dir.exists():
                continue
            for md_file in cat_dir.rglob("*.md"):
                try:
                    meta = load_meta(md_file)
                    doc_lists[cat].append(meta)
                except Exception:
                    continue

        for cat in categories:
            docs = doc_lists[cat]
            if docs:
                typer.echo(f"\n  {cat.upper()} ({len(docs)} documents)")
                for meta in docs:
                    title = meta.get("title", "?")
                    did = meta.get("documentId", "")
                    version = meta.get("version", "?")
                    status = meta.get("status", "active")
                    status_str = " [retired]" if status == "retired" else ""
                    typer.echo(f"    {title:<40} @{did or '---':<7} v{version}{status_str}")

        return

    typer.echo("Use 'versioned-md doc <subcommand>' instead. Subcommands: create, promote, retire, import.")


@app.command("create")
def create(
    name: str = typer.Option(None, "--name", "-n", help="Repository name (e.g. my-docs)."),
    description: str = typer.Option(None, "--description", "-d", help="Short description of the documentation repo."),
    author: str = typer.Option(None, "--author", "-a", help="Author or organisation name, used in the LICENSE file."),
    org: str = typer.Option(None, "--org", "-o", help="Organisation name (defaults to --author if not specified)."),
    framework: str = typer.Option(
        None, "--framework", help="Static documentation framework to scaffold (starlight). Default: none."
    ),
    outdir: str = typer.Option(
        None, "--outdir", "-O", help="Directory to create the repo in. Defaults to current dir."
    ),
    config: str | None = typer.Option(None, "--config", "-c", help="Path to a .yml config file with all settings."),
    force: bool = typer.Option(False, "--force", "-f", help="Overwrite existing directory if it exists."),
    no_git: bool = typer.Option(
        False,
        "--no-git",
        help="Do not initialise a git repository.",
    ),
):
    """Create a new documentation repository from the versioned-md template.

    Run without arguments for an interactive prompt, or supply flags for non-interactive use.
    """
    # If no args provided and not in TTY, error out
    if not any([name, description, author, org, config, framework]):
        if not sys.stdout.isatty():
            typer.echo(
                "Error: No arguments provided and not running interactively. Provide at least --name.",
                err=True,
            )
            raise typer.Exit(1)

    create_app = CreateApplication(
        name=name or "",
        description=description or "",
        author=author or "",
        org=org or "",
        outdir=outdir or ".",
        config_file=config,
        force=force,
        no_git=no_git,
        framework=framework or "",
    )
    # Pass is_interactive based on whether any args were given
    has_args = any([name, description, author, org, config, framework])
    result = create_app.run(is_interactive=not has_args)
    sys.exit(result or 0)


@app.command("sync")
def sync(
    directory: str = typer.Option(".", "--dir", "-d", help="Directory to sync (default: current)."),
    force_pr: bool = typer.Option(False, "--force-pr", "-f", help="Create a PR even if no changes."),
    push: bool = typer.Option(True, "--push/--no-push", help="Push the TEMPLATE branch to remote."),
    create_pr: bool = typer.Option(True, "--pr/--no-pr", help="Create a pull request from TEMPLATE -> main."),
):
    """Sync TEMPLATE branch with the latest versioned-md template.

    Creates a pull request from TEMPLATE -> main so you can review and merge
    template updates. This is the recommended way to update your CI scripts
    and helpers to the latest version.
    """
    sync_app = SyncApplication(
        repo_dir=Path(directory),
        force_pr=force_pr,
        push=push,
        create_pr=create_pr,
    )
    sync_app.run()


@people_app.command("add")
def people_add(
    directory: str = typer.Option(".", "--dir", "-d", help="Repository directory (default: current)."),
    name: str = typer.Option(None, "--name", "-n", help="Person name."),
    handle: str = typer.Option(None, "--handle", "-h", help="Person handle (e.g. github username)."),
    initials: str = typer.Option(None, "--initials", "-i", help="Person initials (e.g. JD)"),
    aliases: list[str] = typer.Option(  # noqa: C901
        None,
        "--alias",
        "-a",
        help="Extra aliases. Repeatable or comma-separated.",
    ),
):
    """Add a person to the repository's people.json."""
    # No validate_people_path here: adding the first person creates people.json
    people_path = Path(directory) / PEOPLE_FILE
    has_args = bool(name or handle or initials)
    is_tty = os.isatty(sys.stdin.fileno()) and os.isatty(sys.stdout.fileno())
    interactive = not has_args and is_tty
    if interactive:
        name = typer.prompt("Name")
        handle = typer.prompt("Handle (e.g. github username)")
        initials = typer.prompt("Initials (e.g. JD)")
    alias_list: list[str] = []
    if aliases:
        for a in aliases:
            alias_list.extend(part.strip() for part in a.split(",") if part.strip())
    result = add_person(people_path, name or "", handle or "", initials or "", alias_list if alias_list else None)
    sys.exit(result or 0)


@people_app.command("deactivate")
def people_deactivate(
    directory: str = typer.Option(".", "--dir", "-d", help="Repository directory (default: current)."),
    handle: str = typer.Option(None, "--handle", "-h", help="Person handle (e.g. github username)."),
):
    """Deactivate a person in the repository's people.json."""
    repo_dir = Path(directory)
    people_path = validate_people_path(repo_dir)
    if not handle:
        handle = typer.prompt("Person handle")
    result = deactivate_person(people_path, handle)
    sys.exit(result or 0)


@people_app.command("import")
def people_import(
    directory: str = typer.Option(".", "--dir", "-d", help="Repository directory for scanning (default: current)."),
    output_dir: str = typer.Option(".", "--output-dir", "-o", help="Output dir for people.json (default: cwd)."),
    token: str = typer.Option("", "--token", help="GitHub personal-access token (or set GITHUB_TOKEN)."),
    from_git: bool = typer.Option(True, "--from-git/--no-git", help="Include authors from git log."),
    pr_limit: int = typer.Option(50, "--pr-limit", "-l", help="Max number of PRs to scan for reviewers."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Preview the import without writing files."),
    skip_existing: bool = typer.Option(False, "--skip-existing", "-k", help="Skip people already in people.json."),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Enable verbose output."),
):
    """Import people from GitHub API and/or local git log.

    Scans git log authors and GitHub contributors/reviewers.
    Detects the owner/repo from the remote URL automatically.
    Not a GitHub repo — falls back to git log only.
    """
    logging.basicConfig(level="DEBUG" if verbose else "INFO", format="%(levelname)s: %(message)s")
    repo_dir = Path(directory)
    if not repo_dir.exists():
        typer.echo(f"Error: Directory '{directory}' not found.", err=True)
        sys.exit(1)
    out_dir = Path(output_dir)
    try:
        out_dir.mkdir(exist_ok=True)
    except OSError as exc:
        typer.echo(f"Error: Cannot create output directory: {exc}", err=True)
        sys.exit(1)
    try:
        result = import_people(
            repo_dir=repo_dir,
            token=token or "",
            dry_run=dry_run,
            skip_existing=skip_existing,
            pr_limit=pr_limit,
            from_git=from_git,
            verbose=verbose,
            output_dir=out_dir,
        )
    except ValueError as exc:
        doc_log.error(f"Validation error: {exc}")
        sys.exit(1)
    sys.exit(result or 0)


@meta_app.command("validate")
def meta_validate(
    directory: str = typer.Option(".", "--dir", "-d", help="Repository directory (default: current)."),
    path: str = typer.Option(None, "--path", "-p", help="Specific meta.json to validate."),
):
    """Validate meta.json files against the schema."""
    repo_dir = Path(directory)
    if not repo_dir.exists():
        typer.echo(f"Error: Directory '{directory}' not found.", err=True)
        sys.exit(1)

    files_to_check: list[Path] = []
    if path:
        fp = Path(path)
        if fp.exists():
            files_to_check.append(fp)
        else:
            typer.echo(f"Error: File '{path}' not found.", err=True)
            sys.exit(1)
    else:
        # Only documents have a .meta.json: skip README.md, template/ and other markdown
        for category_dir in ("strict", "drafts", "reference", "retired"):
            files_to_check.extend(sorted((repo_dir / "docs" / category_dir).rglob("*.md")))

    all_ok = True
    for check_path in files_to_check:
        # If -p specified a meta.json, use it directly; otherwise look for companion
        if str(check_path).endswith(".meta.json"):
            meta_path = check_path
        elif check_path.suffix in (".md", ".txt", ".rst"):
            meta_path = check_path.with_suffix(".meta.json")
        else:
            meta_path = check_path.with_suffix(".meta.json")
        if not meta_path.exists():
            path_is_meta = str(check_path).endswith(".meta.json")
            if path_is_meta:
                print(f"  {check_path}: no such file")
            else:
                print(f"  {check_path}: no companion meta.json found")
            all_ok = False
            continue

        is_valid, errors = validate_meta_json(meta_path)
        if is_valid:
            print(f"  {check_path}: OK")
        else:
            print(f"  {check_path}: FAILED")
            for e in errors:
                print(f"    - {e}")
            all_ok = False

    if not all_ok:
        sys.exit(1)

    print("Meta validation passed.")
    sys.exit(0)


if __name__ == "__main__":
    app()
