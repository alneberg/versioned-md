import { existsSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { defineConfig } from "astro/config";
import starlight from "@astrojs/starlight";
import { unified } from "@astrojs/markdown-remark";
import { buildLinkGraph, CATEGORY_DIRS } from "./src/link-graph";
import remarkNoFirstH1 from "./src/remark-no-first-h1";
import remarkDocMetadata from "./src/remark-doc-metadata";
import remarkDocLinks from "./src/remark-doc-links";
import remarkLinkSummaries from "./src/remark-link-summaries";

// Link graph over all documents (outgoing + incoming), built once at
// config-load time. Powers the per-document link summary sections appended
// by the remark-link-summaries plugin (see src/link-graph.ts).
const linkGraph = buildLinkGraph(fileURLToPath(new URL("./docs", import.meta.url)));

// Sidebar entries for the categories (strict/drafts/reference) that have
// documents. With a single category its documents are listed directly,
// without a group heading. Restart the dev server after adding the first
// document of a new category.
const usedCategories = CATEGORY_DIRS.filter((dir) =>
  [...linkGraph.slugs].some((slug) => slug.startsWith(`${dir}/`)),
);
const categorySidebar =
  usedCategories.length === 1
    ? [{ autogenerate: { directory: `docs/${usedCategories[0]}` } }]
    : usedCategories.map((dir) => ({
        label: dir.charAt(0).toUpperCase() + dir.slice(1),
        items: [{ autogenerate: { directory: `docs/${dir}` } }],
      }));

// Favicon: public/favicon.svg is a neutral default. Replace it with your own,
// or add a favicon.ico or favicon.png, which then takes precedence.
const favicon = ["favicon.ico", "favicon.png", "favicon.svg"].find((file) =>
  existsSync(new URL(`./public/${file}`, import.meta.url)),
);

// https://starlight.astro.build/configuration
export default defineConfig({
  // Set to your deployment URL (used for canonical links, sitemap and RSS).
  // Adjust if you host somewhere other than GitHub Pages:
  site: "https://{{ org }}.github.io/{{ repo_name }}/",
  integrations: [
    starlight({
      title: {{ name | tojson }},
      description: {{ description | tojson }},
      favicon: favicon && `/${favicon}`,
      // Sidebar groups are auto-generated from the versioned-md categories
      // (see categorySidebar above). The "Documents overview" page is a manual
      // entry (see src/pages/documents.astro).
      // Free to customise (labels, ordering, grouping).
      sidebar: [{ label: "Documents overview", link: "/documents/" }, ...categorySidebar],
      // Custom styles (the muted .doc-meta line, see src/remark-doc-metadata.ts).
      customCss: ["/src/styles/custom.css"],
    }),
  ],
  // Documents already start with an H1 matching the page title, which
  // Starlight renders in the page header; drop the duplicate from the body.
  // remark-doc-metadata renders the .meta.json sidecar as a muted line
  // under the header (Document ID, last update, reviewer).
  // remark-doc-links points links between documents at their page URLs.
  // remark-link-summaries appends a "Links on this page" section at the end
  // of each document (fed by the link graph computed above).
  // Note: this must be Astro's top-level markdown config — Starlight's
  // `markdown` option only supports `headingLinks`. Remark plugins run on the
  // unified processor from @astrojs/markdown-remark (Astro's default Markdown
  // processor does not support them).
  markdown: {
    processor: unified({
      remarkPlugins: [
        remarkNoFirstH1,
        remarkDocMetadata,
        [remarkDocLinks, linkGraph],
        [remarkLinkSummaries, linkGraph],
      ],
    }),
  },
});
