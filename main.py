import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from netinfo import check_tcp_ports, get_local_info, get_wifi_details, parse_ports, primary_ipv4, users_os
from devices import default_gateway, discover, sweep_network, wake_sweep
from health import INTERNET_HOST, run_checks
from report import build_report
from wifi_scan import channel_advice, scan_networks, signal_bars

WIFI_COLUMNS = (
    ("ssid", "Network", 170),
    ("signal", "Signal", 110),
    ("band", "Band", 95),
    ("channel", "Channel", 65),
    ("security", "Security", 170),
    ("aps", "APs", 45),
)

RATING_STYLE = {
    "good": ("\u2713", "#7bf3a2"),
    "slow": ("!", "#ffd27a"),
    "lossy": ("!", "#ffd27a"),
    "failed": ("\u2717", "#ff8a80"),
}

DEVICE_COLUMNS = (
    ("ip", "Address", 110),
    ("name", "Name", 120),
    ("mac", "MAC address", 135),
    ("notes", "Notes", 300),
)


class NetworkTool(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("JS Spec | Network Tool")
        self.geometry("800x730")
        self.minsize(640, 640)
        self.configure(bg="#0c0e14")
        self.worker_results = queue.Queue()

        theme = ttk.Style(self)
        theme.theme_use("clam")
        theme.configure("TFrame", background="#151922")
        theme.configure("TLabel", background="#151922", foreground="#f7f9fc", font=("Segoe UI", 10))
        theme.configure("Heading.TLabel", background="#151922", foreground="#7bf3a2", font=("Segoe UI", 16, "bold"))
        theme.configure("TButton", padding=8, font=("Segoe UI", 10, "bold"), background="#7bf3a2",
                        foreground="#0c0e14", bordercolor="#7bf3a2", lightcolor="#7bf3a2", darkcolor="#7bf3a2")
        theme.map("TButton",
                  background=[("disabled", "#2a3140"), ("active", "#a6f8c1")],
                  foreground=[("disabled", "#8a93a6")],
                  bordercolor=[("disabled", "#2a3140")])
        theme.configure("TNotebook", background="#0c0e14", borderwidth=0, bordercolor="#262c3a",
                        lightcolor="#151922", darkcolor="#151922")
        theme.configure("TNotebook.Tab", padding=(18, 10), background="#11151d", foreground="#aeb6c6",
                        bordercolor="#262c3a", lightcolor="#11151d", darkcolor="#11151d")
        theme.map("TNotebook.Tab",
                  background=[("selected", "#151922"), ("active", "#1a2030")],
                  foreground=[("selected", "#7bf3a2")],
                  lightcolor=[("selected", "#151922")],
                  padding=[("selected", (18, 10))],
                  expand=[("selected", (0, 0, 0, 0))])
        theme.configure("TEntry", fieldbackground="#0c0e14", foreground="#f7f9fc", insertcolor="#7bf3a2",
                        bordercolor="#262c3a", lightcolor="#262c3a", darkcolor="#262c3a", padding=6)
        theme.map("TEntry", bordercolor=[("focus", "#7bf3a2")], lightcolor=[("focus", "#7bf3a2")])
        theme.configure("Treeview", background="#0c0e14", fieldbackground="#0c0e14", foreground="#f7f9fc",
                        bordercolor="#262c3a", lightcolor="#0c0e14", darkcolor="#0c0e14", rowheight=26,
                        font=("Segoe UI", 10))
        theme.map("Treeview", background=[("selected", "#24324a")], foreground=[("selected", "#f7f9fc")])
        theme.configure("Treeview.Heading", background="#11151d", foreground="#aeb6c6", relief="flat",
                        bordercolor="#262c3a", lightcolor="#11151d", darkcolor="#11151d", font=("Segoe UI", 10, "bold"))
        theme.map("Treeview.Heading", background=[("active", "#1a2030")], foreground=[("active", "#7bf3a2")])
        theme.configure("Muted.TLabel", foreground="#aeb6c6")
        theme.configure("Vertical.TScrollbar", background="#262c3a", troughcolor="#0c0e14", bordercolor="#0c0e14",
                        lightcolor="#262c3a", darkcolor="#262c3a", arrowcolor="#aeb6c6")
        theme.map("Vertical.TScrollbar", background=[("active", "#34405a")])

        header = tk.Frame(self, bg="#0c0e14", padx=24, pady=18)
        header.pack(fill="x")
        tk.Label(header, text="JS SPEC  /  NETWORK TOOL", bg="#0c0e14", fg="#7bf3a2",
                 font=("Segoe UI", 20, "bold")).pack(anchor="w")
        tk.Label(header, text="Your connection and its health, nearby Wi-Fi, devices on your network and TCP checks",
                 bg="#0c0e14", fg="#aeb6c6", font=("Segoe UI", 10)).pack(anchor="w")

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=22, pady=(0, 10))
        self.info_tab = ttk.Frame(self.notebook, padding=22)
        self.health_tab = ttk.Frame(self.notebook, padding=22)
        self.wifi_tab = ttk.Frame(self.notebook, padding=22)
        self.devices_tab = ttk.Frame(self.notebook, padding=22)
        self.check_tab = ttk.Frame(self.notebook, padding=22)
        self.notebook.add(self.info_tab, text="My connection")
        self.notebook.add(self.health_tab, text="Health")
        self.notebook.add(self.wifi_tab, text="Nearby Wi-Fi")
        self.notebook.add(self.devices_tab, text="Devices")
        self.notebook.add(self.check_tab, text="TCP checker")
        self.info_rows = []
        self.health_result = None
        self.build_info_tab()
        self.build_health_tab()
        self.build_wifi_tab()
        self.build_devices_tab()
        self.build_check_tab()

        tk.Label(self, text="Use only on systems you own or are authorized to test  •  No data is uploaded",
                 bg="#0c0e14", fg="#aeb6c6", font=("Segoe UI", 9)).pack(pady=(0, 12))
        self.after(100, self.process_worker_results)
        self.refresh_info()

    def build_info_tab(self):
        ttk.Label(self.info_tab, text="Connection overview", style="Heading.TLabel").pack(anchor="w", pady=(0, 18))
        self.os_value = self.add_info_row("Operating system")
        self.host_value = self.add_info_row("Computer name")
        self.ip_value = self.add_info_row("Local IPv4 address")
        self.other_ips_value = self.add_info_row("Other IPv4 addresses")
        self.ssid_value = self.add_info_row("Wi-Fi network (SSID)")
        self.signal_value = self.add_info_row("Signal strength")
        self.band_value = self.add_info_row("Band and channel")
        self.security_value = self.add_info_row("Security")
        self.link_value = self.add_info_row("Link speed")
        self.refresh_button = ttk.Button(self.info_tab, text="Refresh information", command=self.refresh_info)
        self.refresh_button.pack(anchor="w", pady=18)
        ttk.Label(self.info_tab, text="Wi-Fi details depend on Wi-Fi hardware, system tools and OS language.",
                  wraplength=570).pack(anchor="w")

    def add_info_row(self, caption):
        frame = ttk.Frame(self.info_tab)
        frame.pack(fill="x", pady=4)
        ttk.Label(frame, text=f"{caption}:", width=29).pack(side="left")
        value = ttk.Label(frame, text="Loading...", wraplength=380)
        value.pack(side="left", fill="x", expand=True)
        self.info_rows.append((caption, value))
        return value

    def build_health_tab(self):
        ttk.Label(self.health_tab, text="Connection health", style="Heading.TLabel").pack(anchor="w", pady=(0, 8))
        ttk.Label(self.health_tab, wraplength=640, text=(
            f"Pings your router and a public address ({INTERNET_HOST}) four times each and looks up one "
            "name, then says where a problem most likely is.")).pack(anchor="w", pady=(0, 12))
        self.health_button = ttk.Button(self.health_tab, text="Run health check", command=self.start_health)
        self.health_button.pack(anchor="w", pady=(0, 12))
        self.health_rows = {}
        for key, caption in (("gateway", "Router (default gateway)"), ("dns", "DNS servers"),
                             ("router", "Router answers"), ("internet", "Internet answers"),
                             ("lookup", "Name lookup")):
            frame = ttk.Frame(self.health_tab)
            frame.pack(fill="x", pady=4)
            ttk.Label(frame, text=f"{caption}:", width=29).pack(side="left")
            mark = ttk.Label(frame, text="", width=2)
            mark.pack(side="left")
            value = ttk.Label(frame, text="-", wraplength=360)
            value.pack(side="left", fill="x", expand=True)
            self.health_rows[key] = (mark, value)
        self.health_verdict = ttk.Label(self.health_tab, text="", wraplength=640, font=("Segoe UI", 11, "bold"))
        self.health_verdict.pack(anchor="w", pady=(14, 0))

        ttk.Separator(self.health_tab).pack(fill="x", pady=16)
        ttk.Label(self.health_tab, wraplength=640, style="Muted.TLabel", text=(
            "Report: everything the app has found so far, as text, for your notes or a help request. "
            "It can include your network name and device addresses.")).pack(anchor="w")
        report_row = ttk.Frame(self.health_tab)
        report_row.pack(fill="x", pady=(10, 0))
        ttk.Button(report_row, text="Copy report", command=self.copy_report).pack(side="left")
        ttk.Button(report_row, text="Save report...", command=self.save_report).pack(side="left", padx=10)
        self.include_macs = tk.BooleanVar(value=False)
        ttk.Checkbutton(report_row, text="Include MAC addresses", variable=self.include_macs).pack(side="left", padx=6)
        self.report_status = ttk.Label(self.health_tab, text="", style="Muted.TLabel")
        self.report_status.pack(anchor="w", pady=(8, 0))

    def start_health(self):
        self.health_button.configure(state="disabled")
        self.health_verdict.configure(text="Checking... (about 5 to 10 seconds)")
        threading.Thread(target=self.health_worker, daemon=True).start()

    def health_worker(self):
        self.worker_results.put(("health", run_checks(primary_ipv4(), default_gateway(users_os), users_os)))

    def show_health(self, result):
        self.health_result = result
        gateway_mark, gateway_value = self.health_rows["gateway"]
        gateway_mark.configure(text="")
        gateway_value.configure(text=result["gateway"] or "None found")
        dns_mark, dns_value = self.health_rows["dns"]
        dns_mark.configure(text="")
        dns_value.configure(text=", ".join(result["dns"]) or "Unknown")
        for key in ("router", "internet", "lookup"):
            rating, words = result[key]
            symbol, colour = RATING_STYLE[rating]
            mark, value = self.health_rows[key]
            mark.configure(text=symbol, foreground=colour)
            value.configure(text=words)
        self.health_verdict.configure(text=result["verdict"])
        self.health_button.configure(state="normal")

    def current_report(self):
        info = [(caption, label.cget("text")) for caption, label in self.info_rows]
        tcp = self.output.get("1.0", "end").strip()
        return build_report(info=info, health=self.health_result, networks=self.wifi_networks,
                            devices=self.devices_found, tcp=tcp or None, include_macs=self.include_macs.get())

    def copy_report(self):
        self.clipboard_clear()
        self.clipboard_append(self.current_report())
        self.report_status.configure(text="Report copied to the clipboard.")

    def save_report(self):
        path = filedialog.asksaveasfilename(parent=self, title="Save report", defaultextension=".txt",
                                            initialfile="network-report.txt",
                                            filetypes=[("Text files", "*.txt"), ("All files", "*.*")])
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(self.current_report())
        except OSError as exc:
            messagebox.showerror("Save report", f"Couldn't save the report: {exc}")
            return
        self.report_status.configure(text=f"Saved to {path}")

    def build_wifi_tab(self):
        ttk.Label(self.wifi_tab, text="Nearby Wi-Fi networks", style="Heading.TLabel").pack(anchor="w", pady=(0, 8))
        ttk.Label(self.wifi_tab, wraplength=640, text=(
            "The networks your Wi-Fi adapter heard in its last scan, strongest first. Open networks "
            "(no password) and weak security are marked. Click a column heading to sort.")).pack(anchor="w", pady=(0, 12))
        controls = ttk.Frame(self.wifi_tab)
        controls.pack(fill="x", pady=(0, 10))
        self.wifi_button = ttk.Button(controls, text="Scan for networks", command=self.start_wifi_scan)
        self.wifi_button.pack(side="left")
        self.wifi_status = ttk.Label(controls, text="Press Scan to list networks.", style="Muted.TLabel")
        self.wifi_status.pack(side="left", padx=14)

        table = ttk.Frame(self.wifi_tab)
        table.pack(fill="both", expand=True)
        self.wifi_tree = ttk.Treeview(table, columns=[c[0] for c in WIFI_COLUMNS], show="headings", height=8,
                                      selectmode="browse")
        for key, title, width in WIFI_COLUMNS:
            self.wifi_tree.heading(key, text=title, command=lambda k=key: self.sort_wifi(k))
            self.wifi_tree.column(key, width=width, minwidth=60, stretch=key in ("ssid", "security"),
                                  anchor="w" if key in ("ssid", "security", "signal") else "center")
        self.wifi_tree.tag_configure("open", foreground="#ff8a80")
        self.wifi_tree.tag_configure("weak", foreground="#ffd27a")
        scroll = ttk.Scrollbar(table, orient="vertical", command=self.wifi_tree.yview)
        self.wifi_tree.configure(yscrollcommand=scroll.set)
        self.wifi_tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.wifi_advice = ttk.Label(self.wifi_tab, text="", wraplength=640, style="Muted.TLabel")
        self.wifi_advice.pack(anchor="w", pady=(10, 0))
        self.wifi_networks = []
        self.wifi_sort = ("signal", True)

    def start_wifi_scan(self):
        self.wifi_button.configure(state="disabled")
        self.wifi_status.configure(text="Scanning...")
        threading.Thread(target=self.wifi_worker, daemon=True).start()

    def wifi_worker(self):
        networks, message = scan_networks(users_os)
        self.worker_results.put(("wifi", networks, message))

    def sort_wifi(self, key):
        current, descending = self.wifi_sort
        self.wifi_sort = (key, not descending if key == current else key in ("signal", "aps"))
        self.fill_wifi_tree()

    def fill_wifi_tree(self):
        key, descending = self.wifi_sort

        def sort_value(net):
            value = net.get(key)
            if key == "channel":
                return int(value) if str(value).isdecimal() else -1
            if key in ("signal", "aps"):
                return value if value is not None else -1
            if key == "security":
                return net["rating_text"].lower()
            return str(value or "").lower()

        self.wifi_tree.delete(*self.wifi_tree.get_children())
        for net in sorted(self.wifi_networks, key=sort_value, reverse=descending):
            band = net["band"] or "?"
            if len(net["bands"]) > 1:
                band = " + ".join(b.replace(" GHz", "") for b in net["bands"]) + " GHz"
            tags = (net["rating"],) if net["rating"] in ("open", "weak") else ()
            self.wifi_tree.insert("", "end", tags=tags, values=(
                net["ssid"], signal_bars(net["signal"]), band, net["channel"] or "?",
                net["rating_text"], net["aps"]))
        for column, title, _ in WIFI_COLUMNS:
            arrow = (" \u25bc" if descending else " \u25b2") if column == key else ""
            self.wifi_tree.heading(column, text=title + arrow)

    def show_wifi(self, networks, message):
        self.wifi_networks = networks
        self.fill_wifi_tree()
        flagged = sum(1 for net in networks if net["rating"] in ("open", "weak"))
        if message:
            self.wifi_status.configure(text=message)
        else:
            summary = f"{len(networks)} network{'s' if len(networks) != 1 else ''} found"
            if flagged:
                summary += f", {flagged} with no or weak security"
            self.wifi_status.configure(text=summary + ".")
        self.wifi_advice.configure(text=channel_advice(networks) if networks else "")
        self.wifi_button.configure(state="normal")

    def build_devices_tab(self):
        ttk.Label(self.devices_tab, text="Devices on my network", style="Heading.TLabel").pack(anchor="w", pady=(0, 8))
        ttk.Label(self.devices_tab, wraplength=640, text=(
            "Find devices lists what this computer already knows about from its neighbour (ARP) table, "
            "without sending anything. A wake-up sweep pings each address on your own private network "
            "once, so quiet devices show up too. Only sweep networks you own or manage.")).pack(anchor="w", pady=(0, 12))
        controls = ttk.Frame(self.devices_tab)
        controls.pack(fill="x", pady=(0, 10))
        self.devices_button = ttk.Button(controls, text="Find devices", command=self.start_devices)
        self.devices_button.pack(side="left")
        self.sweep_button = ttk.Button(controls, text="Wake-up sweep", command=self.start_sweep)
        self.sweep_button.pack(side="left", padx=(10, 0))
        self.devices_status = ttk.Label(controls, text="Press Find devices to list them.", style="Muted.TLabel")
        self.devices_status.pack(side="left", padx=14)

        table = ttk.Frame(self.devices_tab)
        table.pack(fill="both", expand=True)
        self.devices_tree = ttk.Treeview(table, columns=[c[0] for c in DEVICE_COLUMNS], show="headings", height=9,
                                         selectmode="browse")
        for key, title, width in DEVICE_COLUMNS:
            self.devices_tree.heading(key, text=title)
            self.devices_tree.column(key, width=width, minwidth=60, stretch=key in ("name", "notes"), anchor="w")
        self.devices_tree.tag_configure("me", foreground="#7bf3a2")
        self.devices_tree.tag_configure("router", foreground="#8cc8ff")
        scroll = ttk.Scrollbar(table, orient="vertical", command=self.devices_tree.yview)
        self.devices_tree.configure(yscrollcommand=scroll.set)
        self.devices_tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.devices_tree.bind("<Double-1>", self.check_selected_device)
        self.devices_tree.bind("<Return>", self.check_selected_device)
        ttk.Label(self.devices_tab, text="Double-click a device (or select it and press Enter) to check its ports.",
                  style="Muted.TLabel").pack(anchor="w", pady=(10, 0))
        self.devices_found = []

    def check_selected_device(self, _event=None):
        selected = self.devices_tree.selection()
        if not selected:
            return
        address = self.devices_tree.item(selected[0], "values")[0]
        self.host_entry.delete(0, "end")
        self.host_entry.insert(0, address)
        self.notebook.select(self.check_tab)
        self.ports_entry.focus_set()

    def set_device_buttons(self, state):
        self.devices_button.configure(state=state)
        self.sweep_button.configure(state=state)

    def start_devices(self):
        self.set_device_buttons("disabled")
        self.devices_status.configure(text="Reading the neighbour table...")
        threading.Thread(target=self.devices_worker, args=(False,), daemon=True).start()

    def start_sweep(self):
        network = sweep_network(primary_ipv4())
        if network is None:
            messagebox.showinfo("Wake-up sweep", "A sweep only runs on a private home or office network "
                                "(such as 192.168.x.x or 10.x.x.x), and this computer isn't on one right now.")
            return
        if not messagebox.askyesno("Wake-up sweep", f"This pings each of the 254 addresses in {network} once.\n\n"
                                   "Only do this on a network you own or manage. Go ahead?"):
            return
        self.set_device_buttons("disabled")
        self.devices_status.configure(text=f"Sweeping {network}...")
        threading.Thread(target=self.devices_worker, args=(True, network), daemon=True).start()

    def devices_worker(self, sweep, network=None):
        answered = None
        if sweep:
            answered = wake_sweep(network, users_os,
                                  progress=lambda done, total: self.worker_results.put(("sweep", done, total)))
        found, message = discover(primary_ipv4(), users_os)
        self.worker_results.put(("devices", found, message, answered))

    def show_devices(self, found, message, answered):
        self.devices_found = found
        self.devices_tree.delete(*self.devices_tree.get_children())
        for device in found:
            notes = device["notes"]
            tags = ("me",) if "This computer" in notes else ("router",) if notes and notes[0].startswith("Router") else ()
            self.devices_tree.insert("", "end", tags=tags, values=(
                device["ip"], device["name"] or "", device["mac"] or "", "; ".join(notes)))
        if message:
            text = message
        else:
            text = f"{len(found)} devices, including this computer."
        if answered is not None:
            text = f"{answered} answered the sweep. " + text
        self.devices_status.configure(text=text)
        self.set_device_buttons("normal")

    def build_check_tab(self):
        ttk.Label(self.check_tab, text="Targeted TCP checker", style="Heading.TLabel").pack(anchor="w", pady=(0, 8))
        ttk.Label(self.check_tab, text="Checks specific ports on one host you have permission to test.",
                  wraplength=600).pack(anchor="w", pady=(0, 16))
        ttk.Label(self.check_tab, text="Host or IPv4 address").pack(anchor="w")
        self.host_entry = ttk.Entry(self.check_tab, width=50)
        self.host_entry.insert(0, "127.0.0.1")
        self.host_entry.pack(anchor="w", fill="x", pady=(4, 14))
        ttk.Label(self.check_tab, text="TCP ports (comma-separated, maximum 20)").pack(anchor="w")
        self.ports_entry = ttk.Entry(self.check_tab, width=50)
        self.ports_entry.insert(0, "22,80,443")
        self.ports_entry.pack(anchor="w", fill="x", pady=(4, 14))
        self.scan_button = ttk.Button(self.check_tab, text="Check TCP ports", command=self.start_check)
        self.scan_button.pack(anchor="w", pady=(0, 12))
        self.output = tk.Text(self.check_tab, height=12, bg="#0c0e14", fg="#f7f9fc",
                              insertbackground="#7bf3a2", relief="flat", padx=14, pady=12,
                              font=("Consolas", 10), wrap="word", state="disabled")
        self.output.pack(fill="both", expand=True)

    def refresh_info(self):
        self.refresh_button.configure(state="disabled")
        self.ssid_value.configure(text="Checking...")
        threading.Thread(target=self.info_worker, daemon=True).start()

    def info_worker(self):
        wifi = get_wifi_details(users_os)
        hostname, addresses = get_local_info()
        self.worker_results.put(("info", users_os, hostname, primary_ipv4(), addresses, wifi))

    def start_check(self):
        host = self.host_entry.get().strip()
        if not host or len(host) > 253 or any(character.isspace() for character in host):
            messagebox.showerror("Invalid host", "Enter a valid hostname or IPv4 address.")
            return
        try:
            ports = parse_ports(self.ports_entry.get())
        except ValueError as exc:
            messagebox.showerror("Invalid ports", str(exc))
            return
        self.scan_button.configure(state="disabled")
        self.set_output(f"Checking {host} on {len(ports)} TCP port(s)...\n")
        threading.Thread(target=self.check_worker, args=(host, ports), daemon=True).start()

    def check_worker(self, host, ports):
        results, address = check_tcp_ports(host, ports)
        self.worker_results.put(("check", host, address, results))

    def set_output(self, text):
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        self.output.insert("end", text)
        self.output.configure(state="disabled")

    def process_worker_results(self):
        try:
            while True:
                result = self.worker_results.get_nowait()
                if result[0] == "info":
                    _, os_name, hostname, primary, addresses, wifi = result
                    others = [address for address in addresses if address != primary]
                    self.os_value.configure(text=os_name)
                    self.host_value.configure(text=hostname)
                    self.ip_value.configure(text=primary or "Unavailable (no network route)")
                    self.other_ips_value.configure(text=", ".join(others) if others else "None")
                    self.ssid_value.configure(text=wifi.get("ssid") or "Unavailable / not connected")
                    self.signal_value.configure(text=wifi.get("signal") or "Unavailable")
                    band = " / channel ".join(v for v in (wifi.get("band"), wifi.get("channel")) if v)
                    if wifi.get("channel") and not wifi.get("band"):
                        band = f"Channel {wifi['channel']}"
                    self.band_value.configure(text=band or "Unavailable")
                    self.security_value.configure(text=wifi.get("security") or "Unavailable")
                    self.link_value.configure(text=wifi.get("link") or "Unavailable")
                    self.refresh_button.configure(state="normal")
                elif result[0] == "health":
                    self.show_health(result[1])
                elif result[0] == "sweep":
                    self.devices_status.configure(text=f"Sweeping... {result[1]} of {result[2]} addresses")
                elif result[0] == "devices":
                    self.show_devices(result[1], result[2], result[3])
                elif result[0] == "wifi":
                    self.show_wifi(result[1], result[2])
                elif result[0] == "check":
                    _, host, address, results = result
                    lines = [f"Host: {host}" + (f" ({address})" if address else ""), ""]
                    for port, status in results:
                        lines.append(f"{port}/tcp  {status}" if port is not None else status)
                    lines.append("\nNote: TCP connection results are not a security audit.")
                    self.set_output("\n".join(lines))
                    self.scan_button.configure(state="normal")
        except queue.Empty:
            pass
        self.after(100, self.process_worker_results)


if __name__ == "__main__":
    NetworkTool().mainloop()
