"""A short, renewable wait while the other player reads the same unlock.

Both players still dismiss their own native tutorial. Nothing is sent
except the current match, spawn generation, ordinal and weapon name hash.
The peer cannot create a panel or impose a wait on unrelated gameplay.
"""
import lan_commands as base
import time

READER=6
VISIBLE,CLOSED=1,2
# The two loadout snapshots end at 0x8464. Clip stamps start at 0x8480.
SERIAL,SPAWN,ITEM,STATUS,LAST_PACKET,LEASE=range(0x8464,0x847c,4)
PUMP_TIME=40

class Reader:
    def __init__(self):
        self.sent=None
        self.next=0
        self.done=None
        self.event=None

    @staticmethod
    def ticket(box,number,generation):
        status=box._load(STATUS)
        if status not in (VISIBLE,CLOSED) or not generation or box._load(SPAWN)!=generation:return
        ordinal=box._load(SERIAL)
        key=box._load(ITEM)
        if not ordinal or not key or status!=box._load(STATUS) or ordinal!=box._load(SERIAL):return
        return (number,generation,ordinal,key),status

    @staticmethod
    def release(box):
        if box._load(LEASE):box._store(LEASE,0)

    def poll(self,box,link,number,generation,busy,now=None):
        now=time.monotonic() if now is None else now
        current=None if busy else self.ticket(box,number,generation)
        self.event=current
        if current is None:
            self.release(box)
            self.sent=self.done=None
            return
        key,status=current
        if current!=self.sent or (status==VISIBLE and now>=self.next):
            link.enqueue(base.CHANNEL,base.PACKET.pack(READER,status,0,*key))
            self.next=now+.35
            if current!=self.sent:print('LAN weapon tutorial',key[:3],'open' if status==VISIBLE else 'confirmed',flush=True)
            self.sent=current

    def receive(self,box,status,reserved,stamp):
        if reserved or status not in (VISIBLE,CLOSED) or not self.event:return
        if self.event[0]!=stamp or self.done==stamp:return
        if status==CLOSED:
            self.release(box)
            self.done=stamp
        else:
            # This is the local pump time. Never trust a clock from the peer.
            box._store(LAST_PACKET,box._load(PUMP_TIME))
            box._store(LEASE,stamp[2])

