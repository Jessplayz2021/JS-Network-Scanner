import ipaddress
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import devices  # noqa: E402

ARP_WINDOWS = """
Interface: 192.168.0.165 --- 0x12
  Internet Address      Physical Address      Type
  192.168.0.1           38-17-b1-43-16-46     dynamic
  192.168.0.27          4e-91-dd-db-12-12     dynamic
  192.168.0.255         ff-ff-ff-ff-ff-ff     static
  224.0.0.22            01-00-5e-00-00-16     static

Interface: 172.26.32.1 --- 0x25
  Internet Address      Physical Address      Type
  172.26.45.198         00-15-5d-55-9d-bc     dynamic
  239.255.255.250       01-00-5e-7f-ff-fa     static
"""

ARP_MACOS = """? (192.168.1.1) at 38:17:b1:43:16:46 on en0 ifscope [ethernet]
? (192.168.1.20) at 0:17:88:48:14:3d on en0 ifscope [ethernet]
? (192.168.1.30) at (incomplete) on en0 ifscope [ethernet]
? (224.0.0.251) at 1:0:5e:0:0:fb on en0 ifscope permanent [ethernet]
"""

IP_NEIGH = """192.168.1.1 dev wlan0 lladdr 38:17:b1:43:16:46 REACHABLE
192.168.1.40 dev wlan0 lladdr c8:ff:77:6f:ef:89 STALE
192.168.1.41 dev wlan0  FAILED
192.168.1.42 dev wlan0 lladdr 9c:37:cb:9d:24:31 FAILED
"""


class Parsers(unittest.TestCase):
    def test_windows_keeps_interface_and_drops_broadcast_and_multicast(self):
        self.assertEqual(devices.parse_arp_windows(ARP_WINDOWS), [
            ("192.168.0.165", "192.168.0.1", "38:17:b1:43:16:46"),
            ("192.168.0.165", "192.168.0.27", "4e:91:dd:db:12:12"),
            ("172.26.32.1", "172.26.45.198", "00:15:5d:55:9d:bc"),
        ])

    def test_macos_pads_short_mac_parts_and_skips_incomplete(self):
        self.assertEqual(devices.parse_arp_bsd(ARP_MACOS), [
            (None, "192.168.1.1", "38:17:b1:43:16:46"),
            (None, "192.168.1.20", "00:17:88:48:14:3d"),
        ])

    def test_linux_skips_failed(self):
        self.assertEqual(devices.parse_ip_neigh(IP_NEIGH), [
            (None, "192.168.1.1", "38:17:b1:43:16:46"),
            (None, "192.168.1.40", "c8:ff:77:6f:ef:89"),
        ])

    def test_default_gateway(self):
        windows = ("Active Routes:\nNetwork Destination        Netmask          Gateway       Interface  Metric\n"
                   "          0.0.0.0          0.0.0.0      192.168.0.1    192.168.0.165     30\n")
        self.assertEqual(devices.parse_default_gateway(windows, "Windows"), "192.168.0.1")
        self.assertEqual(devices.parse_default_gateway("default via 10.0.0.1 dev eth0 proto dhcp\n", "Linux"), "10.0.0.1")
        self.assertEqual(devices.parse_default_gateway("   route to: default\n    gateway: 192.168.1.254\n", "Darwin"),
                         "192.168.1.254")
        self.assertIsNone(devices.parse_default_gateway("nothing here", "Linux"))


class Macs(unittest.TestCase):
    def test_normalise(self):
        self.assertEqual(devices.normalise_mac("38-17-B1-43-16-46"), "38:17:b1:43:16:46")
        self.assertEqual(devices.normalise_mac("0:17:88:48:14:3d"), "00:17:88:48:14:3d")

    def test_private_mac(self):
        self.assertTrue(devices.is_private_mac("4e:91:dd:db:12:12"))
        self.assertTrue(devices.is_private_mac("16:c5:b1:38:8c:f4"))
        self.assertFalse(devices.is_private_mac("38:17:b1:43:16:46"))
        self.assertFalse(devices.is_private_mac("not-a-mac"))


class SweepNetwork(unittest.TestCase):
    def test_private_home_range(self):
        self.assertEqual(devices.sweep_network("192.168.0.165"), ipaddress.IPv4Network("192.168.0.0/24"))
        self.assertEqual(devices.sweep_network("10.1.2.3"), ipaddress.IPv4Network("10.1.2.0/24"))

    def test_refuses_public_vpn_loopback_and_junk(self):
        for address in ("8.8.8.8", "100.118.159.48", "127.0.0.1", "169.254.10.10", None, "", "nope"):
            with self.subTest(address=address):
                self.assertIsNone(devices.sweep_network(address))


class BuildDevices(unittest.TestCase):
    def setUp(self):
        entries = devices.parse_arp_windows(ARP_WINDOWS)
        with mock.patch.object(devices.socket, "gethostname", return_value="my-pc"):
            self.devices = devices.build_devices(entries, "192.168.0.165", "192.168.0.1")

    def test_only_my_network_plus_this_computer(self):
        self.assertEqual([d["ip"] for d in self.devices], ["192.168.0.1", "192.168.0.27", "192.168.0.165"])

    def test_notes(self):
        router, phone, me = self.devices
        self.assertEqual(router["notes"], ["Router (default gateway)"])
        self.assertEqual(phone["notes"], ["Private MAC: likely a phone or laptop"])
        self.assertEqual((me["name"], me["notes"]), ("my-pc", ["This computer"]))

    def test_unknown_address_keeps_everything(self):
        result = devices.build_devices(devices.parse_ip_neigh(IP_NEIGH), None, None)
        self.assertEqual(len(result), 2)

    def test_sorted_numerically(self):
        entries = [(None, "192.168.1.100", "00:11:22:33:44:55"), (None, "192.168.1.9", "00:11:22:33:44:56")]
        result = devices.build_devices(entries, None, None)
        self.assertEqual([d["ip"] for d in result], ["192.168.1.9", "192.168.1.100"])


class LookupNames(unittest.TestCase):
    def test_names_filled_and_failures_left_blank(self):
        found = [{"ip": "192.168.0.1", "name": None}, {"ip": "192.168.0.2", "name": None},
                 {"ip": "192.168.0.3", "name": "kept"}]

        def fake(ip):
            if ip == "192.168.0.1":
                return ("router.home", [], [ip])
            raise OSError("no name")

        with mock.patch.object(devices.socket, "gethostbyaddr", side_effect=fake) as lookup:
            devices.lookup_names(found)
        self.assertEqual([d["name"] for d in found], ["router.home", None, "kept"])
        self.assertEqual(lookup.call_count, 2)


class WakeSweep(unittest.TestCase):
    def test_counts_only_real_replies(self):
        calls = []

        def fake_run(args, timeout=10, ok_only=True):
            calls.append(args)
            ip = args[-1]
            if ip.endswith(".1"):
                return "Reply from 192.168.5.1: bytes=32 time=2ms TTL=64"
            if ip.endswith(".2"):
                return "Reply from 192.168.5.9: Destination host unreachable."
            return None

        with mock.patch.object(devices, "run_tool", side_effect=fake_run):
            answered = devices.wake_sweep(ipaddress.IPv4Network("192.168.5.0/24"), "Windows", workers=8)
        self.assertEqual(answered, 1)
        self.assertEqual(len(calls), 254)
        self.assertEqual(calls[0][:5], ["ping", "-n", "1", "-w", "600"])

    def test_refuses_more_than_a_slash_24(self):
        with self.assertRaises(ValueError):
            devices.wake_sweep(ipaddress.IPv4Network("10.0.0.0/23"), "Linux")

    def test_ping_commands(self):
        self.assertEqual(devices.ping_command("10.0.0.1", "Linux"), ["ping", "-c", "1", "-W", "1", "10.0.0.1"])
        self.assertEqual(devices.ping_command("10.0.0.1", "Darwin"), ["ping", "-c", "1", "-t", "1", "10.0.0.1"])


class Discover(unittest.TestCase):
    def test_tool_missing(self):
        with mock.patch.object(devices, "run_tool", return_value=None):
            self.assertEqual(devices.discover("192.168.0.165", "Windows", names=False),
                             ([], "Could not read this computer's neighbour table."))

    def test_only_me(self):
        with mock.patch.object(devices, "read_neighbours", return_value=[]), \
                mock.patch.object(devices, "default_gateway", return_value=None):
            found, message = devices.discover("192.168.0.165", "Windows", names=False)
        self.assertEqual(len(found), 1)
        self.assertIn("wake-up sweep", message)


if __name__ == "__main__":
    unittest.main()
