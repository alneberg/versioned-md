// Rewrites links between documents to their page URLs, so that a link such as
// [Miarka](ServerDetails/Miarka.md) works on the site as it does on GitHub.
//
// Relative and site-absolute links are resolved like the link graph does
// (see normalizeTarget in link-graph.ts); an #anchor is kept. Only links to
// documents that exist are rewritten. Other links are left as they are, and
// a link to a missing document is flagged under "Links on this page".

import { normalizeTarget, pageUrl, slugFromFilePath, type LinkGraph } from "./link-graph";

type Node = { type: string; url?: string; children?: Node[] };

// Calls *rewrite* for every link, including reference-style link definitions.
function visitLinks(node: Node, rewrite: (link: Node) => void): void {
  if (node.type === "link" || node.type === "definition") rewrite(node);
  for (const child of node.children ?? []) visitLinks(child, rewrite);
}

export default function remarkDocLinks(graph: LinkGraph) {
  return (tree: Node, file: { path?: string | URL }) => {
    const slug = slugFromFilePath(file.path);
    if (!slug) return;
    const fileDir = slug.includes("/") ? slug.slice(0, slug.lastIndexOf("/")) : ".";
    visitLinks(tree, (link) => {
      const url = link.url ?? "";
      // External links and in-page anchors stay as they are
      if (/^[a-z][a-z0-9+.-]*:/i.test(url) || url.startsWith("//") || url.startsWith("#")) return;
      const target = normalizeTarget(fileDir, url);
      if (!target || target.escaped || !graph.slugs.has(target.slug)) return;
      const hash = url.indexOf("#");
      link.url = pageUrl(target.slug) + (hash === -1 ? "" : url.slice(hash));
    });
  };
}
