import os
import socket
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import netinfo  # noqa: E402

NETSH_INTERFACES = """
There is 1 interface on the system:

    Name                   : Wi-Fi
    Description            : Example Wi-Fi 6E adapter
    GUID                   : 00000000-0000-0000-0000-000000000000
    Physical address       : 00:11:22:33:44:55
    Interface type         : Primary
    State                  : connected
    SSID                   : Home: 5G
    AP BSSID               : 66:77:88:99:aa:bb
    Band                   : 5 GHz
    Channel                : 124
    Network type           : Infrastructure
    Radio type             : 802.11ax
    Authentication         : WPA2-Personal
    Cipher                 : CCMP
    Connection mode        : Auto Connect
    Receive rate (Mbps)    : 1201
    Transmit rate (Mbps)   : 960
    Signal                 : 85%
    Rssi                   : -50
    Profile                : Home: 5G
"""

NETSH_TWO_INTERFACES = """
There are 2 interfaces on the system:

    Name                   : Wi-Fi 2
    State                  : disconnected

    Name                   : Wi-Fi
    State                  : connected
    SSID                   : Upstairs
    Signal                 : 40%
"""


class SplitNmcliFields(unittest.TestCase):
    def test_plain_fields(self):
        self.assertEqual(netinfo.split_nmcli_fields("*:Home:72"), ["*", "Home", "72"])

    def test_escaped_colon_and_backslash(self):
        self.assertEqual(netinfo.split_nmcli_fields(r"*:Cafe\: Guest:50"), ["*", "Cafe: Guest", "50"])
        self.assertEqual(netinfo.split_nmcli_fields("a\\\\b:c"), ["a\\b", "c"])

    def test_trailing_backslash_is_kept(self):
        self.assertEqual(netinfo.split_nmcli_fields("abc\\"), ["abc\\"])


class ParseNetsh(unittest.TestCase):
    def test_reads_every_detail(self):
        details = netinfo.parse_netsh_interfaces(NETSH_INTERFACES)
        self.assertEqual(details["ssid"], "Home: 5G")
        self.assertEqual(details["signal"], "85% (-50 dBm)")
        self.assertEqual(details["band"], "5 GHz")
        self.assertEqual(details["channel"], "124")
        self.assertEqual(details["security"], "WPA2-Personal / CCMP")
        self.assertEqual(details["radio"], "802.11ax")
        self.assertEqual(details["link"], "1201 Mbps down / 960 Mbps up")

    def test_ap_bssid_is_not_taken_for_the_ssid(self):
        self.assertNotEqual(netinfo.parse_netsh_interfaces(NETSH_INTERFACES)["ssid"], "66:77:88:99:aa:bb")

    def test_picks_the_connected_interface(self):
        details = netinfo.parse_netsh_interfaces(NETSH_TWO_INTERFACES)
        self.assertEqual(details["ssid"], "Upstairs")
        self.assertEqual(details["signal"], "40%")

    def test_no_interfaces(self):
        self.assertEqual(netinfo.parse_netsh_interfaces("There is no wireless interface on the system."), {})
        self.assertEqual(netinfo.parse_netsh_interfaces(""), {})

    def test_disconnected_interface_has_no_ssid(self):
        details = netinfo.parse_netsh_interfaces("    Name : Wi-Fi\n    State : disconnected\n")
        self.assertIsNone(details["ssid"])
        self.assertIsNone(details["link"])


class ParseNmcli(unittest.TestCase):
    def test_reads_the_network_in_use(self):
        text = " :Neighbour:30:1:WPA2:130 Mbit/s\n*:Home\\:Net:72:36:WPA2 WPA3:540 Mbit/s\n"
        details = netinfo.parse_nmcli_wifi(text)
        self.assertEqual(details, {"ssid": "Home:Net", "signal": "72%", "channel": "36",
                                   "security": "WPA2 WPA3", "link": "540 Mbit/s"})

    def test_old_three_field_output_still_works(self):
        self.assertEqual(netinfo.parse_nmcli_wifi("*:Home:72")["signal"], "72%")

    def test_not_connected(self):
        self.assertEqual(netinfo.parse_nmcli_wifi(" :Neighbour:30\n"), {})


class ParseNetworksetup(unittest.TestCase):
    def test_reads_the_name(self):
        self.assertEqual(netinfo.parse_networksetup("Current Wi-Fi Network: Home\n"), {"ssid": "Home"})

    def test_not_associated(self):
        self.assertEqual(netinfo.parse_networksetup("You are not associated with an AirPort network.\n"), {})


class WifiDetails(unittest.TestCase):
    def test_missing_tool_gives_nothing(self):
        with mock.patch.object(netinfo, "run_tool", return_value=None):
            for os_name in ("Windows", "Darwin", "Linux"):
                self.assertEqual(netinfo.get_wifi_details(os_name), {})
            self.assertEqual(netinfo.get_wifi_info("Windows"), (None, None))

    def test_windows_uses_netsh(self):
        with mock.patch.object(netinfo, "run_tool", return_value=NETSH_INTERFACES) as tool:
            self.assertEqual(netinfo.get_wifi_info("Windows"), ("Home: 5G", "85% (-50 dBm)"))
        tool.assert_called_once_with(["netsh", "wlan", "show", "interfaces"])

    def test_unknown_os(self):
        self.assertEqual(netinfo.get_wifi_details("Plan9"), {})


class RunTool(unittest.TestCase):
    def test_missing_program(self):
        self.assertIsNone(netinfo.run_tool(["no-such-program-js-scanner"]))

    def test_failure_exit_code(self):
        self.assertIsNone(netinfo.run_tool([sys.executable, "-c", "import sys; sys.exit(3)"]))

    def test_output(self):
        self.assertEqual(netinfo.run_tool([sys.executable, "-c", "print('hi')"]).strip(), "hi")


class PrimaryIpv4(unittest.TestCase):
    def test_uses_the_routed_address(self):
        fake = mock.MagicMock()
        fake.__enter__.return_value.getsockname.return_value = ("192.168.1.20", 50000)
        with mock.patch.object(netinfo.socket, "socket", return_value=fake):
            self.assertEqual(netinfo.primary_ipv4(), "192.168.1.20")
        fake.__enter__.return_value.connect.assert_called_once_with(("192.0.2.1", 80))

    def test_no_route(self):
        fake = mock.MagicMock()
        fake.__enter__.return_value.connect.side_effect = OSError("Network is unreachable")
        with mock.patch.object(netinfo.socket, "socket", return_value=fake):
            self.assertIsNone(netinfo.primary_ipv4())

    def test_loopback_or_unset_is_not_an_answer(self):
        for address in ("0.0.0.0", "127.0.1.1"):
            fake = mock.MagicMock()
            fake.__enter__.return_value.getsockname.return_value = (address, 1)
            with mock.patch.object(netinfo.socket, "socket", return_value=fake):
                self.assertIsNone(netinfo.primary_ipv4())


class ParsePorts(unittest.TestCase):
    def test_valid_and_deduplicated(self):
        self.assertEqual(netinfo.parse_ports("22, 80,443,80"), [22, 80, 443])

    def test_rejects_bad_input(self):
        for text in ("", "abc", "22,,80", "0", "65536", "-1", ",".join(str(p) for p in range(1, 22))):
            with self.subTest(text=text), self.assertRaises(ValueError):
                netinfo.parse_ports(text)


class CheckTcpPorts(unittest.TestCase):
    def test_open_and_closed_on_this_computer(self):
        with socket.socket() as server:
            server.bind(("127.0.0.1", 0))
            server.listen()
            open_port = server.getsockname()[1]
            with socket.socket() as spare:
                spare.bind(("127.0.0.1", 0))
                closed_port = spare.getsockname()[1]
            results, address = netinfo.check_tcp_ports("127.0.0.1", [open_port, closed_port])
        self.assertEqual(address, "127.0.0.1")
        self.assertTrue(results[0][1].startswith("OPEN"))
        self.assertEqual(results[1][0], closed_port)
        self.assertFalse(results[1][1].startswith("OPEN"))

    def test_unresolvable_host(self):
        with mock.patch.object(netinfo.socket, "gethostbyname", side_effect=socket.gaierror("nope")):
            results, address = netinfo.check_tcp_ports("nowhere.invalid", [80])
        self.assertIsNone(address)
        self.assertIsNone(results[0][0])
        self.assertIn("Could not resolve", results[0][1])


if __name__ == "__main__":
    unittest.main()
