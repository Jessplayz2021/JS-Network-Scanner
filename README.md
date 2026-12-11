# JS Network Scanner

A small desktop network tool written in Python. It shows the details of your current connection and checks its health, lists the Wi-Fi networks around you and the devices on your own network, and checks whether specific TCP ports are open on a host you choose. The window is titled **JS Spec | Network Tool**.

**Status: in progress.** The connection overview, health check, nearby Wi-Fi list, device list, TCP checker and report all work today.

## What it does

The app has five tabs.

**My connection** shows:

- your operating system
- your computer's name
- your local IPv4 address: the one your computer actually uses on its network (the address behind its default route; finding it sends no traffic)
- any other IPv4 addresses the computer has, such as VPN or virtual machine adapters
- the Wi-Fi network you're connected to (SSID)
- the signal strength, where the system reports it (on Windows also in dBm)
- the band and channel, the security type and the link speed, where the system reports them

Press **Refresh information** to read everything again.

**Health** checks your connection end to end and says where a problem most likely is:

- your router (the default gateway) and your DNS servers
- whether the router answers: 4 pings, with the average time and any lost pings
- whether the internet answers: 4 pings to `1.1.1.1`
- how long a name lookup takes (`example.com`)
- a one-line verdict, for example "Your router answers but the internet doesn't. The problem is most likely your broadband connection or provider, not this computer."

Under it, **Copy report** and **Save report...** give you everything the app has found so far as plain text: connection, health, nearby networks, devices and the last TCP check. That's handy for your notes or a help request. MAC addresses are left out unless you tick **Include MAC addresses**. The report can include your network's name and device addresses, so share it only with people you trust.

**Nearby Wi-Fi** lists the networks your Wi-Fi adapter heard in its last scan, strongest first:

- the network name (or "hidden network"), its signal as a % with bars, its band(s) and channel, and how many access points (APs) broadcast it
- its security, with **open networks (no password)** in red and **weak security** (WEP, WPA1 or TKIP-only) in amber, in words as well as colour
- a line of 2.4 GHz channel advice: which of the non-overlapping channels 1, 6 and 11 is busiest, and which is least used, if you want to move your own router

Click a column heading to sort by it. The list comes from the operating system's own last scan, so the app sends nothing itself.

**Devices** lists the devices on your own network:

- **Find devices** reads this computer's neighbour (ARP) table: devices it has recently talked to or heard from. This sends nothing.
- **Wake-up sweep** pings each of the 254 addresses on your network once, then reads the table again, so quiet devices show up too. It asks first, and it only runs on a private home or office network (`192.168.x.x`, `10.x.x.x`, `172.16-31.x.x`) and only on the /24 around this computer. It won't sweep public addresses or VPN ranges.
- Each device shows its address, its name where your network gives one, its MAC address, and notes: your router (the default gateway), this computer, and **private MACs**, the random addresses phones and laptops use for privacy.
- Double-click a device (or select it and press Enter) to send its address to the TCP checker.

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

## Tests

The network code lives in `netinfo.py`, apart from the window code in `main.py`, so it can be tested without opening a window. The tests use saved tool output, so they run on any platform:

```sh
python -m unittest discover -s tests
```

## Platform notes

The TCP checker and the computer name and address work the same everywhere. Wi-Fi details depend on a system tool for each platform:

### My connection

| Platform | Tool used | Wi-Fi name | Signal strength |
| --- | --- | --- | --- |
| Windows | `netsh wlan show interfaces` | Yes | Yes, with band, channel, security and link speed |
| macOS | `networksetup -getairportnetwork en0` | Yes | No |
| Linux | `nmcli` (NetworkManager) | Yes | Yes (as a %), with channel, security and rate |

### Nearby Wi-Fi

| Platform | Tool used | Notes |
| --- | --- | --- |
| Windows | `netsh wlan show networks mode=bssid` | Windows 11 only lists networks when Location is on (Settings > Privacy & security > Location, with desktop apps allowed). The app says so if that's why the list is empty. |
| macOS | `system_profiler SPAirPortDataType` | Best effort, not yet tried on a real Mac. Newer macOS may hide network names without Location access. |
| Linux | `nmcli` (NetworkManager) | Signal as a %; band from the frequency, including 6 GHz. |

### Health

| Platform | Pings | DNS servers |
| --- | --- | --- |
| Windows | `ping -n 4 -w 1000` | `ipconfig /all`, for the adapter with your address |
| macOS | `ping -c 4 -W 1000` | `scutil --dns` |
| Linux | `ping -c 4 -W 1` | `/etc/resolv.conf` |

Windows ping output is read by its English labels, like `netsh`. Some routers ignore pings: if the internet answers but the router doesn't, the verdict says that's usually fine.

### Devices

| Platform | Neighbour table | Default gateway | Ping |
| --- | --- | --- | --- |
| Windows | `arp -a` | `route print -4 0.0.0.0` | `ping -n 1 -w 600` |
| macOS | `arp -a -n` | `route -n get default` | `ping -c 1 -t 1` |
| Linux | `ip -4 neigh` | `ip -4 route show default` | `ping -c 1 -W 1` |

A ping only counts as an answer when a real reply (with a TTL) comes back. Many devices (and Windows PCs by default) don't answer pings but still appear in the table after the sweep. Names come from reverse DNS and many home routers don't provide them, so the Name column is often blank.

A few things to know:

- **Windows:** the output is read by its English labels, so on Windows set to another language the Wi-Fi name and signal may show as unavailable.
- **macOS:** the app assumes Wi-Fi is the `en0` interface, which is true on most Macs but not all. Newer macOS versions also limit access to the network name, so it may show as unavailable.
- **Linux:** NetworkManager (`nmcli`) is needed for Wi-Fi details.
- If a tool is missing, times out or the device isn't on Wi-Fi, the app shows "Unavailable" instead of crashing.

## Planned

- Device makers from the MAC address (needs an offline vendor list)
- Better cross-platform Wi-Fi detection

## Responsible use

Only check hosts and networks you own or have permission to test. Probing other people's systems without permission can be illegal. The TCP checker reports whether connections succeed; it is not a security audit.
