import os
import socket
import sys
import unittest
from datetime import datetime
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import health  # noqa: E402
import report  # noqa: E402

PING_WINDOWS = """
Pinging 192.168.0.1 with 32 bytes of data:
Reply from 192.168.0.1: bytes=32 time=1ms TTL=64
Reply from 192.168.0.1: bytes=32 time=2ms TTL=64

Ping statistics for 192.168.0.1:
    Packets: Sent = 4, Received = 3, Lost = 1 (25% loss),
Approximate round trip times in milli-seconds:
    Minimum = 1ms, Maximum = 3ms, Average = 2ms
"""

PING_WINDOWS_NONE = """
Ping statistics for 10.9.9.9:
    Packets: Sent = 4, Received = 0, Lost = 4 (100% loss),
"""

PING_LINUX = """
--- 1.1.1.1 ping statistics ---
4 packets transmitted, 4 received, 0% packet loss, time 3004ms
rtt min/avg/max/mdev = 11.204/13.556/16.010/1.722 ms
"""

PING_MACOS = """
--- 1.1.1.1 ping statistics ---
4 packets transmitted, 4 packets received, 0.0% packet loss
round-trip min/avg/max/stddev = 10.1/12.5/15.0/1.9 ms
"""

IPCONFIG_ALL = """
Windows IP Configuration

   Host Name . . . . . . . . . . . . : my-pc
   DNS Suffix Search List. . . . . . : example.net

Unknown adapter Tailscale:

   IPv4 Address. . . . . . . . . . . : 100.118.159.48(Preferred)
   DNS Servers . . . . . . . . . . . : 100.100.100.100
   Connection-specific DNS Suffix Search List :
                                       tail.example.net

Wireless LAN adapter Wi-Fi:

   IPv4 Address. . . . . . . . . . . : 192.168.0.165(Preferred)
   Default Gateway . . . . . . . . . : 192.168.0.1
   DNS Servers . . . . . . . . . . . : 194.168.4.100
                                       194.168.8.100
   NetBIOS over Tcpip. . . . . . . . : Enabled
                                       10.10.10.10

Ethernet adapter vEthernet (WSL):

   IPv4 Address. . . . . . . . . . . : 192.168.0.16(Preferred)
   DNS Servers . . . . . . . . . . . : 9.9.9.9
"""


class ParsePing(unittest.TestCase):
    def test_windows(self):
        self.assertEqual(health.parse_ping(PING_WINDOWS), {"sent": 4, "received": 3, "loss": 25.0,
                                                           "avg_ms": 2.0, "min_ms": 1.0, "max_ms": 3.0})

    def test_windows_no_answer(self):
        result = health.parse_ping(PING_WINDOWS_NONE)
        self.assertEqual((result["received"], result["loss"], result["avg_ms"]), (0, 100.0, None))

    def test_linux_and_macos(self):
        self.assertEqual(health.parse_ping(PING_LINUX)["avg_ms"], 13.556)
        mac = health.parse_ping(PING_MACOS)
        self.assertEqual((mac["received"], mac["loss"], mac["avg_ms"]), (4, 0.0, 12.5))

    def test_no_summary(self):
        self.assertIsNone(health.parse_ping(""))
        self.assertIsNone(health.parse_ping(None))
        self.assertIsNone(health.parse_ping("ping: unknown host"))

    def test_ping_args(self):
        self.assertEqual(health.ping_args("1.1.1.1", "Windows"), ["ping", "-n", "4", "-w", "1000", "1.1.1.1"])
        self.assertEqual(health.ping_args("1.1.1.1", "Linux")[:3], ["ping", "-c", "4"])


class DnsServers(unittest.TestCase):
    def test_picks_the_adapter_with_my_address(self):
        self.assertEqual(health.parse_ipconfig_dns(IPCONFIG_ALL, "192.168.0.165"), ["194.168.4.100", "194.168.8.100"])

    def test_a_prefix_of_another_address_does_not_match(self):
        self.assertEqual(health.parse_ipconfig_dns(IPCONFIG_ALL, "192.168.0.16"), ["9.9.9.9"])

    def test_unknown_address(self):
        self.assertEqual(health.parse_ipconfig_dns(IPCONFIG_ALL, "10.0.0.5"), [])
        self.assertEqual(health.parse_ipconfig_dns(IPCONFIG_ALL, None), [])

    def test_resolv_conf_and_scutil(self):
        self.assertEqual(health.parse_resolv_conf("# hi\nnameserver 1.1.1.1\nnameserver 8.8.8.8\nsearch home\n"),
                         ["1.1.1.1", "8.8.8.8"])
        scutil = "resolver #1\n  nameserver[0] : 192.168.1.1\nresolver #2\n  nameserver[0] : 192.168.1.1\n"
        self.assertEqual(health.parse_scutil_dns(scutil), ["192.168.1.1"])


class Ratings(unittest.TestCase):
    def test_rate_ping(self):
        self.assertEqual(health.rate_ping(None, 20), ("failed", "No answer"))
        self.assertEqual(health.rate_ping(health.parse_ping(PING_WINDOWS_NONE), 20)[0], "failed")
        self.assertEqual(health.rate_ping(health.parse_ping(PING_WINDOWS), 20),
                         ("lossy", "2 ms average, 25% of pings lost"))
        self.assertEqual(health.rate_ping(health.parse_ping(PING_LINUX), 10), ("slow", "13.556 ms average (slow)"))
        self.assertEqual(health.rate_ping(health.parse_ping(PING_LINUX), 100), ("good", "13.556 ms average"))

    def test_verdicts_point_at_the_right_place(self):
        cases = [
            (("good", "good", 20, "192.168.0.1"), "All good"),
            (("good", "failed", 20, "192.168.0.1"), "broadband"),
            (("failed", "failed", None, "192.168.0.1"), "router isn't answering"),
            (("failed", "good", 20, "192.168.0.1"), "ignore pings"),
            (("good", "good", None, "192.168.0.1"), "DNS"),
            (("lossy", "good", 20, "192.168.0.1"), "between this computer and the router"),
            (("good", "lossy", 20, "192.168.0.1"), "beyond your router"),
            (("good", "slow", 20, "192.168.0.1"), "slow"),
            (("good", "good", 900, "192.168.0.1"), "slow"),
            (("failed", "failed", None, None), "no default gateway"),
        ]
        for args, expected in cases:
            with self.subTest(args=args):
                self.assertIn(expected, health.verdict(*args))


class RunChecks(unittest.TestCase):
    def test_everything_together(self):
        with mock.patch.object(health, "ping", side_effect=lambda host, os_name=None: health.parse_ping(
                PING_LINUX if host == health.INTERNET_HOST else PING_MACOS)) as ping, \
                mock.patch.object(health, "time_lookup", return_value=(12.0, None)), \
                mock.patch.object(health, "dns_servers", return_value=["192.168.1.1"]):
            result = health.run_checks("192.168.1.5", "192.168.1.1", "Linux")
        self.assertEqual(ping.call_count, 2)
        self.assertEqual(result["router"], ("good", "12.5 ms average"))
        self.assertEqual(result["lookup"], ("good", "12 ms"))
        self.assertIn("All good", result["verdict"])

    def test_no_gateway_skips_the_router_ping(self):
        with mock.patch.object(health, "ping", return_value=None) as ping, \
                mock.patch.object(health, "time_lookup", return_value=(None, "no network")), \
                mock.patch.object(health, "dns_servers", return_value=[]):
            result = health.run_checks(None, None, "Linux")
        ping.assert_called_once_with(health.INTERNET_HOST, "Linux")
        self.assertEqual(result["lookup"], ("failed", "Failed (no network)"))

    def test_time_lookup_failure(self):
        with mock.patch.object(health.socket, "getaddrinfo", side_effect=socket.gaierror("nope")):
            self.assertEqual(health.time_lookup("x.invalid"), (None, "nope"))


class Report(unittest.TestCase):
    NOW = datetime(2026, 12, 10, 21, 30)

    def test_empty_report_says_what_is_missing(self):
        text = report.build_report(now=self.NOW)
        self.assertIn("Made 2026-12-10 21:30", text)
        for line in ("Not read yet.", "Not checked yet.", "Not scanned yet, or nothing found.", "Not listed yet."):
            self.assertIn(line, text)
        self.assertNotIn("Last TCP check", text)

    def test_full_report(self):
        net = {"ssid": "Home", "signal": 80, "bands": ["2.4 GHz", "5 GHz"], "band": "5 GHz", "channel": "36",
               "rating_text": "WPA2-Personal / CCMP", "aps": 2}
        device = {"ip": "192.168.0.1", "name": "router.home", "mac": "38:17:b1:43:16:46",
                  "notes": ["Router (default gateway)"]}
        checks = {"gateway": "192.168.0.1", "dns": ["1.1.1.1"], "router": ("good", "1 ms average"),
                  "internet": ("good", "13 ms average"), "lookup": ("good", "16 ms"), "verdict": "All good."}
        text = report.build_report(info=[("Operating system", "Windows")], health=checks, networks=[net],
                                   devices=[device], tcp="Host: 127.0.0.1\n80/tcp  CLOSED", now=self.NOW)
        self.assertIn("Operating system: Windows", text)
        self.assertIn("Verdict: All good.", text)
        self.assertIn("Home | 80% | 2.4 GHz + 5 GHz | channel 36 | WPA2-Personal / CCMP | 2 AP(s)", text)
        self.assertIn("192.168.0.1 | router.home | 38:17:b1:43:16:46 | Router (default gateway)", text)
        self.assertIn("80/tcp  CLOSED", text)

    def test_macs_can_be_left_out(self):
        device = {"ip": "192.168.0.9", "name": None, "mac": "4e:91:dd:db:12:12", "notes": []}
        text = report.build_report(devices=[device], include_macs=False, now=self.NOW)
        self.assertIn("192.168.0.9\n", text)
        self.assertNotIn("4e:91", text)


if __name__ == "__main__":
    unittest.main()
