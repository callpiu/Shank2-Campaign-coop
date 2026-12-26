"""Relay the first chapter's one-shot launch and agreed loadouts."""
import struct

CHANNEL = 5
SNAPSHOT = struct.Struct('<III')
REQUEST, SENT, RECEIVED, APPLIED, DATA = 156, 160, 164, 168, 172


def validate(mailbox, packet):
    seed, host_loadout, guest_loadout = SNAPSHOT.unpack(packet)
    if seed != mailbox._load(16) or (host_loadout | guest_loadout) & 0xe0e0e0e0:
        raise ConnectionError('LAN launch does not match the agreed seed or loadouts')


def pump(mailbox, link):
    if not link.allow_start:
        return True
    if mailbox._load(8) == 1:
        if link.peek_size(CHANNEL):
            raise ConnectionError('Only the host can start the LAN match')
        if mailbox._load(REQUEST) and not mailbox._load(SENT):
            packet = mailbox.data[DATA:DATA+SNAPSHOT.size]
            validate(mailbox, packet)
            link.enqueue(CHANNEL, packet)
            mailbox._store(SENT, 1)
        return bool(mailbox._load(SENT))

    packet = link.read(CHANNEL, SNAPSHOT.size)
    if packet is not None:
        if mailbox._load(RECEIVED):
            raise ConnectionError('Received a second LAN launch for the same room')
        validate(mailbox, packet)
        mailbox.data[DATA:DATA+SNAPSHOT.size] = packet
        mailbox._store(RECEIVED, 1)
    return bool(mailbox._load(APPLIED))
