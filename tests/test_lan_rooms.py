"""Exercise Steam room creation and joining offline, including the Radmin route."""
from pathlib import Path
import socket
import struct
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'source/release-v0.10.10-mod/patch/payload/CampaignCoop/patch'))
import radmin_lan as vpn
import lan_rooms as rooms

LAN = ('10.7.4.2', 24, 4, 'Ethernet')
VPN = ('26.25.6.17', 28, 19, 'Famatech Radmin VPN Ethernet Adapter')
FAKE = (*VPN[:3], 'Ethernet')
PEER, PORT = '26.25.6.18', 42142
BUILD, NONCE = 'ac'*32, b'12345678'
QUERY = rooms.discover(BUILD, NONCE)
REPLY = rooms.discover(BUILD, NONCE, True)
PIN = (socket.IPPROTO_IP, getattr(socket, 'IP_UNICAST_IF', 31), struct.pack('!I', VPN[2]))


class Box:
    def __init__(self):
        self.data = bytearray(rooms.LIMIT)

    def _load(self, field):
        return struct.unpack_from('<I', self.data, field)[0]

    def _store(self, field, value):
        struct.pack_into('<I', self.data, field, value)

    def caption(self):
        return self.data[rooms.LABEL:rooms.LABEL+rooms.SIZE].split(b'\0', 1)[0].decode()


def fake_socket():
    sock = MagicMock()
    sock.__enter__.return_value = sock
    return sock


class TestRooms(unittest.TestCase):
    def setUp(self):
        self.box = Box()
        self.room = rooms.Rooms(self.box, SimpleNamespace(pid=17), BUILD, 1001, PORT)
        self.room.last = 5
        self.room.wanted = Mock(side_effect=[True, True, False])
        self.cards = self.enterContext(patch.object(vpn, '_windows_rows', return_value=[LAN, VPN]))
        self.sockets = self.enterContext(patch.object(socket, 'socket'))
        self.enterContext(patch.object(socket, 'create_connection',
                                       side_effect=AssertionError('Unexpected default route')))
        self.select = self.enterContext(patch.object(rooms.select, 'select', return_value=([], [], [])))
        clock = self.enterContext(patch.object(rooms, 'time'))
        clock.monotonic.side_effect = [0.0, 0.1, 0.2]
        self.clock = clock
        self.enterContext(patch.object(rooms.secrets, 'token_bytes', return_value=NONCE))
        self.picker = Mock()
        self.enterContext(patch.dict(sys.modules, {'lan_room_picker': SimpleNamespace(Picker=self.picker)}))

    def _host(self, local=VPN[0], peer=PEER):
        self.room.wanted.side_effect = [True, False]
        listener, udp, conn = fake_socket(), fake_socket(), fake_socket()
        self.sockets.side_effect = [listener, udp]
        self.select.return_value = [udp, listener], [], []
        udp.recvfrom.return_value = QUERY, (peer, 51000)
        listener.accept.return_value = conn, (peer, 51001)
        conn.getsockname.return_value = local, PORT
        return listener, udp, conn

    def test_host_prefers_vpn_and_routes_discovery_reply(self):
        listener, udp, conn = self._host()
        self.assertIs(self.room.host(), conn)
        self.assertEqual(self.box.caption(), VPN[0]+' >')
        listener.bind.assert_called_once_with(('0.0.0.0', PORT))
        udp.assert_has_calls([call.setsockopt(*PIN), call.sendto(REPLY, (PEER, 51000)),
                              call.setsockopt(*PIN[:2], 0)])
        conn.close.assert_not_called()

    def test_host_rejects_26_on_ordinary_adapter(self):
        self.cards.return_value = [LAN, FAKE]
        _, udp, conn = self._host(local=LAN[0])
        with self.assertRaises(rooms.Cancelled):
            self.room.host()
        self.assertEqual(self.box.caption(), LAN[0])
        udp.sendto.assert_not_called()
        conn.close.assert_called_once()

    def test_host_rechecks_disconnected_vpn_before_reply_or_accept(self):
        self.cards.side_effect = [[LAN, VPN], [LAN], [LAN]]
        _, udp, conn = self._host()
        with self.assertRaises(rooms.Cancelled):
            self.room.host()
        udp.sendto.assert_not_called()
        conn.close.assert_called_once()

    def _guest(self):
        self.room.last = 6
        lan, probe, tcp = fake_socket(), fake_socket(), fake_socket()
        self.sockets.side_effect = [lan, probe, tcp]
        return lan, probe, tcp

    def _assert_vpn_connect(self, tcp):
        self.assertEqual(self.sockets.call_args_list[-1], call(socket.AF_INET, socket.SOCK_STREAM))
        self.assertEqual(tcp.method_calls, [call.settimeout(2), call.setsockopt(*PIN),
                                           call.bind((VPN[0], 0)), call.connect((PEER, PORT))])

    def test_guest_discovery_and_native_confirmation(self):
        lan, probe, tcp = self._guest()
        probe.recvfrom.return_value = REPLY, (PEER, PORT)

        def select(readers, *_):
            self.assertEqual(readers, [lan, probe])
            if not self.box._load(rooms.VERSION):
                return [probe], [], []
            self.assertEqual(self.box.caption(), 'Join '+PEER)
            self.box._store(rooms.CHOOSE, self.box._load(rooms.VERSION))
            return [], [], []

        self.select.side_effect = select
        self.assertIs(self.room.join(), tcp)
        lan.sendto.assert_called_once_with(QUERY, ('10.7.4.255', PORT))
        probe.bind.assert_called_once_with((VPN[0], 0))
        probe.sendto.assert_called_once_with(QUERY, ('26.25.6.31', PORT))
        self.picker.assert_not_called()
        self._assert_vpn_connect(tcp)

    def test_guest_manual_ip_after_discovery_timeout(self):
        _, _, tcp = self._guest()
        self.clock.monotonic.side_effect = [0.0, 0.1, 3.1]
        self.picker.return_value.poll.return_value = PEER
        self.assertIs(self.room.join(), tcp)
        self.picker.assert_called_once_with(17, False)
        self.picker.return_value.poll.assert_called_once_with([])
        self.picker.return_value.close.assert_called_once()
        self._assert_vpn_connect(tcp)

    def test_wrong_interface_or_off_subnet_response_never_shown(self):
        lan, probe, tcp = self._guest()
        lan.recvfrom.return_value = REPLY, (PEER, PORT)
        probe.recvfrom.return_value = REPLY, ('26.25.6.33', PORT)
        self.select.return_value = [lan, probe], [], []
        with self.assertRaises(rooms.Cancelled):
            self.room.join()
        self.assertEqual(self.box.caption(), 'Finding Room')
        self.assertEqual(self.sockets.call_count, 2)
        tcp.connect.assert_not_called()

    def test_manual_entry_cannot_allow_26_without_radmin(self):
        self.cards.return_value = [LAN, FAKE]
        self.sockets.side_effect = [fake_socket()]
        self.box._store(rooms.MORE, 1)
        self.picker.return_value.poll.side_effect = [PEER, False]
        with self.assertRaises(rooms.Cancelled):
            self.room.join()
        self.picker.return_value.failed.assert_called_once()
        self.sockets.assert_called_once_with(socket.AF_INET, socket.SOCK_DGRAM)


if __name__ == '__main__':
    unittest.main()
