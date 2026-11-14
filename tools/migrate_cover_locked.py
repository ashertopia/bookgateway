#!/usr/bin/env python3
"""Move real books from "non_book": true to "cover_locked": true in covers.json.

Why: generate_covers.py flags every post in a reviewer category (Arieltopia,
Matthew Scott, Reviewers, Giveaway ...) as non_book when it has no cover, so
real book reviews ended up marked "not a book". The flag was doing a second
job: stopping the cover scripts from refilling a rejected match.

  non_book: true      the post is not a book review (game, film, event ...)
  cover_locked: true  a book whose cover/ISBN must not be auto-filled

An entry is migrated only when it is demonstrably a book:
  - the reviews.json title has the form "<Title> by <Author>" (or "edited by"),
  - book_meta.json has an author whose last name matches that author,
  - the post page has an Amazon buy button (class="buy-btn"),
  - it is not a giveaway, game, film or event post,
  - it is not in NOT_BOOKS below (looked at by hand).
No network. Idempotent: a second run migrates 0.

Usage: python3 tools/migrate_cover_locked.py
"""
from __future__ import annotations

import re
import sys

from bglib import ROOT, dump_json, load_json, read_text

sys.path.insert(0, str(ROOT))
from generate_covers import author_matches  # noqa: E402  (pure function, no network)
from patch_layout import kind_of  # noqa: E402

# Pass every automatic test above but are not books.
NOT_BOOKS = {
    "faith-of-our-fathers-by-pure-flix-entertainment": "film",
    "support-a-child": "charity appeal ('Affected by HIV/AIDS' is not an author)",
}


def main() -> None:
    reviews = {r["slug"]: r for r in load_json("reviews.json")}
    covers = load_json("covers.json")
    meta = load_json("book_meta.json")
    migrated, kept = [], []
    for slug, entry in list(covers.items()):
        if not entry or not entry.get("non_book"):
            continue
        row = reviews.get(slug)
        m = re.match(r"^(.+?)\s+by\s+(.+)$", row["title"], re.I) if row else None
        bm_author = (meta.get(slug) or {}).get("author")
        post = ROOT / "posts" / f"{slug}.html"
        ok = (
            row and m and bm_author and slug not in NOT_BOOKS
            and kind_of(row, entry) == "other"
            and "Giveaway" not in row["categories"]
            and "giveaway" not in (slug + row["title"]).lower()
            and author_matches(m.group(2), [bm_author])
            and post.exists() and 'class="buy-btn"' in read_text(post)
        )
        if not ok:
            kept.append(slug)
            continue
        # Rename the key in place so the entry keeps its key order.
        covers[slug] = {("cover_locked" if k == "non_book" else k): v for k, v in entry.items()}
        migrated.append(slug)
    changed = dump_json("covers.json", covers)
    print(f"non_book entries kept: {len(kept)}")
    print(f"migrated to cover_locked: {len(migrated)}")
    for s in migrated:
        print(f"  {s}")
    print(f"cover_locked entries now: {sum(1 for e in covers.values() if e and e.get('cover_locked'))}")
    print(f"covers.json {'written' if changed else 'unchanged'}")


if __name__ == "__main__":
    main()
