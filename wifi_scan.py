"""Nearby Wi-Fi networks: what the operating system can already see, read from its own tools.

Nothing here transmits anything itself. Windows, macOS and Linux keep a list of the networks the
Wi-Fi adapter heard in its last scan; this reads that list.
"""

import re

from netinfo import run_tool, split_nmcli_fields, users_os

LOCATION_HINT = (
    "Windows did not list nearby networks. On Windows 11 this needs Location turned on: "
    "Settings > Privacy & security > Location, then allow desktop apps to access your location."
)

_NETSH_SSID = re.compile(r"^SSID \d+\s*:\s?(.*)$")
_NETSH_BSSID = re.compile(r"^BSSID \d+\s*:")


def _percent(text):
    match = re.search(r"(\d+)\s*%", text or "")
    return min(int(match.group(1)), 100) if match else None


def _band_from_channel(channel):
    try:
        number = int(channel)
    except (TypeError, ValueError):
        return None
    if 1 <= number <= 14:
        return "2.4 GHz"
    if 32 <= number <= 177:
        return "5 GHz"
    return None


def _band_from_frequency(freq):
    match = re.search(r"(\d+)", freq or "")
    if not match:
        return None
    mhz = int(match.group(1))
    if 2400 <= mhz < 2500:
        return "2.4 GHz"
    if 4900 <= mhz < 5900:
        return "5 GHz"
    if 5925 <= mhz < 7200:
        return "6 GHz"
    return None


def security_rating(security):
    """('open' | 'weak' | 'ok' | 'unknown', plain words) for a security description."""
    text = (security or "").strip().lower()
    if not text:
        return "unknown", "Unknown"
    if text in ("open", "none", "--", "open/none") or text.startswith("open "):
        return "open", "Open: no password"
    if "wep" in text:
        return "weak", "Weak (WEP)"
    if "tkip" in text and "ccmp" not in text and "aes" not in text:
        return "weak", "Weak (TKIP only)"
    if ("wpa1" in text or re.search(r"\bwpa\b(?![23])", text)) and "wpa2" not in text and "wpa3" not in text:
        return "weak", "Weak (WPA1)"
    return "ok", security.strip()


def _network(ssid, security=None):
    return {"ssid": ssid, "security": security, "signal": None, "band": None, "channel": None,
            "aps": 0, "bands": set(), "radios": set()}


def _add_ap(network, signal, band, channel):
    network["aps"] += 1
    if band:
        network["bands"].add(band)
        network["radios"].add((band, channel))
    if signal is not None and (network["signal"] is None or signal > network["signal"]):
        network["signal"], network["band"], network["channel"] = signal, band, channel


def _finish(networks):
    """Merges networks with the same name and security, then sorts strongest first."""
    merged = {}
    for net in networks:
        key = (net["ssid"], net["security"])
        if key not in merged:
            merged[key] = net
            continue
        into = merged[key]
        into["aps"] += net["aps"]
        into["bands"] |= net["bands"]
        into["radios"] |= net["radios"]
        if net["signal"] is not None and (into["signal"] is None or net["signal"] > into["signal"]):
            into["signal"], into["band"], into["channel"] = net["signal"], net["band"], net["channel"]
    result = []
    for net in merged.values():
        rating, words = security_rating(net["security"])
        bands = sorted(net.pop("bands"))
        radios = sorted(net.pop("radios"), key=lambda r: (r[0], str(r[1])))
        result.append({**net, "bands": bands, "radios": radios, "rating": rating, "rating_text": words,
                       "ssid": net["ssid"] or "(hidden network)"})
    result.sort(key=lambda n: (-(n["signal"] if n["signal"] is not None else -1), n["ssid"].lower()))
    return result


def parse_netsh_networks(text):
    """Networks from `netsh wlan show networks mode=bssid` (English labels)."""
    networks, net, in_ap, ap = [], None, False, {}

    def close_ap():
        if net is not None and in_ap:
            channel = ap.get("Channel")
            band = ap.get("Band") or _band_from_channel(channel)
            _add_ap(net, _percent(ap.get("Signal")), band, channel)

    for raw in text.splitlines():
        line = raw.strip()
        ssid_match = _NETSH_SSID.match(line)
        if ssid_match:
            close_ap()
            net = _network(ssid_match.group(1).strip())
            networks.append(net)
            in_ap, ap = False, {}
            continue
        if net is None or ":" not in line:
            continue
        if _NETSH_BSSID.match(line):
            close_ap()
            in_ap, ap = True, {}
            continue
        key, value = (part.strip() for part in line.split(":", 1))
        if in_ap:
            ap.setdefault(key, value)
        elif key == "Authentication":
            net["security"] = value
        elif key == "Encryption" and net["security"]:
            net["security"] = f"{net['security']} / {value}" if value and value.lower() != "none" else net["security"]
    close_ap()
    return _finish(networks)


def parse_nmcli_networks(text):
    """Networks from `nmcli -t -f SSID,SIGNAL,CHAN,FREQ,SECURITY device wifi list`."""
    networks = []
    for line in text.splitlines():
        if not line.strip():
            continue
        fields = split_nmcli_fields(line) + [""] * 5
        ssid, signal, channel, freq, security = fields[:5]
        net = _network(ssid, security if security and security != "--" else "Open")
        band = _band_from_frequency(freq) or _band_from_channel(channel)
        _add_ap(net, int(signal) if signal.isdecimal() else None, band, channel or None)
        networks.append(net)
    return _finish(networks)


def _dbm_to_percent(text):
    match = re.search(r"(-\d+)\s*dBm", text or "")
    if not match:
        return None
    return max(0, min(100, 2 * (int(match.group(1)) + 100)))


def parse_system_profiler(text):
    """Networks from `system_profiler SPAirPortDataType` (macOS). Best effort: newer macOS may hide names."""
    networks, net, in_section, name_indent = [], None, False, None
    for raw in text.splitlines():
        if not raw.strip():
            continue
        indent = len(raw) - len(raw.lstrip())
        line = raw.strip()
        if line in ("Current Network Information:", "Other Local Wi-Fi Networks:"):
            in_section, name_indent, net = True, None, None
            continue
        if not in_section:
            continue
        if line.endswith(":") and (name_indent is None or indent == name_indent):
            name_indent = indent
            net = _network(line[:-1].strip())
            networks.append(net)
            continue
        if name_indent is not None and indent < name_indent:
            in_section, net = False, None
            continue
        if net is None or ":" not in line:
            continue
        key, value = (part.strip() for part in line.split(":", 1))
        if key == "Security":
            net["security"] = value
        elif key == "Channel":
            channel = value.split(" ", 1)[0]
            band = "6 GHz" if "6GHz" in value else "5 GHz" if "5GHz" in value else "2.4 GHz" if "2GHz" in value else _band_from_channel(channel)
            net["_channel"], net["_band"] = channel, band
        elif key == "Signal / Noise":
            _add_ap(net, _dbm_to_percent(value), net.get("_band"), net.get("_channel"))
    for net in networks:
        if not net["aps"]:
            _add_ap(net, None, net.get("_band"), net.get("_channel"))
        net.pop("_channel", None)
        net.pop("_band", None)
    return _finish(networks)


def signal_bars(percent):
    """'72%  ' followed by 1 to 4 bar characters, or '?' when the strength is unknown."""
    if percent is None:
        return "?"
    filled = min(4, max(1, (percent + 24) // 25)) if percent > 0 else 0
    return f"{percent}%  " + "▂▄▆█"[:filled]


def channel_advice(networks):
    """Plain-words notes on 2.4 GHz crowding: which of channels 1, 6 and 11 is least used."""
    counts = {1: 0, 6: 0, 11: 0}
    for net in networks:
        radios = net.get("radios") or [(net.get("band"), net.get("channel"))]
        nearest = set()
        for band, channel in radios:
            if band != "2.4 GHz":
                continue
            try:
                number = int(channel)
            except (TypeError, ValueError):
                continue
            # Counted on the nearest of the three channels that don't overlap.
            nearest.add(min(counts, key=lambda c: abs(c - number)))
        for channel in nearest:
            counts[channel] += 1
    if not any(counts.values()):
        return "No 2.4 GHz networks seen."

    def networks_word(n):
        return f"{n} network" if n == 1 else f"{n} networks"

    if len(set(counts.values())) == 1:
        return f"2.4 GHz: channels 1, 6 and 11 are equally busy ({networks_word(counts[1])} each)."
    busiest = max(counts, key=lambda c: (counts[c], -c))
    low = min(counts.values())
    quietest = [c for c in counts if counts[c] == low]
    if len(quietest) == 1:
        return (f"2.4 GHz: around channel {busiest} is the busiest ({networks_word(counts[busiest])}); "
                f"channel {quietest[0]} is the least used ({networks_word(low)}). "
                f"If your router is on 2.4 GHz, channel {quietest[0]} is the one to try.")
    return (f"2.4 GHz: around channel {busiest} is the busiest ({networks_word(counts[busiest])}); "
            f"channels {quietest[0]} and {quietest[1]} are the least used ({networks_word(low)} each). "
            f"If your router is on 2.4 GHz, try one of those.")


def scan_networks(os_name=None):
    """(networks, message). networks is a list of dicts; message explains an empty or failed result."""
    os_name = os_name or users_os
    if os_name == "Windows":
        text = run_tool(["netsh", "wlan", "show", "networks", "mode=bssid"], ok_only=False)
        if text is None:
            return [], "Could not run netsh."
        networks = parse_netsh_networks(text)
        if not networks and "location" in text.lower():
            return [], LOCATION_HINT
        return networks, None if networks else "No networks in range, or Wi-Fi is off."
    if os_name == "Linux":
        text = run_tool(["nmcli", "-t", "-f", "SSID,SIGNAL,CHAN,FREQ,SECURITY", "device", "wifi", "list"])
        if text is None:
            return [], "Could not run nmcli (NetworkManager is needed for this)."
        networks = parse_nmcli_networks(text)
        return networks, None if networks else "No networks in range, or Wi-Fi is off."
    if os_name == "Darwin":
        text = run_tool(["system_profiler", "SPAirPortDataType"], timeout=30)
        if text is None:
            return [], "Could not run system_profiler."
        networks = parse_system_profiler(text)
        return networks, None if networks else "macOS listed no networks (it may hide them without Location access)."
    return [], f"Scanning for networks is not supported on {os_name}."
