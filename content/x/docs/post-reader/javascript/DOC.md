---
name: post-reader
description: "Scrape X (Twitter) posts directly from the page and convert them into consistent structured data using Playwright"
metadata:
  languages: "javascript"
  versions: "1.49.0"
  revision: 2
  updated-on: "2026-03-10"
  source: community
  tags: "x,twitter,posts,scraping,data-extraction,social-media,playwright"
---

# X Post Reader — JavaScript

Scrape posts from X (formerly Twitter) directly from rendered pages using a headless browser, and normalize them into a consistent data schema.

## Installation

```bash
npm install playwright
npx playwright install chromium
```

## Browser Setup

```javascript
import { chromium } from 'playwright';

async function createBrowser(headless = true) {
  const browser = await chromium.launch({ headless });
  const context = await browser.newContext({
    viewport: { width: 1280, height: 900 },
    userAgent:
      'Mozilla/5.0 (Windows NT 10.0; Win64; x64) ' +
      'AppleWebKit/537.36 (KHTML, like Gecko) ' +
      'Chrome/131.0.0.0 Safari/537.36',
  });
  return { browser, context };
}
```

## Authentication (Optional)

Logging in gives access to more content (e.g., replies, some restricted profiles). Without login you can still read most public posts.

```javascript
async function login(context, username, password) {
  const page = await context.newPage();
  await page.goto('https://x.com/i/flow/login', { waitUntil: 'networkidle' });
  // Enter username
  await page.fill('input[autocomplete="username"]', username);
  await page.click('text=Next');
  await page.waitForTimeout(1500);
  // Enter password
  await page.fill('input[type="password"]', password);
  await page.click('text=Log in');
  await page.waitForLoadState('networkidle');
  await page.close();
  return context;
}
```

Alternatively, reuse cookies from a previous session:

```javascript
import { readFileSync, writeFileSync } from 'fs';

// Save after login
const cookies = await context.cookies();
writeFileSync('x_cookies.json', JSON.stringify(cookies));

// Restore later
await context.addCookies(JSON.parse(readFileSync('x_cookies.json', 'utf-8')));
```

## Core: Fetch and Normalize Posts

### The Consistent Data Schema

```typescript
interface PostMedia {
  type: 'photo' | 'video' | 'animated_gif';
  url: string;
  altText: string;
  durationMs: number; // video only
}

interface Post {
  id: string;
  text: string;
  authorId: string;
  authorUsername: string;
  authorDisplayName: string;
  createdAt: string;          // ISO 8601
  postType: 'original' | 'retweet' | 'quote' | 'reply';
  language: string;
  url: string;
  likes: number;
  reposts: number;
  replies: number;
  quotes: number;
  views: number;
  media: PostMedia[];
  referencedPostId: string;   // the post being quoted/replied to/retweeted
  conversationId: string;     // thread root ID
  inReplyToUserId: string;
}
```

### Fetching a Single Post

```javascript
async function fetchPost(context, postUrl) {
  const page = await context.newPage();
  try {
    await page.goto(postUrl, { waitUntil: 'networkidle' });
    await page.waitForSelector('article[data-testid="tweet"]', { timeout: 10000 });

    const article = page.locator('article[data-testid="tweet"]').first();
    return await extractPost(article, page);
  } finally {
    await page.close();
  }
}
```

### Fetching a User's Timeline

```javascript
async function fetchUserPosts(context, username, maxPosts = 20) {
  const page = await context.newPage();
  try {
    await page.goto(`https://x.com/${username}`, { waitUntil: 'networkidle' });
    await page.waitForSelector('article[data-testid="tweet"]', { timeout: 10000 });

    const posts = [];
    const seenIds = new Set();

    while (posts.length < maxPosts) {
      const articles = page.locator('article[data-testid="tweet"]');
      const count = await articles.count();

      for (let i = 0; i < count && posts.length < maxPosts; i++) {
        try {
          const post = await extractPost(articles.nth(i), page);
          if (!seenIds.has(post.id)) {
            seenIds.add(post.id);
            posts.push(post);
          }
        } catch { continue; }
      }

      if (posts.length >= maxPosts) break;

      const prevCount = posts.length;
      await page.evaluate(() => window.scrollBy(0, window.innerHeight));
      await page.waitForTimeout(2000);

      const afterCount = await page.locator('article[data-testid="tweet"]').count();
      if (afterCount === count && posts.length === prevCount) break;
    }

    return posts;
  } finally {
    await page.close();
  }
}
```

### Searching Posts

```javascript
async function searchPosts(context, query, maxPosts = 20) {
  // Query operators: 'from:elonmusk', '#AI', 'lang:en', '-filter:replies'
  const page = await context.newPage();
  try {
    const searchUrl = `https://x.com/search?q=${encodeURIComponent(query)}&src=typed_query&f=live`;
    await page.goto(searchUrl, { waitUntil: 'networkidle' });
    await page.waitForSelector('article[data-testid="tweet"]', { timeout: 10000 });

    const posts = [];
    const seenIds = new Set();

    while (posts.length < maxPosts) {
      const articles = page.locator('article[data-testid="tweet"]');
      const count = await articles.count();

      for (let i = 0; i < count && posts.length < maxPosts; i++) {
        try {
          const post = await extractPost(articles.nth(i), page);
          if (!seenIds.has(post.id)) {
            seenIds.add(post.id);
            posts.push(post);
          }
        } catch { continue; }
      }

      if (posts.length >= maxPosts) break;

      const prevCount = posts.length;
      await page.evaluate(() => window.scrollBy(0, window.innerHeight));
      await page.waitForTimeout(2000);
      if (posts.length === prevCount) break;
    }

    return posts;
  } finally {
    await page.close();
  }
}
```

### The Extractor

```javascript
function parseMetric(text) {
  if (!text) return 0;
  text = text.trim().replace(/,/g, '');
  const multipliers = { K: 1_000, M: 1_000_000, B: 1_000_000_000 };
  const upper = text.toUpperCase();
  for (const [suffix, mult] of Object.entries(multipliers)) {
    if (upper.endsWith(suffix)) {
      return Math.round(parseFloat(text.slice(0, -1)) * mult);
    }
  }
  return parseInt(text, 10) || 0;
}

async function extractPost(article, page) {
  // Post URL and ID — from the timestamp link
  const timeLink = article.locator('a[href*="/status/"] time').first();
  const parentHref = await timeLink.evaluate(el => el.closest('a').href);
  const postId = parentHref.split('/status/').pop().split('?')[0].split('/')[0];

  // Timestamp
  const createdAt = await timeLink.getAttribute('datetime') || '';

  // Author info
  const userNameDiv = article.locator('div[data-testid="User-Name"]');
  const userLinks = userNameDiv.locator('a');
  let displayName = '';
  let username = '';

  for (let i = 0; i < await userLinks.count(); i++) {
    const href = await userLinks.nth(i).getAttribute('href') || '';
    if (href.startsWith('/') && !href.includes('/status/')) {
      displayName = await userLinks.nth(i).innerText();
      username = href.replace(/^\//, '').split('/')[0];
      break;
    }
  }

  // Get @handle as fallback
  const handleSpans = userNameDiv.locator('a span');
  for (let i = 0; i < await handleSpans.count(); i++) {
    const txt = await handleSpans.nth(i).innerText();
    if (txt.startsWith('@')) {
      username = txt.slice(1);
      break;
    }
  }

  // Post text
  const textEl = article.locator('div[data-testid="tweetText"]').first();
  const text = (await textEl.count()) > 0 ? await textEl.innerText() : '';

  // Detect post type
  let postType = 'original';
  let referencedPostId = '';

  // Retweet indicator
  const socialCtx = article.locator('span[data-testid="socialContext"]');
  if (await socialCtx.count() > 0) {
    const socialText = await socialCtx.first().innerText();
    if (socialText.toLowerCase().includes('reposted')) {
      postType = 'retweet';
    }
  }

  // Quote tweet
  const quoteTweet = article.locator('div[data-testid="quoteTweet"]');
  if (postType === 'original' && await quoteTweet.count() > 0) {
    postType = 'quote';
    const qtLink = quoteTweet.locator('a[href*="/status/"]').first();
    if (await qtLink.count() > 0) {
      const qtHref = await qtLink.getAttribute('href') || '';
      if (qtHref.includes('/status/')) {
        referencedPostId = qtHref.split('/status/').pop().split('?')[0].split('/')[0];
      }
    }
  }

  // Reply indicator
  const replyingTo = article.getByText(/Replying to/);
  if (postType === 'original' && await replyingTo.count() > 0) {
    postType = 'reply';
  }

  // Metrics
  const metricsGroup = article.locator('[role="group"]').last();
  const metricButtons = metricsGroup.locator('[data-testid]');
  let likes = 0, reposts = 0, repliesCount = 0, quotes = 0, views = 0;

  for (let i = 0; i < await metricButtons.count(); i++) {
    const btn = metricButtons.nth(i);
    const testid = await btn.getAttribute('data-testid') || '';
    const aria = await btn.getAttribute('aria-label') || '';
    const numMatch = aria.match(/^([\d,.]+[KMB]?)/i);
    const val = numMatch ? parseMetric(numMatch[1]) : 0;

    if (testid.includes('reply')) repliesCount = val;
    else if (testid.includes('retweet')) reposts = val;
    else if (testid.includes('like')) likes = val;
  }

  // Views
  const viewEls = article.getByText(/^[\d,.]+[KMB]?\s+Views?$/i);
  if (await viewEls.count() > 0) {
    const viewText = await viewEls.first().innerText();
    const viewMatch = viewText.match(/^([\d,.]+[KMB]?)/i);
    if (viewMatch) views = parseMetric(viewMatch[1]);
  }

  // Media — photos
  const media = [];
  const images = article.locator('div[data-testid="tweetPhoto"] img');
  for (let i = 0; i < await images.count(); i++) {
    const src = await images.nth(i).getAttribute('src') || '';
    const alt = await images.nth(i).getAttribute('alt') || '';
    if (!src.includes('profile_images') && !src.includes('emoji')) {
      media.push({ type: 'photo', url: src, altText: alt, durationMs: 0 });
    }
  }

  // Media — videos
  const videos = article.locator('video');
  for (let i = 0; i < await videos.count(); i++) {
    const src = await videos.nth(i).getAttribute('src') || '';
    const poster = await videos.nth(i).getAttribute('poster') || '';
    media.push({ type: 'video', url: src || poster, altText: '', durationMs: 0 });
  }

  // Language from page
  const lang = await page.evaluate(() => document.documentElement.lang) || '';

  return {
    id: postId,
    text,
    authorId: '',  // not available without API
    authorUsername: username,
    authorDisplayName: displayName,
    createdAt,
    postType,
    language: lang,
    url: `https://x.com/${username}/status/${postId}`,
    likes,
    reposts,
    replies: repliesCount,
    quotes,
    views,
    media,
    referencedPostId,
    conversationId: '',
    inReplyToUserId: '',
  };
}
```

## Fetching Full Threads

```javascript
async function fetchThread(context, postUrl) {
  const page = await context.newPage();
  try {
    await page.goto(postUrl, { waitUntil: 'networkidle' });
    await page.waitForSelector('article[data-testid="tweet"]', { timeout: 10000 });

    const posts = [];
    const seenIds = new Set();

    for (let iter = 0; iter < 20; iter++) {
      const articles = page.locator('article[data-testid="tweet"]');
      const count = await articles.count();

      for (let i = 0; i < count; i++) {
        try {
          const post = await extractPost(articles.nth(i), page);
          if (!seenIds.has(post.id)) {
            seenIds.add(post.id);
            posts.push(post);
          }
        } catch { continue; }
      }

      const prevCount = posts.length;
      await page.evaluate(() => window.scrollBy(0, window.innerHeight));
      await page.waitForTimeout(1500);
      if (posts.length === prevCount) break;
    }

    posts.sort((a, b) => new Date(a.createdAt) - new Date(b.createdAt));
    return posts;
  } finally {
    await page.close();
  }
}
```

## Export to JSON / CSV

```javascript
import { writeFileSync } from 'fs';

function postsToJson(posts, path) {
  writeFileSync(path, JSON.stringify(posts, null, 2));
}

function postsToCsv(posts, path) {
  if (!posts.length) return;
  const fields = [
    'id', 'text', 'authorId', 'authorUsername', 'authorDisplayName',
    'createdAt', 'postType', 'language', 'url', 'likes', 'reposts',
    'replies', 'quotes', 'views', 'referencedPostId', 'conversationId',
  ];
  const escape = v => `"${String(v).replace(/"/g, '""')}"`;
  const header = fields.join(',');
  const rows = posts.map(p => fields.map(f => escape(p[f] ?? '')).join(','));
  writeFileSync(path, [header, ...rows].join('\n'));
}
```

## Full Usage Example

```javascript
async function main() {
  const { browser, context } = await createBrowser();

  // Optional: log in for more access
  // await login(context, 'your_username', 'your_password');

  // Fetch a single post
  const post = await fetchPost(context, 'https://x.com/elonmusk/status/1234567890');
  console.log(`${post.authorUsername}: ${post.text.slice(0, 80)}...`);

  // Fetch a user's recent posts
  const posts = await fetchUserPosts(context, 'elonmusk', 10);
  for (const p of posts) {
    console.log(`  [${p.postType}] ${p.text.slice(0, 60)}... (${p.likes} likes)`);
  }

  // Search
  const results = await searchPosts(context, 'from:elonmusk AI', 5);

  // Export
  postsToJson(posts, 'posts.json');

  await browser.close();
}

main();
```

## Limitations

- **`authorId`** is not available from the page — the field will be empty
- **Metrics are approximate** — X displays rounded values (e.g., "1.2K" instead of 1,237)
- **Scroll-based pagination** means you can fetch dozens of posts, not thousands efficiently
- **X may change its DOM** — selectors like `data-testid="tweet"` can break without notice
- **Rate limiting** — too many rapid requests from one IP may trigger CAPTCHAs or blocks
- **No full-archive search** — the search page only shows recent/relevant results, not historical data

## See Also

- [Data schema reference](references/data-schema.md)
- [Scraping limits and reliability](references/rate-limits.md)
