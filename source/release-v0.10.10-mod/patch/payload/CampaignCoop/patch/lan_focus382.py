"""LAN camera-lock recovery. No world coordinates are accepted from a peer.

F6 and automatic catches use the same existing host-authorized, frame-stamped
commands. IDs 9/10 can only move the lagging seat to a living, grounded peer.
"""
import math
import struct
import time
from typing import NamedTuple
import lan_commands as base
from lan_weapon_sync382 import Reader, READER
from lan_catchup import blocked


class View(NamedTuple):
    scene:tuple
    rail:int
    follow:int
    fixed_count:int
    fixed_id:int
    fixed_center:tuple
    fixed_zoom:float
    positions:tuple
    grounded:tuple
    desired:tuple
    actual:tuple
    zoom:float
    anchored:bool
    fixed_visible:bool=False


def valid_xy(p):
    return all(math.isfinite(v) and abs(v)<1e6 for v in p)


def showing_fixed(read,sim,x,y,zoom):
    """Verify the rectangle used by the active LAN scene's CameraView.

    A rail, follow and positional camera can all be updated in one frame.
    Compare the final rectangle with the positional camera. Never assume a
    cached camera is displayed just because its update serial advanced.
    """
    def word(a):return struct.unpack('<I',read(a,4))[0]
    try:
        app=word(0x7dcccc)
        if not app:return False
        game=word(app+0xb0)
        if not game or word(game)!=0x755314 or word(game+0x68)!=sim:return False
        kind,left,bottom,width,height=struct.unpack('<I4f',read(game+0x530,20))
        if (kind!=0x75104c or not all(map(math.isfinite,(left,bottom,width,height)))
                or width<=0 or height<=0 or not .2<=zoom<=3):return False
        if abs(width*zoom-1280)>3 or abs(height*zoom-720)>3:return False
        if math.hypot(left+width*.5-x,bottom+height*.5-y)*zoom>6:return False
        return word(game+0x68)==sim and word(app+0xb0)==game
    except (KeyError,OSError,ValueError,struct.error):
        return False


def read_view(read,index):
    """Take a short, read-only snapshot and reject any scene hand-off."""
    def w(a):return struct.unpack('<I',read(a,4))[0]
    if w(0x804400)!=1 or w(0x7ff004)!=6 or w(0x804478):return
    sim=w(0x7ff024)
    actors=struct.unpack('<2I',read(0x7ff00c,8))
    if not sim or not all(actors) or actors[0]==actors[1] or w(0x804444)!=actors[index]:return
    data=read(0x804040,152)
    rail,_,owner,rx,ry=struct.unpack_from('<IIIff',data)
    follow,cam,world,x,y,zoom=struct.unpack_from('<IIIfff',data,64)
    count,fixed,fxworld,fx,fy,fz=struct.unpack_from('<IIIfff',data,128)
    if not rail or not follow or not cam or owner!=sim or world!=sim:return
    if not .2<=zoom<=3 or not valid_xy((x,y,rx,ry)):return
    if fxworld!=sim or not valid_xy((fx,fy)) or not .2<=fz<=3:fixed=0
    dx,dy,ax,ay=struct.unpack('<4f',read(cam+0x98,16))
    positions=[];grounded=[]
    for actor in actors:
        if w(actor+32)!=sim:return
        kind,body,_,_,_,hp=struct.unpack('<6I',read(actor+0x134,24))
        if not body or not hp:return
        if kind and read(kind,1)!=b'\0':body,hp=w(body+12),w(hp+12)
        if not body or not hp or read(hp+0x3c,1)!=b'\0':return
        health=struct.unpack('<f',read(hp+0xa0,4))[0]
        if not math.isfinite(health) or health<=0:return
        tr,_,air=struct.unpack('<3I',read(body+0x30,12))
        if not tr:return
        pos=struct.unpack('<2f',read(tr+0x70,8))
        if not valid_xy(pos):return
        positions.append(pos);grounded.append(air==0)
    here=positions[index]
    anchored=(valid_xy((dx,dy,ax,ay)) and math.dist(here,(rx,ry))<240 and math.dist(here,(ax,ay))<300)
    visible=bool(fixed and anchored and showing_fixed(read,sim,fx,fy,fz))
    if w(0x7ff024)!=sim or w(0x804084)!=cam or w(0x7ff004)!=6:return
    if struct.unpack('<2I',read(0x7ff00c,8))!=actors or w(0x804444)!=actors[index]:return
    return View((sim,*actors,cam),rail,follow,count,fixed,(fx,fy),fz,tuple(positions),
                tuple(grounded),(dx,dy),(x,y),zoom,anchored,visible)


def edge(pos,center,zoom):
    """Signed distance in viewport pixels, measured at the torso."""
    return max(abs(pos[0]-center[0])*zoom-640,abs(pos[1]+96-center[1])*zoom-360)


def outside(positions,center,zoom,margin=88):
    """Only a *unique* off-screen seat next to an on-screen teammate."""
    margins=[edge(p,center,zoom) for p in positions]
    for i in (0,1):
        if margins[i]>margin and margins[1-i]<=12:return i+1
    return 0


def roof_exit(view,chapter):
    """Dark Road. The lower camera stays pushed until both leave the room.

    Camera509s covers the street. The pole above it has a separate camera
    that pops as the climber reaches the roof. The hidden seat in that frame
    is the one who just made progress. Bring the street player up to them.
    """
    if chapter!=0 or not view.anchored or abs(view.zoom-.7)>.035:return 0
    cx,cy=view.actual
    if not (28258<=cx<=31200 and 880<=cy<=1160):return 0
    for i,(x,y) in enumerate(view.positions):
        # Lower trigger rectangle from the map, with its two exit platforms.
        if not (28258<=x<=31200 and 125<=y<=1335):continue
        tx,ty=view.positions[1-i]
        if 29952<=tx<=31200 and 1729<=ty<=2400:return i+1
        if 31200<tx<=33672 and 1248<=ty<=2350:return i+1
    return 0


def resort_shaft(view,chapter):
    """Camera2025 locks both views to the one-way crematorium lift.

    At the landing the second player can be just 930 units away. The
    original rail also replaces desired, so neither the general wide-gap
    test nor the pan correction sees the empty shaft. After departure the
    upper rail remains in place even when the car is several floors below.
    """
    if chapter!=6 or not view.anchored or abs(view.zoom-.8)>.035:return 0
    cx,cy=view.actual
    if not (94370<=cx<=94950 and 1940<=cy<=7640):return 0
    for i,(x,y) in enumerate(view.positions):
        if not (89979<=x<94160 and 6880<=y<=7940):continue
        dx,dy=view.positions[1-i]
        if not (94160<=dx<=94900 and 1960<=dy<=7310):continue
        # In the lift's starting area wait for an actual lost view. Once
        # it has left, even a player at the lip cannot walk across the gap.
        if dy<6880 or edge((x,y),view.actual,view.zoom)>88:return i+1
    return 0


def hangar_rail(view,chapter):
    """Vehicle Hangar P2 closes behind the first player at x=64398.

    The two cameras stop at opposite ends of the room. The doorway can
    leave a teammate outside the trailing viewport by less than the usual
    88px margin, with nobody else visible to guide that player's movement.
    Recognise the actual clamped limits (arena plus the 128-unit margin)
    so crossing this coordinate in an ordinary follow view does nothing.
    """
    if chapter!=7 or not view.anchored or not .58<=view.zoom<=.72:return 0
    cx,cy=view.actual
    half=640/view.zoom
    if abs(cy-3232)>4 or min(abs(cx-half-64270),abs(cx+half-67870))>5:return 0
    for i,(x,y) in enumerate(view.positions):
        if not (59600<=x<64270 and 2176<=y<=3650):continue
        tx,ty=view.positions[1-i]
        if 64400<=tx<=67743 and 2940<=ty<=3035 and (64270-x)*view.zoom>24:
            return i+1
    return 0


def clipped(view,i):
    if not view.anchored:return False
    pos=view.positions[i];other=view.positions[1-i]
    if edge(pos,view.actual,view.zoom)<=88:return False
    # A runner can cross the far edge while the other camera is still
    # panning to the fight. Permit half a screen height of overrun here.
    if edge(other,view.actual,view.zoom)<=360 and blocked(
            pos,other,view.desired,view.actual,view.zoom):return True
    # Wide scrolling arenas can clamp each camera at a different end.
    # Neither actor is visible in the trailing view. Require a full screen
    # of displacement, with the centre between the two players and much
    # closer to the other one. The destination must also pass its own check.
    home=(pos[0]-view.actual[0])*view.zoom
    away=(other[0]-view.actual[0])*view.zoom
    if (home*away<0 and abs(home)>1280+128 and 640<abs(away)<abs(home)*.5
            and abs(other[1]+96-view.actual[1])*view.zoom<360+12):
        return True
    # Zoomed combat zones can hide a player even when two characters
    # are separated by less than the full width or height of the viewport.
    if outside(view.positions,view.actual,view.zoom)!=i+1:return False
    for axis,half in enumerate((640,360)):
        gap=other[axis]-pos[axis]
        correction=view.actual[axis]-view.desired[axis]
        # Some locks (Abandoned Buildings) rewrite the desired centre too.
        # The rail and actor anchor still belong to the off-screen seat.
        displacement=view.actual[axis]-pos[axis]
        redirected=(gap*correction>0 and abs(correction)*view.zoom>half*.67)
        forced=(gap*displacement>0 and abs(displacement)*view.zoom>half+88
                and abs(gap)*view.zoom>half*1.65)
        if ((redirected or forced) and abs(gap)*view.zoom>half+64 and
                abs(view.actual[axis]-other[axis])<abs(gap)*.62):
            return True
    return False


class Catchup:
    def __init__(self,host):
        self.index=0 if host else 1
        self.reset(None)

    def reset(self,scope):
        self.scope=scope
        self.next=0
        self.frame=-1
        self.prev=None
        self.candidate=None
        self.lag=0
        self.hold=0
        self.live=False
        self.cool=0
        self.kind=''

    def observe(self,view,number,generation,frame,chapter=None):
        scope=(number,generation)
        if scope!=self.scope or frame+14<self.frame:
            self.reset(scope)
        if view is None:
            self.prev=None;self.candidate=None;self.lag=0;self.kind='';self.live=False
            return
        if frame<=self.frame:return
        prev=self.prev
        continuous=(prev is not None and view.scene==prev.scene and frame-self.frame<=14 and
            view.follow>prev.follow and view.rail>prev.rail)
        fixed=(continuous and view.fixed_id and prev.fixed_id==view.fixed_id and
               view.fixed_count>prev.fixed_count and math.dist(view.fixed_center,prev.fixed_center)<=12 and
               abs(view.fixed_zoom-prev.fixed_zoom)<.04)
        # fixed_count advances on every render tick. It proves activity,
        # not a new cinematic. Use the camera instance for continuity.
        # Dirty Docks. Missing the swing drops one seat against the
        # warehouse wall (x=9952), 79 pixels left of the fixed view. The
        # dormant follow camera still centres that character downstairs.
        # Do not lower the margin in scrolling or transitional views.
        warehouse=(fixed and chapter==2 and view.fixed_visible and prev.fixed_visible
                   and view.anchored and abs(view.fixed_zoom-.6)<.01
                   and math.dist(view.fixed_center,(11151.,3050.))<4)
        lag=outside(view.positions,view.fixed_center,view.fixed_zoom,56 if warehouse else 88) if fixed else 0
        # A level can keep updating a camera that is not actually on screen.
        # At the swing point and on arena exit its centre is behind the runner.
        # Never recall a player who is still visible in their own live view.
        # A positional camera can be on both screens while the dormant
        # follow camera continues to follow the player downstairs (Freezer).
        # Require two current samples and a safe destination in the picture.
        shown=(lag and view.fixed_visible and prev.fixed_visible and
               edge(view.positions[2-lag],view.fixed_center,view.fixed_zoom)<=0)
        if lag==self.index+1 and not shown and edge(view.positions[self.index],view.actual,view.zoom)<=88:
            lag=0
        if lag and (math.dist(*view.positions)*view.fixed_zoom<540 or
                (not view.grounded[lag-1] and
                 abs(view.positions[0][0]-view.positions[1][0])*view.fixed_zoom<640)):
            lag=0
        mode='arena' if lag else ''
        lower=roof_exit(view,chapter)
        shaft=resort_shaft(view,chapter)
        hangar=hangar_rail(view,chapter)
        if hangar:
            lag=hangar;mode='hangar'
        elif shaft:
            lag=shaft;mode='shaft'
        elif lower:
            lag=lower;mode='roof'
        elif not lag and clipped(view,self.index):
            lag=self.index+1;mode='bounds'
        self.prev=view
        self.frame=frame
        self.lag=lag
        self.kind=mode
        self.live=continuous
        token=(view.scene,view.fixed_id,lag)
        if not continuous or token!=self.candidate or not lag:self.hold=frame
        self.candidate=token if lag else None

    def update(self,history,number,generation,frame,busy,now,chapter=None):
        if (number,generation)!=self.scope:self.reset((number,generation))
        if busy or not history or not generation or frame<20:
            self.observe(None,number,generation,frame)
            return
        if now<self.next:return
        self.next=now+.042
        try:view=read_view(history.read,self.index)
        except (OSError,ValueError,struct.error):view=None
        self.observe(view,number,generation,frame,chapter)

    def on_press(self,kind):
        # A confirmed camera lock overrides the normal F6 direction. Do not
        # invert a downed-player rescue. Invalid health discards the view.
        # A manual request already establishes intent. Protect its direction
        # from the first confirmed live lock, including the six frames before
        # the older debounce expired. Automatic movement still needs 18 ticks.
        if kind in (1,2) and self.lag and self.live:
            return 8+self.lag
        return kind

    def hidden_target(self,frame):
        """Do not accept a camera regroup onto a second lost player."""
        v=self.prev
        # On this exit the shared street camera hides the safe upper floor.
        # Only allow the climber's seat as a destination, and only on land.
        if self.kind in ('roof','shaft') and v and abs(self.frame-frame)<=14:
            return self.lag==self.index+1 or not v.grounded[self.index]
        if (v and self.kind=='arena' and v.fixed_visible and self.live
                and abs(self.frame-frame)<=14 and self.frame-self.hold>=18
                and self.lag==2-self.index and
                edge(v.positions[self.index],v.fixed_center,v.fixed_zoom)<=0):
            return not v.grounded[self.index]
        # A live fixed arena can be rendering while the unused follow
        # camera still points at the missing player. In the docks warehouse
        # it excludes both the upper catwalk and the player left behind.
        # Require agreement on which seat is outside, active render ticks,
        # a full debounce and a grounded recipient inside the fixed view.
        if (v and self.kind=='arena' and self.live and self.lag==2-self.index
                and v.anchored and abs(frame-self.frame)<=14 and self.frame-self.hold>=18
                and edge(v.positions[1-self.index],v.actual,v.zoom)>88
                and edge(v.positions[self.index],v.fixed_center,v.fixed_zoom)<=0
                and math.dist(v.desired,v.positions[1-self.index])+640 <
                    math.dist(v.desired,v.positions[self.index])):
            return not v.grounded[self.index]
        return (v is not None and v.anchored and abs(self.frame-frame)<=14 and
                edge(v.positions[self.index],v.actual,v.zoom)>88)

    def poll(self,history,number,generation,frame,available,now=None):
        if not available or self.scope!=(number,generation) or not self.prev:return False
        if frame<self.cool or self.lag!=self.index+1 or abs(frame-self.frame)>14:return False
        if self.frame-self.hold<18 or not self.prev.grounded[1-self.index]:return False
        if not self.prev.grounded[self.index] and self.frame-self.hold<54:return False
        self.cool=frame+60
        print('LAN locked camera regroup',self.lag,self.kind,'at',frame,flush=True)
        return True


class Commands(base.Commands):
    def __init__(self,host,*,lab=False):
        super().__init__(host,lab=lab)
        self.reader=Reader()

    def _send(self,op,kind,seq,target):
        # A guest may ask to regroup itself. Only the host can initiate
        # movement of seat 1. Preserve this restriction on hotkey requests.
        if (not self.host and op==base.ASK and kind==2 and self.catchup and
            self.catchup.on_press(kind)==10):
            kind=10
        super()._send(op,kind,seq,target)

    def _publish(self,kind,seq,frame):
        super()._publish(kind,seq,frame)
        if self.catchup and kind in (1,2,9,10):
            self.catchup.cool=frame+30

    def _queue(self,kind):
        if self.catchup and kind in (1,2):
            changed=self.catchup.on_press(kind)
            if changed!=kind:
                print('LAN F6 protected',kind,'moving seat',changed-8,flush=True)
                kind=changed
        if kind==10 and self.host and self.catchup and self.catchup.hidden_target(self.box._load(base.TICK)):
            return
        if kind in (1,2,9,10):
            # Two hotkeys in the same tick must not undo one another.
            if self.pending and self.pending[0] in (1,2,9,10):return
            if any(q in (9,10) for q in self.queued) and kind in (1,2):return
            self.queued=[q for q in self.queued if q not in (1,2,9,10)]
        super()._queue(kind)

    def _receive(self,data,frame,now,available):
        op,kind,high,number,generation,seq,target=base.PACKET.unpack(data)
        if op==READER:
            self.reader.receive(self.box,kind,high,(number,generation,seq,target))
            return
        if (not self.host and op==base.PLAN and not high and kind==9 and
            (number,generation)==(self.round,self.generation) and seq>self.handled and
            self.catchup and self.catchup.hidden_target(frame)):
            self._send(base.DECLINE,kind,seq,target)
            return
        if (not self.host and op==base.PLAN and not high and kind in (1,2) and
            (number,generation)==(self.round,self.generation) and seq>self.handled and
            self.catchup and not self.pending and available and 10<=target-frame<=base.LEAD+100):
            # Only the guest can see a clamp that affects just its own view.
            # Decline unsafe reversal. Request movement of the guest only.
            protected=self.catchup.on_press(kind)
            if protected>8 and protected-8!=kind:
                self._send(base.DECLINE,kind,seq,target)
                if protected==10:self._send(base.ASK,10,0,frame)
                return
        super()._receive(data,frame,now,available)

    def poll(self,box,link,number,*,busy=False,exercise=None,history=None,now=None):
        self.reader.poll(box,link,number,box._load(base.GEN),busy,now)
        if self.catchup:
            self.catchup.update(history,number,box._load(base.GEN),box._load(base.TICK),busy,
                                time.monotonic() if now is None else now,box._load(64 if self.host else 92))
        super().poll(box,link,number,busy=busy,exercise=exercise,history=history)
