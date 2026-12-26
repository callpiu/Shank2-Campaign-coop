"""LAN co-op commands. The host chooses a common future simulation frame.

Commands are tiny enums, never input keycodes, entity ids or addresses.
Packets are scoped both to a match and a spawn generation. The frame is
retained for deterministic re-simulation after rollback. All writes to a
slot precede publication of its nonzero target frame.
"""
import struct
import time
import lan_gear

CHANNEL=10
PACKET=struct.Struct('!BBHIIII')
ASK,PLAN,ACCEPT,COMMIT,DECLINE=range(1,6)
GEN,KEY,TICK,SEEN=0x4220,0x4224,0x4228,0x422c
SLOTS=0x4230
COUNT=16
LEAD=28
assert SLOTS+COUNT*12<=0x4300
class Commands:
    def __init__(self,host,*,lab=False):
        self.host=host
        self.lab=lab
        self.round=0
        self.generation=0
        self.key=0
        self.serial=0
        self.handled=0
        self.pending=None
        self.after=0
        self.queued=[]
        self.expiry=0
        self.catchup=None
    def _send(self,op,kind,seq,target):
        self.link.enqueue(CHANNEL,PACKET.pack(op,kind&255,kind>>8,self.round,self.generation,seq,target))
    def _publish(self,kind,seq,frame):
        offset=SLOTS+12*(seq%COUNT)
        self.box._store(offset,0)
        self.box._store(offset+4,kind)
        self.box._store(offset+8,self.generation)
        self.box._store(offset,frame)
        self.handled=seq
        self.after=frame+10
        self.pending=None
        print('LAN command committed',self.round,self.generation,seq,frame,kind,flush=True)
    def _valid(self,kind):
        return (lan_gear.valid(kind) or kind in (1,2) or (self.lab and kind in (3,4,5,6))
                or (self.catchup is not None and kind in (9,10)))
    def _receive(self,data,frame,now,available):
        op,kind,reserved,number,generation,seq,target=PACKET.unpack(data)
        kind|=reserved<<8
        if number!=self.round or generation!=self.generation or not self._valid(kind):return
        if op==ASK and self.host:
            if (kind in (2,10) or kind&255==8) and not seq and available and abs(frame-target)<90:
                if kind==10 and (self.pending or self.queued or frame<self.after):return
                self._queue(kind)
            return
        if not seq or seq<=self.handled:return
        if op==PLAN and not self.host:
            if (not available or self.pending or not 10<=target-frame<=LEAD+100 or frame<self.after):
                self._send(DECLINE,kind,seq,target)
                return
            self.pending=(kind,seq,target)
            self.expiry=now+2
            self._send(ACCEPT,kind,seq,target)
            return
        if self.pending!=(kind,seq,target):return
        if op==DECLINE:
            self.pending=None
        elif op==ACCEPT and self.host:
            if available and frame+8<target:
                self._send(COMMIT,kind,seq,target)
                self._publish(kind,seq,target)
            else:
                self.pending=None
                self._send(DECLINE,kind,seq,target)
        elif op==COMMIT and not self.host:
            if frame>=target:
                raise ConnectionError('LAN command missed simulation frame; ending an inconsistent session')
            self._publish(kind,seq,target)
    def _queue(self,kind):
        self.queued=[k for k in self.queued if (k&255)!=(kind&255)]
        self.queued.append(kind)
    def poll(self,box,link,number,*,busy=False,exercise=None,history=None):
        self.link,self.box=link,box
        generation=box._load(GEN)
        key=box._load(KEY)
        frame=box._load(TICK)
        now=time.monotonic()
        if (self.round,self.generation)!=(number,generation):
            self.round,self.generation=number,generation
            self.pending=None
            self.queued=[]
            self.equip=box._load(lan_gear.SEQUENCE)
            self.key=key
            self.serial=self.handled=self.after=0
        available=bool(generation and 20<=frame<=0xffffffff-2*LEAD and not busy)
        while (packet:=link.read(CHANNEL,PACKET.size)) is not None:
            self._receive(packet,frame,now,available)
        if self.pending and now>self.expiry:
            if self.host:self._send(DECLINE,*self.pending)
            self.pending=None
        if self.catchup is not None:
            idle=available and key==self.key and not self.pending and not self.queued and frame>=self.after
            if self.catchup.poll(history,number,generation,frame,idle,now):
                if self.host:self._queue(9)
                else:self._send(ASK,10,0,frame)
        if key!=self.key:
            self.key=key
            if available:
                if self.host:self._queue(1)
                else:self._send(ASK,2,0,frame)
        if self.lab and self.host and available and exercise and self._valid(exercise):
            self._queue(exercise)
        if available:
            self.equip,gear=lan_gear.read(box,self.host,self.equip)
            if gear:
                if self.host:self._queue(gear)
                else:self._send(ASK,gear,0,frame)
        if self.host and self.queued and available and not self.pending and frame>=self.after:
            self.serial+=1
            self.pending=(self.queued.pop(0),self.serial,frame+LEAD)
            self.expiry=now+2
            self._send(PLAN,*self.pending)

