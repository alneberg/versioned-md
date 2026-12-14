"""GitHub API helpers for fetching information about a pull request."""

import os

import requests


def _github_get(path: str, token: str):
    """GET ``path`` from the GitHub API and return the parsed JSON, or None if the call fails."""
    # GITHUB_API_URL is set by GitHub Actions (and GitHub Enterprise); tests point it at a fake server
    api_url = os.environ.get("GITHUB_API_URL", "https://api.github.com")
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    try:
        resp = requests.get(f"{api_url}/{path}", headers=headers, timeout=30)
        resp.raise_for_status()
    except requests.RequestException:
        return None
    return resp.json()


def fetch_reviewers(pr_number: int, repo: str, token: str) -> list[str]:
    """Query the GitHub API and return a list of GitHub logins for approved reviewers.

    Args:
        pr_number: The numeric pull-request number.
        repo: The repository in ``owner/name`` format.
        token: A GitHub personal-access token or ``GITHUB_TOKEN``.

    Returns:
        A list of login strings, e.g. ``["alice", "bob"]``.
        Returns an empty list if the API call fails.
    """
    reviews = _github_get(f"repos/{repo}/pulls/{pr_number}/reviews", token) or []

    # Filter for APPROVED reviews only
    approved = {r["user"]["login"] for r in reviews if r.get("state") == "APPROVED"}
    return sorted(approved)


def fetch_pr_author(pr_number: int, repo: str, token: str) -> str:
    """Query the GitHub API and return the login of the pull request's author.

    Returns an empty string if the API call fails.
    """
    pull = _github_get(f"repos/{repo}/pulls/{pr_number}", token) or {}
    return (pull.get("user") or {}).get("login", "")
