"""Website page discovery and bounded subscription-link collection."""
import re
from concurrent.futures import ThreadPoolExecutor


def _extract_candidate_urls(html, base_url, limit=8):
    from html import unescape
    from urllib.parse import urlparse

    text = unescape(html)
    raw = re.findall(r'''https?://[^\\s"'<>\\\\]+''', text, flags=re.I)
    found = []
    for item in raw:
        url = item.rstrip("),.;]")
        if url not in found and urlparse(url).scheme in ("http", "https"):
            path = urlparse(url).path.lower()
            if path.endswith((".txt", ".yaml", ".yml", ".json")) or any(
                marker in path for marker in ("/sub", "v2ray", "nodes", "subscribe")
            ):
                found.append(url)
    # Keep only likely plain-text V2Ray feeds. Clash/JSON configs are tracked
    # separately and never misrepresented as original V2Ray share URIs.
    preferred = [
        url for url in found
        if urlparse(url).path.lower().endswith(".txt")
        or "/sub" in urlparse(url).path.lower()
        or "v2ray" in urlparse(url).path.lower()
    ]
    return preferred[:limit]


def fetch_page_discovered(
    group, homepage, limit=8, article_mode=False,
    http=None, headers=None, source_stats=None, fetch_subscription=None,
):
    """Discover V2Ray subscription URLs on a page and fetch them via callback."""
    from urllib.parse import urljoin

    if http is None or source_stats is None or fetch_subscription is None:
        raise ValueError("http, source_stats and fetch_subscription are required")
    try:
        response = http.get(homepage, headers=headers, timeout=15)
        response.raise_for_status()
        page_text = response.text
        page_url = homepage
        if article_mode:
            paths = re.findall(r'''href=["']([^"'<>]+)["']''', page_text, flags=re.I)
            articles = []
            for path in paths:
                full = urljoin(homepage, path)
                if "/posts/" in full and full not in articles:
                    articles.append(full)
            if articles:
                article_response = http.get(articles[0], headers=headers, timeout=15)
                article_response.raise_for_status()
                page_text = article_response.text
                page_url = articles[0]
        urls = _extract_candidate_urls(page_text, page_url, limit=limit)
        source_stats.append({
            "group": group, "url": homepage, "ok": bool(urls),
            "discovery_ok": True,
            "article": page_url if page_url != homepage else None,
            "discovered_subscription_count": len(urls),
            "ingested": False,
        })
        if not urls:
            print(f"No V2Ray text subscriptions discovered for [{group}]")
            return ""
        # Keep network fan-out bounded; the callback owns per-feed accounting.
        with ThreadPoolExecutor(max_workers=8) as pool:
            chunks = list(pool.map(lambda url: fetch_subscription(url, group), urls))
        return "\\n".join(chunk for chunk in chunks if chunk)
    except Exception as exc:
        source_stats.append({"group": group, "url": homepage, "ok": False, "error": str(exc)[:240]})
        print(f"Source page skipped [{group}] {homepage}: {exc}")
        return ""
