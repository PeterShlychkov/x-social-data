---
name: post-reader
description: "Scrape X (Twitter) posts directly from the page and convert them into consistent structured data using Playwright"
metadata:
  languages: "python"
  versions: "1.49.0"
  revision: 2
  updated-on: "2026-03-10"
  source: community
  tags: "x,twitter,posts,scraping,data-extraction,social-media,playwright"
---

# X Post Reader — Python

Scrape posts from X (formerly Twitter) directly from rendered pages using a headless browser, and normalize them into a consistent data schema.

## Installation

```bash
pip install playwright
playwright install chromium
```

## Browser Setup

```python
from playwright.async_api import async_playwright

async def create_browser(headless: bool = True):
    pw = await async_playwright().start()
    browser = await pw.chromium.launch(headless=headless)
    context = await browser.new_context(
        viewport={"width": 1280, "height": 900},
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36"
        ),
    )
    return pw, browser, context
```

## Authentication (Optional)

Logging in gives access to more content (e.g., replies, some restricted profiles). Without login you can still read most public posts.

```python
async def login(context, username: str, password: str):
    """Log in to X to access restricted content."""
    page = await context.new_page()
    await page.goto("https://x.com/i/flow/login", wait_until="networkidle")
    # Enter username
    await page.fill('input[autocomplete="username"]', username)
    await page.click("text=Next")
    await page.wait_for_timeout(1500)
    # Enter password
    await page.fill('input[type="password"]', password)
    await page.click("text=Log in")
    await page.wait_for_load_state("networkidle")
    await page.close()
    return context
```

Alternatively, reuse cookies from a previous session:

```python
import json

# Save after login
cookies = await context.cookies()
with open("x_cookies.json", "w") as f:
    json.dump(cookies, f)

# Restore later
with open("x_cookies.json") as f:
    await context.add_cookies(json.load(f))
```

## Core: Fetch and Normalize Posts

### The Consistent Data Schema

Every post gets normalized to this structure regardless of source:

```python
from dataclasses import dataclass, field
from datetime import datetime

@dataclass
class PostMedia:
    type: str            # "photo", "video", "animated_gif"
    url: str
    alt_text: str = ""
    duration_ms: int = 0  # video only

@dataclass
class Post:
    id: str
    text: str
    author_id: str
    author_username: str
    author_display_name: str
    created_at: datetime
    post_type: str       # "original", "retweet", "quote", "reply"
    language: str
    url: str
    likes: int = 0
    reposts: int = 0
    replies: int = 0
    quotes: int = 0
    views: int = 0
    media: list[PostMedia] = field(default_factory=list)
    referenced_post_id: str = ""   # the post being quoted/replied to/retweeted
    conversation_id: str = ""      # thread root ID
    in_reply_to_user_id: str = ""
```

### Fetching a Single Post by URL

```python
async def fetch_post(context, post_url: str) -> Post:
    """Fetch a single post by its URL.
    post_url: https://x.com/{username}/status/{id}
    """
    page = await context.new_page()
    try:
        await page.goto(post_url, wait_until="networkidle")
        await page.wait_for_selector('article[data-testid="tweet"]', timeout=10000)

        article = page.locator('article[data-testid="tweet"]').first
        return await _extract_post(article, page)
    finally:
        await page.close()
```

### Fetching a User's Timeline

```python
async def fetch_user_posts(
    context,
    username: str,
    max_posts: int = 20,
) -> list[Post]:
    """Fetch recent posts from a user's timeline by scrolling."""
    page = await context.new_page()
    try:
        await page.goto(f"https://x.com/{username}", wait_until="networkidle")
        await page.wait_for_selector('article[data-testid="tweet"]', timeout=10000)

        posts = []
        seen_ids = set()

        while len(posts) < max_posts:
            articles = page.locator('article[data-testid="tweet"]')
            count = await articles.count()

            for i in range(count):
                if len(posts) >= max_posts:
                    break
                article = articles.nth(i)
                try:
                    post = await _extract_post(article, page)
                    if post.id not in seen_ids:
                        seen_ids.add(post.id)
                        posts.append(post)
                except Exception:
                    continue

            if len(posts) >= max_posts:
                break

            # Scroll to load more
            prev_count = len(posts)
            await page.evaluate("window.scrollBy(0, window.innerHeight)")
            await page.wait_for_timeout(2000)
            # Stop if no new posts loaded after scroll
            articles_after = page.locator('article[data-testid="tweet"]')
            if await articles_after.count() == count and len(posts) == prev_count:
                break

        return posts
    finally:
        await page.close()
```

### Searching Posts

```python
async def search_posts(
    context,
    query: str,
    max_posts: int = 20,
) -> list[Post]:
    """Search posts on X. Supports the same query operators as the search bar:
    - 'from:elonmusk' — posts by user
    - '#AI' — hashtag
    - 'lang:en' — language filter
    - '-filter:replies' — exclude replies
    """
    from urllib.parse import quote

    page = await context.new_page()
    try:
        search_url = f"https://x.com/search?q={quote(query)}&src=typed_query&f=live"
        await page.goto(search_url, wait_until="networkidle")
        await page.wait_for_selector('article[data-testid="tweet"]', timeout=10000)

        posts = []
        seen_ids = set()

        while len(posts) < max_posts:
            articles = page.locator('article[data-testid="tweet"]')
            count = await articles.count()

            for i in range(count):
                if len(posts) >= max_posts:
                    break
                try:
                    post = await _extract_post(articles.nth(i), page)
                    if post.id not in seen_ids:
                        seen_ids.add(post.id)
                        posts.append(post)
                except Exception:
                    continue

            if len(posts) >= max_posts:
                break

            prev_count = len(posts)
            await page.evaluate("window.scrollBy(0, window.innerHeight)")
            await page.wait_for_timeout(2000)
            if len(posts) == prev_count:
                break

        return posts
    finally:
        await page.close()
```

### The Extractor

```python
import re
from datetime import datetime, timezone

def _parse_metric(text: str) -> int:
    """Parse display metrics like '1.2K', '3.4M', '500'."""
    if not text:
        return 0
    text = text.strip().replace(",", "")
    multipliers = {"K": 1_000, "M": 1_000_000, "B": 1_000_000_000}
    for suffix, mult in multipliers.items():
        if text.upper().endswith(suffix):
            return int(float(text[:-1]) * mult)
    try:
        return int(text)
    except ValueError:
        return 0

async def _extract_post(article, page) -> Post:
    """Extract post data from an article element on the page."""
    # Post URL and ID — from the timestamp link
    time_link = article.locator('a[href*="/status/"] time').first
    time_el = await time_link.element_handle()
    parent_link = await time_el.evaluate('el => el.closest("a").href')
    post_id = parent_link.split("/status/")[-1].split("?")[0].split("/")[0]

    # Timestamp
    created_at_str = await time_link.get_attribute("datetime") or ""
    created_at = datetime.fromisoformat(created_at_str.replace("Z", "+00:00"))

    # Author info — from the user cell
    user_links = article.locator('div[data-testid="User-Name"] a')
    display_name = ""
    username = ""
    for i in range(await user_links.count()):
        href = await user_links.nth(i).get_attribute("href") or ""
        if href.startswith("/") and "/status/" not in href:
            text = await user_links.nth(i).inner_text()
            if not username:
                # first link text is display name, href is /username
                display_name = text
                username = href.strip("/").split("/")[0]
            break
    # Get @handle text as fallback
    handle_el = article.locator('div[data-testid="User-Name"] a span').filter(
        has_text=re.compile(r"^@")
    )
    if await handle_el.count() > 0:
        username = (await handle_el.first.inner_text()).lstrip("@")

    # Post text
    text_el = article.locator('div[data-testid="tweetText"]').first
    text = await text_el.inner_text() if await text_el.count() > 0 else ""

    # Detect post type
    post_type = "original"
    referenced_post_id = ""
    # Check for retweet indicator
    retweet_indicator = article.locator('span[data-testid="socialContext"]')
    if await retweet_indicator.count() > 0:
        social_text = await retweet_indicator.first.inner_text()
        if "reposted" in social_text.lower():
            post_type = "retweet"

    # Check for quote tweet (embedded tweet within this tweet)
    quoted_tweet = article.locator('div[data-testid="quoteTweet"]')
    if post_type == "original" and await quoted_tweet.count() > 0:
        post_type = "quote"
        # Try to get quoted post ID from its link
        qt_link = quoted_tweet.locator('a[href*="/status/"]').first
        if await qt_link.count() > 0:
            qt_href = await qt_link.get_attribute("href") or ""
            if "/status/" in qt_href:
                referenced_post_id = qt_href.split("/status/")[-1].split("?")[0].split("/")[0]

    # Check if reply (page shows "Replying to" or URL contains /status/xxx)
    reply_indicator = article.locator('div[data-testid="reply"]')
    replying_to = article.get_by_text(re.compile(r"Replying to"))
    if post_type == "original" and await replying_to.count() > 0:
        post_type = "reply"

    # Metrics — from the group at the bottom of the article
    metrics_group = article.locator('[role="group"]').last
    metric_buttons = metrics_group.locator('[data-testid]')
    likes = reposts = replies_count = quotes_count = views = 0

    for i in range(await metric_buttons.count()):
        btn = metric_buttons.nth(i)
        testid = await btn.get_attribute("data-testid") or ""
        aria = await btn.get_attribute("aria-label") or ""
        # aria-label is like "123 Likes" or "45 replies"
        num_match = re.match(r"([\d,.]+[KMB]?)", aria)
        val = _parse_metric(num_match.group(1)) if num_match else 0

        if "reply" in testid:
            replies_count = val
        elif "retweet" in testid:
            reposts = val
        elif "like" in testid:
            likes = val

    # Views — sometimes shown separately as "Views" or in analytics link
    view_el = article.get_by_text(re.compile(r"^[\d,.]+[KMB]?\s+Views?$", re.I))
    if await view_el.count() > 0:
        views = _parse_metric(re.match(r"([\d,.]+[KMB]?)", await view_el.first.inner_text()).group(1))

    # Media
    media = []
    # Photos
    images = article.locator('div[data-testid="tweetPhoto"] img')
    for i in range(await images.count()):
        src = await images.nth(i).get_attribute("src") or ""
        alt = await images.nth(i).get_attribute("alt") or ""
        if "profile_images" not in src and "emoji" not in src:
            media.append(PostMedia(type="photo", url=src, alt_text=alt))

    # Videos
    videos = article.locator("video")
    for i in range(await videos.count()):
        src = await videos.nth(i).get_attribute("src") or ""
        poster = await videos.nth(i).get_attribute("poster") or ""
        media.append(PostMedia(type="video", url=src or poster))

    # Language from html lang or post lang attr
    lang = await page.evaluate("() => document.documentElement.lang") or ""

    post_url = f"https://x.com/{username}/status/{post_id}"

    return Post(
        id=post_id,
        text=text,
        author_id="",  # not available without API
        author_username=username,
        author_display_name=display_name,
        created_at=created_at,
        post_type=post_type,
        language=lang,
        url=post_url,
        likes=likes,
        reposts=reposts,
        replies=replies_count,
        quotes=quotes_count,
        views=views,
        media=media,
        referenced_post_id=referenced_post_id,
    )
```

## Fetching Full Threads

```python
async def fetch_thread(context, post_url: str) -> list[Post]:
    """Fetch all visible posts in a thread by scrolling the conversation page."""
    page = await context.new_page()
    try:
        await page.goto(post_url, wait_until="networkidle")
        await page.wait_for_selector('article[data-testid="tweet"]', timeout=10000)

        posts = []
        seen_ids = set()

        for _ in range(20):  # max scroll iterations
            articles = page.locator('article[data-testid="tweet"]')
            count = await articles.count()

            for i in range(count):
                try:
                    post = await _extract_post(articles.nth(i), page)
                    if post.id not in seen_ids:
                        seen_ids.add(post.id)
                        posts.append(post)
                except Exception:
                    continue

            prev_count = len(posts)
            await page.evaluate("window.scrollBy(0, window.innerHeight)")
            await page.wait_for_timeout(1500)
            if len(posts) == prev_count:
                break

        posts.sort(key=lambda p: p.created_at)
        return posts
    finally:
        await page.close()
```

## Export to JSON / CSV

```python
import json
import csv
from dataclasses import asdict

def posts_to_json(posts: list[Post], path: str):
    data = [asdict(p) for p in posts]
    for d in data:
        d["created_at"] = d["created_at"].isoformat()
    with open(path, "w") as f:
        json.dump(data, f, indent=2)

def posts_to_csv(posts: list[Post], path: str):
    if not posts:
        return
    flat_fields = ["id", "text", "author_id", "author_username",
                   "author_display_name", "created_at", "post_type",
                   "language", "url", "likes", "reposts", "replies",
                   "quotes", "views", "referenced_post_id",
                   "conversation_id"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=flat_fields)
        writer.writeheader()
        for p in posts:
            row = asdict(p)
            row["created_at"] = row["created_at"].isoformat()
            writer.writerow({k: row[k] for k in flat_fields})
```

## Full Usage Example

```python
import asyncio

async def main():
    pw, browser, context = await create_browser()

    # Optional: log in for more access
    # await login(context, "your_username", "your_password")

    # Fetch a single post
    post = await fetch_post(context, "https://x.com/elonmusk/status/1234567890")
    print(f"{post.author_username}: {post.text[:80]}...")

    # Fetch a user's recent posts
    posts = await fetch_user_posts(context, "elonmusk", max_posts=10)
    for p in posts:
        print(f"  [{p.post_type}] {p.text[:60]}... ({p.likes} likes)")

    # Search
    results = await search_posts(context, "from:elonmusk AI", max_posts=5)

    # Export
    posts_to_json(posts, "posts.json")

    await browser.close()
    await pw.stop()

asyncio.run(main())
```

## Limitations

- **`author_id`** is not available from the page — the field will be empty
- **Metrics are approximate** — X displays rounded values (e.g., "1.2K" instead of 1,237)
- **Scroll-based pagination** means you can fetch dozens of posts, not thousands efficiently
- **X may change its DOM** — selectors like `data-testid="tweet"` can break without notice
- **Rate limiting** — too many rapid requests from one IP may trigger CAPTCHAs or blocks
- **No full-archive search** — the search page only shows recent/relevant results, not historical data

## See Also

- [Data schema reference](references/data-schema.md)
- [Scraping limits and reliability](references/rate-limits.md)
