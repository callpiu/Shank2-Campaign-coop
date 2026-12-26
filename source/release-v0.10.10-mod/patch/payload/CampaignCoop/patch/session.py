"""Agree on a single campaign seed and two native identities before loading."""
from dataclasses import dataclass
import secrets
import struct
import time

from transport import read_exact

SETUP = struct.Struct('!8sQIB')
READY = struct.Struct('!8sQQIB')
SETUP_MAGIC = b'S2SETUP2'
READY_MAGIC = b'S2READY2'


@dataclass(frozen=True)
class MatchSetup:
    host: bool
    chapter: int
    seed: int
    player1: int
    player2: int
    difficulty: int = 0

    @property
    def local(self):
        return self.player1 if self.host else self.player2

    @property
    def peer(self):
        return self.player2 if self.host else self.player1


def agree(link, *, host, chapter, player, timeout=5, difficulty=0):
    """Run immediately after the version/chapter handshake, before first pump."""
    if not 0 < player < (1 << 64):
        raise ValueError('A nonzero native player identity is required')
    if not 0 <= chapter <= 7:
        raise ValueError('Invalid campaign chapter')
    if difficulty not in (0, 1) or (not host and difficulty):
        raise ValueError('Only the host can set Normal or Hard')
    sock = link.sock
    if link.closed or link.outgoing or link.incoming or any(link.received):
        raise ConnectionError('Match setup requires an idle, open connection')
    seed = (secrets.randbelow(0xffffffff)+1) if host else 0
    deadline = time.monotonic()+timeout
    try:
        sock.settimeout(timeout)
        sock.sendall(SETUP.pack(SETUP_MAGIC,player,seed,difficulty if host else 255))
        magic, peer, other_seed, offered = SETUP.unpack(read_exact(sock,SETUP.size,deadline))
        if magic != SETUP_MAGIC or not peer or peer == player or bool(other_seed) == host:
            raise ConnectionError('Invalid player identity or seed authority')
        player1, player2 = (player,peer) if host else (peer,player)
        if (host and offered != 255) or (not host and offered not in (0, 1)):
            raise ConnectionError('Invalid room difficulty or authority')
        if not host:
            seed, difficulty = other_seed, offered
        accepted = READY.pack(READY_MAGIC,player1,player2,seed,difficulty)
        sock.sendall(accepted)
        if read_exact(sock,READY.size,deadline) != accepted:
            raise ConnectionError('Peer did not agree to the campaign setup')
        sock.setblocking(False)
        return MatchSetup(host,chapter,seed,player1,player2,difficulty)
    except OSError:
        link.close()
        raise
