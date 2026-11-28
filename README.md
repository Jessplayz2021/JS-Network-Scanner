# JS Network Scanner

A small desktop network tool written in Python. It shows the details of your current connection and checks whether specific TCP ports are open on a host you choose. The window is titled **JS Spec | Network Tool**.

**Status: in progress.** The connection overview and TCP checker work today. Scanning for nearby Wi-Fi networks and discovering devices on the local network are planned but not built yet.

## What it does

The app has two tabs.

**My connection** shows:

- your operating system
- your computer's name
- your local IPv4 address (found by looking up the computer's name)
- the Wi-Fi network you're connected to (SSID)
- the signal strength, where the system reports it

Press **Refresh information** to read everything again.

**TCP checker** tests up to 20 ports (comma-separated, for example `22,80,443`) on one host name or IPv4 address. Each port is tried once, with a 1.5-second timeout, and reported as:

- **Open**: the connection succeeded
- **Closed**: the connection was refused
- **No response**: nothing came back in time, which usually means a firewall is filtering it
- **Connection failed**: any other network error, with the reason

Both checks run in the background, so the window stays responsive. Nothing is uploaded anywhere.

## Requirements

- Python 3 with Tkinter. Tkinter comes with the standard Python installers for Windows and macOS. On Linux you may need to install it separately (for example `sudo apt install python3-tk` on Debian or Ubuntu).
- No third-party packages. Everything used is in the Python standard library.
- For Wi-Fi details, the system tool for your platform (see below).

## Running it

```sh
python main.py
```

Use `py main.py` on Windows or `python3 main.py` on macOS and Linux if `python` isn't on your path.

## Platform notes

The TCP checker and the computer name and address work the same everywhere. Wi-Fi details depend on a system tool for each platform:

| Platform | Tool used | Wi-Fi name | Signal strength |
| --- | --- | --- | --- |
| Windows | `netsh wlan show interfaces` | Yes | Yes |
| macOS | `networksetup -getairportnetwork en0` | Yes | No |
| Linux | `nmcli` (NetworkManager) | Yes | Yes (as a %) |

A few things to know:

- **Windows:** the output is read by its English labels, so on Windows set to another language the Wi-Fi name and signal may show as unavailable.
- **macOS:** the app assumes Wi-Fi is the `en0` interface, which is true on most Macs but not all. Newer macOS versions also limit access to the network name, so it may show as unavailable.
- **Linux:** NetworkManager (`nmcli`) is needed for Wi-Fi details. On some distributions the address lookup returns a loopback address such as `127.0.1.1` rather than your network address.
- If a tool is missing, times out or the device isn't on Wi-Fi, the app shows "Unavailable" instead of crashing.

## Planned

- Scanning for nearby Wi-Fi networks
- Discovering devices on the local network
- Better cross-platform Wi-Fi detection

## Responsible use

Only check hosts and networks you own or have permission to test. Probing other people's systems without permission can be illegal. The TCP checker reports whether connections succeed; it is not a security audit.
