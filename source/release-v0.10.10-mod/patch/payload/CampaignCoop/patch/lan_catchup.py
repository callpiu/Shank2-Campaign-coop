"""Detect sustained campaign camera clamps. Only a seat number goes on the wire."""
import math
import struct
import time

def blocked(local,other,desired,actual,zoom):
    """1280 x 720 game-space viewport. Require clipping toward the teammate.
    Running far apart, camera smoothing and short pans are insufficient.
    """
    if not .2 <= zoom <= 3 or not all(math.isfinite(v) and abs(v)<1e6
            for xy in (local,other,desired,actual) for v in xy):
        return False
    for i,half in enumerate((640,360)):
        gap=other[i]-local[i]
        if abs(gap)*zoom < 2*half+128:continue
        delta=actual[i]-desired[i]
        if delta*gap<=0 or abs(delta)*zoom<half*.65:continue
        if abs(actual[i]-local[i])*zoom<half+125:continue
        if abs(actual[i]-other[i])<abs(gap)*.5:return True
    return False

def sample(read,index):
    def word(addr):return int.from_bytes(read(addr,4),'little')
    def pair(addr):return struct.unpack('<ff',read(addr,8))
    def position(actor,needs_ground):
        if word(actor+32)!=sim:return
        kind,body,_,_,_,hp=struct.unpack('<6I',read(actor+0x134,24))
        if not body or not hp:return
        if kind and read(kind,1)!=b'\0':
            body,hp=word(body+12),word(hp+12)
        if not body or not hp or read(hp+0x3c,1)!=b'\0' or not pair(hp+0xa0)[0]>0:return
        tr=word(body+0x30)
        if tr and (not needs_ground or not word(body+0x38)):return pair(tr+0x70)
    if word(0x804400)!=1 or word(0x7ff004)!=6 or word(0x804478):return
    sim=word(0x7ff024)
    actors=struct.unpack('<II',read(0x7ff00c,8))
    if not sim or not all(actors) or actors[0]==actors[1] or word(0x804444)!=actors[index]:return
    data=read(0x804040,132)
    rail,_,world,rx,ry=struct.unpack_from('<IIIff',data)
    follow,cam,world2,x,y,zoom=struct.unpack_from('<IIIfff',data,64)
    fixed=struct.unpack_from('<I',data,128)[0]
    if world!=sim or world2!=sim or not cam or not rail or not follow:return
    # +98/+9c: follow centre before the level bounds, +a0/+a4: actor anchor.
    dx,dy,ax,ay=struct.unpack('<4f',read(cam+0x98,16))
    here=position(actors[index],False)
    there=position(actors[1-index],True)
    if not here or not there or not (math.dist(here,(rx,ry))<240 and math.dist(here,(ax,ay))<300):return
    if not blocked(here,there,(dx,dy),(x,y),zoom):return
    if word(0x7ff024)!=sim or word(0x804084)!=cam:return
    return (sim,actors,cam,fixed),rail,follow,here,there,(x,y)

class Catchup:
    def __init__(self,host):
        self.index=0 if host else 1
        self.next=0
        self.scope=None
        self.last=None
        self.cool=0

    def poll(self,history,number,generation,frame,available,now=None):
        now=time.monotonic() if now is None else now
        if self.scope!=(number,generation):
            self.scope=(number,generation)
            self.last=None
            self.cool=self.next=0
        if not available or not history or frame<30:
            self.last=None
            return False
        if now<self.next or frame<self.cool:return False
        self.next=now+.05
        try:s=sample(history.read,self.index)
        except OSError:s=None  # scene teardown may invalidate a component
        prev=self.last
        self.last=None
        if not s:return False
        identity,rail,follow,here,there,center=s
        start=frame
        if prev and prev[0]==identity and 0<frame-prev[1]<=14 and rail>prev[2] and follow>prev[3]:
            start=prev[4]
        if frame-start<18:
            self.last=(identity,frame,rail,follow,start)
            return False
        self.cool=frame+90
        print('LAN camera catch-up request',self.index+1,number,generation,frame,
              'from',tuple(map(round,here)),'toward',tuple(map(round,there)),
              'camera',tuple(map(round,center)),flush=True)
        return True

