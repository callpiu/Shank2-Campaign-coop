"""Framed point-to-point transport for the isolated Shank 2 LAN prototype.

The bootstrap may block with a deadline. The game-facing packet methods
never wait for the network. Both ends must agree on the build and map.
"""
import collections
import socket
import struct
import time

HELLO = struct.Struct('!6sB32sH')
FRAME = struct.Struct('!BH')
CHECKPOINT_CHANNEL = 7
CHECKPOINT_PACKET = struct.Struct('!BII32s')
EPOCH_CHANNEL = 8
EPOCH_CONTROL = struct.Struct('!BI')
EPOCH_TAG = struct.Struct('!I')
MAGIC = b'S2LAN\x01'
MAX_PACKET = 1024
MAX_QUEUED = 256


def read_exact(sock, count, deadline):
    data = bytearray()
    while len(data) < count:
        remaining = deadline-time.monotonic()
        if remaining <= 0:
            raise TimeoutError('Peer handshake timed out')
        sock.settimeout(remaining)
        data.extend(chunk := sock.recv(count-len(data)))
        if not chunk:
            raise ConnectionError('Peer disconnected during handshake')
    return bytes(data)


class LanTransport:
    """One match connection. Each side drives pump from its own I/O loop."""

    def __init__(self, sock, *, host, build, chapter, timeout=5, allow_lobby=False,
                 allow_invite=False, allow_player_state=False, allow_start=False,
                 allow_intro_sync=False, allow_checkpoint_vote=False, allow_epoch=False):
        self.sock = sock
        role = 1 if host else 2
        try:
            token = bytes.fromhex(build)
            if len(token) != 32 or not 0 <= chapter <= 7:
                raise ValueError('Expected a build SHA-256 and campaign chapter 0 to 7')
            deadline = time.monotonic()+timeout
            sock.settimeout(timeout)
            sock.sendall(HELLO.pack(MAGIC, role, token, chapter))
            expected = (MAGIC, 3-role, token, chapter)
            if HELLO.unpack(read_exact(sock, HELLO.size, deadline)) != expected:
                raise ConnectionError('Peer role, protocol, build or chapter does not match')
            sock.setblocking(False)
        except (OSError, ValueError):
            sock.close()
            raise
        self.closed = False
        self.allow_lobby = allow_lobby
        self.allow_invite = allow_invite
        self.allow_player_state = allow_player_state
        self.allow_start = allow_start
        self.allow_intro_sync = allow_intro_sync
        self.allow_checkpoint_vote = allow_checkpoint_vote
        self.allow_epoch = allow_epoch
        self.incoming = bytearray()
        self.received = tuple(collections.deque() for _ in range(EPOCH_CHANNEL + 4))
        self.outgoing = collections.deque()
        self.sent_offset = 0

    def enqueue(self, channel, packet):
        if self.closed:
            raise ConnectionError('Match transport is closed')
        if not self._valid_frame(channel,len(packet)):
            raise ValueError('Invalid game packet')
        if len(self.outgoing) >= MAX_QUEUED:
            self.close()
            raise ConnectionError('Peer stopped accepting game packets')
        self.outgoing.append(FRAME.pack(channel, len(packet)) + packet)

    def _valid_frame(self, channel, length):
        if channel == 11: return self.allow_start and length == 12
        if channel == 10: return self.allow_start and length == 20
        if channel == 9: return self.allow_start and length == 4
        if channel == 2:
            return self.allow_lobby and length == 16
        if channel == 3:
            return self.allow_invite and length == 1
        if channel == 4:
            return self.allow_player_state and length == 12
        if channel == 5:
            return self.allow_start and length == 12
        if channel == 6:
            return self.allow_intro_sync and length in (1,9)
        if channel == CHECKPOINT_CHANNEL:
            return self.allow_checkpoint_vote and length == CHECKPOINT_PACKET.size
        if channel == EPOCH_CHANNEL:
            return self.allow_epoch and length == EPOCH_CONTROL.size
        tag = EPOCH_TAG.size if self.allow_epoch else 0
        return channel in (0,1) and 1+tag <= length <= MAX_PACKET+tag

    def _parse(self):
        consumed = 0
        while consumed + FRAME.size <= len(self.incoming):
            channel, length = FRAME.unpack_from(self.incoming, consumed)
            if not self._valid_frame(channel,length):
                raise ConnectionError('Invalid frame')
            end = consumed + FRAME.size + length
            if end > len(self.incoming):
                break
            queue = self.received[channel]
            if len(queue) >= MAX_QUEUED:
                raise ConnectionError('Local game stopped consuming packets')
            queue.append(bytes(self.incoming[consumed+FRAME.size:end]))
            consumed = end
        del self.incoming[:consumed]

    def pump(self):
        if self.closed:
            return
        try:
            for _ in range(32):
                if not self.outgoing:
                    break
                frame = self.outgoing[0]
                try:
                    sent = self.sock.send(frame[self.sent_offset:])
                except BlockingIOError:
                    break
                if not sent:
                    raise ConnectionError('Peer disconnected while sending')
                self.sent_offset += sent
                if self.sent_offset == len(frame):
                    self.outgoing.popleft()
                    self.sent_offset = 0
            try:
                data = self.sock.recv(8192)
            except BlockingIOError:
                return
            if not data:
                raise ConnectionError('Peer disconnected')
            self.incoming.extend(data)
            self._parse()
        except OSError:
            self.close()
            raise

    def peek_size(self, channel):
        queue = self.received[channel]
        return len(queue[0]) if queue else 0

    def read(self, channel, capacity):
        queue = self.received[channel]
        if not queue or len(queue[0]) > capacity:
            return None
        return queue.popleft()

    def close(self):
        self.closed = True
        self.sock.close()
