"""Windows LAN interface policy for the Steam co-op companion.

26/8 is public address space. A peer there must belong to a live Radmin
adapter's actual on-link subnet. Never add 26/8 to the private LAN list.
"""
import ctypes as C
import ipaddress
import re
import socket
import struct


PRIVATE = tuple(map(ipaddress.IPv4Network,
                    ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')))
RADMIN = ipaddress.IPv4Network('26.0.0.0/8')
_DRIVER = re.compile(r'(?:Famatech )?Radmin VPN Ethernet Adapter(?: #\d+)?', re.I)
_IP_UNICAST_IF = getattr(socket, 'IP_UNICAST_IF', 31)  # Windows ws2ipdef.h


def _ip(value):
    if isinstance(value, str):
        try:
            return ipaddress.IPv4Address(value)
        except ValueError:
            pass
    return None


def _private(ip):
    return ip is not None and any(ip in net for net in PRIVATE)


def allowed(addr, lab=False):
    """Original static check. Only an Interfaces snapshot can allow a VPN peer."""
    return addr == '127.0.0.1' if lab else _private(_ip(addr))


# Only the leading fields used by the game are needed. Named pointers keep
# these layouts valid for both 32- and 64-bit Windows Python.
_U32 = C.c_uint32


class _SockaddrIn(C.Structure):
    _fields_ = [('family', C.c_uint16), ('port', C.c_uint16),
                ('address', C.c_ubyte * 4), ('padding', C.c_ubyte * 8)]


class _SocketAddress(C.Structure):
    _fields_ = [('ptr', C.POINTER(_SockaddrIn)), ('size', C.c_int)]


class _Unicast(C.Structure):
    pass


_Unicast._fields_ = [
    ('length', _U32), ('flags', _U32), ('next', C.POINTER(_Unicast)),
    ('address', _SocketAddress), ('prefix_origin', _U32), ('suffix_origin', _U32),
    ('dad_state', _U32), ('valid', _U32), ('preferred', _U32), ('lease', _U32),
    ('prefix', C.c_ubyte)]


class _Adapter(C.Structure):
    pass


_Adapter._fields_ = [
    ('length', _U32), ('index', _U32), ('next', C.POINTER(_Adapter)),
    ('name', C.c_void_p), ('unicast', C.POINTER(_Unicast)),
    ('anycast', C.c_void_p), ('multicast', C.c_void_p), ('dns', C.c_void_p),
    ('dns_suffix', C.c_void_p), ('description', C.c_wchar_p), ('alias', C.c_void_p),
    ('mac', C.c_ubyte * 8), ('mac_len', _U32), ('flags', _U32), ('mtu', _U32),
    ('if_type', _U32), ('oper_status', _U32)]


def _addresses(adapter):
    while adapter:
        card = adapter.contents
        adapter = card.next
        if (card.length < _Adapter.oper_status.offset + 4 or
                card.oper_status != 1 or not card.index):  # IfOperStatusUp
            continue
        entry = card.unicast
        while entry:
            row = entry.contents
            entry = row.next
            if (row.length <= _Unicast.prefix.offset or row.dad_state != 4
                    or not row.valid or not row.address.ptr
                    or row.address.size < C.sizeof(_SockaddrIn)):
                continue
            addr = row.address.ptr.contents
            if addr.family == socket.AF_INET:
                yield (socket.inet_ntoa(bytes(addr.address)), row.prefix,
                       card.index, card.description or '')


def _windows_rows():
    api = C.WinDLL('iphlpapi').GetAdaptersAddresses
    api.argtypes = [_U32, _U32, C.c_void_p, C.c_void_p, C.POINTER(_U32)]
    api.restype = _U32
    size = _U32(15 * 1024)
    for _ in range(3):
        buf = C.create_string_buffer(size.value)
        # Skip anycast, multicast and DNS servers. Use the per-address prefix.
        result = api(socket.AF_INET, 0x0e, None, buf, C.byref(size))
        if result == 0:
            yield from _addresses(C.cast(buf, C.POINTER(_Adapter)))
            return
        if result != 111:  # ERROR_BUFFER_OVERFLOW when adapters change
            return


class Interfaces(dict):
    """Local IP -> directed broadcast or None, with per-adapter peer checks."""

    def __init__(self, rows):
        super().__init__()
        self._vpn = {}
        for local, prefix, index, description in rows:
            ip = _ip(local)
            if ip is None or not 0 <= prefix <= 32:
                continue
            net = ipaddress.IPv4Network((ip, prefix), strict=False)
            if _private(ip):
                self[local] = (str(net.broadcast_address)
                               if prefix < 31 and _private(net.broadcast_address) else None)
            elif (index and net.subnet_of(RADMIN) and prefix < 32
                  and _DRIVER.fullmatch(description.strip())
                  and self._usable(ip, net)):
                self[local] = str(net.broadcast_address) if prefix < 31 else None
                self._vpn[local] = (net, index)

    @staticmethod
    def _usable(ip, net):
        return (ip in net and (net.prefixlen == 31 or
                              ip not in (net.network_address, net.broadcast_address)))

    def is_radmin(self, ip):
        return ip in self._vpn

    def allows(self, peer_ip, local_ip=None):
        peer = _ip(peer_ip)
        if local_ip is not None and local_ip not in self:
            return False
        if _private(peer):
            return not self.is_radmin(local_ip)
        if peer is None or peer not in RADMIN or peer_ip in self:
            return False
        if local_ip is None:
            return self.source(peer_ip) is not None
        return (self.is_radmin(local_ip)
                and self._usable(peer, self._vpn[local_ip][0]))

    def source(self, peer_ip):
        """Prefer the most specific Radmin subnet. Ordinary LAN uses Windows routing."""
        peer = _ip(peer_ip)
        if peer is None or peer not in RADMIN or peer_ip in self:
            return None
        matches = (ip for ip, (net, _) in self._vpn.items() if self._usable(peer, net))
        return max(matches, key=lambda ip: self._vpn[ip][0].prefixlen, default=None)

    def pin(self, sock, local_ip):
        """Restrict VPN unicast to the adapter index in network byte order."""
        if self.is_radmin(local_ip):
            index = self._vpn[local_ip][1]
            sock.setsockopt(socket.IPPROTO_IP, _IP_UNICAST_IF, struct.pack('!I', index))

    def connect(self, peer_ip, port, timeout=2):
        if not self.allows(peer_ip):
            raise OSError('Not an available LAN peer')
        local = self.source(peer_ip)
        if local is None:
            return socket.create_connection((peer_ip, port), timeout=timeout)
        # Discovery can outlive an adapter. Never retry on the default route.
        current = interfaces()
        if current._vpn.get(local) != self._vpn[local] or not current.allows(peer_ip, local):
            raise OSError('Radmin VPN adapter changed. Reopen Join Room.')
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.settimeout(timeout)
            self.pin(sock, local)
            sock.bind((local, 0))
            sock.connect((peer_ip, port))
            return sock
        except BaseException:
            sock.close()
            raise


def interfaces():
    return Interfaces(_windows_rows())
