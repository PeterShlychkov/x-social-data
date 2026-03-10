"""Quick test script — scrape a single X post and print the result."""

import asyncio
import json
import re
from dataclasses import dataclass, field, asdict
from datetime import datetime
from playwright.async_api import async_playwright

# ── Change this to any public X post URL ──
POST_URL = "https://x.com/elonmusk/status/1897738092001iture"  # replace with a real post URL


# ── Data classes ──

@dataclass
class PostMedia:
    type: str
    url: str
    alt_text: str = ""
    duration_ms: int = 0

@dataclass
class Post:
    id: str
    text: str
    author_username: str
    author_display_name: str
    created_at: str
    post_type: str
    language: str
    url: str
    likes: int = 0
    reposts: int = 0
    replies: int = 0
    quotes: int = 0
    views: int = 0
    media: list[PostMedia] = field(default_factory=list)
    referenced_post_id: str = ""


# ── Helpers ──

def parse_metric(text: str) -> int:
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


async def extract_post(article, page) -> Post:
    # Post URL and ID
    time_link = article.locator('a[href*="/status/"] time').first
    time_el = await time_link.element_handle()
    parent_href = await time_el.evaluate('el => el.closest("a").href')
    post_id = parent_href.split("/status/")[-1].split("?")[0].split("/")[0]

    # Timestamp
    created_at = await time_link.get_attribute("datetime") or ""

    # Author
    user_links = article.locator('div[data-testid="User-Name"] a')
    display_name = ""
    username = ""
    for i in range(await user_links.count()):
        href = await user_links.nth(i).get_attribute("href") or ""
        if href.startswith("/") and "/status/" not in href:
            display_name = await user_links.nth(i).inner_text()
            username = href.strip("/").split("/")[0]
            break

    handle_el = article.locator('div[data-testid="User-Name"] a span').filter(
        has_text=re.compile(r"^@")
    )
    if await handle_el.count() > 0:
        username = (await handle_el.first.inner_text()).lstrip("@")

    # Text
    text_el = article.locator('div[data-testid="tweetText"]').first
    text = await text_el.inner_text() if await text_el.count() > 0 else ""

    # Post type
    post_type = "original"
    referenced_post_id = ""

    social_ctx = article.locator('span[data-testid="socialContext"]')
    if await social_ctx.count() > 0:
        social_text = await social_ctx.first.inner_text()
        if "reposted" in social_text.lower():
            post_type = "retweet"

    quoted = article.locator('div[data-testid="quoteTweet"]')
    if post_type == "original" and await quoted.count() > 0:
        post_type = "quote"
        qt_link = quoted.locator('a[href*="/status/"]').first
        if await qt_link.count() > 0:
            qt_href = await qt_link.get_attribute("href") or ""
            if "/status/" in qt_href:
                referenced_post_id = qt_href.split("/status/")[-1].split("?")[0].split("/")[0]

    replying_to = article.get_by_text(re.compile(r"Replying to"))
    if post_type == "original" and await replying_to.count() > 0:
        post_type = "reply"

    # Metrics
    metrics_group = article.locator('[role="group"]').last
    metric_buttons = metrics_group.locator('[data-testid]')
    likes = reposts = replies_count = views = 0

    for i in range(await metric_buttons.count()):
        btn = metric_buttons.nth(i)
        testid = await btn.get_attribute("data-testid") or ""
        aria = await btn.get_attribute("aria-label") or ""
        num_match = re.match(r"([\d,.]+[KMB]?)", aria)
        val = parse_metric(num_match.group(1)) if num_match else 0
        if "reply" in testid:
            replies_count = val
        elif "retweet" in testid:
            reposts = val
        elif "like" in testid:
            likes = val

    view_el = article.get_by_text(re.compile(r"^[\d,.]+[KMB]?\s+Views?$", re.I))
    if await view_el.count() > 0:
        view_text = await view_el.first.inner_text()
        vm = re.match(r"([\d,.]+[KMB]?)", view_text)
        if vm:
            views = parse_metric(vm.group(1))

    # Media
    media = []
    images = article.locator('div[data-testid="tweetPhoto"] img')
    for i in range(await images.count()):
        src = await images.nth(i).get_attribute("src") or ""
        alt = await images.nth(i).get_attribute("alt") or ""
        if "profile_images" not in src and "emoji" not in src:
            media.append(PostMedia(type="photo", url=src, alt_text=alt))

    videos = article.locator("video")
    for i in range(await videos.count()):
        src = await videos.nth(i).get_attribute("src") or ""
        poster = await videos.nth(i).get_attribute("poster") or ""
        media.append(PostMedia(type="video", url=src or poster))

    lang = await page.evaluate("() => document.documentElement.lang") or ""

    return Post(
        id=post_id,
        text=text,
        author_username=username,
        author_display_name=display_name,
        created_at=created_at,
        post_type=post_type,
        language=lang,
        url=f"https://x.com/{username}/status/{post_id}",
        likes=likes,
        reposts=reposts,
        replies=replies_count,
        views=views,
        media=media,
        referenced_post_id=referenced_post_id,
    )


# ── Main ──

async def main():
    print(f"Scraping: {POST_URL}\n")

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=False)  # set True to hide browser
        context = await browser.new_context(
            viewport={"width": 1280, "height": 900},
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
        )
        page = await context.new_page()
        await page.goto(POST_URL, wait_until="networkidle")
        await page.wait_for_selector('article[data-testid="tweet"]', timeout=15000)

        article = page.locator('article[data-testid="tweet"]').first
        post = await extract_post(article, page)

        await browser.close()

    # Print result
    data = asdict(post)
    print(json.dumps(data, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
