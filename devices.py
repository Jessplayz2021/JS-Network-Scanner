"""Devices on your own network, from the computer's neighbour (ARP) table.

Reading the table sends nothing: it lists devices this computer has recently talked to or heard
from. The optional wake-up sweep pings each address of your own private /24 network once, so more
devices answer and appear in the table. It refuses anything that isn't a private home or office
range, and never goes beyond the 254 addresses around this computer.
"""

import ipaddress
import re
import socket
from concurrent.futures import ThreadPoolExecutor, wait

from netinfo import run_tool, users_os

_IPV4 = r"(\d{1,3}(?:\.\d{1,3}){3})"
_MAC = r"([0-9a-fA-F]{1,2}(?:[:-][0-9a-fA-F]{1,2}){5})"


def normalise_mac(mac):
    """'38-17-B1-43-16-46' or '38:17:b1:43:16:46' (or with single digits, as macOS prints) -> '38:17:b1:43:16:46'."""
    parts = re.split(r"[:-]", mac.strip())
    return ":".join(part.zfill(2) for part in parts).lower()


def is_private_mac(mac):
    """True for a locally administered address, which phones and laptops use as a 'private' or random MAC."""
    try:
        return bool(int(mac.split(":")[0], 16) & 0x02)
    except (ValueError, IndexError):
        return False


def _usable(ip, mac):
    try:
        address = ipaddress.IPv4Address(ip)
    except ValueError:
        return False
    if address.is_multicast or address.is_loopback or address.is_unspecified or ip.endswith(".255"):
        return False
    first = int(mac.split(":")[0], 16)
    return mac not in ("ff:ff:ff:ff:ff:ff", "00:00:00:00:00:00") and not first & 0x01


def parse_arp_windows(text):
    """[(interface address, device address, mac)] from Windows `arp -a`."""
    entries, interface = [], None
    for line in text.splitlines():
        header = re.match(rf"^Interface:\s*{_IPV4}", line.strip())
        if header:
            interface = header.group(1)
            continue
        row = re.match(rf"^\s*{_IPV4}\s+{_MAC}\s+(\w+)", line)
        if row:
            mac = normalise_mac(row.group(2))
            if _usable(row.group(1), mac):
                entries.append((interface, row.group(1), mac))
    return entries


def parse_arp_bsd(text):
    """[(None, device address, mac)] from macOS `arp -a` ('? (192.168.0.1) at 38:17:b1:43:16:46 on en0 ...')."""
    entries = []
    for line in text.splitlines():
        row = re.search(rf"\({_IPV4}\) at {_MAC}", line)
        if row:
            mac = normalise_mac(row.group(2))
            if _usable(row.group(1), mac):
                entries.append((None, row.group(1), mac))
    return entries


def parse_ip_neigh(text):
    """[(None, device address, mac)] from Linux `ip -4 neigh` (skips FAILED and INCOMPLETE entries)."""
    entries = []
    for line in text.splitlines():
        row = re.match(rf"^{_IPV4}\s.*\blladdr\s+{_MAC}\s+(\w+)", line)
        if row and row.group(3) not in ("FAILED", "INCOMPLETE"):
            mac = normalise_mac(row.group(2))
            if _usable(row.group(1), mac):
                entries.append((None, row.group(1), mac))
    return entries


def parse_default_gateway(text, os_name):
    """The default gateway's address from `route print -4 0.0.0.0`, `ip -4 route show default` or `route -n get default`."""
    for line in text.splitlines():
        stripped = line.strip()
        if os_name == "Windows":
            row = re.match(rf"^0\.0\.0\.0\s+0\.0\.0\.0\s+{_IPV4}\s", stripped)
        elif os_name == "Linux":
            row = re.match(rf"^default via {_IPV4}", stripped)
        else:
            row = re.match(rf"^gateway:\s*{_IPV4}", stripped)
        if row:
            return row.group(1)
    return None


def default_gateway(os_name=None):
    os_name = os_name or users_os
    commands = {
        "Windows": ["route", "print", "-4", "0.0.0.0"],
        "Linux": ["ip", "-4", "route", "show", "default"],
        "Darwin": ["route", "-n", "get", "default"],
    }
    if os_name not in commands:
        return None
    text = run_tool(commands[os_name])
    return parse_default_gateway(text, os_name) if text else None


def read_neighbours(os_name=None):
    """Entries from the neighbour table, or None if the tool couldn't be run."""
    os_name = os_name or users_os
    if os_name == "Windows":
        text = run_tool(["arp", "-a"])
        return parse_arp_windows(text) if text is not None else None
    if os_name == "Linux":
        text = run_tool(["ip", "-4", "neigh"])
        return parse_ip_neigh(text) if text is not None else None
    if os_name == "Darwin":
        text = run_tool(["arp", "-a", "-n"])
        return parse_arp_bsd(text) if text is not None else None
    return None


def sweep_network(my_address):
    """The ipaddress network a wake-up sweep may cover: this computer's /24, only if it's private. Else None."""
    try:
        address = ipaddress.IPv4Address(my_address)
    except (ValueError, TypeError):
        return None
    if not address.is_private or address.is_loopback or address.is_link_local:
        return None
    network = ipaddress.IPv4Network(f"{address}/24", strict=False)
    shared = ipaddress.IPv4Network("100.64.0.0/10")  # carrier-grade NAT and VPN ranges such as Tailscale
    if network.subnet_of(shared):
        return None
    return network


def build_devices(entries, my_address, gateway):
    """Device dicts for my_address's /24 (or every entry if it's unknown), sorted by address."""
    network = ipaddress.IPv4Network(f"{my_address}/24", strict=False) if my_address else None
    seen = {}
    for interface, ip, mac in entries:
        if network is not None:
            if interface is not None and interface != my_address:
                continue
            if ipaddress.IPv4Address(ip) not in network:
                continue
        seen[ip] = mac
    devices = []
    for ip, mac in seen.items():
        notes = []
        if ip == gateway:
            notes.append("Router (default gateway)")
        if is_private_mac(mac):
            notes.append("Private MAC: likely a phone or laptop")
        devices.append({"ip": ip, "mac": mac, "name": None, "notes": notes})
    if my_address and network is not None and my_address not in seen:
        devices.append({"ip": my_address, "mac": None, "name": socket.gethostname(), "notes": ["This computer"]})
    devices.sort(key=lambda d: ipaddress.IPv4Address(d["ip"]))
    return devices


def lookup_names(devices, timeout=2.5):
    """Fills in each device's name by reverse DNS, giving up on the whole batch after `timeout` seconds."""
    pending = [d for d in devices if not d["name"]]
    if not pending:
        return devices

    def name_of(ip):
        try:
            return socket.gethostbyaddr(ip)[0]
        except (OSError, UnicodeError):
            return None

    pool = ThreadPoolExecutor(max_workers=16)
    futures = {pool.submit(name_of, d["ip"]): d for d in pending}
    done, _ = wait(futures, timeout=timeout)
    for future in done:
        name = future.result()
        if name and name != futures[future]["ip"]:
            futures[future]["name"] = name
    pool.shutdown(wait=False, cancel_futures=True)
    return devices


def ping_command(ip, os_name):
    if os_name == "Windows":
        return ["ping", "-n", "1", "-w", "600", ip]
    if os_name == "Darwin":
        return ["ping", "-c", "1", "-t", "1", ip]
    return ["ping", "-c", "1", "-W", "1", ip]


def wake_sweep(network, os_name=None, workers=32, progress=None):
    """Pings every host address of `network` once (at most 254). Returns how many answered."""
    os_name = os_name or users_os
    hosts = list(network.hosts())
    if len(hosts) > 254:
        raise ValueError("The sweep only covers a single /24 network.")
    def answered_ping(ip):
        # A real echo reply carries a TTL. Windows also exits 0 for "Destination host unreachable".
        output = run_tool(ping_command(str(ip), os_name), timeout=5, ok_only=False)
        return output is not None and "ttl=" in output.lower()

    answered = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = pool.map(answered_ping, hosts)
        for index, ok in enumerate(results, 1):
            answered += ok
            if progress and index % 16 == 0:
                progress(index, len(hosts))
    return answered


def discover(my_address, os_name=None, names=True):
    """(devices, message). Reads the neighbour table; message explains an empty or failed result."""
    os_name = os_name or users_os
    entries = read_neighbours(os_name)
    if entries is None:
        return [], "Could not read this computer's neighbour table."
    devices = build_devices(entries, my_address, default_gateway(os_name))
    if names:
        lookup_names(devices)
    if len(devices) <= 1:
        return devices, "Only this computer is known so far. Try a wake-up sweep."
    return devices, None
