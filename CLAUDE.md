# X Social Data — Context Hub

## What this is

A [Context Hub](https://github.com/andrewyng/context-hub) content repo that provides AI agents with documentation for scraping X (Twitter) posts directly from the page using Playwright and normalizing them into a consistent data schema.

## Project structure

```
content/x/docs/post-reader/
├── python/DOC.md          # Playwright 1.49.0 — scrape + normalize guide
├── javascript/DOC.md      # Playwright 1.49.0 — same coverage in JS
└── references/
    ├── data-schema.md     # field mapping from page DOM → normalized Post
    └── rate-limits.md     # scraping limits, anti-bot measures, selector stability
```

## The normalized Post schema

Every X post gets flattened to this structure regardless of source or language:

| Field | Type | Notes |
|---|---|---|
| `id` | string | Snowflake ID |
| `text` | string | Full post text |
| `author_id`, `author_username`, `author_display_name` | string | From user expansion |
| `created_at` | ISO 8601 | Always UTC |
| `post_type` | enum | `original`, `retweet`, `quote`, `reply` |
| `language` | string | BCP-47 code |
| `url` | string | Constructed `https://x.com/{user}/status/{id}` |
| `likes`, `reposts`, `replies`, `quotes`, `views` | int | From `public_metrics` |
| `media` | array | `{type, url, alt_text, duration_ms}` |
| `referenced_post_id` | string | The quoted/replied/retweeted post |
| `conversation_id` | string | Thread root ID |
| `in_reply_to_user_id` | string | Empty if not a reply |

## Key decisions

- **Post type** is derived from page indicators: social context banner for retweets, `quoteTweet` div for quotes, "Replying to" text for replies
- **Media URLs**: `src` attribute from `tweetPhoto` images or `video` elements
- **Retweet text** shows the original post's text directly (no `RT @user:` prefix on the page)
- **Threads** are reconstructed by scrolling the post's page and extracting all rendered articles
- **`author_id`**, **`conversation_id`**, and **`in_reply_to_user_id`** are not available via scraping

## Access

- **No API key required** — scrapes the public page with a headless browser (Playwright)
- Login is optional but recommended for broader access (sensitive content, deeper threads)
- Metrics are approximate (X displays rounded values like "1.2K")

## Chub conventions

- Content files are `DOC.md` with YAML frontmatter (`name`, `description`, `metadata.languages`, `metadata.versions`, `metadata.revision`, `metadata.updated-on`, `metadata.source`, `metadata.tags`)
- Build with `chub build content/`
- Agent retrieves with `chub get x/post-reader --lang py`
