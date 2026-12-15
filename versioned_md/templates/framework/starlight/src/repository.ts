// The docs repository's web URL and the forge-specific URLs built from it,
// shared by the metadata table (remark-doc-metadata.ts) and the documents
// overview (pages/documents.astro).
//
// The URL is read from `git remote get-url origin` when the site is built;
// without a remote REPO_URL is "" and callers leave out their links. URLs
// work for GitHub and for Forgejo/Gitea, which differ in the PR path and in
// how files are anchored in a diff (see FORGE).

import { execFileSync } from "node:child_process";

// Web URL of a git remote: git@host:owner/repo.git and
// https://host/owner/repo.git both become https://host/owner/repo. An http://
// remote (e.g. a local Forgejo at http://localhost:3000) stays http://, and
// credentials in the URL are dropped.
export function webUrl(remoteUrl: string): string {
  const ssh = remoteUrl.match(/^git@([^:]+):(.+?)(?:\.git)?$/);
  if (ssh) return `https://${ssh[1]}/${ssh[2]}`;
  const web = remoteUrl.match(/^(https?):\/\/(?:[^@/]+@)?(.+?)(?:\.git)?\/?$/);
  return web ? `${web[1]}://${web[2]}` : "";
}

// The docs repository's web URL, read once when the site is built.
function repositoryUrl(): string {
  try {
    const remote = execFileSync("git", ["remote", "get-url", "origin"], { encoding: "utf-8" });
    return webUrl(remote.trim());
  } catch {
    return ""; // not a git repository, or no origin remote
  }
}

export const REPO_URL = repositoryUrl();

// URL differences between GitHub and Forgejo/Gitea. github.com and GitHub
// Enterprise hosts named github.* are GitHub; any other host is taken to be
// Forgejo or Gitea. Both anchor each file in a diff as #diff-<hash of its
// path>: GitHub with SHA-256, Forgejo and Gitea with SHA-1.
const IS_GITHUB = /^https:\/\/github\./.test(REPO_URL);
export const FORGE = IS_GITHUB
  ? { pullPath: "pull", diffAnchorHash: "sha256" }
  : { pullPath: "pulls", diffAnchorHash: "sha1" };

export function pullUrl(prNumber: number | string): string {
  return `${REPO_URL}/${FORGE.pullPath}/${prNumber}`;
}
