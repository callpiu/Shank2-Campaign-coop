"""Offline validation of the proposed gameplay epoch tags.

The native queues need their own producer/consumer reset before a real reload.
This module only fences the TCP gameplay payloads and is not used by R17.
"""
from transport import EPOCH_TAG as TAG
MAX_EPOCH = 0xffffffff


class CheckpointEpoch:
    def __init__(self):
        self.current = 0
        self.pending = None
        self.local_ready = self.peer_ready = False

    def prepare(self, epoch):
        if self.pending is not None or epoch != self.current+1 or epoch > MAX_EPOCH:
            raise ValueError('Expected the next unused checkpoint epoch')
        self.pending = epoch
        self.local_ready = self.peer_ready = False

    def ready(self, epoch, *, local):
        if epoch != self.pending:
            raise ValueError('Checkpoint epoch readiness does not match the pending reset')
        if local:
            self.local_ready = True
        else:
            self.peer_ready = True
        if self.local_ready and self.peer_ready:
            self.current, self.pending = epoch, None

    def pack(self, payload):
        if self.pending is not None:
            raise RuntimeError('Gameplay is held during the native reset')
        if not payload:
            raise ValueError('Empty gameplay payload')
        return TAG.pack(self.current)+payload

    def accept(self, packet):
        if len(packet) <= TAG.size:
            raise ConnectionError('Invalid tagged gameplay packet')
        epoch, = TAG.unpack_from(packet)
        if epoch < self.current or (self.pending is not None and epoch == self.current):
            return None  # old network traffic; never deliver to the next native session
        if epoch != self.current:
            raise ConnectionError('Future gameplay packet arrived before reset completion')
        return packet[TAG.size:]
