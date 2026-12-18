"""Short-lived Govee LAN discovery and H6093 model verification helpers.

This module binds UDP port 4002 ONLY transiently (for a couple of seconds)
during config/options flow setup, then closes it immediately. Normal runtime
operation never holds port 4002 so this integration remains compatible with
other Govee integrations.
"""

from __future__ import annotations

from dataclasses import dataclass
import errno
import json
import select
import socket
import time

from .const import MODEL

MULTICAST_GROUP = "239.255.255.250"
SCAN_PORT = 4001
LISTEN_PORT = 4002
DEFAULT_SCAN_TIMEOUT = 2.5

SCAN_PAYLOAD = json.dumps(
    {"msg": {"cmd": "scan", "data": {"account_topic": "reserve"}}},
    separators=(",", ":"),
).encode("utf-8")


class PortInUseError(OSError):
    """Raised when UDP listen port 4002 is already held by another process."""


@dataclass(frozen=True, slots=True)
class DiscoveredDevice:
    """A Govee LAN device discovered via UDP scan."""

    ip: str
    device_id: str
    sku: str
    wifi_version_soft: str | None = None
    ble_version_soft: str | None = None

    @property
    def is_h6093(self) -> bool:
        """Return True if this device reports the H6093 SKU."""
        return self.sku.strip().upper() == MODEL


def parse_scan_response(payload: bytes, sender_ip: str) -> DiscoveredDevice | None:
    """Parse a Govee LAN UDP scan response packet."""
    try:
        decoded = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None

    if not isinstance(decoded, dict):
        return None
    msg = decoded.get("msg")
    if not isinstance(msg, dict) or msg.get("cmd") != "scan":
        return None
    data = msg.get("data")
    if not isinstance(data, dict):
        return None

    sku = str(data.get("sku", "")).strip()
    if not sku:
        return None

    ip = str(data.get("ip", "")).strip() or sender_ip
    device_id = str(data.get("device", "")).strip()
    wifi_sw = str(data.get("wifiVersionSoft", "")).strip() or None
    ble_sw = str(data.get("bleVersionSoft", "")).strip() or None

    return DiscoveredDevice(
        ip=ip,
        device_id=device_id,
        sku=sku,
        wifi_version_soft=wifi_sw,
        ble_version_soft=ble_sw,
    )


def _send_scan_burst(
    tx: socket.socket,
    *,
    target_ip: str | None,
    scan_port: int,
    multicast_group: str,
) -> None:
    """Send one burst of Govee scan datagrams."""
    targets: list[tuple[str, int]] = []
    if target_ip:
        targets.append((target_ip, scan_port))
        if multicast_group:
            targets.append((multicast_group, scan_port))
    else:
        if multicast_group:
            targets.append((multicast_group, scan_port))
        targets.append(("255.255.255.255", scan_port))

    for dest in targets:
        try:
            tx.sendto(SCAN_PAYLOAD, dest)
        except OSError:
            continue


def discover_devices(
    timeout: float = DEFAULT_SCAN_TIMEOUT,
    *,
    target_host: str | None = None,
    listen_host: str = "0.0.0.0",
    listen_port: int = LISTEN_PORT,
    scan_port: int = SCAN_PORT,
    multicast_group: str = MULTICAST_GROUP,
) -> list[DiscoveredDevice]:
    """Send Govee LAN scan queries and collect responses for up to `timeout` seconds.

    Raises PortInUseError if `listen_port` is already bound by another process.
    """
    resolved_target: str | None = None
    if target_host:
        try:
            resolved_target = socket.gethostbyname(target_host.strip())
        except OSError:
            return []

    rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rx.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        rx.bind((listen_host, listen_port))
    except OSError as err:
        rx.close()
        if err.errno in (errno.EADDRINUSE, errno.EACCES):
            raise PortInUseError(
                err.errno, f"UDP port {listen_port} is already in use"
            ) from err
        raise

    tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        try:
            tx.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        except OSError:
            pass
        try:
            tx.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        except OSError:
            pass

        found: dict[str, DiscoveredDevice] = {}
        start = time.monotonic()
        deadline = start + max(timeout, 0.2)
        second_burst_at = start + min(0.6, timeout * 0.35)
        sent_second = False

        _send_scan_burst(
            tx,
            target_ip=resolved_target,
            scan_port=scan_port,
            multicast_group=multicast_group,
        )

        while True:
            now = time.monotonic()
            if now >= deadline:
                break
            if not sent_second and now >= second_burst_at:
                _send_scan_burst(
                    tx,
                    target_ip=resolved_target,
                    scan_port=scan_port,
                    multicast_group=multicast_group,
                )
                sent_second = True

            wait = min(0.2, deadline - now)
            ready, _, _ = select.select([rx], [], [], max(wait, 0.01))
            if not ready:
                continue

            try:
                payload, addr = rx.recvfrom(4096)
            except OSError:
                continue

            device = parse_scan_response(payload, addr[0])
            if device is None:
                continue

            key = device.device_id.lower() if device.device_id else device.ip
            found[key] = device

            if resolved_target and (device.ip == resolved_target or addr[0] == resolved_target):
                return [device]

        if resolved_target:
            return [dev for dev in found.values() if dev.ip == resolved_target]
        return sorted(found.values(), key=lambda d: (d.ip, d.device_id))
    finally:
        tx.close()
        rx.close()


def discover_h6093_devices(
    timeout: float = DEFAULT_SCAN_TIMEOUT,
    *,
    listen_host: str = "0.0.0.0",
    listen_port: int = LISTEN_PORT,
    scan_port: int = SCAN_PORT,
    multicast_group: str = MULTICAST_GROUP,
) -> list[DiscoveredDevice]:
    """Discover Govee H6093 Starlight Projectors on the local network."""
    devices = discover_devices(
        timeout=timeout,
        listen_host=listen_host,
        listen_port=listen_port,
        scan_port=scan_port,
        multicast_group=multicast_group,
    )
    return [dev for dev in devices if dev.is_h6093]


def verify_h6093_host(
    host: str,
    timeout: float = DEFAULT_SCAN_TIMEOUT,
    *,
    listen_host: str = "0.0.0.0",
    listen_port: int = LISTEN_PORT,
    scan_port: int = SCAN_PORT,
    multicast_group: str = MULTICAST_GROUP,
) -> DiscoveredDevice | None:
    """Probe a specific host via Govee LAN scan and return its reply, if any.

    Returns the DiscoveredDevice (check `.is_h6093` to distinguish H6093 from
    other Govee models), or None if no Govee device responded from that host.
    Raises PortInUseError if UDP port 4002 is already held by another process.
    """
    try:
        resolved_ip = socket.gethostbyname(host.strip())
    except OSError:
        return None

    devices = discover_devices(
        timeout=timeout,
        target_host=resolved_ip,
        listen_host=listen_host,
        listen_port=listen_port,
        scan_port=scan_port,
        multicast_group=multicast_group,
    )
    return devices[0] if devices else None
