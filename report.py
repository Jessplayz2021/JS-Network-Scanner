"""A plain-text report of everything the app has found so far, for saving or pasting into a help request."""

from datetime import datetime


def _section(lines, title):
    if lines:
        lines.append("")
    lines += [title, "-" * len(title)]


def build_report(info=None, health=None, networks=None, devices=None, tcp=None, include_macs=True, now=None):
    """Text for whatever has been gathered. Each argument is optional; missing parts say so."""
    now = now or datetime.now()
    lines = ["JS Spec Network Tool report", f"Made {now:%Y-%m-%d %H:%M}", ""]
    lines.append("This report can include your network's name and device addresses. Share it only with people you trust.")

    _section(lines, "My connection")
    if info:
        for label, value in info:
            lines.append(f"{label}: {value}")
    else:
        lines.append("Not read yet.")

    _section(lines, "Health")
    if health:
        lines.append(f"Default gateway: {health['gateway'] or 'None'}")
        lines.append(f"DNS servers: {', '.join(health['dns']) or 'Unknown'}")
        lines.append(f"Router: {health['router'][1]}")
        lines.append(f"Internet: {health['internet'][1]}")
        lines.append(f"Name lookup: {health['lookup'][1]}")
        lines.append(f"Verdict: {health['verdict']}")
    else:
        lines.append("Not checked yet.")

    _section(lines, "Nearby Wi-Fi")
    if networks:
        for net in networks:
            signal = f"{net['signal']}%" if net["signal"] is not None else "?"
            bands = " + ".join(net["bands"]) or net["band"] or "?"
            lines.append(f"{net['ssid']} | {signal} | {bands} | channel {net['channel'] or '?'} | "
                         f"{net['rating_text']} | {net['aps']} AP(s)")
    else:
        lines.append("Not scanned yet, or nothing found.")

    _section(lines, "Devices")
    if devices:
        for device in devices:
            parts = [device["ip"]]
            if device.get("name"):
                parts.append(device["name"])
            if include_macs and device.get("mac"):
                parts.append(device["mac"])
            if device.get("notes"):
                parts.append("; ".join(device["notes"]))
            lines.append(" | ".join(parts))
    else:
        lines.append("Not listed yet.")

    if tcp:
        _section(lines, "Last TCP check")
        lines += tcp.splitlines()
    return "\n".join(lines) + "\n"
