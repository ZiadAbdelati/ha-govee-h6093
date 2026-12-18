"""Unit tests for Govee H6093 LAN discovery and host verification."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import socket
import sys
import threading
import types
import unittest

PKG_DIR = Path(__file__).resolve().parents[1] / "custom_components" / "govee_h6093"


def _load_discovery_module():
    pkg_name = "govee_h6093_testpkg"
    if pkg_name not in sys.modules:
        pkg = types.ModuleType(pkg_name)
        pkg.__path__ = [str(PKG_DIR)]
        sys.modules[pkg_name] = pkg

    for mod_name in ("const", "discovery"):
        full = f"{pkg_name}.{mod_name}"
        if full in sys.modules:
            continue
        spec = importlib.util.spec_from_file_location(full, PKG_DIR / f"{mod_name}.py")
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        sys.modules[full] = mod
        spec.loader.exec_module(mod)
    return sys.modules[f"{pkg_name}.discovery"]


discovery = _load_discovery_module()


def _free_udp_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _start_fake_responder(
    scan_port: int,
    listen_port: int,
    responses: list[dict],
) -> tuple[threading.Event, threading.Thread]:
    """Listen on 127.0.0.1:scan_port and send canned Govee scan replies to listen_port."""
    stop_event = threading.Event()
    ready_event = threading.Event()

    def _run() -> None:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as srv:
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            srv.bind(("127.0.0.1", scan_port))
            srv.settimeout(0.1)
            ready_event.set()
            replied = False
            while not stop_event.is_set():
                try:
                    data, _addr = srv.recvfrom(4096)
                except TimeoutError:
                    continue
                if replied:
                    continue
                if b'"cmd":"scan"' in data or b'"cmd": "scan"' in data:
                    replied = True
                    for item in responses:
                        srv.sendto(
                            json.dumps(item).encode("utf-8"),
                            ("127.0.0.1", listen_port),
                        )

    thread = threading.Thread(target=_run, daemon=True)
    thread.start()
    ready_event.wait(timeout=2.0)
    return stop_event, thread


class TestH6093Discovery(unittest.TestCase):
    """Test Govee LAN scan parsing, filtering, verification, and port conflict handling."""

    def test_parse_scan_response_h6093(self) -> None:
        payload = json.dumps(
            {
                "msg": {
                    "cmd": "scan",
                    "data": {
                        "ip": "192.168.1.50",
                        "device": "AA:BB:CC:DD:EE:FF:00:11",
                        "sku": "H6093",
                        "wifiVersionSoft": "1.02.03",
                        "bleVersionSoft": "1.00.11",
                    },
                }
            }
        ).encode("utf-8")

        dev = discovery.parse_scan_response(payload, "192.168.1.50")
        assert dev is not None
        self.assertTrue(dev.is_h6093)
        self.assertEqual(dev.ip, "192.168.1.50")
        self.assertEqual(dev.device_id, "AA:BB:CC:DD:EE:FF:00:11")
        self.assertEqual(dev.wifi_version_soft, "1.02.03")

    def test_parse_scan_response_rejects_noise(self) -> None:
        self.assertIsNone(discovery.parse_scan_response(b"not json", "127.0.0.1"))
        self.assertIsNone(
            discovery.parse_scan_response(
                json.dumps({"msg": {"cmd": "devStatus", "data": {"onOff": 1}}}).encode(),
                "127.0.0.1",
            )
        )
        other = discovery.parse_scan_response(
            json.dumps(
                {
                    "msg": {
                        "cmd": "scan",
                        "data": {"ip": "192.168.1.60", "device": "11:22", "sku": "H6076"},
                    }
                }
            ).encode(),
            "192.168.1.60",
        )
        assert other is not None
        self.assertFalse(other.is_h6093)

    def test_discover_h6093_filters_other_models(self) -> None:
        scan_port = _free_udp_port()
        listen_port = _free_udp_port()
        responses = [
            {
                "msg": {
                    "cmd": "scan",
                    "data": {
                        "ip": "127.0.0.1",
                        "device": "AA:BB:CC:DD:EE:FF:00:01",
                        "sku": "H6093",
                        "wifiVersionSoft": "1.02.03",
                    },
                }
            },
            {
                "msg": {
                    "cmd": "scan",
                    "data": {
                        "ip": "127.0.0.2",
                        "device": "AA:BB:CC:DD:EE:FF:00:02",
                        "sku": "H6076",
                    },
                }
            },
        ]
        stop_event, thread = _start_fake_responder(scan_port, listen_port, responses)
        try:
            found = discovery.discover_h6093_devices(
                timeout=0.5,
                listen_host="127.0.0.1",
                listen_port=listen_port,
                scan_port=scan_port,
                multicast_group="127.0.0.1",
            )
        finally:
            stop_event.set()
            thread.join(timeout=1.0)

        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].sku, "H6093")
        self.assertEqual(found[0].device_id, "AA:BB:CC:DD:EE:FF:00:01")

    def test_verify_h6093_host_matches_and_detects_wrong_model(self) -> None:
        scan_port = _free_udp_port()
        listen_port = _free_udp_port()
        stop_event, thread = _start_fake_responder(
            scan_port,
            listen_port,
            [
                {
                    "msg": {
                        "cmd": "scan",
                        "data": {
                            "ip": "127.0.0.1",
                            "device": "AA:BB:CC:DD:EE:FF:00:99",
                            "sku": "H6093",
                        },
                    }
                }
            ],
        )
        try:
            verified = discovery.verify_h6093_host(
                "127.0.0.1",
                timeout=0.6,
                listen_host="127.0.0.1",
                listen_port=listen_port,
                scan_port=scan_port,
                multicast_group="",
            )
        finally:
            stop_event.set()
            thread.join(timeout=1.0)

        assert verified is not None
        self.assertTrue(verified.is_h6093)

        # Wrong model on target host
        scan_port_2 = _free_udp_port()
        listen_port_2 = _free_udp_port()
        stop_event_2, thread_2 = _start_fake_responder(
            scan_port_2,
            listen_port_2,
            [
                {
                    "msg": {
                        "cmd": "scan",
                        "data": {
                            "ip": "127.0.0.1",
                            "device": "BB:CC:DD:EE:FF:00:11:22",
                            "sku": "H61A0",
                        },
                    }
                }
            ],
        )
        try:
            wrong = discovery.verify_h6093_host(
                "127.0.0.1",
                timeout=0.6,
                listen_host="127.0.0.1",
                listen_port=listen_port_2,
                scan_port=scan_port_2,
                multicast_group="",
            )
        finally:
            stop_event_2.set()
            thread_2.join(timeout=1.0)

        assert wrong is not None
        self.assertFalse(wrong.is_h6093)
        self.assertEqual(wrong.sku, "H61A0")

    def test_verify_h6093_host_returns_none_when_unreachable(self) -> None:
        scan_port = _free_udp_port()
        listen_port = _free_udp_port()
        result = discovery.verify_h6093_host(
            "127.0.0.1",
            timeout=0.25,
            listen_host="127.0.0.1",
            listen_port=listen_port,
            scan_port=scan_port,
            multicast_group="",
        )
        self.assertIsNone(result)

    def test_port_in_use_raises_port_in_use_error(self) -> None:
        holder = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            holder.bind(("127.0.0.1", 0))
            busy_port = int(holder.getsockname()[1])
            with self.assertRaises(discovery.PortInUseError):
                discovery.discover_h6093_devices(
                    timeout=0.2,
                    listen_host="127.0.0.1",
                    listen_port=busy_port,
                    scan_port=_free_udp_port(),
                    multicast_group="",
                )
        finally:
            holder.close()


if __name__ == "__main__":
    unittest.main()
