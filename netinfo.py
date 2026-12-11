"""Network information for JS Network Scanner, kept apart from the window code.

Everything here works without Tkinter. The parsers take the text a system tool printed, so they
can be tested with saved output on any platform.
"""

import platform
import socket
import subprocess

# A documentation-only address (RFC 5737). Connecting a UDP socket to it sends nothing: it only
# asks the operating system which local address it would use for the internet.
_ROUTE_PROBE = ("192.0.2.1", 80)


def detect_os():
    return platform.system()


users_os = detect_os()


def run_tool(args, timeout=10, ok_only=True):
    """Runs a system tool and returns its output, or None if it is missing or times out.

    With ok_only (the default) a non-zero exit code also gives None. Without it, the output is
    returned anyway, so a caller can explain the tool's own error message.
    """
    try:
        result = subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=timeout)
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return None
    if result.returncode != 0:
        return None if ok_only else (result.stdout or "") + (result.stderr or "")
    return result.stdout


def split_nmcli_fields(line):
    """Splits one line of `nmcli -t` output on unescaped colons."""
    fields, current, escaped = [], [], False
    for char in line:
        if escaped:
            current.append(char)
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == ":":
            fields.append("".join(current))
            current = []
        else:
            current.append(char)
    if escaped:
        current.append("\\")
    fields.append("".join(current))
    return fields


def parse_key_values(text):
    """Reads `Key : value` lines into blocks. A new block starts each time a key repeats."""
    blocks, current = [], {}
    for line in text.splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key, value = key.strip(), value.strip()
        if not key:
            continue
        if key in current:
            blocks.append(current)
            current = {}
        current[key] = value
    if current:
        blocks.append(current)
    return blocks


def _rate(value):
    return f"{value} Mbps" if value else None


def parse_netsh_interfaces(text):
    """Wi-Fi details from `netsh wlan show interfaces` (English labels).

    Uses the first connected interface, or the first interface if none says connected.
    """
    blocks = [block for block in parse_key_values(text) if "Name" in block or "SSID" in block]
    if not blocks:
        return {}
    chosen = next((b for b in blocks if b.get("State", "").lower() == "connected"), blocks[0])
    rx, tx = chosen.get("Receive rate (Mbps)"), chosen.get("Transmit rate (Mbps)")
    link = None
    if rx or tx:
        link = f"{_rate(rx) or '?'} down / {_rate(tx) or '?'} up"
    signal = chosen.get("Signal")
    rssi = chosen.get("Rssi")
    if signal and rssi:
        signal = f"{signal} ({rssi} dBm)"
    return {
        "ssid": chosen.get("SSID") or None,
        "signal": signal or None,
        "band": chosen.get("Band") or None,
        "channel": chosen.get("Channel") or None,
        "security": " / ".join(v for v in (chosen.get("Authentication"), chosen.get("Cipher")) if v) or None,
        "radio": chosen.get("Radio type") or None,
        "link": link,
    }


def parse_nmcli_wifi(text):
    """Wi-Fi details from `nmcli -t -f IN-USE,SSID,SIGNAL,CHAN,SECURITY,RATE device wifi list`."""
    for line in text.splitlines():
        fields = split_nmcli_fields(line)
        if len(fields) >= 3 and fields[0] == "*":
            fields += [""] * (6 - len(fields))
            return {
                "ssid": fields[1] or None,
                "signal": f"{fields[2]}%" if fields[2] else None,
                "channel": fields[3] or None,
                "security": fields[4] or None,
                "link": fields[5] or None,
            }
    return {}


def parse_networksetup(text):
    """The network name from `networksetup -getairportnetwork en0` (macOS)."""
    for line in text.splitlines():
        if line.strip().startswith("Current Wi-Fi Network:"):
            return {"ssid": line.split(":", 1)[1].strip() or None}
    return {}


def get_wifi_details(os_name=None):
    """Everything known about the current Wi-Fi connection, as a dict. Missing keys mean unknown."""
    os_name = os_name or users_os
    if os_name == "Windows":
        output = run_tool(["netsh", "wlan", "show", "interfaces"])
        return parse_netsh_interfaces(output) if output else {}
    if os_name == "Darwin":
        output = run_tool(["networksetup", "-getairportnetwork", "en0"])
        return parse_networksetup(output) if output else {}
    if os_name == "Linux":
        output = run_tool(["nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL,CHAN,SECURITY,RATE", "device", "wifi", "list"])
        return parse_nmcli_wifi(output) if output else {}
    return {}


def get_wifi_info(users_os):
    """The original (ssid, signal strength) pair, kept for anything that still uses it."""
    details = get_wifi_details(users_os)
    return details.get("ssid"), details.get("signal")


def primary_ipv4():
    """The address this computer uses on its network (the one behind its default route), or None."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(_ROUTE_PROBE)
            address = probe.getsockname()[0]
    except OSError:
        return None
    return None if address.startswith(("0.", "127.")) else address


def get_local_info():
    """(computer name, every IPv4 address its name resolves to)."""
    hostname = socket.gethostname()
    try:
        addresses = sorted({result[4][0] for result in socket.getaddrinfo(hostname, None, family=socket.AF_INET)})
    except OSError:
        addresses = []
    return hostname, addresses


def parse_ports(text):
    raw = [piece.strip() for piece in text.split(",")]
    if not raw or any(not piece.isdecimal() for piece in raw):
        raise ValueError("Enter port numbers separated by commas (for example: 22,80,443).")
    ports = list(dict.fromkeys(int(piece) for piece in raw))
    if len(ports) > 20 or any(not 1 <= port <= 65535 for port in ports):
        raise ValueError("Choose up to 20 distinct ports between 1 and 65535.")
    return ports


def check_tcp_ports(host, ports):
    try:
        address = socket.gethostbyname(host)
    except socket.gaierror as exc:
        return [(None, f"Could not resolve {host}: {exc}")], None

    results = []
    for port in ports:
        try:
            with socket.create_connection((address, port), timeout=1.5):
                status = "OPEN (TCP connection succeeded)"
        except (socket.timeout, TimeoutError):
            status = "No response (filtered or timed out)"
        except ConnectionRefusedError:
            status = "CLOSED (connection refused)"
        except OSError as exc:
            status = f"Connection failed ({exc.strerror or str(exc)})"
        results.append((port, status))
    return results, address
