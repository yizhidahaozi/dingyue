#!/usr/bin/env python3
"""End-to-end proxy checks with diagnostic failure categories."""
import json
import os
import shutil
import socket
import subprocess
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

TEST_URLS = [
    os.getenv("PROXY_TEST_URL", "https://www.gstatic.com/generate_204"),
    "https://www.google.com/generate_204",
    "https://cp.cloudflare.com/generate_204",
]
TIMEOUT = int(os.getenv("PROXY_TEST_TIMEOUT", "10"))
WORKERS = int(os.getenv("PROXY_TEST_WORKERS", "12"))


def _check_one(outbound, binary):
    tag = "tested-proxy"
    outbound = dict(outbound)
    outbound["tag"] = tag
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    config = {
        "log": {"level": "error"},
        "inbounds": [{"type": "mixed", "tag": "local-in", "listen": "127.0.0.1", "listen_port": port}],
        "outbounds": [outbound, {"type": "direct", "tag": "direct"}],
        "route": {"final": tag},
    }
    with tempfile.TemporaryDirectory(prefix="proxy-check-") as tmp:
        path = os.path.join(tmp, "config.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(config, handle)
        try:
            checked = subprocess.run(
                [binary, "check", "-c", path],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=8, check=False,
            )
            if checked.returncode != 0:
                detail = (checked.stderr or checked.stdout).strip().replace("\n", " ")[:240]
                return False, "config_invalid: " + detail, None
            process = subprocess.Popen(
                [binary, "run", "-c", path],
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                start_new_session=True,
            )
            try:
                deadline = time.monotonic() + 3.0
                listening = False
                while time.monotonic() < deadline:
                    if process.poll() is not None:
                        detail = (process.stderr.read() or b"").decode(errors="replace").strip()[:200]
                        return False, "process_exit: " + detail, None
                    try:
                        with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                            listening = True
                            break
                    except OSError:
                        time.sleep(0.1)
                if not listening:
                    return False, "inbound_not_listening", None
                last_error = "no_http_response"
                for url in TEST_URLS:
                    try:
                        result = subprocess.run(
                            [
                                "curl", "--silent", "--show-error", "--noproxy", "",
                                "--output", "/dev/null", "--write-out", "%{http_code} %{time_total}",
                                "--proxy", f"socks5h://127.0.0.1:{port}",
                                "--connect-timeout", "5", "--max-time", str(TIMEOUT),
                                "--max-redirs", "0", url,
                            ],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, timeout=TIMEOUT + 2, check=False,
                        )
                        try:
                            status_text, elapsed_text = result.stdout.strip().split()[-2:]
                            status = int(status_text)
                            latency_ms = round(float(elapsed_text) * 1000, 1)
                        except (ValueError, TypeError):
                            status, latency_ms = 0, None
                        if result.returncode == 0 and 200 <= status < 400:
                            return True, "ok", latency_ms
                        detail = result.stderr.strip().replace("\n", " ")[:140]
                        last_error = f"http_{status}_curl_{result.returncode}: {detail}"
                    except subprocess.TimeoutExpired:
                        last_error = "curl_timeout"
                return False, last_error, None
            finally:
                process.terminate()
                try:
                    process.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=1)
        except (OSError, subprocess.SubprocessError) as exc:
            return False, f"runner_error: {type(exc).__name__}: {str(exc)[:160]}", None


def check_proxies(outbounds):
    binary = os.getenv("SING_BOX_BIN") or shutil.which("sing-box")
    if not binary:
        raise RuntimeError("sing-box binary not found; install the pinned binary in the workflow.")
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        results = list(pool.map(lambda outbound: _check_one(outbound, binary), outbounds))
    counts = Counter(reason.split(":", 1)[0] for ok, reason, _ in results)
    print("Proxy test diagnostics: " + json.dumps(dict(counts), ensure_ascii=False, sort_keys=True))
    for ok, reason, _ in results:
        if not ok:
            print("Proxy test sample failure: " + reason)
            break
    return [(ok, latency_ms) for ok, _, latency_ms in results]
