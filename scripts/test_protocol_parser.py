"""Regression tests for supported V2Ray share URI parsing and sing-box mapping."""
import base64
import json
import unittest
from urllib.parse import quote

from update import parse_uri, singbox


class ProtocolParserTests(unittest.TestCase):
    def test_vmess_ws_tls_preserves_transport_and_tls_metadata(self):
        payload = {
            "v": "2", "ps": "vmess-ws", "add": "edge.example.com",
            "port": "443", "id": "11111111-1111-4111-8111-111111111111",
            "aid": "0", "scy": "auto", "net": "ws", "tls": "tls",
            "path": "/gateway", "host": "cdn.example.com",
            "sni": "front.example.com", "alpn": "h2,http/1.1", "fp": "chrome",
        }
        token = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
        node = parse_uri("vmess://" + token + "#vmess-ws")
        outbound = singbox(node)
        self.assertEqual(outbound["transport"], {
            "type": "ws", "path": "/gateway",
            "headers": {"Host": "cdn.example.com"},
        })
        self.assertEqual(outbound["tls"]["server_name"], "front.example.com")
        self.assertEqual(outbound["tls"]["alpn"], ["h2", "http/1.1"])
        self.assertEqual(outbound["tls"]["utls"]["fingerprint"], "chrome")

    def test_vless_reality_grpc_flow_and_tls_fields(self):
        uri = (
            "vless://user-id@edge.example.com:443?"
            "encryption=none&security=reality&type=grpc&flow=xtls-rprx-vision"
            "&sni=front.example.com&fp=chrome&pbk=public-key&sid=short-id"
            "&serviceName=grpc-gateway&alpn=h2%2Chttp%2F1.1#reality"
        )
        node = parse_uri(uri)
        outbound = singbox(node)
        self.assertEqual(node["flow"], "xtls-rprx-vision")
        self.assertEqual(outbound["transport"], {
            "type": "grpc", "service_name": "grpc-gateway",
        })
        self.assertEqual(outbound["tls"]["server_name"], "front.example.com")
        self.assertEqual(outbound["tls"]["alpn"], ["h2", "http/1.1"])
        self.assertEqual(outbound["tls"]["reality"], {
            "enabled": True, "public_key": "public-key", "short_id": "short-id",
        })
        self.assertEqual(outbound["tls"]["utls"]["fingerprint"], "chrome")

    def test_trojan_tls_websocket_preserves_password_and_host(self):
        uri = (
            "trojan://secret%3Avalue@edge.example.com:443?"
            "security=tls&type=ws&sni=front.example.com"
            "&path=%2Fws&host=cdn.example.com#trojan"
        )
        node = parse_uri(uri)
        outbound = singbox(node)
        self.assertEqual(outbound["password"], "secret:value")
        self.assertEqual(outbound["transport"]["path"], "/ws")
        self.assertEqual(outbound["transport"]["headers"]["Host"], "cdn.example.com")
        self.assertEqual(outbound["tls"]["server_name"], "front.example.com")

    def test_shadowsocks_sip002_credentials_and_plugin_rejection(self):
        auth = base64.urlsafe_b64encode(b"chacha20-ietf-poly1305:secret").decode().rstrip("=")
        uri = "ss://" + auth + "@edge.example.com:8388#ss-node"
        node = parse_uri(uri)
        self.assertEqual(node["cipher"], "chacha20-ietf-poly1305")
        self.assertEqual(node["password"], "secret")
        self.assertEqual(singbox(node)["type"], "shadowsocks")
        with self.assertRaisesRegex(ValueError, "plugin"):
            parse_uri("ss://YWVzLTI1Ni1nY206cGFzcw==@edge.example.com:8388?plugin=v2ray-plugin")

    def test_invalid_or_unsupported_uri_returns_none(self):
        self.assertIsNone(parse_uri("https://example.com/config"))
        with self.assertRaises((ValueError, KeyError)):
            parse_uri("vless://broken-uri")


if __name__ == "__main__":
    unittest.main()
