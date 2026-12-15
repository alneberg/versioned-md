"""Sync TEMPLATE branch with the latest versioned-md template."""

import json
import logging
import os
import re
import tempfile
import textwrap
import urllib.error
import urllib.request
from pathlib import Path

import git

import versioned_md
from versioned_md.create import _add_derived_names, _normalize_framework, render_template

log = logging.getLogger(__name__)


def _github_owner_and_repo(remote_url: str) -> tuple[str, str] | None:
    """(owner, repo) from a GitHub remote URL (SSH or HTTPS), or None."""
    match = re.search(r"[:/]([^/:]+)/([^/]+?)(?:\.git)?/?$", remote_url)
    if not match:
        return None
    return match.group(1), match.group(2)


class SyncApplication:
    """Handle syncing a repo's TEMPLATE branch with the latest versioned-md template."""

    def __init__(
        self,
        repo_dir: Path,
        force_pr: bool = False,
        push: bool = True,
        create_pr: bool = True,
    ):
        self.repo_dir = Path(repo_dir)
        self.force_pr = force_pr
        self.push = push
        self.create_pr = create_pr

    def run(self) -> None:
        """Execute the sync process."""
        self._validate_repo()
        context = self._load_config()
        repo = git.Repo(self.repo_dir)
        start_branch = repo.active_branch.name
        self._checkout_template_branch()
        tracked_files = self._clear_template_branch()
        rendered_files = self._render_template(context)
        self._stage_template_files(repo, tracked_files + rendered_files)

        if not self._has_changes(repo) and not self.force_pr:
            log.info("No changes detected in template -- nothing to sync.")
            repo.git.checkout(start_branch)
            return

        self._commit_template_changes(repo)
        # Leave the user on the branch they started from
        repo.git.checkout(start_branch)
        if self.push:
            self._push_template_branch()
        if self.create_pr:
            self._create_pull_request()

    def _validate_repo(self) -> None:
        if not self.repo_dir.exists():
            log.error(f"Directory does not exist: {self.repo_dir}")
            raise SystemExit(1)

        try:
            git.Repo(self.repo_dir)
        except git.InvalidGitRepositoryError:
            log.error(f"{self.repo_dir} is not a git repository")
            raise SystemExit(1)

        config_file = self.repo_dir / ".versioned-md.yml"
        if not config_file.exists():
            log.error(f"No .versioned-md.yml found in {self.repo_dir}. Use `versioned-md create` to create a new repo.")
            raise SystemExit(1)

    def _load_config(self) -> dict:
        import yaml

        config_file = self.repo_dir / ".versioned-md.yml"
        config_data = yaml.safe_load(config_file.read_text(encoding="utf-8"))
        template_config = config_data.get("template", {})

        context = {
            "name": template_config.get("name", ""),
            "description": template_config.get("description", ""),
            "org": template_config.get("org", ""),
            "author": template_config.get("author", ""),
            "framework": _normalize_framework(template_config.get("framework", "")),
        }

        _add_derived_names(context)

        return context

    def _checkout_template_branch(self) -> None:
        repo = git.Repo(self.repo_dir)

        if "TEMPLATE" not in repo.branches:
            try:
                repo.remotes.origin.fetch()
            except git.GitCommandError:
                log.warning("Could not fetch from origin, continuing with local state")

        if "TEMPLATE" not in repo.branches:
            repo.git.checkout(["-b", "TEMPLATE"])
            log.info("Created new TEMPLATE branch from main")
        else:
            repo.git.checkout("TEMPLATE")
            log.info("Checked out existing TEMPLATE branch")

    def _clear_template_branch(self) -> list[str]:
        """Delete the TEMPLATE branch's tracked files and return their paths."""
        repo = git.Repo(self.repo_dir)

        try:
            tracked_files = repo.git.ls_files().splitlines()
        except git.GitCommandError:
            tracked_files = []

        for f in tracked_files:
            path = self.repo_dir / f
            if path.exists():
                try:
                    path.unlink()
                    log.debug(f"Deleted tracked file: {f}")
                except OSError as e:
                    log.warning(f"Could not delete {f}: {e}")

        # Clean up empty non-hidden directories
        for dirpath, dirnames, filenames in sorted(
            os.walk(self.repo_dir, topdown=False),
        ):
            dir_obj = Path(dirpath)
            if str(dir_obj) == str(self.repo_dir):
                continue
            if dir_obj.name.startswith("."):
                continue
            try:
                if not any(dir_obj.iterdir()):
                    dir_obj.rmdir()
            except OSError:
                pass

        return tracked_files

    def _render_template(self, context: dict) -> list[str]:
        """Render the template into the repository and return the paths written."""
        rendered_files = []
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            template_dir = Path(versioned_md.__file__).parent / "templates"
            render_template(template_dir, tmp_path, context, force=True)

            for item in tmp_path.rglob("*"):
                if item.is_file():
                    rel_path = item.relative_to(tmp_path)
                    dest = self.repo_dir / rel_path
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(item.read_bytes())
                    rendered_files.append(rel_path.as_posix())
        return rendered_files

    def _stage_template_files(self, repo: git.Repo, paths: list[str]) -> None:
        """Stage the template's files: new and changed ones, and deleted ones that
        the template no longer has. Only these paths, so other untracked files in
        the working tree (e.g. a package-lock.json from a local npm install) stay
        out of the template commit."""
        repo.git.add("-A", "--", *sorted(set(paths)))

    def _has_changes(self, repo: git.Repo) -> bool:
        """Whether anything is staged, i.e. the template differs from TEMPLATE."""
        return repo.git.diff("--cached", "--name-only").strip() != ""

    def _commit_template_changes(self, repo: git.Repo) -> None:
        if not self._has_changes(repo) and self.force_pr:
            marker = self.repo_dir / ".versioned-md-sync-marker"
            marker.write_text(f"synced at {versioned_md.__version__}\n")
            repo.git.add(str(marker))

        git_message = f"[versioned-md] Template update v{versioned_md.__version__}"
        repo.index.commit(git_message)
        log.info("Committed changes to TEMPLATE branch")

    def _push_template_branch(self) -> None:
        repo = git.Repo(self.repo_dir)
        try:
            repo.git.push("origin", "TEMPLATE")
            log.info("Pushed TEMPLATE branch to origin")
        except git.GitCommandError as e:
            log.warning(f"Could not push TEMPLATE branch: {e}")
            log.info("  git push origin TEMPLATE")

    def _create_pull_request(self) -> None:
        github_token = os.environ.get("GITHUB_TOKEN", "")
        if not github_token:
            log.warning("GITHUB_TOKEN not set -- skipping PR creation")
            log.info("Set GITHUB_TOKEN to create PRs automatically.")
            return

        repo = git.Repo(self.repo_dir)
        try:
            remote_url = repo.remotes.origin.url
        except (AttributeError, IndexError) as e:
            log.warning(f"Could not determine owner/repo: {e}")
            return
        owner_and_repo = _github_owner_and_repo(remote_url)
        if not owner_and_repo:
            log.warning(f"Could not parse owner/repo from remote URL: {remote_url}")
            return
        owner, repo_name = owner_and_repo

        api_url = f"https://api.github.com/repos/{owner}/{repo_name}/pulls"
        pr_data = {
            "title": f"[versioned-md] Template update v{versioned_md.__version__}",
            "body": textwrap.dedent(
                f"""## versioned-md Template Update

A new version of the versioned-md template is available.

**Template version:** {versioned_md.__version__}

**What changed?**
Review the diff between TEMPLATE and main to see what CI
scripts, helpers, or infrastructure files were updated.

**To merge:**
```bash
git checkout main
git merge TEMPLATE
git push origin main
```"""
            ),
            "head": "TEMPLATE",
            "base": "main",
        }

        log.info(f"Creating PR: {owner}/{repo_name} TEMPLATE -> main")

        try:
            data = json.dumps(pr_data).encode("utf-8")
            req = urllib.request.Request(
                api_url,
                data=data,
                headers={
                    "Authorization": f"token {github_token}",
                    "Accept": "application/vnd.github.v3+json",
                    "Content-Type": "application/json",
                },
            )
            resp = urllib.request.urlopen(req, timeout=30)
            pr_result = json.loads(resp.read().decode("utf-8"))
            pr_url = pr_result.get("html_url", "")
            log.info(f"Pull request created: {pr_url}")
        except urllib.error.HTTPError as e:
            # 422: a pull request from TEMPLATE is already open, and now has this update
            if e.code == 422:
                log.info("A pull request from TEMPLATE to main is already open; it now includes this update.")
                return
            log.warning(f"Failed to create PR: {e}")
            log.info("You can create the PR manually:")
            log.info("  gh pr create --base main --head TEMPLATE")
        except Exception as e:
            log.warning(f"Failed to create PR: {e}")
            log.info("You can create the PR manually:")
            log.info("  cd PATH/TO/REPO")
            log.info("  gh pr create --base main --head TEMPLATE")
