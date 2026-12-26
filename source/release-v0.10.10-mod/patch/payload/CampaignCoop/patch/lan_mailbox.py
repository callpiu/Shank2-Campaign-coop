"""Shared packet queues between the isolated x86 client and the TCP pump."""
import ctypes
import mmap
import struct

import lobby_map
import intro_sync
import match_start
import player_state
import room_invite
from transport import MAX_PACKET

SLOTS = 16
SLOT_SIZE = 0x410
RING_SIZE = 0x4200
HEADER_SIZE = 0x100
MAPPING_SIZE = HEADER_SIZE + 4*RING_SIZE
READY, GAME_CLOSED, LINK_CLOSED = 1, 2, 3
SETUP_TAG = int.from_bytes(b'S2M1','little')
SETUP_HEADER = struct.Struct('<IIIIQQ')
PUMP_TICK = 40


class Mailbox:
    def __init__(self, tag, setup):
        self.data = mmap.mmap(-1,MAPPING_SIZE,tagname=tag)
        self._tick = ctypes.windll.kernel32.GetTickCount
        SETUP_HEADER.pack_into(self.data,4,SETUP_TAG,1 if setup.host else 2,
                               setup.chapter,setup.seed,setup.player1,setup.player2)
        self._store(0,READY)
        self._store(PUMP_TICK,self._tick())

    # Control words are aligned 32-bit values. Each ring has one writer of
    # the produced counter and one writer of the consumed counter. On x86
    # and x64 the slot bytes become visible before the published counter.
    def _load(self, offset):
        return ctypes.c_uint32.from_buffer(self.data,offset).value

    def _store(self, offset, value):
        ctypes.c_uint32.from_buffer(self.data,offset).value = value

    @property
    def status(self):
        return self._load(0)

    @staticmethod
    def _ring(direction, channel):
        if channel not in (0,1):
            raise ValueError('Invalid packet channel')
        return HEADER_SIZE+(direction*2+channel)*RING_SIZE

    def _cursors(self, ring):
        # Read consumed first: if producer publishes during this operation,
        # the consumer can see an extra packet, but never unpublished bytes.
        consumed = self._load(ring+4)
        produced = self._load(ring)
        pending = (produced-consumed) & 0xffffffff
        if pending > SLOTS:
            raise ConnectionError('Invalid native packet queue')
        return produced, consumed, pending

    def can_receive(self, channel):
        return self._cursors(self._ring(0,channel))[2] < SLOTS

    def deliver(self, channel, packet):
        if not 1 <= len(packet) <= MAX_PACKET:
            raise ValueError('Invalid packet length')
        ring = self._ring(0,channel)
        produced, _, pending = self._cursors(ring)
        if pending == SLOTS:
            return False
        slot = ring+0x10+(produced & (SLOTS-1))*SLOT_SIZE
        struct.pack_into('<I',self.data,slot,len(packet))
        self.data[slot+4:slot+4+len(packet)] = packet
        self._store(ring,produced+1)
        return True

    def take(self, channel):
        ring = self._ring(1,channel)
        _, consumed, pending = self._cursors(ring)
        if not pending:
            return None
        slot = ring+0x10+(consumed & (SLOTS-1))*SLOT_SIZE
        length = self._load(slot)
        if not 1 <= length <= MAX_PACKET:
            raise ConnectionError('Invalid packet from native queue')
        packet = self.data[slot+4:slot+4+length]
        self._store(ring+4,consumed+1)
        return packet

    def pump(self, link, trial=None):
        if self.status != READY:
            link.close()
            return False
        try:
            if link.closed:
                raise ConnectionError('LAN connection closed')
            relay=trial.cutover if trial is not None else link
            if trial is None:
                link.pump()
            else:
                trial.pump_link()
            lobby_map.pump(self,link)
            room_invite.pump(self,link)
            player_state.pump(self,link)
            if not match_start.pump(self,link):
                self._store(PUMP_TICK,self._tick())
                return True
            intro_sync.pump(self,link)
            if trial is not None:
                trial.update(self)
                if relay.epoch.pending is not None:
                    self._store(PUMP_TICK,self._tick())
                    return True
            for channel in (0,1):
                for _ in range(SLOTS):
                    packet = self.take(channel)
                    if packet is None:
                        break
                    if trial is None:
                        link.enqueue(channel,packet)
                    else:
                        if channel==1 and len(packet)>=9 and packet[0]==3 and relay.epoch.current:
                            n,ack=struct.unpack_from('<II',packet,1)
                            if n<=3 or n in (8,64) or self.__dict__.get('epoch_sample')!=relay.epoch.current:
                                self.epoch_sample=relay.epoch.current
                                print('Epoch packet',relay.epoch.current,n,ack,flush=True)
                        relay.send(channel,packet)
                for _ in range(SLOTS):
                    if not self.can_receive(channel):
                        break
                    packet = link.read(channel,MAX_PACKET) if trial is None else relay.read(channel)
                    if packet is None:
                        break
                    if not self.deliver(channel,packet):
                        raise ConnectionError('Native incoming queue rejected a packet')
            self._store(PUMP_TICK,self._tick())
            return True
        except OSError:
            self._store(0,LINK_CLOSED)
            link.close()
            raise

    def close(self):
        if self.status == READY:
            self._store(0,LINK_CLOSED)
        self.data.close()
