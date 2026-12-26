"""Barrier between matches. Keep the live lobby's player/map selections."""
import struct,time
from lan_mailbox import HEADER_SIZE, MAPPING_SIZE, PUMP_TICK
RESET=MAPPING_SIZE-4
class Round:
    def __init__(self):
        self.number=1
        self.seen=False
        self.absent=None
        self.sent=False
        self.peer=False
        self.next_check=0
    def poll(self,box,link,history):
        now=time.monotonic()
        if now<self.next_check: return False
        self.next_check=now+.05
        packet=link.read(9,4)
        if packet is not None:
            if packet!=struct.pack('!I',self.number) or self.peer: raise ConnectionError('Invalid round barrier')
            self.peer=True
        if not self.sent:
            if box._load(216)==0:return False
            def read(a):return struct.unpack('<I',history.read(a,4))[0]
            try:
                app=read(0x7dcccc)
                game=read(app+0xb0) if app else 0
                active=game and read(game)==0x755314
            except OSError:return False
            if active:
                if not self.seen:print('Round live',self.number,'chapter',box._load(64 if box._load(8)==1 else 92)+1,flush=True)
                self.seen=True
                self.absent=None
                return False
            if not self.seen:return False
            if self.absent is None:self.absent=now
            if now-self.absent<.7:return False
            self.sent=True
            link.enqueue(9,struct.pack('!I',self.number))
            print('Round returned',self.number,flush=True)
        if not self.peer:return False
        # No old gameplay after the two TCP fences. Keep invitation and selection state.
        for channel in (0,1,5,6,7,8):link.received[channel].clear()
        box.data[156:HEADER_SIZE]=bytes(HEADER_SIZE-156)
        # The R38 room selection stays active across a scoreboard rematch.
        # Never overwrite a simultaneous menu request from the game thread.
        start,end=getattr(box,'room_span',(RESET,RESET))
        box.data[HEADER_SIZE:start]=bytes(start-HEADER_SIZE)
        box.data[end:RESET]=bytes(RESET-end)
        for off in (52,72,100):box._store(off,0)
        # A new invitation must be accepted again. If both remain on the
        # character screen no invitation is needed for another Begin.
        for off in (104,108,112):box._store(off,0)
        box._store(16,(box._load(16)*1664525+1013904223)&0xffffffff or 1)
        box._store(RESET,1)
        self.number+=1
        self.seen=self.peer=self.sent=False
        self.absent=None
        print('Lobby rearmed for round',self.number,flush=True)
        return True
