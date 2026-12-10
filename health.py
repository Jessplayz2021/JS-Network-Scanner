"""Connection health: is the router answering, is the internet reachable, do names resolve, and how fast.

Each check is small: four pings to the router, four to a public address, and one name lookup.
The results come with a plain-words verdict that says where a problem most likely is.
"""

import re
import socket
import time

from netinfo import run_tool, users_os

INTERNET_HOST = "1.1.1.1"
LOOKUP_NAME = "example.com"
_IP = r"(\d{1,3}(?:\.\d{1,3}){3})"


def ping_args(host, os_name, count=4):
    if os_name == "Windows":
        return ["ping", "-n", str(count), "-w", "1000", host]
    if os_name == "Darwin":
        return ["ping", "-c", str(count), "-W", "1000", host]
    return ["ping", "-c", str(count), "-W", "1", host]


def parse_ping(text):
    """{'sent', 'received', 'loss', 'avg_ms', 'min_ms', 'max_ms'} from ping's summary, or None if there isn't one."""
    if not text:
        return None
    win = re.search(r"Sent = (\d+), Received = (\d+), Lost = \d+ \((\d+)% loss\)", text)
    unix = re.search(r"(\d+) packets transmitted, (\d+) (?:packets )?received.*?([\d.]+)% packet loss", text)
    if win:
        sent, received, loss = int(win.group(1)), int(win.group(2)), float(win.group(3))
    elif unix:
        sent, received, loss = int(unix.group(1)), int(unix.group(2)), float(unix.group(3))
    else:
        return None
    result = {"sent": sent, "received": received, "loss": loss, "avg_ms": None, "min_ms": None, "max_ms": None}
    times = re.search(r"Minimum = (\d+)ms, Maximum = (\d+)ms, Average = (\d+)ms", text)
    if times:
        result["min_ms"], result["max_ms"], result["avg_ms"] = (float(times.group(i)) for i in (1, 2, 3))
    else:
        times = re.search(r"= ([\d.]+)/([\d.]+)/([\d.]+)", text)
        if times:
            result["min_ms"], result["avg_ms"], result["max_ms"] = (float(times.group(i)) for i in (1, 2, 3))
    return result


def ping(host, os_name=None):
    os_name = os_name or users_os
    return parse_ping(run_tool(ping_args(host, os_name), timeout=20, ok_only=False))


def parse_ipconfig_dns(text, my_address):
    """DNS servers of the adapter that holds my_address, from Windows `ipconfig /all`."""
    blocks, current = [], []
    for line in text.splitlines():
        if line and not line[0].isspace() and line.rstrip().endswith(":"):
            current = []
            blocks.append(current)
        current.append(line)
    for block in blocks:
        mine = re.compile(rf"(?<![\d.]){re.escape(my_address)}(?![\d.])") if my_address else None
        if not mine or not any(mine.search(line) for line in block if "IPv4 Address" in line):
            continue
        servers, collecting = [], False
        for line in block:
            if "DNS Servers" in line and ":" in line:
                collecting = True
                value = line.split(":", 1)[1]
            elif collecting and ". :" not in line and line.startswith(" " * 20):
                value = line
            else:
                collecting = False
                continue
            match = re.search(_IP, value)
            if match:
                servers.append(match.group(1))
        return servers
    return []


def parse_resolv_conf(text):
    return [m.group(1) for m in re.finditer(rf"^\s*nameserver\s+{_IP}", text, re.MULTILINE)]


def parse_scutil_dns(text):
    servers = []
    for match in re.finditer(rf"nameserver\[\d+\]\s*:\s*{_IP}", text):
        if match.group(1) not in servers:
            servers.append(match.group(1))
    return servers


def dns_servers(my_address, os_name=None):
    os_name = os_name or users_os
    if os_name == "Windows":
        text = run_tool(["ipconfig", "/all"])
        return parse_ipconfig_dns(text, my_address) if text else []
    if os_name == "Darwin":
        text = run_tool(["scutil", "--dns"])
        return parse_scutil_dns(text) if text else []
    try:
        with open("/etc/resolv.conf", encoding="utf-8", errors="replace") as handle:
            return parse_resolv_conf(handle.read())
    except OSError:
        return []


def time_lookup(name=LOOKUP_NAME):
    """(milliseconds, None) for a successful name lookup, or (None, reason)."""
    start = time.perf_counter()
    try:
        socket.getaddrinfo(name, 443, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, OSError, UnicodeError) as exc:
        return None, str(exc)
    return round((time.perf_counter() - start) * 1000, 1), None


def rate_ping(result, slow_ms):
    """('good' | 'slow' | 'lossy' | 'failed', words)."""
    if not result or result["received"] == 0:
        return "failed", "No answer"
    avg = result["avg_ms"]
    words = f"{avg:g} ms average" if avg is not None else "answered"
    if result["loss"] > 0:
        return "lossy", f"{words}, {result['loss']:g}% of pings lost"
    if avg is not None and avg > slow_ms:
        return "slow", f"{words} (slow)"
    return "good", words


def verdict(router, internet, lookup_ms, gateway):
    """One sentence on where a problem most likely is, from the ratings of each check."""
    router_ok = router in ("good", "slow", "lossy")
    internet_ok = internet in ("good", "slow", "lossy")
    if gateway is None:
        return "This computer has no default gateway, so it isn't connected to a network that leads anywhere."
    if not router_ok and internet_ok:
        return ("The internet is reachable, but your router doesn't answer pings. Many routers ignore pings, "
                "so this is usually fine.")
    if not router_ok:
        return "Your router isn't answering. Check the Wi-Fi or cable connection, or restart the router."
    if not internet_ok:
        return ("Your router answers but the internet doesn't. The problem is most likely your broadband "
                "connection or provider, not this computer.")
    if lookup_ms is None:
        return "The internet is reachable but names don't resolve, so the DNS servers are the likely problem."
    if "lossy" in (router, internet):
        where = "between this computer and the router" if router == "lossy" else "beyond your router"
        return f"Everything answers, but some pings were lost {where}. Expect stutters in games and calls."
    if "slow" in (router, internet) or lookup_ms > 300:
        return "Everything works, but something is slow. See the lines above for which part."
    return "All good: your router, the internet and name lookups all answer quickly."


def run_checks(my_address, gateway, os_name=None):
    """Runs every check. Returns a dict the window and the report both use."""
    os_name = os_name or users_os
    router = ping(gateway, os_name) if gateway else None
    internet = ping(INTERNET_HOST, os_name)
    lookup_ms, lookup_error = time_lookup()
    router_rating = rate_ping(router, slow_ms=20)
    internet_rating = rate_ping(internet, slow_ms=100)
    return {
        "gateway": gateway,
        "dns": dns_servers(my_address, os_name),
        "router": router_rating,
        "internet": internet_rating,
        "lookup": ("good" if lookup_ms is not None and lookup_ms <= 300 else "slow" if lookup_ms is not None else "failed",
                   f"{lookup_ms:g} ms" if lookup_ms is not None else f"Failed ({lookup_error})"),
        "verdict": verdict(router_rating[0], internet_rating[0], lookup_ms, gateway),
    }
