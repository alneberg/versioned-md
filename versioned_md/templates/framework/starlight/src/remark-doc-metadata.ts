// Renders the document's .meta.json sidecar as a muted metadata table under
// the page header:
//
//   | Document ID | 1001                                  |
//   | Version     | 3 · 2026-06-25 · johannes · PR #12    |
//   | Reviewed by | sarah, mike                           |
//   | History     | ▸ 3 versions                          |
//
// The History row is a <details> element, collapsed by default, listing every
// version (newest first). Versions made in this repository link to their pull
// request, to their diff (what the version changed, on the merge commit's
// page) and "changes since": the compare view from just before that version
// to the version on this page, so it includes that version's own changes.
// Both diffs open at this file.
//
// Links need the repository's web URL, read from `git remote get-url origin`
// when the site is built; without a remote the table has no links. They work
// for GitHub and for Forgejo/Gitea, which differ in the PR path and in how
// files are anchored in a diff (see FORGE). Imported versions link to their
// commit in the source repository instead.
//
// The table is a raw HTML node styled by src/styles/custom.css (.doc-meta),
// so it stays out of the table of contents. Documents without a sidecar get
// no table.

import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

type Node = {
  type: string;
  depth?: number;
  value?: string;
};

type HistoryEntry = {
  version?: string;
  updated_by?: string;
  last_updated?: string;
  commit_hash?: string;
  pr_number?: number | null;
  source_repo?: string;
  action?: string;
  message?: string;
};

// Escape a sidecar value for embedding in raw HTML.
function escapeHtml(value: string): string {
  return value
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function link(href: string, text: string): string {
  return `<a href="${escapeHtml(href)}">${escapeHtml(text)}</a>`;
}

// Web URL of a git remote: git@host:owner/repo.git and
// https://host/owner/repo.git both become https://host/owner/repo.
export function webUrl(remoteUrl: string): string {
  const ssh = remoteUrl.match(/^git@([^:]+):(.+?)(?:\.git)?$/);
  if (ssh) return `https://${ssh[1]}/${ssh[2]}`;
  const https = remoteUrl.match(/^https?:\/\/(?:[^@/]+@)?(.+?)(?:\.git)?\/?$/);
  return https ? `https://${https[1]}` : "";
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

const REPO_URL = repositoryUrl();

// URL differences between GitHub and Forgejo/Gitea. github.com and GitHub
// Enterprise hosts named github.* are GitHub; any other host is taken to be
// Forgejo or Gitea. Both anchor each file in a diff as #diff-<hash of its
// path>: GitHub with SHA-256, Forgejo and Gitea with SHA-1.
const IS_GITHUB = /^https:\/\/github\./.test(REPO_URL);
const FORGE = IS_GITHUB
  ? { pullPath: "pull", diffAnchorHash: "sha256" }
  : { pullPath: "pulls", diffAnchorHash: "sha1" };

function pullUrl(prNumber: number): string {
  return `${REPO_URL}/${FORGE.pullPath}/${prNumber}`;
}

// Path of the document's .md file, from the vfile path. In this pipeline the
// path is project-root-relative ("docs/strict/1001.md"); absolute paths and
// file:// URLs are handled too. Mirrors remark-no-first-h1.ts.
function documentPath(filePath: string | URL | undefined): string | undefined {
  if (!filePath) return undefined;
  const raw = typeof filePath === "string" ? filePath : filePath.href;
  return raw.startsWith("file://") ? fileURLToPath(raw) : raw;
}

// Links for one version: its PR, its diff and the changes since it.
function versionLinks(entry: HistoryEntry, currentCommit: string, repoPath: string): string[] {
  const links: string[] = [];
  if (entry.action === "imported") {
    // source_repo is "url#hash" of the commit in the repository it came from
    const [url, hash] = (entry.source_repo ?? "").split("#");
    if (url && hash) links.push(link(`${url}/commit/${hash}`, "source commit"));
    return links;
  }
  if (!REPO_URL) return links;
  if (entry.pr_number) links.push(link(pullUrl(entry.pr_number), `PR #${entry.pr_number}`));
  if (entry.commit_hash) {
    const anchor = createHash(FORGE.diffAnchorHash).update(repoPath).digest("hex");
    // The merge commit's page shows what this version changed, opened at this file
    links.push(link(`${REPO_URL}/commit/${entry.commit_hash}#diff-${anchor}`, "diff"));
    if (currentCommit && !currentCommit.startsWith(entry.commit_hash) && !entry.commit_hash.startsWith(currentCommit)) {
      // From just before this version (the merge commit's first parent, ^) to the
      // version on this page, so this version's own changes are included
      links.push(link(`${REPO_URL}/compare/${entry.commit_hash}%5E...${currentCommit}#diff-${anchor}`, "changes since"));
    }
  }
  return links;
}

function historyList(history: HistoryEntry[], currentCommit: string, repoPath: string): string {
  const items = [...history].reverse().map((entry) => {
    const facts = [entry.last_updated, entry.updated_by].filter(Boolean).map((v) => escapeHtml(String(v)));
    const links = versionLinks(entry, currentCommit, repoPath);
    let message = entry.message ? escapeHtml(entry.message) : "";
    if (entry.action === "imported") message += message ? " (imported)" : "Imported";
    return (
      `<li><span class="doc-history-version">${escapeHtml(String(entry.version ?? ""))}</span>` +
      `<span class="doc-history-facts">${facts.join(" · ")}</span>` +
      (links.length ? `<span class="doc-history-links">${links.join(" · ")}</span>` : "") +
      (message ? `<span class="doc-history-message">${message}</span>` : "") +
      `</li>`
    );
  });
  const count = `${history.length} version${history.length === 1 ? "" : "s"}`;
  return `<details class="doc-history"><summary>${count}</summary><ol>${items.join("")}</ol></details>`;
}

export default function remarkDocMetadata() {
  return (tree: { children: Node[] }, file: { path?: string | URL }) => {
    const docPath = documentPath(file.path);
    if (!docPath) return;
    let meta: Record<string, unknown>;
    try {
      meta = JSON.parse(readFileSync(docPath.replace(/\.md$/, ".meta.json"), "utf-8"));
    } catch {
      return; // no sidecar — nothing to show
    }
    const history = Array.isArray(meta.version_history) ? (meta.version_history as HistoryEntry[]) : [];
    const latest = history[history.length - 1];
    const currentCommit = typeof meta.commitHash === "string" ? meta.commitHash : "";
    // The file's path in the repository, for GitHub's diff anchors
    const repoPath = path.relative(process.cwd(), path.resolve(docPath)).split(path.sep).join("/");

    const rows: Array<[string, string]> = [];
    if (typeof meta.documentId === "string" && meta.documentId) {
      rows.push(["Document ID", escapeHtml(meta.documentId)]);
    }
    if (typeof meta.version === "string" && meta.version) {
      const parts = [meta.version, meta.lastUpdated, meta.updatedBy]
        .filter((v) => typeof v === "string" && v)
        .map((v) => escapeHtml(v as string));
      // The PR of the latest version. Not the top-level prNumber: for an
      // imported document that is the import PR, not the latest version's.
      if (REPO_URL && latest?.pr_number && latest.action !== "imported") {
        parts.push(link(pullUrl(latest.pr_number), `PR #${latest.pr_number}`));
      }
      rows.push(["Version", parts.join(" · ")]);
    }
    if (Array.isArray(meta.reviewer) && meta.reviewer.length > 0) {
      rows.push(["Reviewed by", meta.reviewer.map((r) => escapeHtml(String(r))).join(", ")]);
    }
    if (history.length > 0) {
      rows.push(["History", historyList(history, currentCommit, repoPath)]);
    }
    if (rows.length === 0) return;
    const body = rows
      .map(([label, value]) => `<tr><th scope="row">${label}</th><td>${value}</td></tr>`)
      .join("");
    const node: Node = {
      type: "html",
      value: `<table class="doc-meta"><tbody>${body}</tbody></table>`,
    };
    // Insert under the header: after the body's H1 when it is still first
    // (remark-no-first-h1.ts runs earlier and removes it when it duplicates
    // the page title), otherwise at the very top of the body.
    const [first] = tree.children;
    const at = first && first.type === "heading" && first.depth === 1 ? 1 : 0;
    tree.children.splice(at, 0, node);
  };
}
