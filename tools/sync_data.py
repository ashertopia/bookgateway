#!/usr/bin/env python3
"""Keep the JSON data files consistent with each other.  No network. Idempotent.

  1. reviews.json "amazon_url": copied from covers.json when covers.json has a
     direct /dp/ product link (social_post_generator.py reads this field; it
     was still a search link for most rows).
  2. book_meta.json: adds an entry for every review that has none, using only
     what reviews.json already says (title and author from "<Title> by
     <Author>"). Unknown fields are null; nothing is looked up.
  3. A few hand-checked corrections (FIXES below).

Usage: python3 tools/sync_data.py
"""
from __future__ import annotations

import re

from bglib import dump_json, load_json

# file -> slug -> field -> (wrong value, right value). Applied only while the
# wrong value is still there.
FIXES = {
    "book_meta.json": {
        # The page's "By Lori Stilger" is the reviewer; the book is by David Gregory.
        "the-last-christian-by-david-gregory": {"author": ("Lori Stilger", "David Gregory")},
        "hot-x": {"title": ("Hot X:Algebra Exposed", "Hot X: Algebra Exposed")},
    },
    "reviews.json": {
        "the-last-christian-by-david-gregory": {
            "reviewer": ("", "Reviewed by Lori Stilger"),
            "excerpt": ("By Lori Stilger < As an Amazon Associate I earn from qualifying purchases. Find on Amazon →",
                        "By Lori Stilger"),
        },
        "hot-x": {"title": ("Hot X:Algebra Exposed by Danica McKellar", "Hot X: Algebra Exposed by Danica McKellar")},
    },
}


def main() -> None:
    reviews = load_json("reviews.json")
    covers = load_json("covers.json")
    meta = load_json("book_meta.json")
    by_slug = {r["slug"]: r for r in reviews}

    synced = 0
    for row in reviews:
        dp = (covers.get(row["slug"]) or {}).get("amazon") or ""
        if "/dp/" in dp and row.get("amazon_url") != dp:
            row["amazon_url"] = dp
            synced += 1

    added = []
    for row in reviews:
        if row["slug"] in meta:
            continue
        m = re.match(r"^(.+?)\s+by\s+(.+)$", row["title"], re.I)
        meta[row["slug"]] = {
            "title": m.group(1).strip() if m else row["title"],
            "author": m.group(2).strip() if m else None,
            "publisher": None, "series": None, "date": None,
            "source": "reviews_json",
            "slug": row["slug"],
        }
        added.append(row["slug"])

    fixed = 0
    for name, target in (("book_meta.json", meta), ("reviews.json", by_slug)):
        for slug, fields in FIXES[name].items():
            for field, (wrong, right) in fields.items():
                if slug in target and target[slug].get(field) == wrong:
                    target[slug][field] = right
                    fixed += 1
    # the hot-x excerpt carries the same misspelling of the author's name
    hot = by_slug.get("hot-x")
    if hot and "McKeller" in hot.get("excerpt", ""):
        hot["excerpt"] = hot["excerpt"].replace("McKeller", "McKellar")
        fixed += 1

    dump_json("reviews.json", reviews)
    dump_json("book_meta.json", meta)
    direct = sum(1 for r in reviews if "/dp/" in (r.get("amazon_url") or ""))
    print(f"reviews.json amazon_url synced from covers.json: {synced} (rows with a /dp/ link now: {direct})")
    print(f"book_meta.json entries added: {len(added)} {added}")
    print(f"hand-checked field corrections applied: {fixed}")


if __name__ == "__main__":
    main()
