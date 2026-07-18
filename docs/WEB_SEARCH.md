# ToneClaw Web Search

ToneClaw uses SearXNG as the default free web search backend.

## Local Setup

Set these values in `.env.local`:

```env
WEB_SEARCH_PROVIDER=searxng
SEARXNG_URL=http://localhost:8080
WEB_SEARCH_TIMEOUT_SECONDS=12
```

Run SearXNG locally and make sure JSON output is enabled in its `settings.yml`:

```yaml
search:
  formats:
    - html
    - json
```

## Tools

- `web_search`: queries SearXNG and returns ranked titles, URLs, snippets, engines, and optional dates.
- `web_fetch`: fetches a public URL and extracts readable text. It prefers Scrapling if installed and falls back to a standard-library HTML extractor.

`web_fetch` blocks localhost and private network targets by default.
