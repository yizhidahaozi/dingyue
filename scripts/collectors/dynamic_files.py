"""Collectors for rotating public V2Ray TXT files and feeds."""
import base64
import re


SUPPORTED_PREFIXES = ("vmess://", "vless://", "trojan://", "ss://")


def _count_uris(text):
    return sum(text.count(prefix) for prefix in SUPPORTED_PREFIXES)


def fetch_freev2raynodes(http, headers, source_stats, decode_text):
    """Fetch the dated V2Ray TXT shards exposed by the site's daily article page."""
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo

    today = datetime.now(ZoneInfo("Asia/Shanghai")).date()
    errors = []
    for offset in range(3):
        day = today - timedelta(days=offset)
        year_month = day.strftime("%Y/%m")
        compact = day.strftime("%Y%m%d")
        chunks = []
        uri_count = 0
        files_ok = 0
        for index in range(5):
            url = (
                f"https://node.freeclashnode.com/uploads/{year_month}/"
                f"{index}-{compact}.txt"
            )
            try:
                response = http.get(url, headers=headers, timeout=20)
                response.raise_for_status()
                files_ok += 1
                decoded = decode_text(response.text)
                count = _count_uris(decoded)
                if count:
                    chunks.append(decoded)
                    uri_count += count
            except Exception as exc:
                errors.append(f"{compact} shard {index}: {str(exc)[:160]}")

        if uri_count:
            source_stats.append({
                "group": "freevmessnode",
                "url": "https://freev2raynodes.github.io/newly-discovered-nodes/",
                "ok": True,
                "date": day.isoformat(),
                "files_succeeded": files_ok,
                "uri_count": uri_count,
            })
            print(
                f"Fetched FreeVmessNode date {day.isoformat()}: "
                f"{uri_count} URI candidates from {files_ok}/5 files"
            )
            return "\n".join(chunks)

    source_stats.append({
        "group": "freevmessnode",
        "url": "https://freev2raynodes.github.io/newly-discovered-nodes/",
        "ok": False,
        "error": ("No dated V2Ray TXT shards yielded nodes. " + "; ".join(errors))[:500],
    })
    print("Source skipped: FreeVmessNode: no dated V2Ray TXT shards yielded nodes")
    return ""


def fetch_clashnode(http, headers, source_stats, decode_text):
    """Discover the latest dated article and fetch its V2Ray TXT shards."""
    from html import unescape
    from urllib.parse import urljoin

    home = "https://clashnode.net/free-node/"
    errors = []
    try:
        response = http.get(home, headers=headers, timeout=20)
        response.raise_for_status()
        html = unescape(response.text)
        article_paths = re.findall(
            r'''href=["']([^"'<>]+\.htm)["']''', html, flags=re.I
        )
        article_urls = []
        for path in article_paths:
            url = urljoin(home, path)
            if "clashnode.net/free-node/" in url and url not in article_urls:
                article_urls.append(url)
        for article_url in article_urls[:5]:
            try:
                page = http.get(article_url, headers=headers, timeout=20)
                page.raise_for_status()
                shard_urls = list(dict.fromkeys(re.findall(
                    r'https?://node\.clashnode\.net/uploads/\d{4}/\d{2}/\d+-\d{8}\.txt',
                    page.text
                )))
                chunks = []
                count = 0
                for shard_url in shard_urls:
                    try:
                        data = http.get(shard_url, headers=headers, timeout=20)
                        data.raise_for_status()
                        decoded = decode_text(data.text)
                        n = _count_uris(decoded)
                        if n:
                            chunks.append(decoded)
                            count += n
                    except Exception as exc:
                        errors.append(f"{shard_url}: {str(exc)[:120]}")
                if count:
                    source_stats.append({
                        "group": "clashnode",
                        "url": home, "ok": True, "article": article_url,
                        "subscription_files": len(shard_urls), "uri_count": count,
                    })
                    print(f"Fetched ClashNode article {article_url}: {count} URI candidates")
                    return "\n".join(chunks)
            except Exception as exc:
                errors.append(f"{article_url}: {str(exc)[:120]}")
    except Exception as exc:
        errors.append(f"homepage: {str(exc)[:160]}")
    source_stats.append({
        "group": "clashnode",
        "url": home, "ok": False,
        "error": ("No V2Ray TXT shards found. " + "; ".join(errors))[:500],
    })
    print("Source skipped: ClashNode: no V2Ray TXT shards found")
    return ""


def fetch_clashfreenode(http, headers, source_stats, decode_text):
    """Read the current V2Ray subscription URL from the live homepage."""
    home = "https://clashfreenode.com/"
    try:
        response = http.get(home, headers=headers, timeout=20)
        response.raise_for_status()
        match = re.search(
            r'https?://nodebus\.net/cfn/[A-Za-z0-9_-]+/\d{8}-v2ray\.txt',
            response.text
        )
        if not match:
            raise ValueError("No dated V2Ray subscription URL found on homepage")
        subscription_url = match.group(0)
        data = http.get(subscription_url, headers=headers, timeout=30)
        data.raise_for_status()
        decoded = decode_text(data.text)
        count = _count_uris(decoded)
        if not count:
            raise ValueError("Downloaded V2Ray subscription contains no supported URI")
        source_stats.append({
            "group": "clashfreenode",
            "url": home, "ok": True, "subscription_url": subscription_url,
            "uri_count": count,
        })
        print(f"Fetched ClashFreeNode subscription: {count} URI candidates")
        return decoded
    except Exception as exc:
        source_stats.append({
            "group": "clashfreenode",
            "url": home, "ok": False, "error": str(exc)[:300]
        })
        print(f"Source skipped: ClashFreeNode: {exc}")
        return ""



def fetch_sfdr_daily(http, headers, fetch_subscription, source_stats):
    """Fetch date-rotating V2Ray TXT feed; retain YAML/JSON as separately tracked formats."""
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    today = datetime.now(ZoneInfo("Asia/Shanghai")).date()
    chunks = []
    for offset in range(3):
        day = today - timedelta(days=offset)
        stamp = day.strftime("%Y%m%d")
        base = f"https://sfdr.zaixianyouxi.dpdns.org/uploads/{day:%Y/%m}/{stamp}"
        text = fetch_subscription(base + ".txt", "sfdr_v2ray_txt", timeout=20)
        if text:
            chunks.append(text)
            break
    # These are distinct source formats. Record availability, but do not feed
    # Clash YAML or sing-box JSON through the V2Ray URI parser.
    for suffix, group in ((".yaml", "sfdr_clash_yaml"), (".json", "sfdr_singbox_json")):
        found_config = False
        last_url = None
        last_error = None
        for offset in range(3):
            day = today - timedelta(days=offset)
            stamp = day.strftime("%Y%m%d")
            url = f"https://sfdr.zaixianyouxi.dpdns.org/uploads/{day:%Y/%m}/{stamp}{suffix}"
            last_url = url
            try:
                response = http.get(url, headers=headers, timeout=15)
                response.raise_for_status()
                source_stats.append({
                    "group": group, "url": url, "ok": True,
                    "bytes": len(response.content), "uri_count": 0,
                    "ingested": False,
                    "note": "Fetched as a separate config format; not converted into original V2Ray share URIs.",
                })
                print(f"Fetched [{group}] config reference: {len(response.content)} bytes (not converted)")
                found_config = True
                break
            except Exception as exc:
                last_error = str(exc)[:200]
        if not found_config:
            source_stats.append({"group": group, "url": last_url, "ok": False, "error": last_error})
            print(f"Source skipped [{group}] {last_url}: {last_error}")
    return "\n".join(chunks)

