# BookGateway

bookgateway.com is a static book-review site. There is no build step and no
template system: every page is a hand-maintained HTML file in this repo, and
Vercel serves the repo root from the `main` branch. **A push to `main` is a
deploy.**

## What is in the repo

| Path | What it is |
| --- | --- |
| `index.html`, `page-2.html` … | Main feed, newest first, 12 cards per page. Page numbers past the last real page are redirect stubs. |
| `posts/<slug>.html` | One page per review or post (1,088). |
| `category/<slug>.html`, `category/<slug>-page-N.html` | Category listings. `category/other*.html` lists games, films and giveaways, which are kept out of the main feed and the book genres. |
| `genres.html` | Index of every category with counts. Built by `tools/build_pages.py`. |
| `404.html` | Not-found page (Vercel serves it automatically). Built by `tools/build_pages.py`. |
| `privacy.html` | Privacy, terms, about. `about.html` and `terms.html` redirect to it. |
| `style.css` | The one stylesheet. |
| `assets/covers/`, `assets/games/` | Local cover images (keep them 600px wide or less). |
| `sitemap.xml` | Built by `tools/build_sitemap.py`. |
| `vercel.json` | Response headers only (security headers, a week of caching for `/assets/`). No build settings, redirects or clean URLs. |
| `.vercelignore` | Keeps scripts and working data off the live site. |
| `CNAME` | Left over from GitHub Pages. Not used by Vercel. |

### Data files

| File | Used for | Served? |
| --- | --- | --- |
| `reviews.json` | One row per post: slug, title, categories, reviewer, date, `amazon_url`, excerpt. The source of truth for categories and dates. | Yes (no page fetches it) |
| `covers.json` | Per slug: `cover`, `amazon`, `isbn13`, `isbn10`, and optionally `asin`, `cover_source`, `youtube_id`, `media_kind`. **Every page fetches this file at runtime** to place cover images. | Yes, must stay |
| `book_meta.json` | Per slug: book title, author, publisher, series, date. Used by the cover scripts and for structured data. | No |
| `audit_cleared.json`, `social_posted.json`, `social_queue/` | Working files of the cover audit and the social post generator. | No |

Flags in `covers.json`:

- `"non_book": true` means the post is not a book review (game, film, event).
- `"cover_locked": true` means a book whose cover and ISBN must not be filled
  in automatically (a person rejected the automatic match). It does not mean
  "not a book".
- Entries with `asin`, `cover_source`, a `/dp/` Amazon link or either flag are
  never changed by `generate_covers.py`.

### Generated regions

Tools write between `<!-- bg:NAME:start -->` and `<!-- bg:NAME:end -->`
markers and replace only that span on later runs. Do not edit inside a marked
region by hand; change the tool instead.

| Region | Written by |
| --- | --- |
| `bg:bookaside`, `bg:buyline`, `bg:related` | `patch_layout.py` |
| `bg:consent`, `bg:seo`, `bg:h1`, `bg:analytics` | `tools/patch_head.py` |

## Scripts

### `tools/` (all offline, all safe to run twice)

Run them from the repo root, in this order. A second run of any of them
changes nothing and says so.

| # | Script | What it does |
| --- | --- | --- |
| 1 | `tools/sync_data.py` | Copies `/dp/` links from `covers.json` into `reviews.json` `amazon_url`; adds missing `book_meta.json` entries from `reviews.json`; applies a few hand-checked data corrections. |
| 2 | `tools/rebuild_categories.py` | Re-paginates the main feed and the Other list; rebuilds every category series, its "N posts" header and pagination from `reviews.json`; updates the sidebar counts; marks one-card categories `noindex,follow`. |
| 3 | `tools/fix_links.py` | Repairs links left from the WordPress migration, adds `rel` to old Amazon links, upgrades `http://` images where safe. |
| 4 | `tools/fix_editorial.py` | A short closed list of text slips. Add to its list only with the reviewer's agreement. |
| 5 | `tools/fix_covers.py` | Points hotlinked covers at local copies, resizes local covers to 600px, deletes proven-orphan images, prints cover source counts. Needs Pillow (`pip install pillow`). |
| 6 | `tools/patch_head.py` | Consent Mode default, Open Graph tags, JSON-LD `Review` blocks, titles, descriptions, `noindex` on thin posts and on page 2+ of the main feed, nav links to `genres.html`. |
| 7 | `tools/build_pages.py` | Builds `genres.html` and `404.html`. |
| 8 | `tools/stamp_version.py` | Stamps the `covers.json` content hash into every page (`/covers.json?v=<hash>`). **Run after any change to `covers.json`.** |
| 9 | `tools/build_sitemap.py` | Rebuilds `sitemap.xml`. |
| 10 | `tools/check_site.py` | Read-only checker. Exits 1 on broken internal links, pagination gaps, reviews missing from every category page, bad sitemap entries, posts missing canonical/description/og:title, JSON-LD that does not parse, missing local covers, or a stale version stamp. |

`tools/migrate_cover_locked.py` was a one-off (moved 60 real books from
`non_book` to `cover_locked`). It is safe to run again and does nothing.
`tools/bglib.py` holds the helpers the tools share.

### Root scripts

| Script | Network? | Purpose |
| --- | --- | --- |
| `generate_covers.py` | **Yes** (Google Books, Open Library) | Fills missing covers and ISBNs in `covers.json`. Gap-filling only; `--dry-run` shows what would change. Run by hand or from the GitHub workflow (manual trigger only). |
| `fill_missing_covers.py` | **Yes** | Fills missing covers, Amazon image CDN first. |
| `upgrade_covers.py` | **Yes** | Swaps Open Library scans for cleaner art; assigns local game images. |
| `backfill_isbns.py` | **Yes** | Looks up ISBNs for entries that have a cover but no ISBN-10. |
| `audit_covers.py` | **Yes** (Open Library) | Clears cover/ISBN matches that disagree with the page. |
| `assign_youtube_thumbs.py` | **Yes** (YouTube thumbnails) | Sets video thumbnails as covers for video posts. |
| `book_meta.py` | No | Library: parses title/author/publisher out of post HTML into `book_meta.json`. |
| `update_amazon_links.py` | No | Rewrites Amazon links in posts from `covers.json`. |
| `patch_layout.py` | No | Regenerates the cover/buy box, the end-of-review buy line and the "More like this" sidebar on every post. See the warning below. |
| `patch_ads.py` | No | Makes sure listing pages and posts carry the AdSense loader, one AdSense unit and the right house ad. Skips thin (`noindex`) posts and redirect stubs. |
| `patch_post_covers_js.py` | No | One-off: installed the cover script on posts. |
| `patch_favicons.py LINK_TAGS_FILE` | No | Replaces the favicon `<link>` tags on every page with the ones in the file you pass. |
| `rebuild_listings.py` | No | One-off migration that created `category/other*`. **Do not run again**; it refuses unless forced. |
| `social_post_generator.py` | No | Picks an unposted review and writes social copy to `social_queue/`. |

Warning about `patch_layout.py`: on the current tree it rewrites the sidebar
of all 1,088 posts, because the committed "Popular genres" pills (which
include LitRPG) are not what the script generates today. Read the diff before
committing a run of it, and run `tools/patch_head.py` and
`tools/stamp_version.py` afterwards.

## Publishing a new review

1. **Post page.** Copy a recent post (for example
   `posts/contend-by-mitchell.html`) to `posts/<slug>.html`. Change the
   `<title>`, canonical URL, meta description, `<h1>`, body text and the date
   in `post-meta-bottom`. In the `bg:bookaside` and `bg:buyline` regions set
   the cover path, the alt text, the book title and the Amazon link (keep
   `tag=bookgateway02-20` and `rel="sponsored nofollow noopener"`). Leave the
   `bg:seo` and `bg:consent` regions alone; step 6 rewrites them.
2. **Cover.** Save the cover as `assets/covers/<slug>.jpg`, 600px wide or
   less.
3. **`reviews.json`.** Add a row: `slug`, `url`, `title` ("Title by Author"),
   `categories` (at least one, spelled exactly like an existing category),
   `reviewer` ("Reviewed by Name"), `date` (YYYY-MM-DD), `amazon_url`,
   `excerpt`.
4. **`covers.json`.** Add an entry for the slug: `cover`
   (`/assets/covers/<slug>.jpg`), `amazon`
   (`https://www.amazon.com/dp/<ASIN>/?tag=bookgateway02-20`), `isbn13`,
   `isbn10`, `asin`, `cover_source`.
5. **Card.** Add the review's card as the first card inside
   `<div class="cards-grid">` in `index.html` (copy the card next to it and
   change the slug, title, category links and excerpt). A game, film or
   giveaway goes at the top of `category/other.html` instead, with `../`
   in front of its links.
6. **Run the tools**, in order:

   ```
   python3 tools/sync_data.py
   python3 tools/rebuild_categories.py
   python3 tools/fix_covers.py
   python3 tools/patch_head.py
   python3 tools/build_pages.py
   python3 tools/stamp_version.py
   python3 tools/build_sitemap.py
   python3 tools/check_site.py
   ```

   `rebuild_categories.py` moves the older cards down a page, adds the card
   to its category pages and updates the counts. `stamp_version.py` is what
   makes browsers load the new `covers.json`; skip it and the new cover will
   not show on listing pages.
7. **Check.** `check_site.py` must end with `RESULT: PASS`. Read
   `git diff --stat`: a new review touches the new post, the data files, the
   main feed pages, its category pages, `genres.html`, `sitemap.xml`, and
   every page once for the version stamp.
8. **Publish.** Commit and push to `main`. The site is live about a minute
   later.

Optional: `python3 social_post_generator.py` queues a social post for an
unposted review.

## Things to know

- **Consent.** Every page sets a Google Consent Mode default that denies ad
  and analytics storage in the EEA, the UK and Switzerland only. Visitors
  there are asked by Google's consent message, which is switched on in
  AdSense under Privacy & messaging. Without that message they are never
  asked and those cookies stay off.
- **Thin posts.** Posts with under 60 words of body text are `noindex,follow`
  and carry no AdSense. `tools/patch_head.py` decides this on every run, so a
  post that gains real text loses its `noindex` on the next run. Its AdSense
  loader and unit are not put back automatically: run `patch_ads.py` after
  `tools/patch_head.py` for that, and read the diff (it also adjusts house
  ads on other pages).
- **Uncategorised reviews.** A review needs at least one category or it is
  listed nowhere but the main feed. Six older reviews sit in "Uncategorized"
  until someone picks a genre: change their `categories` in `reviews.json`
  and run the tools.
- **GitHub workflow.** `.github/workflows/generate-covers.yml` runs
  `generate_covers.py` and commits to `main`. It only runs when started by
  hand from the Actions tab.
