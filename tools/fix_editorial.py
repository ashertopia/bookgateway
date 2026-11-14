#!/usr/bin/env python3
"""A short, closed list of editorial slips.  No network. Idempotent.

Review text is the reviewers' own writing; this tool only makes the exact
replacements listed in FIXES and nothing else. Each fix names the files it
may touch. The matching data-file fixes (reviews.json, book_meta.json) are
in tools/sync_data.py.

Usage: python3 tools/fix_editorial.py
"""
from __future__ import annotations

from bglib import ROOT, all_pages, read_text, rel, write_if_changed

LISTINGS = "listings"  # every index/page-N/category page

# (where, old, new, why)
FIXES = [
    (["posts/brad-the-impaler-by-sating.html"],
     "<p>Unfinished: stopped at chapter 16. No star rating supplied.</p>",
     "<p>Not rated: I stopped at chapter 16.</p>",
     "leftover drafting note"),
    (["posts/solaris-by-lem.html"],
     "<p>//</p>\n", "", "stray // after the reviewer bio"),
    (["posts/hot-x.html", LISTINGS],
     "Hot X:Algebra Exposed", "Hot X: Algebra Exposed", "missing space in the title"),
    (["posts/hot-x.html", LISTINGS],
     "McKeller", "McKellar", "author's name is McKellar (as in the title)"),
    ([LISTINGS],
     '<div class="excerpt">By Lori Stilger&lt;</div>', '<div class="excerpt">By Lori Stilger</div>',
     "stray < in The Last Christian card"),
]


def main() -> None:
    listings = [p for p in all_pages() if p.parent.name != "posts"]
    files = set()
    for where, old, new, why in FIXES:
        paths = []
        for w in where:
            paths += listings if w == LISTINGS else [ROOT / w]
        count = 0
        for path in paths:
            text = read_text(path)
            if old in text:
                count += text.count(old)
                write_if_changed(path, text.replace(old, new), text)
                files.add(rel(path))
        print(f"{why}: {count} replacement(s)")
    print(f"files written: {len(files)}")


if __name__ == "__main__":
    main()
