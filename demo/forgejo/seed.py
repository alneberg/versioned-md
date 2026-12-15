"""Seed the Forgejo demo, then build and serve the docs repository's site.

Runs in the "site" service of docker-compose.yml. On the first start it:
1. creates the users in story.PEOPLE, an "example-lab" organisation and its
   "docs" repository on Forgejo;
2. creates the docs repository with `versioned-md create` and pushes it;
3. imports the lab's old documents (a backdated git history built from
   story.LEGACY_COMMITS) in a PR;
4. makes each change in story.CHANGES through a PR that is reviewed and
   merged on Forgejo.

After each merge it runs the repository's own .github/scripts/update-metadata.py,
as CI would, against Forgejo's API, which answers the PR and review calls like
GitHub's. Later starts find the repository on Forgejo and only clone it.

The site is then built with the repository's origin set to Forgejo's public
URL, so its PR, commit and "changes since" links open the PRs on Forgejo.
"""

import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from story import CHANGES, LEGACY_COMMITS, PEOPLE  # noqa: E402

FORGEJO_URL = os.environ.get("FORGEJO_URL", "http://forgejo:3000")
PUBLIC_URL = os.environ.get("PUBLIC_URL", "http://localhost:3000")
PASSWORD = "demo-password"
ADMIN = "demo-admin"
ORG = "example-lab"
REPO = "docs"
WORK = Path("/work")
REPO_DIR = WORK / REPO
LEGACY_DIR = WORK / "legacy"
LAB_DIR = Path("docs/reference/lab")


def api(method: str, path: str, user: str = ADMIN, **kwargs) -> dict | list | None:
    """Call Forgejo's API as *user* and return the parsed JSON; stop on an error."""
    resp = requests.request(method, f"{FORGEJO_URL}/api/v1/{path}", auth=(user, PASSWORD), timeout=60, **kwargs)
    if resp.status_code >= 400:
        sys.exit(f"{method} {path} as {user} failed: {resp.status_code} {resp.text}")
    return resp.json() if resp.content else None


def run(cmd: list[str], cwd: Path = REPO_DIR, env: dict | None = None) -> str:
    """Run a command and return its output; stop if it fails."""
    result = subprocess.run(cmd, cwd=cwd, env={**os.environ, **(env or {})}, capture_output=True, text=True)
    if result.returncode != 0:
        sys.exit(f"{' '.join(cmd)} failed:\n{result.stdout}{result.stderr}")
    return result.stdout


def versioned_md(*args: str, cwd: Path = REPO_DIR, env: dict | None = None) -> str:
    """Run the versioned-md command line."""
    return run([sys.executable, "-m", "versioned_md", *args], cwd=cwd, env=env)


def identity(name: str, email: str, date: str | None = None) -> dict:
    """Environment that makes git commit as *name*, optionally at *date*."""
    env = {
        "GIT_AUTHOR_NAME": name,
        "GIT_AUTHOR_EMAIL": email,
        "GIT_COMMITTER_NAME": name,
        "GIT_COMMITTER_EMAIL": email,
    }
    if date:
        env["GIT_AUTHOR_DATE"] = date
        env["GIT_COMMITTER_DATE"] = date
    return env


def person(handle: str) -> dict:
    """Commit identity of one of the people in the story."""
    name = next(name for h, name, _ in PEOPLE if h == handle)
    return identity(name, f"{handle}@example.org")


def push_url() -> str:
    """URL to push to as the admin, from inside the compose network."""
    host = FORGEJO_URL.split("://", 1)[1]
    return f"http://{ADMIN}:{PASSWORD}@{host}/{ORG}/{REPO}.git"


def repository_exists() -> bool:
    resp = requests.get(f"{FORGEJO_URL}/api/v1/repos/{ORG}/{REPO}", timeout=60)
    return resp.status_code == 200


def create_forgejo_side() -> None:
    """Users, the organisation and its empty docs repository."""
    for handle, name, _ in PEOPLE:
        api(
            "POST",
            "admin/users",
            json={
                "username": handle,
                "full_name": name,
                "email": f"{handle}@example.org",
                "password": PASSWORD,
                "must_change_password": False,
            },
        )
    api("POST", "orgs", json={"username": ORG, "full_name": "Example Lab"})
    api(
        "POST",
        f"orgs/{ORG}/repos",
        json={"name": REPO, "description": "Example Lab's documentation", "default_branch": "main"},
    )
    for handle, _, _ in PEOPLE:
        api("PUT", f"repos/{ORG}/{REPO}/collaborators/{handle}", json={"permission": "write"})


def create_docs_repository() -> None:
    """The versioned-md repository with the lab's people, pushed to Forgejo."""
    versioned_md(
        "create",
        "--name", REPO,
        "--description", "Example Lab's documentation",
        "--author", "Example Lab",
        "--framework", "starlight",
        "--outdir", str(WORK),
        cwd=WORK,
        env=person("ada"),
    )  # fmt: skip
    for handle, name, initials in PEOPLE:
        versioned_md("people", "add", "-n", name, "-h", handle, "-i", initials)
    run(["git", "add", "people.json"])
    run(["git", "commit", "-m", "Add the lab's people"], env=person("ada"))
    run(["git", "remote", "add", "origin", push_url()])
    run(["git", "push", "origin", "main"])


def create_legacy_repository() -> None:
    """The lab's old documents as a plain git repository with backdated commits."""
    LEGACY_DIR.mkdir()
    run(["git", "init", "-q", "-b", "main"], cwd=LEGACY_DIR)
    for date, name, message, files in LEGACY_COMMITS:
        for rel_path, text in files.items():
            path = LEGACY_DIR / rel_path
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as f:
                f.write(text)
        handle = next(h for h, n, _ in PEOPLE if n == name)
        run(["git", "add", "-A"], cwd=LEGACY_DIR)
        run(["git", "commit", "-q", "-m", message], cwd=LEGACY_DIR, env=identity(name, f"{handle}@example.org", date))


def update_metadata() -> None:
    """Run the repository's metadata update for the merge at HEAD, as CI does."""
    env = {
        "GITHUB_API_URL": f"{FORGEJO_URL}/api/v1",
        "GITHUB_SERVER_URL": PUBLIC_URL,
        "GITHUB_TOKEN": "",  # the repository is public, so reading PRs needs no token
        **identity("versioned-md bot", "bot@example.org"),
    }
    print(run([sys.executable, ".github/scripts/update-metadata.py", "--repo", f"{ORG}/{REPO}"], env=env), end="")
    # The script pushes without checking the result; make sure it got there
    run(["git", "push", "origin", "main"])


def wait_for_branch(branch: str) -> None:
    """Wait until Forgejo has registered a pushed branch, which it does in the
    background; a PR from it cannot be opened before that."""
    path = f"{FORGEJO_URL}/api/v1/repos/{ORG}/{REPO}/branches/{branch}"
    for _ in range(30):
        if requests.get(path, timeout=60).status_code == 200:
            return
        time.sleep(1)
    sys.exit(f"Forgejo did not register the branch {branch}")


def merge(number: int, user: str) -> None:
    """Merge a PR. Forgejo checks a new PR's mergeability in the background and
    refuses to merge until it is done, so retry for a while."""
    path = f"{FORGEJO_URL}/api/v1/repos/{ORG}/{REPO}/pulls/{number}/merge"
    for _ in range(30):
        resp = requests.post(
            path, auth=(user, PASSWORD), json={"Do": "merge", "delete_branch_after_merge": True}, timeout=60
        )
        if resp.status_code < 400:
            return
        time.sleep(1)
    sys.exit(f"Merging PR #{number} failed: {resp.status_code} {resp.text}")


def change_through_pr(title: str, author: str, approvers: list[str], commenters: list[str], prepare) -> None:
    """Commit *prepare*'s changes on a branch as *author*, then open, review and merge a PR."""
    branch = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    run(["git", "checkout", "-q", "-b", branch, "main"])
    prepare()
    run(["git", "add", "-A"])
    run(["git", "commit", "-q", "-m", title], env=person(author))
    run(["git", "push", "-q", "origin", branch])
    wait_for_branch(branch)

    pull = api(
        "POST",
        f"repos/{ORG}/{REPO}/pulls",
        user=author,
        json={"title": title, "head": branch, "base": "main"},
    )
    number = pull["number"]
    for handle in commenters:
        api(
            "POST",
            f"repos/{ORG}/{REPO}/pulls/{number}/reviews",
            user=handle,
            json={"event": "COMMENT", "body": "Nice, one question: is this agreed with the facilities team?"},
        )
    for handle in approvers:
        api(
            "POST",
            f"repos/{ORG}/{REPO}/pulls/{number}/reviews",
            user=handle,
            json={"event": "APPROVED", "body": "Looks good to me."},
        )
    merge(number, author)
    print(f"PR #{number} merged: {title}")

    run(["git", "checkout", "-q", "main"])
    run(["git", "branch", "-q", "-D", branch])
    run(["git", "pull", "-q", "--ff-only", "origin", "main"])
    update_metadata()


def import_legacy_documents() -> None:
    def prepare():
        versioned_md("doc", "import", "-s", str(LEGACY_DIR), "-c", "reference", "-S", "lab")

    change_through_pr("Import the lab's documents", "ada", ["grace"], [], prepare)


def make_change(change: dict) -> None:
    def prepare():
        if "new" in change:
            file_name, title, description = change["new"]
            versioned_md("doc", "create", "-t", title, "-d", description, "-c", "reference")
            # doc create puts it directly under docs/reference/; move it next to the others
            for suffix in (".md", ".meta.json"):
                created = Path("docs/reference") / file_name.replace(".md", suffix)
                (REPO_DIR / created).rename(REPO_DIR / LAB_DIR / created.name)
        for rel_path, text in change["edits"].items():
            with (REPO_DIR / LAB_DIR / rel_path).open("a", encoding="utf-8") as f:
                f.write(text)

    change_through_pr(change["title"], change["author"], change["approvers"], change.get("commenters", []), prepare)


def seed() -> None:
    print("Seeding Forgejo with the demo repository...")
    create_forgejo_side()
    create_docs_repository()
    create_legacy_repository()
    import_legacy_documents()
    for change in CHANGES:
        make_change(change)


def clone() -> None:
    shutil.rmtree(REPO_DIR, ignore_errors=True)
    run(["git", "clone", "-q", push_url(), str(REPO_DIR)], cwd=WORK)


def build_and_serve() -> None:
    # The site reads its repository links from origin, so point it at the public URL
    run(["git", "remote", "set-url", "origin", f"{PUBLIC_URL}/{ORG}/{REPO}.git"])
    run(["npm", "install", "--prefer-offline", "--no-audit", "--no-fund"])
    run(["npx", "astro", "build"])
    print(f"Forgejo: {PUBLIC_URL}/{ORG}/{REPO}  (users {', '.join(h for h, _, _ in PEOPLE)}, password {PASSWORD})")
    print("Site:    http://localhost:4321", flush=True)
    os.execvp(sys.executable, [sys.executable, "-m", "http.server", "4321", "--directory", str(REPO_DIR / "dist")])


def main() -> None:
    WORK.mkdir(exist_ok=True)
    if repository_exists():
        print("The demo repository is already on Forgejo; cloning it.")
        clone()
    else:
        shutil.rmtree(REPO_DIR, ignore_errors=True)
        shutil.rmtree(LEGACY_DIR, ignore_errors=True)
        seed()
    build_and_serve()


if __name__ == "__main__":
    main()
