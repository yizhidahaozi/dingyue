#!/usr/bin/env python3
"""End-to-end proxy checks using a pinned sing-box binary and a local SOCKS5 inbound."""
import json
import os
import shutil
import socket
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

TEST_URL = os.getenv("PROXY_TEST_URL", "https://www.gstatic.com/generate_204")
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
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5, check=False,
            )
            if checked.returncode != 0:
                return False
            process = subprocess.Popen(
                [binary, "run", "-c", path],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            try:
                deadline = time.monotonic() + 2.0
                while time.monotonic() < deadline:
                    if process.poll() is not None:
                        return False
                    try:
                        with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                            break
                    except OSError:
                        time.sleep(0.1)
                else:
                    return False
                result = subprocess.run(
                    [
                        "curl", "--silent", "--show-error", "--output", "/dev/null",
                        "--write-out", "%{http_code}", "--proxy", f"socks5h://127.0.0.1:{port}",
                        "--connect-timeout", "5", "--max-time", str(TIMEOUT),
                        "--max-redirs", "0", TEST_URL,
                    ],
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    text=True, timeout=TIMEOUT + 2, check=False,
                )
                try:
                    status = int(result.stdout.strip()[-3:])
                except (ValueError, TypeError):
                    return False
                return result.returncode == 0 and 200 <= status < 400
            finally:
                process.terminate()
                try:
                    process.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=1)
        except (OSError, subprocess.SubprocessError):
            return False


def check_proxies(outbounds):
    binary = os.getenv("SING_BOX_BIN") or shutil.which("sing-box")
    if not binary:
        raise RuntimeError("sing-box binary not found; install the pinned binary in the workflow.")
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        return list(pool.map(lambda outbound: _check_one(outbound, binary), outbounds))
