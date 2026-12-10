import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import wifi_scan  # noqa: E402

NETSH_NETWORKS = """
Interface name : Wi-Fi
There are 4 networks currently visible.

SSID 1 : Home
    Network type            : Infrastructure
    Authentication          : WPA2-Personal
    Encryption              : CCMP
    BSSID 1                 : 00:11:22:33:44:55
         Signal             : 45%
         Radio type         : 802.11ax
         Band               : 2.4 GHz
         Channel            : 6
         Bss Load:
             Connected Stations:         0
             Channel Utilization:        73 (28 %)
    BSSID 2                 : 00:11:22:33:44:56
         Signal             : 88%
         Band               : 5 GHz
         Channel            : 124

SSID 2 : Cafe Free WiFi
    Network type            : Infrastructure
    Authentication          : Open
    Encryption              : None
    BSSID 1                 : 66:77:88:99:aa:bb
         Signal             : 30%
         Channel            : 1

SSID 3 :
    Network type            : Infrastructure
    Authentication          : WPA2-Personal
    Encryption              : CCMP
    BSSID 1                 : 66:77:88:99:aa:bc
         Signal             : 20%
         Band               : 2.4 GHz
         Channel            : 6

SSID 4 : OldRouter
    Network type            : Infrastructure
    Authentication          : WPA-Personal
    Encryption              : TKIP
    BSSID 1                 : 66:77:88:99:aa:bd
         Signal             : 60%
         Band               : 2.4 GHz
         Channel            : 11
"""

NMCLI_NETWORKS = """Home:72:36:5180 MHz:WPA2 WPA3
Home:40:6:2437 MHz:WPA2 WPA3
Cafe\\: Guest:55:11:2462 MHz:
::30:6:2437 MHz:WPA2
Six:66:37:6135 MHz:WPA3
"""

SYSTEM_PROFILER = """Wi-Fi:

      Software Versions:
          CoreWLAN: 16.0 (1657)
      Interfaces:
        en0:
          Card Type: Wi-Fi  (0x14E4, 0x4387)
          Status: Connected
          Current Network Information:
            Home:
              PHY Mode: 802.11ax
              Channel: 36 (5GHz, 80MHz)
              Network Type: Infrastructure
              Security: WPA2 Personal
              Signal / Noise: -55 dBm / -92 dBm
          Other Local Wi-Fi Networks:
            Neighbour:
              PHY Mode: 802.11n
              Channel: 6 (2GHz, 20MHz)
              Network Type: Infrastructure
              Security: WPA2 Personal
              Signal / Noise: -70 dBm / -90 dBm
            Library:
              PHY Mode: 802.11g
              Channel: 1 (2GHz, 20MHz)
              Security: None
        awdl0:
          Status: Off
"""


def by_name(networks):
    return {net["ssid"]: net for net in networks}


class NetshNetworks(unittest.TestCase):
    def setUp(self):
        self.networks = wifi_scan.parse_netsh_networks(NETSH_NETWORKS)
        self.named = by_name(self.networks)

    def test_every_network_once(self):
        self.assertEqual(sorted(self.named), ["(hidden network)", "Cafe Free WiFi", "Home", "OldRouter"])

    def test_access_points_merge_and_the_strongest_wins(self):
        home = self.named["Home"]
        self.assertEqual(home["aps"], 2)
        self.assertEqual(home["signal"], 88)
        self.assertEqual((home["band"], home["channel"]), ("5 GHz", "124"))
        self.assertEqual(home["bands"], ["2.4 GHz", "5 GHz"])
        self.assertEqual(home["security"], "WPA2-Personal / CCMP")
        self.assertEqual(home["rating"], "ok")

    def test_open_network_is_flagged(self):
        cafe = self.named["Cafe Free WiFi"]
        self.assertEqual(cafe["rating"], "open")
        self.assertEqual(cafe["rating_text"], "Open: no password")
        self.assertEqual(cafe["band"], "2.4 GHz")

    def test_tkip_is_weak(self):
        self.assertEqual(self.named["OldRouter"]["rating"], "weak")

    def test_sorted_strongest_first(self):
        self.assertEqual([n["signal"] for n in self.networks], [88, 60, 30, 20])

    def test_bss_load_percent_is_not_read_as_the_signal(self):
        self.assertNotEqual(self.named["Home"]["signal"], 28)

    def test_empty(self):
        self.assertEqual(wifi_scan.parse_netsh_networks(""), [])
        self.assertEqual(wifi_scan.parse_netsh_networks("There are 0 networks currently visible."), [])


class NmcliNetworks(unittest.TestCase):
    def setUp(self):
        self.named = by_name(wifi_scan.parse_nmcli_networks(NMCLI_NETWORKS))

    def test_merge_and_bands(self):
        home = self.named["Home"]
        self.assertEqual((home["aps"], home["signal"], home["band"]), (2, 72, "5 GHz"))
        self.assertEqual(home["bands"], ["2.4 GHz", "5 GHz"])

    def test_escaped_name_and_open(self):
        self.assertEqual(self.named["Cafe: Guest"]["rating"], "open")

    def test_hidden_and_6ghz(self):
        self.assertIn("(hidden network)", self.named)
        self.assertEqual(self.named["Six"]["band"], "6 GHz")


class SystemProfiler(unittest.TestCase):
    def test_reads_current_and_nearby_networks(self):
        named = by_name(wifi_scan.parse_system_profiler(SYSTEM_PROFILER))
        self.assertEqual(sorted(named), ["Home", "Library", "Neighbour"])
        self.assertEqual(named["Home"]["signal"], 90)
        self.assertEqual(named["Home"]["band"], "5 GHz")
        self.assertEqual(named["Neighbour"]["channel"], "6")
        self.assertEqual(named["Library"]["rating"], "open")
        self.assertIsNone(named["Library"]["signal"])

    def test_interface_names_are_not_networks(self):
        named = by_name(wifi_scan.parse_system_profiler(SYSTEM_PROFILER))
        self.assertNotIn("awdl0", named)
        self.assertNotIn("en0", named)


class SecurityRating(unittest.TestCase):
    def test_ratings(self):
        cases = {
            "Open": "open", "None": "open", "--": "open", "": "unknown",
            "WEP": "weak", "WPA-Personal / TKIP": "weak", "WPA1": "weak",
            "WPA2-Personal / CCMP": "ok", "WPA1 WPA2": "ok", "WPA3 Personal": "ok", "WPA2-Enterprise": "ok",
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(wifi_scan.security_rating(text)[0], expected)


class ChannelAdvice(unittest.TestCase):
    def test_equal(self):
        networks = [{"band": "2.4 GHz", "channel": c} for c in ("1", "6", "11")]
        self.assertEqual(wifi_scan.channel_advice(networks),
                         "2.4 GHz: channels 1, 6 and 11 are equally busy (1 network each).")

    def test_busiest_and_quietest(self):
        networks = [{"band": "2.4 GHz", "channel": c} for c in ("6", "7", "5", "11", "1", "11")]
        self.assertEqual(wifi_scan.channel_advice(networks),
                         "2.4 GHz: around channel 6 is the busiest (3 networks); channel 1 is the least used "
                         "(1 network). If your router is on 2.4 GHz, channel 1 is the one to try.")

    def test_every_2_4_radio_counts_once_per_network(self):
        networks = wifi_scan.parse_netsh_networks(NETSH_NETWORKS)
        home = by_name(networks)["Home"]
        self.assertEqual(home["radios"], [("2.4 GHz", "6"), ("5 GHz", "124")])
        # Home's 2.4 GHz radio on 6 counts even though its strongest signal is on 5 GHz.
        self.assertEqual(wifi_scan.channel_advice(networks),
                         "2.4 GHz: around channel 6 is the busiest (2 networks); channels 1 and 11 are the "
                         "least used (1 network each). If your router is on 2.4 GHz, try one of those.")

    def test_unknown_channel_is_skipped(self):
        self.assertEqual(wifi_scan.channel_advice([{"band": "2.4 GHz", "channel": None}]), "No 2.4 GHz networks seen.")

    def test_nothing_on_2_4(self):
        self.assertEqual(wifi_scan.channel_advice([{"band": "5 GHz", "channel": "36"}]), "No 2.4 GHz networks seen.")


class SignalBars(unittest.TestCase):
    def test_bars(self):
        self.assertEqual(wifi_scan.signal_bars(None), "?")
        self.assertEqual(wifi_scan.signal_bars(0), "0%  ")
        self.assertEqual(wifi_scan.signal_bars(1), "1%  ▂")
        self.assertEqual(wifi_scan.signal_bars(50), "50%  ▂▄")
        self.assertEqual(wifi_scan.signal_bars(100), "100%  ▂▄▆█")


class ScanNetworks(unittest.TestCase):
    def test_windows_location_hint(self):
        text = "Network shell commands need location permission to access WLAN information."
        with mock.patch.object(wifi_scan, "run_tool", return_value=text):
            networks, message = wifi_scan.scan_networks("Windows")
        self.assertEqual(networks, [])
        self.assertEqual(message, wifi_scan.LOCATION_HINT)

    def test_windows_ok(self):
        with mock.patch.object(wifi_scan, "run_tool", return_value=NETSH_NETWORKS) as tool:
            networks, message = wifi_scan.scan_networks("Windows")
        self.assertIsNone(message)
        self.assertEqual(len(networks), 4)
        tool.assert_called_once_with(["netsh", "wlan", "show", "networks", "mode=bssid"], ok_only=False)

    def test_missing_tool(self):
        with mock.patch.object(wifi_scan, "run_tool", return_value=None):
            for os_name in ("Windows", "Linux", "Darwin"):
                networks, message = wifi_scan.scan_networks(os_name)
                self.assertEqual(networks, [])
                self.assertTrue(message.startswith("Could not run"))

    def test_unsupported(self):
        self.assertEqual(wifi_scan.scan_networks("Plan9")[0], [])


if __name__ == "__main__":
    unittest.main()
