# {{ name }}

**{% if description %}{{ description }}{% else %}Documentation repository{% endif %}.**

Automated metadata management for markdown documentation repositories, powered by
[versioned-md](https://github.com/nf-core/tools). This repo manages version history, reviewers,
and document lifecycle using git workflows — forking is all that's needed to use the tooling.

{% if org == "nf-core" or author == "National Genomics Infrastructure (NGI), SciLifeLab" %}
Born at the National Genomics Infrastructure (NGI), Sweden.
{% endif %}

## Purpose

versioned-md enforces versioning on individual markdown documents. The version is a human readable
integer but is also tightly coupled to the git commit hash. Additionally the change process for
documents is completely piggy-backing on the review process for a pull request in GitHub.

In short, versioned-md enables:

- **Versioning of individual documents**: Each document has its own version id, tightly linked to a commit hash.
- **Reviewer tracking**: Know who approved each document
- **Automated governance**: Enforce metadata consistency without manual effort
- **Stable identifiers**: Unique IDs that survive renames and refactoring

The backbone of versioned-md is GitHub Actions workflows and Python tooling that handles all of this
automatically.

## How It Works

1. **Authors write Markdown docs** in `docs/{strict,drafts,reference}/` — metadata lives in companion `.meta.json` files
2. **Open a PR** — the `check-header.yml` workflow validates that protected metadata isn't tampered with
3. **Review and merge the PR**
4. **Merge triggers updates** — the `update-metadata.yml` workflow runs on every merge to:
    - Bump the version number
    - Record who updated the document and when
    - Store approved reviewers
    - Track the PR number
    - Maintain `version_history` in companion `.meta.json` files
5. **Static output** — any MkDocs, Starlight, or custom tooling can consume the `.meta.json` files

## Document Categories

| Category | Directory | Governance |
|---|---|---|
| `strict` | `docs/strict/` | Full governance. Unique 4-digit IDs. Filename must be `<documentId>.md` |
| `drafts` | `docs/drafts/` | Transitional. Lightweight governance. Descriptive filenames OK |
| `reference` | `docs/reference/` | Static reference docs. Descriptive IDs and names OK. Still versioned by CI |

Documents can be promoted from `drafts` → `strict` via a dedicated PR. The CI handles the rest.

## Template Updates

This repo was bootstrapped from the versioned-md template. To update the infrastructure (CI scripts,
workflow files, helpers) to the latest version, run:

```bash
pip install versioned-md --upgrade
versioned-md sync
```

This will create a PR from the `TEMPLATE` branch into `main` that you can review and merge.

{% if framework == "starlight" %}
## Static Site (Starlight)

This repo includes a [Starlight](https://starlight.astro.build/) (Astro) static site, scaffolded
by versioned-md. It serves the documents in `docs/` directly — no frontmatter required, titles
are derived from the `.meta.json` sidecars. Under each document's header, a small muted table shows its
**Document ID**, **Version** (with date, author and PR), **Reviewed by**, and a collapsed **History**
of every version, with links to each PR and to the changes since that version
(built by the remark plugin in `src/remark-doc-metadata.ts`, styled in `src/styles/custom.css`).
The sidebar's **Documents overview** page
(`src/pages/documents.astro`) lists every versioned document with its version, last update,
reviewers and PR, built from the sidecars. Click a column header to sort, pick a folder to show
only its documents, and group the table by PR, by who updated or by who reviewed. The folder
and grouping are kept in the URL, so a view can be shared as a link. Each document that has links ends with summary sections: **Links on this page**
and, where other documents link to it, **Links pointing to this page** (built by the remark plugins in
`src/remark-link-summaries.ts` from the link graph in `src/link-graph.ts`).

```bash
npm install
npm run dev      # local preview at http://localhost:4321
npm run build    # static output in dist/
npm run preview  # preview the production build
```

The Starlight files (`astro.config.mjs`, `package.json`, `src/`) are part of the versioned-md
template: `versioned-md sync` may update them, and you are free to customise them in `main`
(theme, sidebar, deployment, …) — customisations stay on `main` and only the `TEMPLATE` branch
is refreshed by sync.

Note: some document metadata (version, history) is not rendered by the default
scaffold. Extend the theme to surface it as needed.

{% endif %}
## Quick Start

1. Create documentation files in `docs/strict/`, `docs/drafts/`, or `docs/reference/`
2. Use `template/example.md` as a starting point
3. Open PRs — metadata is updated automatically on merge

See [docs/README.md](docs/README.md) for detailed instructions on creating and formatting documents.

## License

MIT License — see [LICENSE](LICENSE) for details.
