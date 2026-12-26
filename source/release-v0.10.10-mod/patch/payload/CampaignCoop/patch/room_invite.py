"""Relay the two explicit in-game invitation actions for a direct test room."""

CHANNEL = 3
ACTION, SENT, RECEIVED = 104,108,112
OFFER, ACCEPT = 1,2


def pump(mailbox, link):
    if not link.allow_invite:
        return
    host = mailbox._load(8) == 1
    send, receive = (OFFER,ACCEPT) if host else (ACCEPT,OFFER)
    if mailbox._load(ACTION) == send and mailbox._load(SENT) == 0:
        if not host and mailbox._load(RECEIVED) != OFFER:
            raise ConnectionError('No LAN invitation is pending')
        link.enqueue(CHANNEL,bytes((send,)))
        mailbox._store(SENT,send)
        print('Invitation sent.' if host else 'LAN invitation accepted.',flush=True)
    packet = link.read(CHANNEL,1)
    if packet is not None:
        if packet != bytes((receive,)) or (host and mailbox._load(SENT) != OFFER):
            raise ConnectionError('Unexpected LAN invitation action')
        mailbox._store(RECEIVED,receive)
        if not host:
            print('Invitation pending. In the game, choose Accept LAN Invite.',flush=True)
