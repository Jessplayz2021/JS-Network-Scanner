import queue
import threading
import tkinter as tk
from tkinter import messagebox, ttk

from netinfo import check_tcp_ports, get_local_info, get_wifi_details, parse_ports, primary_ipv4, users_os
from wifi_scan import channel_advice, scan_networks, signal_bars

WIFI_COLUMNS = (
    ("ssid", "Network", 170),
    ("signal", "Signal", 110),
    ("band", "Band", 95),
    ("channel", "Channel", 65),
    ("security", "Security", 170),
    ("aps", "APs", 45),
)


class NetworkTool(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("JS Spec | Network Tool")
        self.geometry("780x700")
        self.minsize(620, 600)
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
        tk.Label(header, text="Your connection, nearby Wi-Fi networks and targeted TCP checks",
                 bg="#0c0e14", fg="#aeb6c6", font=("Segoe UI", 10)).pack(anchor="w")

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=22, pady=(0, 10))
        self.info_tab = ttk.Frame(self.notebook, padding=22)
        self.wifi_tab = ttk.Frame(self.notebook, padding=22)
        self.check_tab = ttk.Frame(self.notebook, padding=22)
        self.notebook.add(self.info_tab, text="My connection")
        self.notebook.add(self.wifi_tab, text="Nearby Wi-Fi")
        self.notebook.add(self.check_tab, text="TCP checker")
        self.build_info_tab()
        self.build_wifi_tab()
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
        return value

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
