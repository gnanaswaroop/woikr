"""Write redirect pages for old woikr.com URLs that no longer exist in the built site.

GitHub Pages cannot send server-side redirects, so each old path gets a small
HTML page with a meta refresh and a canonical link to its new home.

Resolution, per old path (query string and fragment ignored):
  1. /search/<term>            -> /search/?q=<term>            (old search links)
  2. strip a leading /wp/      -> the same path without /wp/   (old WordPress URLs,
                                  including /wp/tag/<slug>/ -> /tag/<slug>/)
  3. the post slug, when it matches exactly one built page  -> that page
     (old category URLs such as /iphone/<slug>/ -> /news/<slug>/)
Anything else is left as a 404 and listed in the output.

Usage (after hugo build):  python tools/legacy_redirects.py _site [tools/legacy_urls.txt]
"""
import html
import os
import re
import sys
from urllib.parse import quote, unquote, urlsplit

SPECIAL = {
    "/rss2": "/index.xml",
    "/rss2/": "/index.xml",
}


def tag_key(slug):
    """Old WordPress tags and new tags differ only in dots and hyphens:
    android-2-3, android-2.3 and Android 2.3 all reduce to android23."""
    return re.sub(r"[^a-z0-9]", "", slug.lower())


def build_index(root):
    """Return (exact paths that exist, slug -> set of post paths, tag key -> set of tag paths)."""
    exists = set()
    slugs = {}
    tag_keys = {}
    for dp, _, files in os.walk(root):
        if "index.html" not in files:
            continue
        rel = "/" + os.path.relpath(dp, root).replace(os.sep, "/")
        rel = "/" if rel == "/." else rel.rstrip("/") + "/"
        exists.add(rel.lower())
        parts = [p for p in rel.strip("/").split("/") if p]
        if len(parts) == 2:
            slugs.setdefault(parts[1].lower(), set()).add(rel)
            if parts[0].lower() == "tag":
                tag_keys.setdefault(tag_key(parts[1]), set()).add(rel)
    return exists, slugs, tag_keys


def normalise(url, strip_suffix=True):
    path = unquote(urlsplit(url.strip()).path or "/")
    if not path.startswith("/"):
        path = "/" + path
    if not path.endswith("/"):
        path += "/"
    if not strip_suffix:
        return path
    # WordPress feed and comment-page suffixes point at the same post.
    while True:
        trimmed = re.sub(r"/(feed|comment-page-\d+)/$", "/", path, flags=re.I)
        if trimmed == path:
            break
        path = trimmed
    return path


def resolve(path, exists, slugs, tag_keys):
    lower = path.lower()
    if lower in SPECIAL:
        return SPECIAL[lower]
    if lower.startswith("/search/") and len(lower) > len("/search/"):
        term = path[len("/search/"):].rstrip("/")
        return "/search/?q=" + quote(term)
    stripped = path[len("/wp"):] if lower.startswith("/wp/") else path
    if stripped.lower() in exists:
        # Same path and lowercase already: the page is served, nothing to do.
        # Otherwise point at the lowercase page (GitHub Pages is case-sensitive).
        return stripped.lower() if stripped != stripped.lower() or stripped != path else None
    parts = [p for p in stripped.strip("/").split("/") if p]
    # Old tag slugs differ from the new ones only in dots and hyphens (android-2-3 -> android-2.3).
    if len(parts) == 2 and parts[0].lower() == "tag":
        matches = tag_keys.get(tag_key(parts[1]), set())
        if len(matches) == 1:
            return next(iter(matches))
    # Old category URLs were single segments, e.g. /wtf/ -> /category/wtf/.
    if len(parts) == 1:
        category = "/category/" + parts[0] + "/"
        if category.lower() in exists:
            return category
    if len(parts) >= 2:
        slug = parts[-1].lower()
        # Only long slugs: short words like "feed" must not match random pages.
        if len(slug) >= 8 and "-" in slug:
            matches = slugs.get(slug, set())
            if len(matches) == 1:
                return next(iter(matches))
    return None


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta http-equiv="refresh" content="0; url={target}">
<link rel="canonical" href="https://woikr.com{target}">
<title>Moved · woikr</title></head>
<body><p>This page has moved to <a href="{target}">{target}</a>.</p></body></html>
"""


def main(root, url_file, tags_file=None):
    exists, slugs, tag_keys = build_index(root)
    with open(url_file, encoding="utf-8") as f:
        urls = [line.strip() for line in f if line.strip() and not line.startswith("#")]
    if tags_file and os.path.isfile(tags_file):
        # Every old WordPress tag, so /wp/tag/<slug>/ works for all of them.
        with open(tags_file, encoding="utf-8") as f:
            urls += ["/wp/tag/" + s.strip() + "/" for s in f if s.strip()]

    written, unresolved = 0, []
    seen = set()
    for url in urls:
        # Redirect both the exact requested path (with any feed or comment-page
        # suffix) and the path with the suffix removed.
        target = None
        sources = []
        for src in (normalise(url, strip_suffix=False), normalise(url)):
            if src not in sources:
                sources.append(src)
        target = resolve(sources[-1], exists, slugs, tag_keys)
        for src in sources:
            if src in seen:
                continue
            seen.add(src)
            dest = os.path.join(root, *[p for p in src.strip("/").split("/") if p], "index.html")
            if os.path.isfile(dest):
                continue  # the page exists exactly as requested
            if target is None:
                unresolved.append(src)
                continue
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with open(dest, "w", encoding="utf-8") as f:
                f.write(PAGE.format(target=html.escape(target, quote=True)))
            written += 1

    print(f"legacy redirects written: {written}")
    if unresolved:
        print(f"no new location found (still 404): {len(unresolved)}")
        for u in unresolved:
            print("  " + u)
    return 0


if __name__ == "__main__":
    root = sys.argv[1] if len(sys.argv) > 1 else "_site"
    here = os.path.dirname(__file__)
    url_file = sys.argv[2] if len(sys.argv) > 2 else os.path.join(here, "legacy_urls.txt")
    tags_file = sys.argv[3] if len(sys.argv) > 3 else os.path.join(here, "legacy_tags.txt")
    sys.exit(main(root, url_file, tags_file))
