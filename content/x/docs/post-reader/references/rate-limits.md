# Scraping Limits and Reliability

## No API Key Required

Page scraping with a headless browser does not require any API credentials or paid tier. Public posts are accessible without logging in. Logging in expands access to some restricted content.

## Practical Throughput

| Approach | Realistic Volume | Bottleneck |
|---|---|---|
| Single post fetch | ~1 post/3-5 seconds | Page load + render time |
| Timeline scroll | ~20-50 posts/minute | Scroll + wait for DOM updates |
| Search scroll | ~20-50 posts/minute | Same as timeline |
| Thread fetch | ~10-30 posts/minute | Depends on thread length |

These are rough estimates. Actual speed depends on network latency, page complexity, and whether X serves cached content.

## Anti-Scraping Measures

X employs several defenses that may interrupt scraping:

| Measure | Trigger | Mitigation |
|---|---|---|
| **CAPTCHA** | Too many requests from one IP in a short period | Slow down requests, add random delays between pages |
| **Login wall** | Browsing too many pages without authentication | Log in with a real account, or use saved cookies |
| **Rate limiting** | Rapid successive page loads | Add 3-10 second delays between fetches |
| **IP blocking** | Sustained high-volume scraping | Rotate IPs or use residential proxies |
| **DOM changes** | X deploys frontend updates | Monitor selectors, update `data-testid` values as needed |
| **JavaScript challenges** | Bot detection heuristics | Use realistic user agents, viewport sizes, and mouse movements |

## Recommended Delays

```python
import random, asyncio

async def polite_delay():
    """Wait 3-8 seconds between page loads to avoid detection."""
    await asyncio.sleep(random.uniform(3, 8))
```

```javascript
function politeDelay() {
  const ms = 3000 + Math.random() * 5000;
  return new Promise(resolve => setTimeout(resolve, ms));
}
```

## Logged-In vs Logged-Out Access

| Content | Logged Out | Logged In |
|---|---|---|
| Public posts | Yes | Yes |
| Protected/private accounts | No | Only if following |
| "Sensitive content" posts | Sometimes blocked | Yes |
| Full reply threads | Partial | More complete |
| Search results depth | Limited | Deeper |

## Data Accuracy

| Field | Accuracy | Notes |
|---|---|---|
| `text` | Exact | Full post text from DOM |
| `author_username` | Exact | From profile link |
| `created_at` | Exact | ISO 8601 from `<time>` element |
| `likes`, `reposts`, `replies` | Approximate | X rounds to "1.2K", "3.4M" etc. |
| `views` | Approximate | Same rounding; may be absent on older posts |
| `author_id` | Unavailable | Numeric ID not in page HTML |
| `conversation_id` | Unavailable | Not exposed in DOM |

## Selector Stability

The scraper relies on `data-testid` attributes that X uses for internal testing. These are more stable than class names (which are obfuscated and change frequently), but can still break during major frontend updates.

Key selectors to monitor:

| Selector | Purpose |
|---|---|
| `article[data-testid="tweet"]` | Post container |
| `div[data-testid="tweetText"]` | Post body text |
| `div[data-testid="User-Name"]` | Author name/handle block |
| `div[data-testid="tweetPhoto"]` | Photo media container |
| `div[data-testid="quoteTweet"]` | Quoted post embed |
| `span[data-testid="socialContext"]` | "X reposted" banner |
| `[role="group"]` (last in article) | Metrics buttons row |

If posts stop extracting, check these selectors first against the live page DOM.
