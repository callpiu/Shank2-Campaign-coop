"""Require an explicit host offer and guest acceptance before opening LAN play."""
import secrets
import time

from transport import read_exact

OFFER, ACCEPT, DECLINE, CANCEL, OPEN = (
    b'S2INVITE',b'S2ACCEP1',b'S2DECLN1',b'S2CANCE1',b'S2OPEN01')
TOKEN_SIZE = 16
MESSAGE_SIZE = len(OFFER)+TOKEN_SIZE


def invite(link, *, host, confirm, timeout=120):
    """Consume the control exchange before opening the game mailbox."""
    sock = link.sock
    if link.closed or link.outgoing or link.incoming or any(link.received):
        raise ConnectionError('An invitation requires an idle LAN connection.')

    def receive():
        data = read_exact(sock,MESSAGE_SIZE,time.monotonic()+timeout)
        return data[:8],data[8:]

    def send(kind, token):
        sock.settimeout(timeout)
        sock.sendall(kind+token)

    try:
        if host:
            token = secrets.token_bytes(TOKEN_SIZE)
            if not confirm():
                send(CANCEL,token)
                return False
            send(OFFER,token)
            answer, reply = receive()
            if reply != token or answer not in (ACCEPT,DECLINE):
                raise ConnectionError('Invalid LAN invitation reply.')
            if answer == DECLINE:
                return False
            send(OPEN,token)
            return True
        request, token = receive()
        if request == CANCEL:
            return False
        if request != OFFER:
            raise ConnectionError('Expected an invitation from the LAN host.')
        if not confirm():
            send(DECLINE,token)
            return False
        send(ACCEPT,token)
        if receive() != (OPEN,token):
            raise ConnectionError('The LAN host did not open the accepted room.')
        return True
    finally:
        if not link.closed:
            sock.setblocking(False)
