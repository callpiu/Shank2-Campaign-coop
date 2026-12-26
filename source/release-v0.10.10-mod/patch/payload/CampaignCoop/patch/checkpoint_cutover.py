"""Private, test-only control protocol for cutting over a gameplay connection."""
import time

from checkpoint_epoch import CheckpointEpoch
from transport import EPOCH_CHANNEL, EPOCH_CONTROL, EPOCH_TAG, MAX_PACKET

PREPARE, QUIESCED, RESET, READY = range(1,5)


class CheckpointCutover:
    def __init__(self, link, *, host, timeout=5, native_gate=None):
        if not link.allow_epoch or timeout <= 0:
            raise ValueError('The link must opt in to checkpoint epochs')
        self.link = link
        self.host = host
        self.epoch = CheckpointEpoch()
        self.timeout = timeout
        self.native_gate = native_gate
        self.deadline = None
        self._barrier = False
        self._guest_quiesced = False
        self._ack_sent = False

    def _control(self, action, generation):
        self.link.enqueue(EPOCH_CHANNEL,EPOCH_CONTROL.pack(action,generation))

    def start(self):
        if not self.host:
            raise RuntimeError('Only the host starts a checkpoint reset')
        generation = self.epoch.current+1
        self._prepare(generation)
        self._control(PREPARE,generation)

    def _prepare(self, generation):
        self.epoch.prepare(generation)
        self.deadline = time.monotonic()+self.timeout
        self._barrier = self._guest_quiesced = self._ack_sent = False
        if self.native_gate is not None:
            self.native_gate.request(generation)

    def _advance_barrier(self):
        generation = self.epoch.pending
        if generation is None or self._barrier:
            return
        if self.native_gate is not None and not self.native_gate.drain():
            return
        if self.host and self._guest_quiesced:
            self._control(RESET,generation)
            self._barrier = True
        elif not self.host and not self._ack_sent:
            self._control(QUIESCED,generation)
            self._ack_sent = True

    def _ready(self, generation, *, local):
        self.epoch.ready(generation,local=local)
        if self.epoch.pending is None and self.native_gate is not None:
            self.native_gate.release(generation)

    @property
    def may_reset(self):
        return self._barrier and self.epoch.pending is not None and not self.epoch.local_ready

    def local_reset_complete(self):
        generation = self.epoch.pending
        if not self.may_reset:
            raise RuntimeError('Both peers must stop gameplay before a single local reset')
        # Queue READY first. Any outgoing gameplay for the new generation is
        # behind it on the same socket, even if the peer was already ready.
        self._control(READY,generation)
        self._ready(generation,local=True)

    def _receive_control(self):
        while (packet := self.link.read(EPOCH_CHANNEL,EPOCH_CONTROL.size)) is not None:
            action,generation = EPOCH_CONTROL.unpack(packet)
            if action == PREPARE and not self.host:
                self._prepare(generation)
            elif (action == QUIESCED and self.host and generation == self.epoch.pending
                  and not self._guest_quiesced):
                self._guest_quiesced = True
            elif (action == RESET and not self.host and generation == self.epoch.pending
                  and self._ack_sent and not self._barrier):
                self._barrier = True
            elif (action == READY and generation == self.epoch.pending
                  and self._barrier and not self.epoch.peer_ready):
                self._ready(generation,local=False)
            else:
                raise ConnectionError('Unexpected checkpoint cutover control message')

    def pump(self, *, check_deadline=True):
        try:
            if self.link.closed:
                raise ConnectionError('Peer disconnected during checkpoint cutover')
            if check_deadline and self.epoch.pending is not None and time.monotonic() >= self.deadline:
                raise TimeoutError('Checkpoint cutover timed out')
            self.link.pump()
            # The transport splits one TCP stream into per-channel queues.
            # Always consume the control queue before exposing gameplay.
            self._receive_control()
            self._advance_barrier()
        except (OSError,ValueError):
            self.link.close()
            raise

    def send(self, channel, payload):
        if channel not in (0,1) or not 1 <= len(payload) <= MAX_PACKET:
            raise ValueError('Invalid gameplay payload')
        self.link.enqueue(channel,self.epoch.pack(payload))

    def read(self, channel):
        if channel not in (0,1):
            raise ValueError('Invalid gameplay channel')
        try:
            self._receive_control()
            while (packet := self.link.read(channel,MAX_PACKET+EPOCH_TAG.size)) is not None:
                accepted = self.epoch.accept(packet)
                if accepted is not None:
                    return accepted
        except (OSError,ValueError):
            self.link.close()
            raise
        return None
