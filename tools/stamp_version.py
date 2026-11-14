#!/usr/bin/env python3
"""Card/cover script upkeep on every page.  No network. Idempotent.

  1. Version stamp: pages fetch /covers.json to place cover images. The URL
     used to be '/covers.json?v=' + Date.now(), which re-downloaded ~290 KB
     on every page view. It is now '/covers.json?v=<hash>', where <hash> is
     the first 10 hex digits of the SHA-1 of covers.json. Run this tool after
     ANY change to covers.json so browsers pick up the new file.
  2. Removes the client-side Google Books lookup (fetchFromAPI) from listing
     pages. It sent each visitor's browser to googleapis.com with a title
     search and could show the wrong cover; a review that has no entry in
     covers.json now gets the same placeholder as a known miss.

Usage: python3 tools/stamp_version.py
"""
from __future__ import annotations

import hashlib
import re

from bglib import ROOT, all_pages, read_text, write_if_changed

STAMP_RE = re.compile(r"'/covers\.json\?v=(?:' \+ Date\.now\(\)|[0-9a-f]{10}')")
FETCH_FN_RE = re.compile(r"  function fetchFromAPI\(.*?\n  }\n\n(?=  function processCard\()", re.S)
FETCH_CALL = ("      /* Not in covers.json yet — try API */\n"
              "      fetchFromAPI(bookTitle, author, coverEl);\n")
FETCH_CALL_NEW = ("      /* Not in covers.json yet — placeholder; no lookups from the visitor's browser */\n"
                  "      useLogo(coverEl);\n")


def main() -> None:
    version = hashlib.sha1((ROOT / "covers.json").read_bytes()).hexdigest()[:10]
    stamp = f"'/covers.json?v={version}'"
    stamped = lookups = files = 0
    for path in all_pages():
        text = read_text(path)
        new = text
        if "fetchFromAPI" in new:
            new, k = FETCH_FN_RE.subn("", new, count=1)
            if k and FETCH_CALL in new:
                new = new.replace(FETCH_CALL, FETCH_CALL_NEW, 1)
                lookups += 1
            else:
                new = text  # unexpected shape: leave the page alone
                print(f"WARNING: could not remove the Google Books lookup from {path.name}")
        if STAMP_RE.search(new) and stamp not in new:
            new = STAMP_RE.sub(lambda m: stamp, new)
            stamped += 1
        files += write_if_changed(path, new, text)
    print(f"covers.json version: {version}")
    print(f"pages re-stamped: {stamped}")
    print(f"pages with the Google Books lookup removed: {lookups}")
    print(f"files written: {files}")


if __name__ == "__main__":
    main()
