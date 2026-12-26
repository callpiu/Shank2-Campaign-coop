"""Campaign tallies are a boundary between two matches on one LAN connection.

Only the original results screen can vote. Both players choose Next, finish
unloading the old match and acknowledge entering the menu before the next
lobby may consume any packets. Back, the eighth level and non-LAN screens
retain the original exit path.
"""
from dataclasses import replace
import struct,time
from lan_rooms import Rooms as BaseRooms,Cancelled
from lan_room_shared import REQUEST,ENTERED,RETURNED

# Three aligned words after cinema synchronization and before R38 menu data.
STAGE,COMMAND,TARGET=0x84b4,0x84b8,0x84bc
assert TARGET+4==REQUEST
VOTE,UNLOAD,AT_MENU,LAUNCH,CHOOSE=1,2,3,4,5
LEAVE,START=1,2
CHANNEL=11
MSG=struct.Struct('!III')
NEXT,FENCE,MENU=1,2,3

class Chapters:
    def __init__(self,room,link,setup):
        self.room=room
        self.box=room.box
        self.link=link
        self.setup=setup
        self.local=self.peer=0
        self.commit=False
    def current(self):
        b=self.box
        host=self.setup.host
        if not b._load(48 if host else 80):return None
        current=b._load(64 if host else 92)
        if current>=7:return None
        return current
    def send(self,kind,chapter):
        self.link.enqueue(CHANNEL,MSG.pack(kind,self.setup.seed,chapter))
    def receive(self):
        payload=self.link.read(CHANNEL,MSG.size)
        if payload is None:return None
        kind,seed,chapter=MSG.unpack(payload)
        if seed!=self.setup.seed or not 1<=chapter<=7 or self.current()!=chapter-1:
            raise ConnectionError('Unexpected LAN chapter or round')
        return kind,chapter
    def poll(self):
        b=self.box
        message=self.receive()
        if message:
            kind,chapter=message
            if kind!=NEXT or self.peer:raise ConnectionError('Unexpected LAN advance vote')
            self.peer=chapter
            print('Next chapter: peer ready',chapter+1,flush=True)
        if b._load(STAGE)==VOTE and not self.local:
            proposed=b._load(TARGET)
            if not 1<=proposed<=7 or self.current()!=proposed-1:
                raise ConnectionError('Next chapter does not follow the completed map')
            self.local=proposed
            self.send(NEXT,proposed)
            print('Next chapter: local ready',proposed+1,flush=True)
        self.commit=bool(self.local and self.local==self.peer and b._load(STAGE)==VOTE)
        return self.commit
    def transition(self,timeout=45):
        """A TCP fence separates gameplay generations, even after a retry."""
        if not self.commit:raise ValueError('Chapter not agreed')
        b=self.box
        self.send(FENCE,self.local)
        b._store(COMMAND,LEAVE)
        end=time.monotonic()+timeout
        sent=fenced=arrived=False
        # Do not rely on the next match's first pump to flush MENU. The
        # slower side can already have received its peer's acknowledgement.
        while not (sent and arrived and not self.link.outgoing):
            if not self.room.alive() or b._load(RETURNED)==self.room.last:raise Cancelled
            if time.monotonic()>end:raise TimeoutError('LAN chapter transition timed out')
            self.link.pump()
            if not fenced:
                # Discard only old-generation application frames. Once FENCE
                # arrives neither side may send new gameplay until MENU.
                for q in self.link.received[:CHANNEL]:q.clear()
            message=self.receive()
            if message:
                kind,chapter=message
                if chapter!=self.local:raise ConnectionError('LAN transition target mismatch')
                if kind==FENCE and not fenced:fenced=True
                elif kind==MENU and fenced and not arrived:arrived=True
                else:raise ConnectionError('Invalid LAN chapter barrier')
            if b._load(STAGE)==AT_MENU and not sent and fenced:
                self.send(MENU,self.local)
                sent=True
            time.sleep(.004)
        if self.link.closed:raise ConnectionError('Room lost while changing chapter')
        # The launcher keeps the same socket and identities. The map field
        # in the handshake stays neutral until native selection runs.
        fresh=replace(self.setup,seed=(self.setup.seed*1664525+1013904223)&0xffffffff or 1)
        b._store(REQUEST,self.room.last)
        self.room.publish(fresh)
        b._store(REQUEST,0)
        b._store(TARGET,self.local)
        b._store(COMMAND,START)
        b._store(STAGE,LAUNCH)
        print('LAN next chapter armed',self.local+1,flush=True)
        return fresh

class Rooms(BaseRooms):
    chapters=None
    def ended(self):
        if super().ended():return True
        return bool(self.chapters and self.chapters.poll())
    def serve(self,play):
        def series(link,setup):
            try:
                while True:
                    self.chapters=Chapters(self,link,setup)
                    play(link,setup)
                    if not self.chapters.commit:break
                    setup=self.chapters.transition()
            finally:self.chapters=None
        super().serve(series)
