#!/usr/bin/env python3
"""Fetch public proxy subscriptions, keep TCP-reachable URI nodes, and export configs."""
import base64, gzip, ipaddress, json, os, re, socket, subprocess, tempfile, urllib.parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
import yaml
from proxy_check import check_proxies
from node_history import update_node_history

SOURCES = [
    "https://raw.githubusercontent.com/peasoft/NoMoreWalls/master/list.txt",
    "https://raw.githubusercontent.com/Pawdroid/Free-servers/main/sub",
    "https://raw.githubusercontent.com/mahdibland/V2RayAggregator/master/sub/sub_merge.txt",
    # Supplementary public Gist Base64 feed; only supported V2Ray URI schemes
    # are parsed, and every imported node must pass the same TCP + proxy checks.
    "https://gist.githubusercontent.com/shuaidaoya/9e5cf2749c0ce79932dd9229d9b4162b/raw/base64.txt",
]
TIMEOUT = 3
MAX_WORKERS = 64
SOURCE_STATS = []
UA = {"User-Agent": "Mozilla/5.0 subscription-updater/1.0"}

def decode_text(raw):
    raw = raw.strip()
    for candidate in (raw, raw + "=" * (-len(raw) % 4)):
        try:
            decoded = base64.b64decode(candidate).decode("utf-8", "ignore")
            if re.search(r"(vmess|vless|trojan|ss)://", decoded):
                return decoded
        except Exception:
            pass
    return raw

def fetch_freev2raynodes():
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
                response = requests.get(url, headers=UA, timeout=20)
                response.raise_for_status()
                files_ok += 1
                decoded = decode_text(response.text)
                count = sum(
                    decoded.count(prefix)
                    for prefix in ("vmess://", "vless://", "trojan://", "ss://")
                )
                if count:
                    chunks.append(decoded)
                    uri_count += count
            except Exception as exc:
                errors.append(f"{compact} shard {index}: {str(exc)[:160]}")

        if uri_count:
            SOURCE_STATS.append({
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

    SOURCE_STATS.append({
        "url": "https://freev2raynodes.github.io/newly-discovered-nodes/",
        "ok": False,
        "error": ("No dated V2Ray TXT shards yielded nodes. " + "; ".join(errors))[:500],
    })
    print("Source skipped: FreeVmessNode: no dated V2Ray TXT shards yielded nodes")
    return ""


def fetch_clashnode():
    """Discover the latest dated article and fetch its V2Ray TXT shards."""
    from html import unescape
    from urllib.parse import urljoin

    home = "https://clashnode.net/free-node/"
    errors = []
    try:
        response = requests.get(home, headers=UA, timeout=20)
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
                page = requests.get(article_url, headers=UA, timeout=20)
                page.raise_for_status()
                shard_urls = list(dict.fromkeys(re.findall(
                    r'https?://node\.clashnode\.net/uploads/\d{4}/\d{2}/\d+-\d{8}\.txt',
                    page.text
                )))
                chunks = []
                count = 0
                for shard_url in shard_urls:
                    try:
                        data = requests.get(shard_url, headers=UA, timeout=20)
                        data.raise_for_status()
                        decoded = decode_text(data.text)
                        n = sum(decoded.count(p) for p in ("vmess://", "vless://", "trojan://", "ss://"))
                        if n:
                            chunks.append(decoded)
                            count += n
                    except Exception as exc:
                        errors.append(f"{shard_url}: {str(exc)[:120]}")
                if count:
                    SOURCE_STATS.append({
                        "url": home, "ok": True, "article": article_url,
                        "subscription_files": len(shard_urls), "uri_count": count,
                    })
                    print(f"Fetched ClashNode article {article_url}: {count} URI candidates")
                    return "\n".join(chunks)
            except Exception as exc:
                errors.append(f"{article_url}: {str(exc)[:120]}")
    except Exception as exc:
        errors.append(f"homepage: {str(exc)[:160]}")
    SOURCE_STATS.append({
        "url": home, "ok": False,
        "error": ("No V2Ray TXT shards found. " + "; ".join(errors))[:500],
    })
    print("Source skipped: ClashNode: no V2Ray TXT shards found")
    return ""


def fetch_clashfreenode():
    """Read the current V2Ray subscription URL from the live homepage."""
    home = "https://clashfreenode.com/"
    try:
        response = requests.get(home, headers=UA, timeout=20)
        response.raise_for_status()
        match = re.search(
            r'https?://nodebus\.net/cfn/[A-Za-z0-9_-]+/\d{8}-v2ray\.txt',
            response.text
        )
        if not match:
            raise ValueError("No dated V2Ray subscription URL found on homepage")
        subscription_url = match.group(0)
        data = requests.get(subscription_url, headers=UA, timeout=30)
        data.raise_for_status()
        decoded = decode_text(data.text)
        count = sum(decoded.count(p) for p in ("vmess://", "vless://", "trojan://", "ss://"))
        if not count:
            raise ValueError("Downloaded V2Ray subscription contains no supported URI")
        SOURCE_STATS.append({
            "url": home, "ok": True, "subscription_url": subscription_url,
            "uri_count": count,
        })
        print(f"Fetched ClashFreeNode subscription: {count} URI candidates")
        return decoded
    except Exception as exc:
        SOURCE_STATS.append({"url": home, "ok": False, "error": str(exc)[:300]})
        print(f"Source skipped: ClashFreeNode: {exc}")
        return ""


def _fetch_named_subscription(url, group, timeout=15):
    try:
        response = requests.get(url, headers=UA, timeout=timeout)
        response.raise_for_status()
        decoded = decode_text(response.text)
        count = sum(decoded.count(prefix) for prefix in ("vmess://", "vless://", "trojan://", "ss://"))
        SOURCE_STATS.append({
            "group": group, "url": url, "ok": True,
            "bytes": len(response.content), "uri_count": count,
            "ingested": bool(count),
        })
        print(f"Fetched [{group}] {url}: {count} supported URI candidates")
        return decoded if count else ""
    except Exception as exc:
        SOURCE_STATS.append({"group": group, "url": url, "ok": False, "error": str(exc)[:240]})
        print(f"Source skipped [{group}] {url}: {exc}")
        return ""


def _extract_candidate_urls(html, base_url, limit=8):
    from html import unescape
    from urllib.parse import urljoin, urlparse
    text = unescape(html)
    raw = re.findall(r'''https?://[^\s"'<>\\]+''', text, flags=re.I)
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


def _fetch_page_discovered(group, homepage, limit=8, article_mode=False):
    from urllib.parse import urljoin
    try:
        response = requests.get(homepage, headers=UA, timeout=15)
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
                article_response = requests.get(articles[0], headers=UA, timeout=15)
                article_response.raise_for_status()
                page_text = article_response.text
                page_url = articles[0]
        urls = _extract_candidate_urls(page_text, page_url, limit=limit)
        SOURCE_STATS.append({
            "group": group, "url": homepage, "ok": bool(urls),
            "discovery_ok": True,
            "article": page_url if page_url != homepage else None,
            "discovered_subscription_count": len(urls),
            "ingested": False,
        })
        if not urls:
            print(f"No V2Ray text subscriptions discovered for [{group}]")
            return ""
        chunks = []
        # Bound total downloads and run them concurrently to keep the workflow
        # inside its 20-minute execution budget.
        with ThreadPoolExecutor(max_workers=8) as pool:
            chunks = list(pool.map(lambda url: _fetch_named_subscription(url, group), urls))
        return "\n".join(chunk for chunk in chunks if chunk)
    except Exception as exc:
        SOURCE_STATS.append({"group": group, "url": homepage, "ok": False, "error": str(exc)[:240]})
        print(f"Source page skipped [{group}] {homepage}: {exc}")
        return ""


def _fetch_reference_config(url, group):
    try:
        response = requests.get(url, headers=UA, timeout=15)
        response.raise_for_status()
        SOURCE_STATS.append({
            "group": group, "url": url, "ok": True,
            "bytes": len(response.content), "uri_count": 0,
            "ingested": False,
            "note": "Configuration format retained as a separately tracked source; not converted to V2Ray share URIs.",
        })
        print(f"Fetched [{group}] config reference: {len(response.content)} bytes (not converted)")
    except Exception as exc:
        SOURCE_STATS.append({"group": group, "url": url, "ok": False, "error": str(exc)[:200]})
        print(f"Source skipped [{group}] {url}: {exc}")


def fetch_sfdr_daily():
    """Fetch date-rotating V2Ray TXT feed; retain YAML/JSON as separately tracked formats."""
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    today = datetime.now(ZoneInfo("Asia/Shanghai")).date()
    chunks = []
    for offset in range(3):
        day = today - timedelta(days=offset)
        stamp = day.strftime("%Y%m%d")
        base = f"https://sfdr.zaixianyouxi.dpdns.org/uploads/{day:%Y/%m}/{stamp}"
        text = _fetch_named_subscription(base + ".txt", "sfdr_v2ray_txt", timeout=20)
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
                response = requests.get(url, headers=UA, timeout=15)
                response.raise_for_status()
                SOURCE_STATS.append({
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
            SOURCE_STATS.append({"group": group, "url": last_url, "ok": False, "error": last_error})
            print(f"Source skipped [{group}] {last_url}: {last_error}")
    return "\n".join(chunks)



def fetch_telegram_public_channel(channel="freeVPNjd", max_pages=4):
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
            response = requests.get(url, headers=UA, timeout=20)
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
    SOURCE_STATS.append({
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



def fetch_all():
    chunks = []
    # Existing maintained URI feeds.
    for url in SOURCES:
        try:
            response = requests.get(url, headers=UA, timeout=20)
            response.raise_for_status()
            decoded = decode_text(response.text)
            count = sum(decoded.count(prefix) for prefix in ("vmess://", "vless://", "trojan://", "ss://"))
            chunks.append(decoded)
            SOURCE_STATS.append({"group": "existing_core", "url": url, "ok": True, "bytes": len(response.content), "uri_count": count, "ingested": bool(count)})
            print(f"Fetched [existing_core] {url}: {count} URI candidates")
        except Exception as exc:
            SOURCE_STATS.append({"group": "existing_core", "url": url, "ok": False, "error": str(exc)[:240]})
            print(f"Source skipped: {url}: {exc}")

    # Direct Base64 V2Ray feed and its separate Clash config counterpart.
    _fetch_reference_config(
        "https://raw.githubusercontent.com/zhuhaiuk/free-nodes/main/clash_config.yaml",
        "zhuhaiuk_clash_yaml",
    )
    direct = _fetch_named_subscription(
        "https://raw.githubusercontent.com/zhuhaiuk/free-nodes/main/nodes.txt",
        "zhuhaiuk_v2ray_base64",
    )
    if direct:
        chunks.append(direct)

    # Websites are kept as independent source groups. Their pages are queried
    # each run so rotating daily links are not hard-coded.
    page_sources = [
        ("zhaotizi_freeclash", "https://freeclash.zhaotizi.best/nodes", 8, True),
        ("jichangfast_public_sources", "https://jichangfast.com/free-nodes/", 8, False),
        ("jiedianleida_site", "https://jiedianleida.com/", 6, False),
        ("clashmint_site", "https://clashmint.com/", 6, False),
    ]
    for group, homepage, limit, article_mode in page_sources:
        found = _fetch_page_discovered(group, homepage, limit, article_mode)
        if found:
            chunks.append(found)

    telegram_channels = [
        "freeVPNjd",
        "clashv8",
        "v6165",
        "j5257",
        "mfjdfx6",
        "fxfxfxfxf66",
        "hgwzcd",
        "ProxyMTProting",
        "jisou_mfdl_dnyxw_TGdl",
        "hymfdl",
        "hymfdl1",
        "gaosudaili188",
        "oneproxy_top",
        "VPNProxyFree67",
        "xsygsdl",
    ]
    for telegram_channel in telegram_channels:
        telegram_text = fetch_telegram_public_channel(telegram_channel, max_pages=4)
        if telegram_text:
            chunks.append(telegram_text)

    sfdr = fetch_sfdr_daily()
    if sfdr:
        chunks.append(sfdr)

    dynamic_text = fetch_freev2raynodes()
    if dynamic_text:
        chunks.append(dynamic_text)
    for fetcher in (fetch_clashnode, fetch_clashfreenode):
        dynamic_text = fetcher()
        if dynamic_text:
            chunks.append(dynamic_text)
    if not any(item["ok"] and item.get("uri_count", 0) > 0 for item in SOURCE_STATS):
        raise RuntimeError("No source yielded supported V2Ray URI candidates; refusing to publish empty output.")
    return "\n".join(chunks)

def parse_uri(uri):
    uri = uri.strip()
    if uri.startswith("vmess://"):
        token = uri[8:].split("#", 1)[0]
        data = json.loads(base64.b64decode(token + "=" * (-len(token) % 4)))
        node = {"type":"vmess", "name":urllib.parse.unquote(uri.split("#",1)[1]) if "#" in uri else data.get("ps","vmess"),
                "server":data["add"], "port":int(data["port"]), "uuid":data["id"],
                "alterId":int(data.get("aid",0)), "cipher":data.get("scy","auto"),
                "tls":data.get("tls") == "tls", "network":data.get("net","tcp")}
        if node["network"] == "ws":
            node["ws_path"] = data.get("path", "")
            node["ws_host"] = data.get("host", "")
        return node
    if uri.startswith("vless://") or uri.startswith("trojan://"):
        u = urllib.parse.urlsplit(uri)
        q = urllib.parse.parse_qs(u.query)
        kind = u.scheme
        security = q.get("security", [""])[0]
        node = {"type":kind, "name":urllib.parse.unquote(u.fragment or kind),
                "server":u.hostname, "port":u.port, "tls":security in ("tls","reality")}
        if kind == "vless":
            node["uuid"] = urllib.parse.unquote(u.username or "")
            if q.get("flow"): node["flow"] = q["flow"][0]
        else:
            node["password"] = urllib.parse.unquote(u.username or "")
        network = q.get("type", ["tcp"])[0]
        if network and network != "tcp": node["network"] = network
        if q.get("sni"): node["servername"] = q["sni"][0]
        if q.get("alpn"): node["alpn"] = q["alpn"][0].split(",")
        if q.get("fp"): node["fingerprint"] = q["fp"][0]
        if security == "reality":
            node["reality"] = {"enabled": True}
            if q.get("pbk"): node["reality"]["public_key"] = q["pbk"][0]
            if q.get("sid"): node["reality"]["short_id"] = q["sid"][0]
        if network == "ws":
            node["ws_path"] = q.get("path", [""])[0]
            node["ws_host"] = q.get("host", [""])[0]
        if network == "grpc":
            node["grpc_service_name"] = q.get("serviceName", [""])[0]
        return node
    if uri.startswith("ss://"):
        body, _, fragment = uri[5:].partition("#")
        # SIP003 plugin parameters change the actual proxy transport. Do not
        # silently discard them and test/export a different, incomplete node.
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(uri).query)
        if "plugin" in query:
            raise ValueError("Shadowsocks SIP003 plugin URI is not supported by this tester")
        body = body.split("?",1)[0]
        if "@" not in body:
            decoded = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)).decode()
            body = decoded
        auth, host = body.rsplit("@",1)
        if ":" not in auth:
            auth = base64.urlsafe_b64decode(auth + "=" * (-len(auth) % 4)).decode()
        cipher, password = auth.split(":",1)
        server, port = host.rsplit(":",1)
        return {"type":"ss", "name":urllib.parse.unquote(fragment or "ss"), "server":server.strip("[]"),
                "port":int(port), "cipher":urllib.parse.unquote(cipher),
                "password":urllib.parse.unquote(password)}
    return None

def reachable(n):
    try:
        with socket.create_connection((n["server"], int(n["port"])), timeout=TIMEOUT):
            return True
    except Exception:
        return False

def singbox(n):
    kind = n["type"]
    # sing-box uses the outbound type name "shadowsocks" (not the URI scheme "ss").
    outbound_type = "shadowsocks" if kind == "ss" else kind
    out = {"type":outbound_type, "tag":n["name"], "server":n["server"], "server_port":n["port"]}
    for key in ("uuid", "password", "flow"):
        if key in n:
            out[key] = n[key]
    if kind == "vmess":
        out["security"] = n.get("cipher", "auto")
        out["alter_id"] = n.get("alterId", 0)
    elif kind == "ss":
        # sing-box names the Shadowsocks cipher field "method", not "cipher".
        out["method"] = n["cipher"]
    if n.get("tls"):
        out["tls"] = {"enabled":True}
        if n.get("servername"): out["tls"]["server_name"] = n["servername"]
        if n.get("alpn"): out["tls"]["alpn"] = n["alpn"]
        if n.get("reality"): out["tls"]["reality"] = n["reality"]
        if n.get("fingerprint"): out["tls"]["utls"] = {"enabled":True, "fingerprint":n["fingerprint"]}
    if n.get("network") == "ws":
        out["transport"] = {"type":"ws"}
        if n.get("ws_path"): out["transport"]["path"] = n["ws_path"]
        if n.get("ws_host"): out["transport"]["headers"] = {"Host":n["ws_host"]}
    elif n.get("network") == "grpc":
        out["transport"] = {"type":"grpc"}
        if n.get("grpc_service_name"): out["transport"]["service_name"] = n["grpc_service_name"]
    return out

def load_geoip_reader():
    """Load the current monthly DB-IP Country Lite database; fail open if unavailable."""
    try:
        import maxminddb
        now = __import__("datetime").datetime.now(__import__("datetime").timezone.utc)
        url = f"https://download.db-ip.com/free/dbip-country-lite-{now:%Y-%m}.mmdb.gz"
        response = requests.get(url, headers=UA, timeout=90)
        response.raise_for_status()
        with tempfile.NamedTemporaryFile(prefix="dbip-country-", suffix=".mmdb", delete=False) as handle:
            database_path = handle.name
            with gzip.GzipFile(fileobj=__import__("io").BytesIO(response.content)) as compressed:
                while chunk := compressed.read(1024 * 1024):
                    handle.write(chunk)
        return maxminddb.open_database(database_path), database_path, url
    except Exception as exc:
        print(f"GeoIP database unavailable; country classification skipped: {exc}")
        return None, None, None


def lookup_country(reader, server, cache):
    """Resolve a node endpoint to an IP and look up its country without trusting its label."""
    if not reader:
        return None, None
    if server not in cache:
        try:
            try:
                addresses = [str(ipaddress.ip_address(server))]
            except ValueError:
                addresses = sorted({
                    item[4][0] for item in socket.getaddrinfo(server, None, type=socket.SOCK_STREAM)
                })
            result = (None, None)
            for address in addresses:
                ip = ipaddress.ip_address(address)
                if not ip.is_global:
                    continue
                record = reader.get(address) or {}
                country = record.get("country", {})
                code = country.get("iso_code")
                if code:
                    result = (code, country.get("names", {}).get("en"))
                    break
            cache[server] = result
        except Exception:
            cache[server] = (None, None)
    return cache[server]

def resolve_public_ipv4(server, timeout=2):
    """Resolve a hostname with a hard subprocess timeout; return sorted public IPv4s."""
    try:
        result = subprocess.run(
            ["getent", "ahostsv4", server],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, timeout=timeout, check=False,
        )
        addresses = set()
        if result.returncode == 0:
            for line in result.stdout.splitlines():
                fields = line.split()
                if not fields:
                    continue
                try:
                    address = ipaddress.ip_address(fields[0])
                    if address.version == 4 and address.is_global:
                        addresses.add(str(address))
                except ValueError:
                    continue
        return sorted(addresses)
    except (OSError, subprocess.SubprocessError):
        return []


def main():
    text = fetch_all()
    uris = re.findall(r"(?:vmess|vless|trojan|ss)://[^\\s<>]+", text, flags=re.I)
    candidates, seen = [], set()
    for uri in uris:
        clean_uri = uri.rstrip(",;")
        try:
            n = parse_uri(clean_uri)
            if not n or not n.get("server") or not n.get("port"):
                continue
            # Keep distinct configurations on the same endpoint: cipher,
            # transport, TLS/SNI, flow and Reality credentials can all matter.
            reality = n.get("reality", {})
            key = (
                n["type"], n["server"], n["port"],
                n.get("uuid") or n.get("password") or "",
                n.get("cipher", ""), n.get("network", "tcp"),
                n.get("tls", False), n.get("servername", ""),
                n.get("flow", ""), n.get("ws_path", ""), n.get("ws_host", ""),
                n.get("grpc_service_name", ""), n.get("fingerprint", ""),
                tuple(n.get("alpn", [])),
                reality.get("public_key", ""), reality.get("short_id", ""),
            )
            if key in seen:
                continue
            seen.add(key)
            candidates.append((n, clean_uri))
        except Exception:
            continue

    # Stage 1: TCP reachability. Stage 2: real proxy request through sing-box.
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        tcp_results = list(pool.map(reachable, (node for node, _ in candidates)))
    tcp_candidates = [item for item, ok in zip(candidates, tcp_results) if ok]
    if not tcp_candidates:
        raise RuntimeError(
            f"No TCP-reachable nodes found from {len(uris)} URI candidates; "
            "refusing to overwrite the last published subscriptions."
        )

    # Load GeoIP before sampling. Literal IPs are classified directly; a bounded,
    # rotating set of hostnames is resolved with a hard subprocess timeout so
    # domain-based Japanese endpoints are not systematically omitted.
    geo_reader, geo_path, geo_url = load_geoip_reader()
    geo_cache = {}
    tcp_country_codes = {}
    slot = int(__import__("time").time() // (6 * 3600))
    if geo_reader:
        hostname_nodes = {}
        for node, _uri in tcp_candidates:
            server = node["server"]
            try:
                ipaddress.ip_address(server)
                code, _name = lookup_country(geo_reader, server, geo_cache)
                if code:
                    tcp_country_codes[id(node)] = code
            except ValueError:
                hostname_nodes.setdefault(server, node)
        dns_host_limit = 500
        host_order = sorted(hostname_nodes, key=lambda host: __import__("hashlib").sha256(host.encode("utf-8")).digest())
        dns_batch_count = max(1, (len(host_order) + dns_host_limit - 1) // dns_host_limit)
        dns_batch_index = slot % dns_batch_count
        dns_start = dns_batch_index * dns_host_limit
        dns_selected_hosts = host_order[dns_start:dns_start + dns_host_limit]
        def classify_hostname(host):
            addresses = resolve_public_ipv4(host)
            found = []
            for address in addresses:
                code, _name = lookup_country(geo_reader, address, geo_cache)
                if code:
                    found.append(code)
            return host, ("JP" if "JP" in found else (found[0] if found else None))
        with ThreadPoolExecutor(max_workers=32) as pool:
            for host, code in pool.map(classify_hostname, dns_selected_hosts):
                if code:
                    for node, _uri in tcp_candidates:
                        if node["server"] == host:
                            tcp_country_codes[id(node)] = code
    else:
        dns_host_limit = 500
        dns_batch_count = 1
        dns_batch_index = 0
        dns_selected_hosts = []

    # Reserve up to 100 of the 400 proxy tests for Japan endpoints on every
    # six-hour run. Remaining capacity rotates across all non-Japan candidates.
    # If Japan has more than 100 candidates, its own hash-stable batches rotate.
    test_limit = min(400, len(tcp_candidates))
    jp_priority_limit = min(100, test_limit)
    jp_candidates = [item for item in tcp_candidates if tcp_country_codes.get(id(item[0])) == "JP"]
    other_candidates = [item for item in tcp_candidates if tcp_country_codes.get(id(item[0])) != "JP"]
    hash_key = lambda item: __import__("hashlib").sha256(item[1].encode("utf-8")).digest()
    jp_order = sorted(jp_candidates, key=hash_key)
    if len(jp_order) > jp_priority_limit:
        jp_start = (slot * jp_priority_limit) % len(jp_order)
        jp_selected = (jp_order + jp_order)[jp_start:jp_start + jp_priority_limit]
    else:
        jp_selected = jp_order
    remaining_limit = test_limit - len(jp_selected)
    other_order = sorted(other_candidates, key=hash_key)
    batch_count = max(1, (len(other_order) + max(1, remaining_limit) - 1) // max(1, remaining_limit))
    batch_index = slot % batch_count
    batch_start = batch_index * remaining_limit if remaining_limit else 0
    general_selected = other_order[batch_start:batch_start + remaining_limit] if remaining_limit else []
    selected = jp_selected + general_selected
    print("Japan priority sampling: " + json.dumps({
        "jp_candidates": len(jp_candidates),
        "jp_selected": len(jp_selected),
        "jp_test_limit": jp_priority_limit,
        "general_selected": len(general_selected),
        "general_batch": f"{batch_index + 1}/{batch_count}",
    }, ensure_ascii=False, sort_keys=True))
    proxy_results = check_proxies([singbox(node) for node, _ in selected])
    # Independently re-test first-pass Japanese successes. Only retain JP nodes
    # that pass both rounds; use the median of the two request latencies.
    jp_indices = [
        index for index, ((node, _uri), (ok, _latency)) in enumerate(zip(selected, proxy_results))
        if tcp_country_codes.get(id(node)) == "JP" and ok
    ]
    jp_repeat_results = check_proxies([singbox(selected[index][0]) for index in jp_indices]) if jp_indices else []
    jp_repeat_ok = 0
    for index, (repeat_ok, repeat_latency) in zip(jp_indices, jp_repeat_results):
        first_ok, first_latency = proxy_results[index]
        if repeat_ok:
            jp_repeat_ok += 1
            samples = sorted(value for value in (first_latency, repeat_latency) if value is not None)
            combined_latency = round(samples[len(samples) // 2], 1) if samples else None
            proxy_results[index] = (True, combined_latency)
        else:
            proxy_results[index] = (False, None)
    print("Japan stability verification: " + json.dumps({
        "first_pass_jp": len(jp_indices),
        "repeat_pass_jp": jp_repeat_ok,
        "repeat_tested": len(jp_indices),
        "required_successes": 2
    }, ensure_ascii=False, sort_keys=True))
    # Break down end-to-end results by protocol and retain measured HTTPS latency.
    protocol_diagnostics = {}
    measured = []
    for (node, uri), (is_usable, latency_ms) in zip(selected, proxy_results):
        item = protocol_diagnostics.setdefault(node["type"], {"tested": 0, "usable": 0})
        item["tested"] += 1
        item["usable"] += int(is_usable)
        if is_usable:
            measured.append((node, uri, latency_ms))
    print("Proxy test protocol diagnostics: " + json.dumps(protocol_diagnostics, ensure_ascii=False, sort_keys=True))
    # Fastest measured nodes appear first in V2Ray-compatible subscriptions.
    measured.sort(key=lambda item: item[2] if item[2] is not None else float("inf"))
    nodes = [node for node, _, _ in measured]
    valid_uris = [uri for _, uri, _ in measured]
    Path("output").mkdir(parents=True, exist_ok=True)
    history, stable_uris, stability_summary = update_node_history(selected, proxy_results)
    if history is not None:
        Path("output/node-history.json").write_text(
            json.dumps(history, ensure_ascii=False, separators=(",", ":")) + "\n",
            encoding="utf-8",
        )
        stable_set = set(stable_uris)
        stable_ordered = [uri for uri in valid_uris if uri in stable_set]
        if stable_ordered:
            stable_payload = base64.b64encode("\n".join(stable_ordered).encode("utf-8")).decode("ascii") + "\n"
            Path("output/stable.txt").write_text(stable_payload, encoding="utf-8")
        else:
            Path("output/stable.txt").unlink(missing_ok=True)
    if not nodes:
        raise RuntimeError(
            f"No end-to-end proxy tests passed among {len(selected)} TCP-reachable nodes; "
            "refusing to overwrite the last published subscriptions."
        )

    # Country labels are derived from the node endpoint IP, never from user-supplied
    # node names. Reuse the GeoIP reader/cache loaded for Japan-aware sampling.
    country_results = [lookup_country(geo_reader, n["server"], geo_cache) for n in nodes]
    if geo_reader:
        geo_reader.close()
    if geo_path:
        try:
            os.unlink(geo_path)
        except OSError:
            pass
    country_counts = {}
    for code, _ in country_results:
        if code:
            country_counts[code] = country_counts.get(code, 0) + 1
    print("GeoIP country coverage: " + json.dumps({
        "classified": sum(1 for code, _ in country_results if code),
        "unclassified": sum(1 for code, _ in country_results if not code),
        "countries": country_counts
    }, ensure_ascii=False, sort_keys=True))

    Path("output").mkdir(exist_ok=True)
    proxies = []
    for n in nodes:
        p = {k:v for k,v in n.items() if k != "name"}
        p["name"] = n["name"]
        p["udp"] = True
        if n["type"] in ("vmess","vless","trojan"): p["tls"] = bool(n.get("tls"))
        proxies.append(p)
    clash = {"port":7890, "socks-port":7891, "allow-lan":False, "mode":"rule",
             "log-level":"warning", "proxies":proxies,
             "proxy-groups":[{"name":"🚀 节点选择","type":"select","proxies":[p["name"] for p in proxies] + ["DIRECT"]}],
             "rules":["MATCH,🚀 节点选择"]}
    Path("output/clash.yaml").write_text(yaml.safe_dump(clash, allow_unicode=True, sort_keys=False), encoding="utf-8")
    sb = {"log":{"level":"warn"}, "outbounds":[singbox(n) for n in nodes] +
          [{"type":"selector","tag":"节点选择","outbounds":[n["name"] for n in nodes]+["direct"]},
           {"type":"direct","tag":"direct"}],
          "route":{"final":"节点选择"}}
    Path("output/singbox.json").write_text(json.dumps(sb, ensure_ascii=False, indent=2), encoding="utf-8")
    # Export v2rayNG-compatible Base64 subscriptions grouped by GeoIP country.
    # This dedicated generated namespace leaves all existing repository files untouched.
    country_dir = Path("output/by-country/v2ray")
    country_dir.mkdir(parents=True, exist_ok=True)
    country_uri_groups = {}
    for uri, (code, _country_name) in zip(valid_uris, country_results):
        if code and re.fullmatch(r"[A-Z]{2}", code):
            country_uri_groups.setdefault(code, []).append(uri)
    for old_file in country_dir.glob("*.txt"):
        old_file.unlink()
    for code, uris_for_country in sorted(country_uri_groups.items()):
        country_payload = base64.b64encode("\n".join(uris_for_country).encode("utf-8")).decode("ascii") + "\n"
        (country_dir / f"{code}.txt").write_text(country_payload, encoding="utf-8")

    # Export latency tiers using measured end-to-end HTTPS proxy latency.
    latency_dir = Path("output/by-latency/v2ray")
    latency_dir.mkdir(parents=True, exist_ok=True)
    for old_file in latency_dir.glob("*.txt"):
        old_file.unlink()
    latency_thresholds = {"low_max_ms": 300, "medium_max_ms": 800}
    latency_uri_groups = {"low": [], "medium": [], "high": []}
    latency_tier_by_uri = {}
    latency_unmeasured_count = 0
    for node, uri, latency_ms in measured:
        if latency_ms is None:
            latency_unmeasured_count += 1
            continue
        if latency_ms <= latency_thresholds["low_max_ms"]:
            tier = "low"
        elif latency_ms <= latency_thresholds["medium_max_ms"]:
            tier = "medium"
        else:
            tier = "high"
        latency_uri_groups[tier].append(uri)
        latency_tier_by_uri[uri] = tier
    for tier, tier_uris in latency_uri_groups.items():
        if tier_uris:
            payload = base64.b64encode("\n".join(tier_uris).encode("utf-8")).decode("ascii") + "\n"
            (latency_dir / f"{tier}.txt").write_text(payload, encoding="utf-8")
    latency_tier_counts = {tier: len(items) for tier, items in latency_uri_groups.items()}

    raw = "\n".join(valid_uris).encode()
    encoded = base64.b64encode(raw).decode() + "\n"
    Path("output/all.txt").write_text(encoded, encoding="utf-8")
    Path("output/v2ray-base64.txt").write_text(encoded, encoding="utf-8")
    checked_at = __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat()
    # Keep source collection organized by acquisition method, independently of
    # the protocol/config format returned by each source.
    website_groups = {
        "zhaotizi_freeclash", "jichangfast_public_sources",
        "jiedianleida_site", "clashmint_site",
    }
    dynamic_file_groups = {"freevmessnode", "clashnode", "clashfreenode"}
    config_groups = {"zhuhaiuk_clash_yaml", "sfdr_clash_yaml", "sfdr_singbox_json"}
    for source in SOURCE_STATS:
        group = source.get("group", "")
        if group == "telegram_public_channel":
            source["category"] = "Telegram频道"
        elif group in website_groups:
            source["category"] = "网页采集"
        elif group in config_groups:
            source["category"] = "配置参考"
        elif group in dynamic_file_groups or any(
            domain in source.get("url", "")
            for domain in ("freev2raynodes.github.io", "clashnode.net", "clashfreenode.com")
        ):
            source["category"] = "动态文件源"
        elif source.get("url", "").startswith(("http://", "https://")) and group not in ("existing_core", "zhuhaiuk_v2ray_base64", "sfdr_v2ray_txt"):
            source["category"] = "网页采集"
        else:
            source["category"] = "订阅直连"
    source_category_counts = {}
    for source in SOURCE_STATS:
        category = source["category"]
        stats = source_category_counts.setdefault(category, {"sources": 0, "succeeded": 0, "uri_candidates": 0})
        stats["sources"] += 1
        stats["succeeded"] += int(bool(source.get("ok")))
        stats["uri_candidates"] += int(source.get("uri_count", 0))
    manifest = {
        "checked_at": checked_at,
        "sources_configured": len(SOURCE_STATS),
        "sources_succeeded": sum(1 for item in SOURCE_STATS if item["ok"]),
        "source_details": SOURCE_STATS,
        "source_category_counts": source_category_counts,
        "fetched_uri_count": len(uris),
        "unique_tcp_reachable_count": len(tcp_candidates),
        "proxy_tested_count": len(selected),
        "proxy_usable_count": len(nodes),
        "proxy_test_limit_per_run": test_limit,
        "proxy_test_rotation": "stable_uri_sha256_batches",
        "proxy_test_batch_index": batch_index + 1,
        "proxy_test_batch_count": batch_count,
        "jp_priority_candidate_count": len(jp_candidates),
        "jp_priority_tested_count": len(jp_selected),
        "jp_priority_test_limit": jp_priority_limit,
        "jp_repeat_tested_count": len(jp_indices),
        "jp_repeat_usable_count": jp_repeat_ok,
        "dns_hostname_candidate_count": len(hostname_nodes) if geo_reader else 0,
        "dns_hostname_tested_count": len(dns_selected_hosts),
        "dns_hostname_batch_index": dns_batch_index + 1,
        "dns_hostname_batch_count": dns_batch_count,
        "dns_hostname_batch_limit": dns_host_limit,
        "protocol_counts": {kind: sum(1 for n in nodes if n["type"] == kind)
                            for kind in ("vmess", "vless", "trojan", "ss")},
        "latency_measurement": "curl HTTPS elapsed time in milliseconds; Japanese nodes require two successful independent checks and report the median; indicative only",
        "latency_tier_thresholds_ms": latency_thresholds,
        "latency_tier_counts": latency_tier_counts,
        "latency_unmeasured_count": latency_unmeasured_count,
        "geoip_source": {
            "name": "DB-IP IP to Country Lite",
            "url": "https://db-ip.com/db/download/ip-to-country-lite",
            "database_url": geo_url,
            "license": "CC BY 4.0",
            "attribution": "IP Geolocation by DB-IP.com",
            "accuracy_note": "Country-level IP geolocation is approximate; VPN exit IP location may differ from provider labels."
        } if geo_url else {"status": "unavailable; country fields omitted"},
        "country_counts": country_counts,
        "country_subscription_counts": {code: len(items) for code, items in sorted(country_uri_groups.items())},
        "country_classified_count": sum(1 for code, _ in country_results if code),
        "stability_tracking": stability_summary,
        "node_metrics": [
            {
                "name": n["name"], "protocol": n["type"], "server": n["server"],
                "latency_ms": latency,
                **({"latency_tier": latency_tier_by_uri[valid_uris[i]]} if valid_uris[i] in latency_tier_by_uri else {}),
                **({"country_code": country_results[i][0], "country_name": country_results[i][1]}
                   if country_results[i][0] else {})
            }
            for i, (n, _, latency) in enumerate(measured)
        ],
        "note": "Proxy-usable means a sing-box outbound passed HTTPS checks through a local SOCKS5 inbound. Japanese nodes must pass two independent checks; other nodes pass one. Latency is not a sustained speed test. Tests cover a rotating slice; this is not a privacy or anonymity audit."
    }
    Path("output/manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    Path("output/status.json").write_text(json.dumps({
        "updated_at": checked_at, "status": "success",
        "candidate_count": len(uris), "tcp_reachable_count": len(tcp_candidates),
        "proxy_tested_count": len(selected), "proxy_usable_count": len(nodes),
        "sources_succeeded": manifest["sources_succeeded"],
        "protocol_counts": manifest["protocol_counts"]
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    with open("output/clash.yaml", encoding="utf-8") as handle:
        checked_clash = yaml.safe_load(handle)
    with open("output/singbox.json", encoding="utf-8") as handle:
        checked_singbox = json.load(handle)
    if not checked_clash or len(checked_clash.get("proxies", [])) != len(nodes):
        raise RuntimeError("Generated Clash config failed structural validation.")
    if not checked_singbox or len(checked_singbox.get("outbounds", [])) < len(nodes):
        raise RuntimeError("Generated sing-box config failed structural validation.")
    if Path("output/node-history.json").is_file():
        with open("output/node-history.json", encoding="utf-8") as handle:
            history_check = json.load(handle)
        if history_check.get("schema_version") != 1 or not isinstance(history_check.get("nodes"), dict):
            raise RuntimeError("Node history artifact failed structural validation.")
    if Path("output/stable.txt").is_file():
        stable_text = Path("output/stable.txt").read_text(encoding="utf-8").strip()
        stable_uris = base64.b64decode(stable_text, validate=True).decode("utf-8").splitlines()
        if not stable_uris or any(uri not in valid_uris for uri in stable_uris):
            raise RuntimeError("Stable subscription contains a URI not currently proxy-tested.")
        if len(stable_uris) != manifest["stability_tracking"].get("stable_subscription_count", 0):
            raise RuntimeError("Stable subscription count does not match manifest.")
    for filename in ("all.txt", "v2ray-base64.txt", "manifest.json", "status.json"):
        if not Path("output", filename).is_file() or Path("output", filename).stat().st_size == 0:
            raise RuntimeError(f"Generated artifact missing or empty: {filename}")

    # v2rayNG consumes the original V2Ray share URIs in a Base64 subscription.
    # Verify decoding and exact URI preservation before anything is published.
    encoded_text = Path("output/all.txt").read_text(encoding="utf-8").strip()
    try:
        decoded_text = base64.b64decode(encoded_text, validate=True).decode("utf-8")
    except Exception as exc:
        raise RuntimeError(f"V2Ray Base64 subscription failed strict decoding: {exc}") from exc
    decoded_uris = decoded_text.splitlines()
    if decoded_uris != valid_uris:
        mismatch_index = next(
            (i for i, pair in enumerate(zip(decoded_uris, valid_uris)) if pair[0] != pair[1]),
            min(len(decoded_uris), len(valid_uris)),
        )
        import hashlib
        decoded_sample = decoded_uris[mismatch_index] if mismatch_index < len(decoded_uris) else ""
        valid_sample = valid_uris[mismatch_index] if mismatch_index < len(valid_uris) else ""
        print("Subscription validation mismatch: " + json.dumps({
            "decoded_count": len(decoded_uris),
            "expected_count": len(valid_uris),
            "first_mismatch_index": mismatch_index,
            "decoded_length": len(decoded_sample),
            "expected_length": len(valid_sample),
            "decoded_sha256": hashlib.sha256(decoded_sample.encode("utf-8")).hexdigest() if decoded_sample else None,
            "expected_sha256": hashlib.sha256(valid_sample.encode("utf-8")).hexdigest() if valid_sample else None,
            "decoded_prefix": decoded_sample[:12],
            "expected_prefix": valid_sample[:12],
        }, ensure_ascii=False))
        raise RuntimeError("V2Ray Base64 subscription does not exactly match the proxy-tested original URIs.")
    if any(not uri.startswith(("vmess://", "vless://", "trojan://", "ss://")) for uri in decoded_uris):
        raise RuntimeError("V2Ray Base64 subscription contains an unsupported URI scheme.")
    if Path("output/v2ray-base64.txt").read_bytes() != Path("output/all.txt").read_bytes():
        raise RuntimeError("Legacy V2Ray subscription alias differs from all.txt.")
    if len(decoded_uris) != len(nodes):
        raise RuntimeError("V2Ray Base64 subscription node count does not match proxy-tested nodes.")
    for country_file in sorted(country_dir.glob("*.txt")):
        country_decoded = base64.b64decode(country_file.read_text(encoding="utf-8").strip(), validate=True).decode("utf-8").splitlines()
        if not country_decoded or any(uri not in valid_uris for uri in country_decoded):
            raise RuntimeError(f"Country subscription contains invalid or untested URIs: {country_file.name}")
        if len(country_decoded) != manifest["country_subscription_counts"].get(country_file.stem, 0):
            raise RuntimeError(f"Country subscription count mismatch: {country_file.name}")
    print(f"Validated {len(list(country_dir.glob('*.txt')))} country-specific v2rayNG subscriptions.")

    tier_membership = []
    for tier_file in sorted(latency_dir.glob("*.txt")):
        if tier_file.stem not in ("low", "medium", "high"):
            raise RuntimeError(f"Unexpected latency tier file: {tier_file.name}")
        tier_decoded = base64.b64decode(tier_file.read_text(encoding="utf-8").strip(), validate=True).decode("utf-8").splitlines()
        if not tier_decoded or any(uri not in valid_uris for uri in tier_decoded):
            raise RuntimeError(f"Latency subscription contains invalid or untested URIs: {tier_file.name}")
        if len(tier_decoded) != manifest["latency_tier_counts"].get(tier_file.stem, 0):
            raise RuntimeError(f"Latency subscription count mismatch: {tier_file.name}")
        if any(latency_tier_by_uri.get(uri) != tier_file.stem for uri in tier_decoded):
            raise RuntimeError(f"Latency subscription contains a URI in the wrong tier: {tier_file.name}")
        tier_membership.extend(tier_decoded)
    if len(tier_membership) != len(set(tier_membership)):
        raise RuntimeError("Latency tier subscriptions overlap.")
    if len(tier_membership) + latency_unmeasured_count != len(valid_uris):
        raise RuntimeError("Latency tier subscriptions do not account for every proxy-usable node.")
    print("Validated latency tier subscriptions: " + json.dumps(latency_tier_counts, sort_keys=True))
    print(f"Validated {len(decoded_uris)} original V2Ray URIs for v2rayNG subscription output.")
    print(f"Exported {len(nodes)} TCP-reachable nodes from {len(uris)} candidates.")

if __name__ == "__main__":
    main()
