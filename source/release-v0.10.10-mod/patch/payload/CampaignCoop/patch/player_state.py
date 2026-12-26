"""Replicate a player's character and readiness during direct LAN selection."""
import struct

CHANNEL = 4
SIZE = 12
TX_SEQ, TX_ACK, TX_DATA = 116,120,124
RX_SEQ, RX_ACK, RX_DATA = 136,140,144


def valid(packet):
    if len(packet) != SIZE:
        return False
    kind, choices, ready = struct.unpack('<3I',packet)
    return kind == 4 and choices & 0xe0e0e0e0 == 0 and ready <= 1


def pump(mailbox, link):
    if not link.allow_player_state:
        return
    seq = mailbox._load(TX_SEQ)
    if seq != mailbox._load(TX_ACK):
        packet = mailbox.data[TX_DATA:TX_DATA+SIZE]
        if not valid(packet):
            raise ConnectionError('Invalid local character selection')
        link.enqueue(CHANNEL,packet)
        mailbox._store(TX_ACK,seq)
    if mailbox._load(RX_SEQ) == mailbox._load(RX_ACK):
        packet = link.read(CHANNEL,SIZE)
        if packet is not None:
            if not valid(packet):
                raise ConnectionError('Invalid peer character selection')
            mailbox.data[RX_DATA:RX_DATA+SIZE] = packet
            mailbox._store(RX_SEQ,mailbox._load(RX_SEQ)+1)
