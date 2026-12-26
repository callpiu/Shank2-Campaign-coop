"""First-chapter selection event relayed from the LAN host to its guest."""
import struct

CHANNEL = 2
SIZE = 16
TX_SEQ, TX_ACK, TX_DATA = 44,48,56
RX_SEQ, RX_ACK, RX_DATA = 76,80,84


def valid(packet):
    if len(packet) != SIZE:
        return False
    event, _, mode, options = struct.unpack('<4I',packet)
    # The third options byte varied between two live selections of the
    # same first map. The remaining bytes and the event/mode stay fixed.
    return event == 11 and 0 <= mode <= 7 and options & 0xff00ffff == 0


def pump(mailbox, link):
    if not link.allow_lobby:
        return
    if mailbox._load(8) == 1:
        if link.peek_size(CHANNEL):
            raise ConnectionError('Only the host can publish the map choice')
        seq = mailbox._load(TX_SEQ)
        if seq != mailbox._load(TX_ACK):
            packet = mailbox.data[TX_DATA:TX_DATA+SIZE]
            if not valid(packet):
                raise ConnectionError('The host selected an unsupported map')
            link.enqueue(CHANNEL,packet)
            mailbox._store(TX_ACK,seq)
    elif mailbox._load(RX_SEQ) == mailbox._load(RX_ACK):
        packet = link.read(CHANNEL,SIZE)
        if packet is not None:
            if not valid(packet):
                raise ConnectionError('Invalid LAN map choice')
            mailbox.data[RX_DATA:RX_DATA+SIZE] = packet
            mailbox._store(RX_SEQ,mailbox._load(RX_SEQ)+1)
