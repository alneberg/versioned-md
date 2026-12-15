"""Check that the running demo site's repository links open on Forgejo.

    python demo/forgejo/check_links.py

Visits every document listed on the site's documents overview, follows each
link into the Forgejo repository (PRs, "changes since" diffs, commits), and
checks that it opens. For a diff link, the #diff-... anchor must also be on
the page, so the link lands on the document's file. Uses only the standard
library, so it runs on the host. Exits non-zero if a link is broken.
"""

import re
import sys
import urllib.error
import urllib.request

SITE_URL = "http://localhost:4321"
REPO_URL = "http://localhost:3000/example-lab/docs"


def fetch(url: str) -> str:
    with urllib.request.urlopen(url, timeout=60) as resp:
        return resp.read().decode("utf-8")


def main() -> int:
    overview = fetch(f"{SITE_URL}/documents/")
    pages = sorted(set(re.findall(r'<td data-sort="[^"]*">\s*<a href="(/[^"]*)"', overview)))
    links = set()
    for page in pages:
        html = fetch(SITE_URL + page)
        links.update(link.replace("&amp;", "&") for link in re.findall(rf'href="({re.escape(REPO_URL)}/[^"]*)"', html))
    print(f"{len(pages)} documents, {len(links)} links into {REPO_URL}")

    broken = []
    for link in sorted(links):
        url, _, anchor = link.partition("#")
        try:
            html = fetch(url)
        except urllib.error.HTTPError as err:
            broken.append(f"{link}: HTTP {err.code}")
            continue
        if anchor and f'id="{anchor}"' not in html:
            broken.append(f"{link}: no #{anchor} on the page")
    for problem in broken:
        print(f"BROKEN {problem}")
    if not links:
        print("No links into the repository found; is the demo running and seeded?")
        return 1
    print("All links work." if not broken else f"{len(broken)} broken link(s).")
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
