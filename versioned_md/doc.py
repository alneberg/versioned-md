"""Manage documents locally within a documentation repository."""

import json
import logging
import os
import re
from datetime import UTC, datetime
from pathlib import Path

from versioned_md.people import _find_match, _load_people

log = logging.getLogger(__name__)

VALID_CATEGORIES = ("strict", "draft", "reference")
CAT_DIR_MAP = {
    "strict": "docs/strict",
    "draft": "docs/drafts",
    "reference": "docs/reference",
}
DOC_BODY_TEMPLATE = """# {title}

{description}

<!-- Add document content below -->

"""


def _get_file_history(repo_dir: Path, filepath: Path) -> tuple[str, str] | None:
    """Return (author, date) from the last commit affecting this file, tracing renames.

    Tries with the current path first, then without the repo_dir prefix.
    Returns None if no git history exists for the file.
    """
    import subprocess

    # Try relative path first, then bare filename
    for rel_path in (str(filepath), filepath.name):
        result = subprocess.run(
            ["git", "-C", str(repo_dir), "log", "--follow", "--format=%an|||%ad", "--date=short", "-1", "--", rel_path],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode == 0 and result.stdout.strip():
            parts = result.stdout.strip().split("|||", 1)
            if len(parts) == 2:
                return parts[0].strip(), parts[1].strip()
    # Last resort: plain git log on the filename only
    result = subprocess.run(
        ["git", "-C", str(repo_dir), "log", "--format=%an|||%ad", "--date=short", "-50", "--", filepath.name],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode == 0:
        lines = [line for line in result.stdout.strip().split("\n") if line]
        if lines:
            parts = lines[0].split("|||", 1)
            if len(parts) == 2:
                return parts[0].strip(), parts[1].strip()
    return None


def _get_git_remote_url(repo_path: Path) -> str:
    """Get the remote URL for a git repository."""
    import subprocess

    try:
        # Try origin first
        result = subprocess.run(
            ["git", "-C", str(repo_path), "remote", "get-url", "origin"], capture_output=True, text=True, check=False
        )
        if result.returncode == 0:
            return result.stdout.strip()

        # If origin doesn't exist, try any remote
        result = subprocess.run(["git", "-C", str(repo_path), "remote"], capture_output=True, text=True, check=False)
        if result.returncode == 0:
            remotes = result.stdout.strip().splitlines()
            if remotes:
                result = subprocess.run(
                    ["git", "-C", str(repo_path), "remote", "get-url", remotes[0]],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if result.returncode == 0:
                    return result.stdout.strip()

    except (subprocess.SubprocessError, OSError) as e:
        log.debug(f"Error getting remote URL for {repo_path}: {e}")

    return ""


def _web_url(remote_url: str) -> str:
    """Turn a git remote URL into a web URL, or '' if it is neither SSH nor HTTPS.

    git@github.com:user/repo.git and https://github.com/user/repo.git both
    become https://github.com/user/repo.
    """
    if remote_url.startswith("git@"):
        match = re.match(r"git@([^:]+):(.+?)(?:\.git)?$", remote_url)
        if match:
            domain, repo_path = match.groups()
            return f"https://{domain}/{repo_path}"
    elif remote_url.startswith("https://"):
        return remote_url.removesuffix(".git")
    return ""


def _find_git_root(path: Path) -> Path | None:
    """Return the root of the git repository containing *path*, or None."""
    for directory in path.resolve().parents:
        if (directory / ".git").exists():
            return directory
    return None


def _git_user_name() -> str:
    """Return the name of the person running the command, from git config."""
    import subprocess

    result = subprocess.run(["git", "config", "user.name"], capture_output=True, text=True, check=False)
    return result.stdout.strip()


def _handle_for(people: list[dict], name: str, email: str = "") -> str:
    """The people.json handle of a person, or *name* if they are not listed.

    Matches handle, name, email and aliases, ignoring case.
    """
    person = _find_match(people, name, None, email)
    if person and person.get("handle"):
        return person["handle"]
    return name


def _current_person(repo_dir: Path) -> str:
    """The people.json handle of the person running the command, or their git name."""
    return _handle_for(_load_people(repo_dir / "people.json")["people"], _git_user_name())


def _import_source(source_file: Path) -> str:
    """Where a document is imported from: 'url#commit' of its git repository, or else its path."""
    import subprocess

    git_root = _find_git_root(source_file)
    if git_root:
        url = _web_url(_get_git_remote_url(git_root))
        result = subprocess.run(
            ["git", "-C", str(git_root), "rev-parse", "HEAD"], capture_output=True, text=True, check=False
        )
        commit = result.stdout.strip()
        if url and commit:
            return f"{url}#{commit}"
    return str(source_file.resolve())


def _get_git_history(file_path: Path, people: list[dict], max_commits: int = 10) -> list[dict]:
    """Extract git commit history from a file, even if it's in a different git repo.

    Returns a list of version_history entries with:
    - version: commit sequence number
    - updated_by: the author's people.json handle, or their git name if not listed
    - last_updated: commit date (YYYY-MM-DD)
    - commit_hash: full commit hash
    - source_repo: URL of the source repository and commit hash in format "url#hash"
    - action: 'imported'
    - message: commit message
    """
    import subprocess

    if not file_path.exists():
        return []

    git_root = _find_git_root(file_path)
    if not git_root:
        return []

    # Web URL of the source repo, used for each entry's source_repo
    source_url = _web_url(_get_git_remote_url(git_root))

    # Get relative path from git root
    rel_path = str(file_path.resolve().relative_to(git_root))

    # Get commit history
    cmd = [
        "git",
        "-C",
        str(git_root),
        "log",
        "--follow",
        f"--max-count={max_commits}",
        "--pretty=format:%H|||%an|||%ae|||%ad|||%s",
        "--date=short",
        "--",
        rel_path,
    ]

    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if result.returncode != 0:
            return []

        history = []
        lines = result.stdout.strip().split("\n") if result.stdout.strip() else []

        for i, line in enumerate(reversed(lines)):  # Reverse to get oldest first
            if not line:
                continue

            parts = line.split("|||", 4)
            if len(parts) < 5:
                continue

            commit_hash, author, email, date, commit_msg = parts
            commit_hash = commit_hash.strip()

            # Create sourceRepo field with URL#hash format
            source_repo = f"{source_url}#{commit_hash}" if source_url else ""

            history.append(
                {
                    "version": str(i + 1),
                    "updated_by": _handle_for(people, author.strip(), email.strip()),
                    "last_updated": date.strip(),
                    "commit_hash": commit_hash,
                    "source_repo": source_repo,
                    "action": "imported",
                    "message": commit_msg.strip(),
                }
            )

        return history

    except (subprocess.SubprocessError, OSError) as e:
        log.debug(f"Error getting git history for {file_path}: {e}")
        return []


def _read_source_meta(source_file: Path) -> dict:
    """Return the source document's .meta.json, or {} if it has none or it can't be read."""
    source_meta_path = source_file.with_suffix(".meta.json")
    if not source_meta_path.exists():
        return {}
    try:
        return json.loads(source_meta_path.read_text(encoding="utf-8")) or {}
    except json.JSONDecodeError:
        log.warning(f"Ignoring invalid {source_meta_path}")
        return {}


def _local_image_paths(body: str) -> list[str]:
    """Relative image paths used in a markdown body: ![alt](path) and <img src="path">."""
    paths = re.findall(r"!\[[^\]]*\]\(\s*<?([^)\s>]+)", body)
    paths += re.findall(r"<img\s[^>]*src=[\"']([^\"']+)", body)
    # Leave out URLs (https:, data:, ...), site-absolute paths and anchors
    return [path for path in paths if not re.match(r"^([a-z][a-z0-9+.-]*:|/|#)", path, re.IGNORECASE)]


def _copy_local_images(body: str, source_file: Path, target_file: Path, docs_dir: Path, *, force: bool) -> None:
    """Copy the images a document uses, keeping their paths relative to the document."""
    import shutil
    from urllib.parse import unquote

    for image in _local_image_paths(body):
        source_image = source_file.parent / unquote(image)
        target_image = (target_file.parent / unquote(image)).resolve()
        if not source_image.is_file():
            log.warning(f"Image not found, not copied: {source_image}")
            continue
        if not target_image.is_relative_to(docs_dir.resolve()):
            log.warning(f"Image would end up outside docs/, not copied: {image}")
            continue
        if target_image.exists() and not force:
            log.info(f"Image already exists, not copied: {target_image}")
            continue
        target_image.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_image, target_image)
        log.info(f"Copied image: {source_image} -> {target_image}")


def _import_title(source_file: Path, body: str) -> str:
    """Title for an imported document.

    The first '#' heading, otherwise the first heading of any level, otherwise
    the file name. Lines inside fenced code blocks (e.g. shell comments) are skipped.
    """
    first_heading = ""
    in_code_block = False
    for line in body.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            in_code_block = not in_code_block
            continue
        if in_code_block:
            continue
        match = re.match(r"^ {0,3}(#{1,6})\s+(.+)$", line)
        if not match:
            continue
        if match.group(1) == "#":
            return match.group(2).strip()
        if not first_heading:
            first_heading = match.group(2).strip()
    if first_heading:
        return first_heading
    return source_file.stem.replace("-", " ").replace("_", " ").title()


def _build_imported_meta(
    source_file: Path,
    target_file: Path,
    title: str,
    category: str,
    document_id: str,
    *,
    people: list[dict],
    skip_history: bool,
    skip_existing: bool,
) -> dict:
    """Build the .meta.json for an imported document.

    The history comes from the source's .meta.json if it has one, otherwise from
    the git log of the source file. Every entry keeps its original author and date;
    authors listed in people.json are written as their handle.
    The top-level version, lastUpdated and updatedBy describe the latest imported
    entry; merging the import does not add a version (see update-metadata.py).
    The 'imported' field records where the document came from, when and by whom.
    """
    importer = _handle_for(people, _git_user_name())
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    meta_json = {
        "title": title,
        "description": "",
        "category": category,
        "documentId": document_id,
        "status": "active",
        "version": "0",
        "lastUpdated": today,
        "updatedBy": importer,
        "reviewer": [],
        "commitHash": "",  # Will be filled by CI
        "prNumber": "",  # Will be filled by CI
        "imported": {"source": _import_source(source_file), "date": today, "by": importer},
        "version_history": [],
    }

    source_meta = _read_source_meta(source_file)
    if source_meta.get("title"):
        meta_json["title"] = source_meta["title"]
    if source_meta.get("description"):
        meta_json["description"] = source_meta["description"]

    if skip_history:
        log.info("  version_history: skipped (--skip-history)")
        return meta_json

    if source_meta.get("version_history"):
        history = _merge_version_history(target_file, source_meta["version_history"], skip_existing=skip_existing)
        for entry in history:
            entry["updated_by"] = _handle_for(people, entry.get("updated_by", ""))
        log.info(f"  version_history: {len(history)} entries imported from .meta.json")
    else:
        history = _get_git_history(source_file, people)
        if history:
            log.info(f"  version_history: {len(history)} entries imported from git history")
        else:
            log.info("  version_history: no source .meta.json or git history found")

    if history:
        last = history[-1]
        meta_json["version_history"] = history
        meta_json["version"] = last["version"]
        meta_json["lastUpdated"] = last["last_updated"]
        meta_json["updatedBy"] = last["updated_by"]
    return meta_json


def _load_counter(repo_dir: Path) -> int:
    """Load next document ID counter."""
    counter_path = repo_dir / ".doc_id_counter.json"
    if counter_path.exists():
        try:
            data = json.loads(counter_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return int(data.get("next_id", 1001))
        except (json.JSONDecodeError, OSError) as e:
            log.debug(f"Error reading counter file {counter_path}: {e}")
    return 1001


def _save_counter(repo_dir: Path, n: int) -> None:
    """Save next document ID counter."""
    counter_path = repo_dir / ".doc_id_counter.json"
    counter_path.write_text(json.dumps({"next_id": n}, indent=2) + "\n", encoding="utf-8")


def _next_id(repo_dir: Path, skip_ids: set[str] | None = None, *, save: bool = True) -> str:
    """Get and increment the next document ID, avoiding collisions."""
    skip_ids = skip_ids or set()
    candidate = _load_counter(repo_dir)
    while f"{candidate:04d}" in skip_ids:
        candidate += 1
    if save:
        _save_counter(repo_dir, candidate + 1)
    while f"{candidate:04d}" in skip_ids:
        candidate += 1
    return f"{candidate:04d}"


def _load_meta(path: Path) -> dict:
    """Load companion .meta.json for a document."""
    meta_path = path.with_suffix(".meta.json")
    if meta_path.exists():
        try:
            return json.loads(meta_path.read_text(encoding="utf-8")) or {}
        except (json.JSONDecodeError, OSError) as e:
            log.debug(f"Error reading meta file {meta_path}: {e}")
            return {}
    return {"version_history": []}


def _merge_version_history(
    dest_path: Path,
    source_history: list[dict],
    *,
    skip_existing: bool = False,
) -> list[dict]:
    """Merge source version_history into the destination's history.

    Skips entries that already exist in the destination (by version key).
    Sets action='imported' on copied entries.
    """
    dest_data = _load_meta(dest_path)
    dest_history = dest_data.get("version_history") or []
    dest_by_version = {h.get("version") for h in dest_history if h.get("version")}

    merged = list(dest_history)

    for entry in source_history:
        if not isinstance(entry, dict):
            continue
        version = entry.get("version")
        if version and skip_existing and version in dest_by_version:
            continue
        if version:
            dest_by_version.add(version)
        entry_with_action = dict(entry)
        entry_with_action["action"] = entry_with_action.get("action") or "imported"
        merged.append(entry_with_action)

    return merged


def _merge_history_from_json(dest_path: Path, source_data: dict, *, skip_existing: bool = False) -> int:
    """Merge version_history from a JSON-parsed source .meta.json.

    Returns the number of entries that were actually imported.
    """
    source_history = source_data.get("version_history") or []
    merged = _merge_version_history(dest_path, source_history, skip_existing=skip_existing)
    return len([e for e in merged if e.get("action") == "imported"])


def _save_meta(path: Path, data: dict) -> None:
    """Save companion .meta.json for a document."""
    meta_path = path.with_suffix(".meta.json")
    meta_path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def _slugify(text: str) -> str:
    """Convert a string to a URL-safe slug."""
    text = text.lower().strip()
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"[\s_]+", "-", text)
    return text


def _visible_files(base_dir: Path) -> list[Path]:
    """Find all files recursively in base_dir, skipping hidden files and directories such as .git and .DS_Store."""
    results = []
    for root, dirs, files in os.walk(base_dir):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for f in files:
            if not f.startswith("."):
                results.append(Path(root) / f)
    return results


def _find_all_md(base_dir: Path) -> list[Path]:
    """Find all .md files recursively in base_dir."""
    results = []
    for root, _, files in os.walk(base_dir):
        for f in files:
            if f.endswith(".md"):
                results.append(Path(root) / f)
    return results


def _collect_existing_ids(repo_dir: Path, category: str) -> dict[str, Path]:
    """Map documentId to path for a given category, using .meta.json."""
    ids: dict[str, Path] = {}
    base = CAT_DIR_MAP.get(category)
    if not base:
        return ids
    base_path = repo_dir / base
    if not base_path.exists():
        return ids
    for md_file in _find_all_md(base_path):
        try:
            meta = _load_meta(md_file)
            did = meta.get("documentId", "")
            if did:
                ids[did] = md_file
        except (json.JSONDecodeError, OSError) as e:
            log.debug(f"Error reading meta file {md_file}: {e}")
            continue
    return ids


def _validate_document_id(doc_id: str) -> None:
    """Validate that a documentId is a 4-digit number."""
    doc_id = str(doc_id)
    if not doc_id.isdigit():
        raise ValueError(f"DocumentId must be numeric: {doc_id}")
    if len(doc_id) != 4:
        raise ValueError(f"DocumentId must be 4 digits, got {len(doc_id)}: {doc_id}")


def _write_md_file(path: Path, title: str, description: str, body: str = "") -> None:
    """Write a plain markdown file (no frontmatter)."""
    if body:
        content = body
    else:
        content = DOC_BODY_TEMPLATE.format(title=title, description=description)
    path.write_text(content, encoding="utf-8")


class DocCreate:
    """Create a new document."""

    def __init__(
        self,
        title: str = "",
        category: str = "",
        description: str = "",
        interactive: bool = False,
    ):
        self.title = title
        self.category = category
        self.description = description
        self.interactive = interactive

    def run(self, repo_dir: Path) -> int:
        if not self.title:
            self.title = self._prompt("Document title")

        if not self.category:
            print("\nWhat kind of document is this?")
            print("  1) draft — work in progress, no governance")
            print("  2) strict — published documentation, requires documentId")
            print("  3) reference — static reference docs, no governance")
            while not self.category:
                choice = input("> ").strip()
                if choice == "1":
                    self.category = "draft"
                elif choice == "2":
                    self.category = "strict"
                elif choice == "3":
                    self.category = "reference"
                else:
                    print("Please enter 1, 2, or 3")

        if self.category not in ("strict", "draft", "reference"):
            log.error(f"Invalid category '{self.category}'. Must be 'draft', 'strict', or 'reference'.")
            return 1

        if not self.description:
            self.description = self._prompt("Description", default="A new documentation document")

        # Build filename based on category
        doc_dir = Path(CAT_DIR_MAP.get(self.category, f"docs/{self.category}"))
        if self.category == "draft":
            # Drafts: use a slugified version of the title
            filename = self._make_slug(self.title) + ".md"
        elif self.category == "reference":
            # Reference: use a slugified version of the title
            filename = self._make_slug(self.title) + ".md"
        else:
            # Strict: ask for the document number
            doc_number = self._prompt("Document number (e.g. 1001)")
            if not doc_number.isdigit():
                log.error("Document number must be numeric.")
                return 1
            if len(doc_number) != 4:
                log.error("Document number must be 4 digits.")
                return 1
            filename = doc_number + ".md"

        target_path = doc_dir / filename

        # Ensure parent directory exists
        target_path.parent.mkdir(parents=True, exist_ok=True)

        # Set documentId: use user-entered number for strict, auto-assign for draft/reference
        if self.category == "strict":
            document_id = doc_number
        elif self.category == "reference":
            # Reference: allow any documentId, skip if not provided
            if self.title:
                document_id = self._make_slug(self.title)
            else:
                document_id = "ref" + datetime.now(UTC).strftime("%Y%m%d%H%M")
        else:
            skip_ids = set()
            for cat in CAT_DIR_MAP:
                skip_ids.update(_collect_existing_ids(repo_dir, cat))
            document_id = _next_id(repo_dir, skip_ids)
            print(f"  Auto-assigned documentId: {document_id}")

        # Collect git info
        author = _current_person(repo_dir)
        today = datetime.now(UTC).strftime("%Y-%m-%d")

        # Build .meta.json
        meta_json = {
            "title": self.title,
            "description": self.description,
            "category": self.category,
            "documentId": document_id,
            "status": "active",
            "version": "0",
            "lastUpdated": today,
            "updatedBy": author,
            "reviewer": [],
            "commitHash": "",
            "prNumber": "",
            "version_history": [],
        }

        # Handle existing file vs new file
        if target_path.exists():
            log.info(f"Overwriting existing file: {target_path}")
        else:
            log.info(f"Creating: {target_path}")

        # Write plain markdown file (no frontmatter)
        _write_md_file(target_path, self.title, self.description)

        # Save .meta.json
        _save_meta(target_path, meta_json)

        log.info(f"Created document: {target_path}")
        log.info(f"  title: {self.title}")
        log.info(f"  category: {self.category}")
        log.info(f"  documentId: {document_id}")
        return 0

    def _prompt(self, message: str, default: str = "") -> str:
        if default:
            prompt_str = f"{message} [{default}]: "
        else:
            prompt_str = f"{message}: "
        value = input(prompt_str).strip()
        return value or default

    def _make_slug(self, text: str) -> str:
        """Convert a title to a slug for use in filenames."""
        return _slugify(text)


class DocPromote:
    """Promote a document from draft to strict."""

    def __init__(self, path: str = "", category: str = "", interactive: bool = False):
        self.path = path
        self.category = category
        self.interactive = interactive

    def run(self, repo_dir: Path) -> int:
        if not self.path:
            self.path = self._prompt("Document path (e.g. docs/drafts/my-doc.md)")

        if not self.category:
            self.category = self._prompt("Category", default="strict")

        src_path = Path(self.path)
        if not src_path.is_absolute():
            src_path = repo_dir / src_path

        if not src_path.exists():
            log.error(f"File not found: {src_path}")
            return 1

        meta = _load_meta(src_path)

        # Validate current category
        current_category = meta.get("category", "")
        if current_category not in ("draft",):
            log.error(
                f"Cannot promote '{src_path}'. Current category is '{current_category}' — only 'draft' can be promoted."
            )
            return 1

        if meta.get("category") == self.category:
            log.error("Document is already in the target category.")
            return 1

        # Determine destination path
        target_dir = repo_dir / CAT_DIR_MAP.get(self.category, f"docs/{self.category}")
        target_dir.mkdir(parents=True, exist_ok=True)

        target_path = target_dir / src_path.name

        # For strict: rename to documentId
        document_id = meta.get("documentId", "")
        if self.category == "strict":
            if not document_id:
                skip_ids = set()
                for cat in CAT_DIR_MAP:
                    skip_ids.update(_collect_existing_ids(repo_dir, cat))
                if src_path.name.replace(".md", "") in skip_ids:
                    skip_ids.discard(src_path.name.replace(".md", ""))
                document_id = _next_id(repo_dir, skip_ids)
                log.info(f"Auto-assigned documentId for promotion: {document_id}")
            target_path = target_dir / f"{document_id}.md"

        # Validate uniqueness
        existing = _collect_existing_ids(repo_dir, self.category)
        if document_id in existing and existing[document_id] != src_path:
            log.error(f"DocumentId '{document_id}' already exists at {existing[document_id]}.")
            return 1

        # Update .meta.json fields
        meta["category"] = self.category
        meta["lastUpdated"] = datetime.now(UTC).strftime("%Y-%m-%d")
        meta["updatedBy"] = _current_person(repo_dir)

        if target_path.exists():
            log.error(f"Target path already exists: {target_path}. Remove or rename '{target_path}' before promoting.")
            return 1

        # Move the .md file, and write its .meta.json at the new location only
        import shutil

        shutil.move(src_path, target_path)
        src_path.with_suffix(".meta.json").unlink(missing_ok=True)
        _save_meta(target_path, meta)
        log.info(f"Promoted: {src_path} -> {target_path}")

        log.info(f"  documentId: {meta.get('documentId')}")
        return 0

    def _prompt(self, message: str, default: str = "") -> str:
        if default:
            prompt_str = f"{message} [{default}]: "
        else:
            prompt_str = f"{message}: "
        value = input(prompt_str).strip()
        return value or default


class DocRetire:
    """Retire a document."""

    def __init__(self, path: str = "", reason: str = "", interactive: bool = False):
        self.path = path
        self.reason = reason
        self.interactive = interactive

    def run(self, repo_dir: Path) -> int:
        if not self.path:
            self.path = self._prompt("Document path (e.g. docs/strict/1001.md)")

        src_path = Path(self.path)
        if not src_path.is_absolute():
            src_path = repo_dir / src_path

        if not src_path.exists():
            log.error(f"File not found: {src_path}")
            return 1

        if not self.reason:
            self.reason = self._prompt("Reason for retirement", default="")

        meta = _load_meta(src_path)

        # Ensure retired directory exists
        retired_dir = repo_dir / "docs" / "retired"
        retired_dir.mkdir(parents=True, exist_ok=True)

        # Move file to retired directory
        retired_name = f"retired-{src_path.name}"
        new_path = retired_dir / retired_name

        if new_path.exists():
            log.error(f"File already exists at {new_path}")
            return 1

        import shutil

        shutil.move(src_path, new_path)
        src_path.with_suffix(".meta.json").unlink(missing_ok=True)
        log.info(f"Retired: {src_path} -> {new_path}")

        # Update .meta.json
        author = _current_person(repo_dir)
        today = datetime.now(UTC).strftime("%Y-%m-%d")
        meta["status"] = "retired"
        meta["statusChangedBy"] = author
        meta["lastUpdated"] = today
        meta["updatedBy"] = author

        if self.reason:
            meta["retiredReason"] = self.reason

        # Save .meta.json at new location
        _save_meta(new_path, meta)

        log.info("  status: retired")
        log.info(f"  reason: {self.reason or '(none provided)'}")
        return 0

    def _prompt(self, message: str, default: str = "") -> str:
        if default:
            prompt_str = f"{message} [{default}]: "
        else:
            prompt_str = f"{message}: "
        value = input(prompt_str).strip()
        return value or default


class DocImport:
    """Import an existing markdown file or directory into the versioned-md structure."""

    def __init__(
        self,
        source: str = "",
        category: str = "",
        document_id: str = "",
        subdirectory: str = "",
        interactive: bool = False,
        dry_run: bool = False,
        force: bool = False,
        skip_existing: bool = False,
        skip_history: bool = False,
    ):
        self.source = source
        self.category = category
        self.document_id = document_id
        self.subdirectory = subdirectory
        self.interactive = interactive
        self.dry_run = dry_run
        self.force = force
        self.skip_existing = skip_existing
        self.skip_history = skip_history

    def _import_directory(self, repo_dir: Path, source_dir: Path) -> int:
        """Import an entire directory with its structure and assets."""
        if not self.category:
            if self.interactive:
                self.category = self._prompt("Category (strict, draft, or reference)", default="reference")
            else:
                log.error("No category provided. Use --category.")
                return 1

        if self.category not in VALID_CATEGORIES:
            log.error(f"Invalid category '{self.category}'. Must be 'strict', 'draft', or 'reference'.")
            return 1

        # Determine target directory
        target_base = repo_dir / CAT_DIR_MAP.get(self.category, f"docs/{self.category}")
        if self.subdirectory:
            target_base = target_base / self.subdirectory

        # Create target directory
        if self.dry_run:
            log.info(f"[DRY RUN] Would create directory: {target_base}")
        else:
            target_base.mkdir(parents=True, exist_ok=True)

        # Find all markdown files in the source directory
        md_files = []
        for source_file in _visible_files(source_dir):
            if source_file.suffix == ".md":
                md_files.append(source_file)

        if not md_files:
            log.error(f"No markdown files found in {source_dir}")
            return 1

        # Process each markdown file
        people = _load_people(repo_dir / "people.json")["people"]
        for source_file in md_files:
            # Calculate relative path from source directory
            rel_path = source_file.relative_to(source_dir)
            target_file = target_base / rel_path

            # Create target directory if it doesn't exist
            if not self.dry_run:
                target_file.parent.mkdir(parents=True, exist_ok=True)

            # Check if target exists
            if target_file.exists():
                if self.skip_existing:
                    log.info(f"Skipping existing file: {target_file}")
                    continue
                if not self.force:
                    log.error(
                        f"Target already exists: {target_file}. Use --force to overwrite or --dry-run to preview."
                    )
                    return 1
                log.warning(f"Overwriting existing file: {target_file}")

            # Read source content
            try:
                body = source_file.read_text(encoding="utf-8")
            except Exception as e:
                log.error(f"Error reading {source_file}: {e}")
                return 1

            title = _import_title(source_file, body)

            # Determine documentId (use directory/filename path for reference category)
            if self.category == "reference":
                # Convert path to a slug (replace / and - with -)
                path_slug = str(rel_path.with_suffix(""))
                if rel_path.stem == "index":
                    # A folder page (e.g. MkDocs' smrnaseq/index.md) is named after its folder
                    if rel_path.parent == Path("."):
                        path_slug = source_dir.name
                    else:
                        path_slug = str(rel_path.parent)
                path_slug = path_slug.replace("/", "-").replace("_", "-")
                document_id = _slugify(path_slug)
            else:
                # For strict/draft, use the document_id parameter or auto-assign
                document_id = self.document_id or ""
                if not document_id:
                    skip_ids = set()
                    for cat in VALID_CATEGORIES:
                        skip_ids.update(_collect_existing_ids(repo_dir, cat))
                    document_id = _next_id(repo_dir, skip_ids, save=not self.dry_run)
                    log.info(f"Auto-assigned documentId: {document_id}")

            meta_json = _build_imported_meta(
                source_file,
                target_file,
                title,
                self.category,
                document_id,
                people=people,
                skip_history=self.skip_history,
                skip_existing=self.skip_existing,
            )

            # Write plain markdown file (no frontmatter)
            if not self.dry_run:
                _write_md_file(target_file, meta_json["title"], meta_json.get("description", ""), body)

            # Save .meta.json
            if not self.dry_run:
                _save_meta(target_file, meta_json)

            log.info(f"Imported: {source_file} -> {target_file}")
            log.info(f"  title: {meta_json.get('title')}")
            log.info(f"  category: {self.category}")
            log.info(f"  documentId: {document_id}")

        # Copy non-markdown files (images, etc.)
        for source_asset in _visible_files(source_dir):
            if source_asset.name.endswith(".md") or source_asset.name.endswith(".meta.json"):
                continue
            rel_asset_path = source_asset.relative_to(source_dir)
            target_asset = target_base / rel_asset_path

            if target_asset.exists() and not self.force:
                if self.skip_existing:
                    log.info(f"Skipping existing asset: {target_asset}")
                    continue
                log.error(f"Asset already exists: {target_asset}. Use --force to overwrite.")
                return 1

            if not self.dry_run:
                target_asset.parent.mkdir(parents=True, exist_ok=True)
                try:
                    import shutil

                    shutil.copy2(source_asset, target_asset)
                    log.info(f"Copied asset: {source_asset} -> {target_asset}")
                except Exception as e:
                    log.error(f"Error copying {source_asset}: {e}")
                    return 1

        return 0

    def run(self, repo_dir: Path) -> int:
        source_path = Path(self.source)
        if not source_path.is_absolute():
            source_path = repo_dir / source_path

        if not source_path.exists():
            log.error(f"Source not found: {source_path}")
            return 1

        # Handle directory import
        if source_path.is_dir():
            return self._import_directory(repo_dir, source_path)

        # Handle single file import
        if not self.source.endswith(".md"):
            log.error(f"Source file must be a markdown file (.md): {source_path}")
            return 1

        # Read the source markdown body (no frontmatter)
        body = source_path.read_text(encoding="utf-8") if source_path.exists() else ""

        if not body.strip():
            log.error(f"Source file has no body content: {source_path}")
            return 1

        # Determine category
        if not self.category:
            if self.interactive:
                self.category = self._prompt("Category (strict, draft, or reference)", default="draft")
            else:
                log.error("No category provided. Use --category or add 'category:' to source .meta.json.")
                return 1

        if self.category not in VALID_CATEGORIES:
            log.error(f"Invalid category '{self.category}'. Must be 'strict', 'draft', or 'reference'.")
            return 1

        # Handle documentId
        document_id = self.document_id or ""

        if self.category == "strict":
            # Strict documents require a 4-digit documentId
            if not document_id and self.interactive:
                document_id = self._prompt("Document number (e.g. 1001)")
            elif not document_id:
                log.error("Strict documents require a documentId. Provide --document-id.")
                return 1
            _validate_document_id(document_id)
            document_id = str(document_id)
        elif self.category == "reference":
            # Reference: allow any documentId, generate from title if missing
            if not document_id:
                slug = _slugify(source_path.stem)
                document_id = slug
                log.info(f"Auto-assigned documentId: {document_id}")
            else:
                document_id = str(document_id)
        else:
            # Draft: auto-assign if missing
            if not document_id:
                skip_ids = set()
                for cat in VALID_CATEGORIES:
                    skip_ids.update(_collect_existing_ids(repo_dir, cat))
                document_id = _next_id(repo_dir, skip_ids, save=not self.dry_run)
                log.info(f"Auto-assigned documentId: {document_id}")

        # Determine target path
        target_dir = repo_dir / CAT_DIR_MAP.get(self.category, f"docs/{self.category}")
        if self.subdirectory:
            target_dir = target_dir / self.subdirectory
        if self.category == "draft":
            title = source_path.stem.replace("-", " ").title()
            slug = _slugify(title)
            filename = slug + ".md"
        elif self.category == "reference":
            title = source_path.stem.replace("-", " ").title()
            slug = _slugify(title)
            filename = slug + ".md"
        else:
            filename = f"{document_id}.md"

        target_path = target_dir / filename

        if target_path.exists():
            if self.skip_existing:
                log.info(f"Skipping existing document: {target_path}")
                return 0
            if not self.force:
                log.error(f"Target already exists: {target_path}. Use --force to overwrite or --dry-run to preview.")
                return 1
            log.warning(f"Overwriting existing target: {target_path}")

        title = _import_title(source_path, body)
        meta_json = _build_imported_meta(
            source_path,
            target_path,
            title,
            self.category,
            document_id,
            people=_load_people(repo_dir / "people.json")["people"],
            skip_history=self.skip_history,
            skip_existing=self.skip_existing,
        )

        # Dry-run: just report
        if self.dry_run:
            log.info(f"[DRY RUN] Would create: {target_path}")
            log.info(f"  source: {source_path}")
            log.info(f"  category: {self.category}")
            log.info(f"  documentId: {document_id}")
            return 0

        # Write plain markdown file (no frontmatter)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        _write_md_file(target_path, meta_json["title"], meta_json.get("description", ""), body)

        # Save .meta.json
        _save_meta(target_path, meta_json)

        log.info(f"Imported: {source_path} -> {target_path}")
        log.info(f"  title: {meta_json.get('title')}")
        log.info(f"  category: {self.category}")
        log.info(f"  documentId: {document_id}")

        _copy_local_images(body, source_path, target_path, repo_dir / "docs", force=self.force)
        return 0

    def _prompt(self, message: str, default: str = "") -> str:
        if default:
            prompt_str = f"{message} [{default}]: "
        else:
            prompt_str = f"{message}: "
        value = input(prompt_str).strip()
        return value or default
