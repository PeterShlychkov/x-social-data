# Post Data Schema Reference

The normalized post schema maps data scraped from X page elements into a flat, consistent structure suitable for storage, analysis, and downstream processing.

## Field Mapping

| Normalized Field | Page Source | Type | Notes |
|---|---|---|---|
| `id` | Extracted from `/status/{id}` link on timestamp | string | Snowflake ID |
| `text` | `div[data-testid="tweetText"]` inner text | string | Full text including @mentions and URLs |
| `author_id` | *not available* | string | Always empty — page does not expose numeric user ID |
| `author_username` | `div[data-testid="User-Name"]` link href | string | Handle without @ |
| `author_display_name` | `div[data-testid="User-Name"]` link text | string | Display name (can include emoji/unicode) |
| `created_at` | `<time>` element `datetime` attribute | ISO 8601 datetime | Always UTC |
| `post_type` | derived from page indicators | enum | See Post Types below |
| `language` | `<html lang>` attribute | string | BCP-47 code — reflects page language, not post language |
| `url` | constructed | string | `https://x.com/{username}/status/{id}` |
| `likes` | `[data-testid*="like"]` aria-label | int | Approximate — X displays rounded values |
| `reposts` | `[data-testid*="retweet"]` aria-label | int | Approximate |
| `replies` | `[data-testid*="reply"]` aria-label | int | Approximate |
| `quotes` | not reliably exposed in DOM | int | Usually 0 |
| `views` | "Views" text element | int | Approximate, may be absent |
| `media` | `div[data-testid="tweetPhoto"] img`, `video` | array | See Media Object below |
| `referenced_post_id` | `div[data-testid="quoteTweet"]` inner link | string | Empty for originals, only populated for quotes |
| `conversation_id` | *not available* | string | Always empty — not exposed in page DOM |
| `in_reply_to_user_id` | *not available* | string | Always empty — not exposed in page DOM |

## Post Types

Derived from page indicators:

| Page Indicator | Normalized `post_type` | Meaning |
|---|---|---|
| No indicator | `original` | New standalone post |
| `span[data-testid="socialContext"]` contains "reposted" | `retweet` | Native repost of another post |
| `div[data-testid="quoteTweet"]` is present | `quote` | Repost with added commentary |
| "Replying to" text is present | `reply` | Reply in a conversation |

## Media Object

| Field | Type | Notes |
|---|---|---|
| `type` | `"photo"` / `"video"` / `"animated_gif"` | GIFs may appear as `"video"` |
| `url` | string | `src` attribute for images, `src` or `poster` for video |
| `alt_text` | string | `alt` attribute on images. Empty for video. |
| `duration_ms` | int | Always 0 — not reliably exposed in DOM |

## Retweet Text Behavior

Retweets show the original post's text directly on the page (not prefixed with `RT @username:`). The social context banner above the post indicates who reposted it. The actual text content is the original author's text.

## Thread Reconstruction

When viewing a post's page, X renders the thread inline:

1. Navigate to the post URL
2. Scroll to load conversation replies
3. Extract all `article[data-testid="tweet"]` elements
4. Sort by `created_at` ascending

Note: only replies that X chooses to display are visible — deeply nested or hidden replies may not appear.

## JSON Output Example

```json
{
  "id": "1834567890123456789",
  "text": "Just shipped a new feature for our API. Here's what changed and why it matters for developers:",
  "author_id": "",
  "author_username": "devrelguy",
  "author_display_name": "DevRel Guy",
  "created_at": "2026-03-10T14:30:00.000Z",
  "post_type": "original",
  "language": "en",
  "url": "https://x.com/devrelguy/status/1834567890123456789",
  "likes": 142,
  "reposts": 38,
  "replies": 12,
  "quotes": 0,
  "views": 28400,
  "media": [
    {
      "type": "photo",
      "url": "https://pbs.twimg.com/media/example.jpg",
      "alt_text": "Screenshot of the new API dashboard",
      "duration_ms": 0
    }
  ],
  "referenced_post_id": "",
  "conversation_id": "",
  "in_reply_to_user_id": ""
}
```
