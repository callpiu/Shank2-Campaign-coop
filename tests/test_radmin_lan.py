"""Offline Radmin policy tests. No discovery traffic or real connections."""
import ctypes as C
import socket
import struct
import unittest
from unittest.mock import call, patch

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'source/release-v0.10.10-mod/patch/payload/CampaignCoop/patch'))
import radmin_lan as lan


DRIVER = 'Famatech Radmin VPN Ethernet Adapter'
LAN = ('192.168.2.3', 24, 5, 'Realtek Ethernet')
VPN = ('26.13.5.7', 8, 412, DRIVER)
PEER = '26.25.6.18'
PORT = 42142


class AdapterPolicy(unittest.TestCase):
    def test_original_ranges_and_loopback(self):
        for ip in ('172.16.0.2', '172.31.255.254', '10.4.1.2', '192.168.1.2'):
            self.assertTrue(lan.allowed(ip))
            self.assertFalse(lan.allowed(ip, lab=True))
        self.assertTrue(lan.allowed('127.0.0.1', lab=True))
        for ip in ('localhost', '26.1.2.3', '172.32.0.3', '127.0.0.1',
                   '192.168.3.8:42142', '::1', '8.8.8.8', '', None, 123):
            self.assertFalse(lan.allowed(ip))

    def test_physical_or_renamed_card_cannot_enable_public_addresses(self):
        for description in ('Ethernet', 'Radmin VPN', 'Fake ' + DRIVER, DRIVER + ' proxy'):
            rows = lan.Interfaces([LAN, (*VPN[:3], description)])
            self.assertEqual(rows, {LAN[0]: '192.168.2.255'})
            self.assertFalse(rows.allows(PEER))
            self.assertIsNone(rows.source(PEER))
        for bad in (('25.1.2.3', 8, 4, DRIVER), (VPN[0], 7, 4, DRIVER),
                    (VPN[0], 32, 4, DRIVER), (VPN[0], 8, 0, DRIVER)):
            self.assertEqual(lan.Interfaces([bad]), {})

    def test_only_on_link_radmin_peers(self):
        local = VPN[0]
        rows = lan.Interfaces([LAN, VPN])
        self.assertEqual(rows[local], '26.255.255.255')
        self.assertTrue(rows.is_radmin(local))
        self.assertFalse(rows.is_radmin(PEER))
        self.assertTrue(rows.allows(PEER))
        self.assertTrue(rows.allows(PEER, local))
        self.assertFalse(rows.allows(PEER, LAN[0]))
        self.assertFalse(rows.allows(PEER, '26.23.4.5'))
        self.assertFalse(rows.allows('172.19.163.2', local))
        self.assertTrue(rows.allows('172.19.163.2', LAN[0]))
        self.assertIsNone(rows.source('172.19.163.2'))
        for ip in (local, '26.0.0.0', rows[local], '26.1.5.256', '26.25.6.18:80',
                   '224.0.0.1', '0.0.0.0', '27.1.1.1', '26.000.001.001', 'example.com'):
            self.assertFalse(rows.allows(ip))
            self.assertIsNone(rows.source(ip))

    def test_narrow_subnet_and_multiple_cards(self):
        narrow = ('26.25.6.17', 28, 9, DRIVER + ' #2')
        rows = lan.Interfaces([narrow])
        self.assertEqual(rows[narrow[0]], '26.25.6.31')
        self.assertTrue(rows.allows(PEER))
        for ip in ('26.25.6.16', '26.25.6.31', '26.25.6.32'):
            self.assertFalse(rows.allows(ip))
        rows = lan.Interfaces([VPN, narrow])
        self.assertEqual(rows.source(PEER), narrow[0])
        self.assertEqual(rows.source('26.120.6.18'), VPN[0])
        self.assertFalse(rows.allows('26.120.6.18', narrow[0]))
        pair = lan.Interfaces([('26.0.5.2', 31, 5, DRIVER)])
        self.assertIsNone(pair['26.0.5.2'])
        self.assertTrue(pair.allows('26.0.5.3'))

    def test_windows_up_state_and_driver_description(self):
        addr = lan._SockaddrIn()
        addr.family = socket.AF_INET
        addr.address[:] = socket.inet_aton(VPN[0])
        row = lan._Unicast()
        row.length, row.valid, row.dad_state, row.prefix = C.sizeof(row), 60, 4, 8
        row.address.ptr, row.address.size = C.pointer(addr), C.sizeof(addr)
        card = lan._Adapter()
        card.length, card.index, card.oper_status = C.sizeof(card), VPN[2], 1
        card.unicast, card.description = C.pointer(row), DRIVER
        def enumerate_card():
            return list(lan._addresses(C.pointer(card)))
        self.assertEqual(enumerate_card(), [VPN])
        for obj, field, value in ((card, 'oper_status', 2), (card, 'length', 16),
                                  (row, 'length', 16), (row, 'dad_state', 2),
                                  (row, 'valid', 0), (addr, 'family', socket.AF_INET6)):
            original = getattr(obj, field)
            setattr(obj, field, value)
            self.assertFalse(enumerate_card())
            setattr(obj, field, original)


class Connections(unittest.TestCase):
    def setUp(self):
        self.rows = lan.Interfaces([LAN, VPN])
        self.sockets = patch.object(lan.socket, 'socket')
        self.factory = self.sockets.start()
        self.addCleanup(self.sockets.stop)
        self.ordinary = patch.object(lan.socket, 'create_connection')
        self.default = self.ordinary.start()
        self.addCleanup(self.ordinary.stop)

    def test_vpn_connection_pins_interface_and_source(self):
        with patch.object(lan, '_windows_rows', return_value=[LAN, VPN]):
            sock = self.rows.connect(PEER, PORT, timeout=3)
        self.factory.assert_called_once_with(socket.AF_INET, socket.SOCK_STREAM)
        self.assertEqual(sock.method_calls, [
            call.settimeout(3),
            call.setsockopt(socket.IPPROTO_IP, 31, struct.pack('!I', VPN[2])),
            call.bind((VPN[0], 0)), call.connect((PEER, PORT))])
        self.default.assert_not_called()

    def test_private_connection_keeps_existing_route(self):
        self.rows.connect('172.19.163.2', PORT)
        self.default.assert_called_once_with(('172.19.163.2', PORT), timeout=2)
        self.factory.assert_not_called()

    def test_no_default_route_on_interface_change_or_pin_failure(self):
        for current in ([LAN], [(VPN[0], 8, 1, DRIVER)], [(VPN[0], 8, VPN[2], 'Other')]):
            with patch.object(lan, '_windows_rows', return_value=current):
                with self.assertRaises(OSError):
                    self.rows.connect(PEER, PORT)
        with self.assertRaises(OSError):
            self.rows.connect('8.8.8.8', PORT)
        self.factory.assert_not_called()
        sock = self.factory.return_value
        sock.setsockopt.side_effect = OSError('No route')
        with patch.object(lan, '_windows_rows', return_value=[VPN]):
            with self.assertRaises(OSError):
                self.rows.connect(PEER, PORT)
        sock.close.assert_called_once_with()
        sock.connect.assert_not_called()
        self.default.assert_not_called()


if __name__ == '__main__':
    unittest.main()
