"""Telegram public-channel collector; dependencies are injected by the orchestrator."""
import re

def fetch_public_channel(channel, max_pages, http, headers, source_stats):
    """Collect supported share URIs from recent posts on a public Telegram channel."""
    from html import unescape
    from html.parser import HTMLParser

    class MessageTextParser(HTMLParser):
        def __init__(self):
            super().__init__()
            self.parts = []
            self.skip_depth = 0
        def handle_starttag(self, tag, attrs):
            attrs = dict(attrs)
            classes = attrs.get("class", "")
            if tag in ("script", "style"):
                self.skip_depth += 1
            if tag == "br" or tag in ("p", "div"):
                self.parts.append(" ")
            if tag == "a":
                href = attrs.get("href", "")
                if href.lower().startswith(("vmess://", "vless://", "trojan://", "ss://")):
                    self.parts.append(href)
        def handle_endtag(self, tag):
            if tag in ("script", "style") and self.skip_depth:
                self.skip_depth -= 1
            if tag in ("p", "div"):
                self.parts.append(" ")
        def handle_data(self, data):
            if not self.skip_depth:
                self.parts.append(data)

    base = f"https://t.me/s/{channel}"
    collected = []
    seen_posts = set()
    before = None
    pages_ok = 0
    errors = []
    for _ in range(max_pages):
        url = base + (f"?before={before}" if before else "")
        try:
            response = http.get(url, headers=headers, timeout=20)
            response.raise_for_status()
            html = response.text
            pages_ok += 1
            post_ids = re.findall(r"""data-post=["']""" + re.escape(channel) + r"""/([0-9]+)["']""", html)
            for post_id in post_ids:
                if post_id in seen_posts:
                    continue
                seen_posts.add(post_id)
            parser = MessageTextParser()
            parser.feed(html)
            page_text = unescape("".join(parser.parts))
            page_uris = re.findall(
                r"(?:vmess|vless|trojan|ss)://[^\s<>\"']+",
                page_text,
                flags=re.I,
            )
            collected.extend(uri.rstrip(",;)]}") for uri in page_uris)
            if not post_ids:
                break
            oldest = min(int(item) for item in post_ids)
            if before is not None and oldest >= int(before):
                break
            before = oldest
        except Exception as exc:
            errors.append(str(exc)[:180])
            break

    # Preserve exact share-link text while removing duplicates.
    unique = list(dict.fromkeys(collected))
    source_stats.append({
        "group": "telegram_public_channel",
        "channel": f"@{channel}",
        "url": base,
        "ok": pages_ok > 0,
        "pages_fetched": pages_ok,
        "posts_seen": len(seen_posts),
        "uri_count": len(unique),
        "ingested": bool(unique),
        **({"error": "; ".join(errors)[:300]} if errors else {}),
    })
    print(
        f"Fetched Telegram public channel @{channel}: "
        f"{len(seen_posts)} posts, {len(unique)} supported URI candidates"
    )
    return "\n".join(unique)
